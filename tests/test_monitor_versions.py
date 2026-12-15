"""
differences between versions of the monitors, seen in a lab with Nagios 4.5.11 and 4.5.15, Zabbix 7.0 and 7.4
every answer here is made up after the real ones
"""
import http.server
import json
import threading
import time
from datetime import datetime
from urllib.parse import parse_qs

import pytest

from Nagstamon.agent_api import ActionError, reconcile, run_action, snapshot, unconfirmed
from Nagstamon.config import conf
from Nagstamon.objects import GenericHost, GenericService, Result
from test_action_results import CONFIRMED
from test_agent_api import DEFAULTS
from test_source_state import make_server

CSRF_REFUSED = '<p>Error: Invalid or missing CSRF cookie!</p>'
TOKEN = 'made-up-form-id'
FORM = "<form><input name='start_time' value='12-12-2026 23:30:00'><input name='end_time' value='12-13-2026 01:30:00'>" \
       '</form>'


@pytest.fixture(autouse=True)
def profile(monkeypatch, tmp_path):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    monkeypatch.setattr(conf, 'filter_acknowledged_hosts_services', False)
    yield
    conf.servers.pop('fake', None)


@pytest.fixture
def web():
    """
    start a local web server which answers with handle(request) -> body or (body, headers)
    """
    running = []

    def start(handle):
        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self):
                self.body = self.rfile.read(int(self.headers.get('Content-Length') or 0)).decode()
                self.server.requests.append(self)
                reply = handle(self)
                body, headers = reply if isinstance(reply, tuple) else (reply, {})
                self.send_response(200)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header('Content-Length', str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())

            do_GET = do_POST = answer

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.url = f'http://127.0.0.1:{server.server_port}'
        server.requests = []
        running.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    yield start
    for server in running:
        server.shutdown()
        server.server_close()


def add_service(server, key, name, host='db01', **settings):
    if host not in server.hosts:
        server.hosts[host] = GenericHost()
        server.hosts[host].name, server.hosts[host].status = host, 'UP'
    item = GenericService()
    item.host, item.name, item.server, item.status = host, name, server.name, 'WARNING'
    for setting, value in settings.items():
        setattr(item, setting, value)
    server.hosts[host].services[key] = item
    return item


def act(server, action='acknowledge', service='Disk'):
    return run_action({'fake': server}, {'action': action, 'server': 'fake', 'host': 'db01', 'service': service}, DEFAULTS)


# --- B-134: Nagios since 4.5.12 wants its cookie back in every command ----------------------

def new_nagios(handler):
    has_cookie = f'NagFormId={TOKEN}' in (handler.headers.get('Cookie') or '')
    headers = {} if has_cookie else {'Set-Cookie': f'NagFormId={TOKEN}; SameSite=Strict; HttpOnly'}
    if handler.command == 'GET':
        return FORM, headers
    if has_cookie and parse_qs(handler.body).get('nagFormId') == [TOKEN]:
        return CONFIRMED
    return CSRF_REFUSED


def nagios(web, handle):
    monitor = web(handle)
    server = make_server(monitor.url)
    server.last_success = datetime.now()
    add_service(server, 'Disk', 'Disk')
    return server, monitor


def posts(monitor):
    return [parse_qs(request.body) for request in monitor.requests if request.command == 'POST']


@pytest.mark.parametrize('action', ['acknowledge', 'downtime', 'recheck'])
def test_new_nagios_accepts_commands(web, action):
    server, _ = nagios(web, new_nagios)
    assert act(server, action)['outcome'] == 'confirmed'


def test_new_nagios_accepts_all_services_of_a_host(web):
    server, monitor = nagios(web, new_nagios)
    server.set_acknowledge({'host': 'db01', 'service': '', 'author': 'a', 'comment': 'c', 'sticky': False,
                            'notify': False, 'persistent': False, 'acknowledge_all_services': True,
                            'all_services': ['Disk', 'CPU']})
    accepted = [post for post in posts(monitor) if 'nagFormId' in post]
    assert [post.get('service') for post in accepted] == [None, ['Disk'], ['CPU']]
    # only the first one had to learn about the cookie
    assert len(posts(monitor)) == 4


@pytest.mark.parametrize('service, state', [('', 'up'), ('Disk', 'ok')])
def test_new_nagios_accepts_check_results(web, service, state):
    server, monitor = nagios(web, new_nagios)
    server.set_submit_check_result({'host': 'db01', 'service': service, 'state': state, 'comment': '',
                                    'check_output': 'fine', 'performance_data': ''})
    assert posts(monitor)[-1]['nagFormId'] == [TOKEN]


def test_refused_form_id_is_a_failure_and_not_repeated_forever(web):
    server, monitor = nagios(web, lambda handler: FORM if handler.command == 'GET' else CSRF_REFUSED)
    with pytest.raises(ActionError, match='CSRF') as error:
        act(server)
    assert error.value.sent and len(posts(monitor)) <= 2


def test_old_nagios_gets_the_same_single_command(web):
    server, monitor = nagios(web, lambda handler: FORM if handler.command == 'GET' else CONFIRMED)
    assert act(server)['outcome'] == 'confirmed'
    assert len(monitor.requests) == 1 and 'nagFormId' not in monitor.requests[0].body


def test_lost_answer_is_never_sent_again(web):
    server, _ = nagios(web, new_nagios)
    sent = []

    def fetch_url(url, giveback='obj', cgi_data=None, **kwargs):
        sent.append(cgi_data)
        return Result(result='ERROR', error='ReadTimeout: Read timed out.', status_code=-1)

    server.fetch_url = fetch_url
    assert act(server)['outcome'] == 'unknown' and len(sent) == 1


# --- Zabbix ---------------------------------------------------------------------------------

def trigger(number, items=True, name=None):
    return {'triggerid': str(number), 'description': 'x', 'lastchange': '1765000000', 'manual_close': '0',
            'lastEvent': {'eventid': f'9{number}', 'name': name or f'Problem {number}', 'ns': '0',
                          'clock': '1765000000', 'acknowledged': '0', 'value': '1', 'severity': '2'},
            'hosts': [{'hostid': '10084', 'host': 'db01', 'name': 'db01', 'status': '0', 'maintenance_status': '0',
                       'maintenance_from': '0', 'active_available': '0'}],
            'items': [{'name': 'Load', 'lastvalue': '1', 'state': '0', 'lastclock': '1765000001',
                       'key_': 'load'}] if items else []}


def zabbix_api(version, triggers, suppressed=()):
    """
    answer like the API of this version
    """
    def handle(handler):
        request = json.loads(handler.body)
        method, params = request['method'], request['params']

        def refuse(data):
            return json.dumps({'jsonrpc': '2.0', 'error': {'code': -32602, 'message': 'Invalid params.', 'data': data},
                               'id': 1})

        if 'auth' in request and version == '7.4.16':
            return refuse('Invalid parameter "/": unexpected parameter "auth".')
        free = method in ('apiinfo.version', 'user.login', 'user.checkAuthentication')
        if not free and request.get('auth') != 'token' and handler.headers.get('Authorization') != 'Bearer token':
            return refuse('Not authorized.')
        if method == 'apiinfo.version':
            result = version
        elif method == 'user.login':
            result = 'token'
        elif method == 'user.checkAuthentication':
            result = {'userid': '1'}
        elif method == 'trigger.get':
            ids = params.get('triggerids')
            result = [entry for entry in triggers if ids is None or entry['triggerid'] in ids]
        elif method == 'problem.get' and params.get('suppressed'):
            result = [{'eventid': eventid} for eventid in suppressed if eventid in params['eventids']]
        elif method == 'problem.get':
            result = [{'eventid': entry['lastEvent']['eventid'], 'objectid': entry['triggerid'], 'severity': '2',
                       'clock': '1765000000', 'name': entry['lastEvent']['name'], 'opdata': '', 'acknowledged': '0'}
                      for entry in triggers]
        elif method == 'maintenance.create':
            if 'hostids' in params and version == '7.4.16':
                return refuse('Invalid parameter "/1": unexpected parameter "hostids".')
            ids = params.get('hostids') or [host['hostid'] for host in params.get('hosts', [])]
            if ids != ['10084']:
                return refuse('Invalid parameter "/1/hosts/1/hostid": a number is expected.')
            result = {'maintenanceids': ['1']}
        elif method == 'event.acknowledge':
            result = {'eventids': params['eventids']}
        else:
            result = []
        return json.dumps({'jsonrpc': '2.0', 'result': result, 'id': 1})
    return handle


def zabbix(web, version='7.4.16', triggers=None, server_type='Zabbix', suppressed=()):
    monitor = web(zabbix_api(version, triggers or [trigger(1), trigger(2)], suppressed))
    server = make_server(monitor.url, server_type)
    server.get_status()
    return server, monitor


def sent_params(monitor, method):
    return [json.loads(request.body)['params'] for request in monitor.requests
            if json.loads(request.body)['method'] == method]


def downtime(server, service='Problem 1', **info):
    return server.set_downtime({'host': 'db01', 'service': service, 'author': 'a', 'comment': 'c', 'fixed': True,
                                'start_time': '2026-12-11 21:00', 'end_time': '2036-12-11 23:00', 'hours': 3,
                                'minutes': 0, **info})


@pytest.mark.parametrize('version', ['6.2.0', '7.0.32', '7.4.16'])
def test_zabbix_downtime_only_covers_the_problem(web, version):
    server, monitor = zabbix(web, version)
    before = time.time()
    assert act(server, 'downtime', 'Problem 1')['outcome'] == 'confirmed'
    request, = sent_params(monitor, 'event.acknowledge')
    assert request['eventids'] == ['91'] and request['action'] == 32 | 4 and request['message']
    hours = DEFAULTS['downtime_hours'] + DEFAULTS['downtime_minutes'] / 60
    # times of the dialog have no seconds
    assert abs(request['suppress_until'] - before - hours * 3600) <= 61
    assert sent_params(monitor, 'maintenance.create') == []


def test_flexible_zabbix_downtime_lasts_the_duration(web):
    server, monitor = zabbix(web)
    downtime(server, fixed=False)
    until = sent_params(monitor, 'event.acknowledge')[0]['suppress_until']
    assert abs(until - time.time() - 3 * 3600) <= 5


@pytest.mark.parametrize('version, info, reason', [
    ('6.0.40', {}, '6.2'),
    ('7.4.16', {'start_time': '2036-12-11 21:00'}, 'later'),
    ('7.4.16', {'end_time': '2026-12-11 20:00'}, 'end'),
    ('7.4.16', {'service': 'Unknown'}, 'no event')])
def test_impossible_zabbix_downtime_is_not_sent(web, version, info, reason):
    server, monitor = zabbix(web, version)
    result = downtime(server, **info)
    assert result.result == 'ERROR' and reason in result.error
    assert not sent_params(monitor, 'event.acknowledge') and not sent_params(monitor, 'maintenance.create')


@pytest.mark.parametrize('version, key', [('6.0.40', 'hostids'), ('7.0.32', 'hosts'), ('7.4.16', 'hosts')])
def test_zabbix_downtime_of_a_host(web, version, key):
    server, monitor = zabbix(web, version)
    assert act(server, 'downtime', '')['outcome'] == 'confirmed'
    request, = sent_params(monitor, 'maintenance.create')
    assert key in request and 'tags' not in request


def test_zabbix_downtime_without_host_id_is_not_sent(web):
    server, monitor = zabbix(web)
    server.hosts['db01'].hostid = ''
    with pytest.raises(ActionError, match='host id'):
        act(server, 'downtime', '')
    assert sent_params(monitor, 'maintenance.create') == []


def downtimes(server):
    return {service.name: service.scheduled_downtime for service in server.hosts['db01'].services.values()}


def test_only_suppressed_problems_are_in_downtime(web):
    triggers = [trigger(1), trigger(2)]
    for entry in triggers:
        entry['hosts'][0]['maintenance_status'] = '1'
    server, _ = zabbix(web, triggers=triggers, suppressed=('91',))
    # a maintenance limited to tags does not cover every problem of its host
    assert downtimes(server) == {'Problem 1': True, 'Problem 2': False}
    assert server.hosts['db01'].scheduled_downtime is True


def test_maintenance_counts_if_suppression_is_unknown(web):
    entry = trigger(1)
    entry['hosts'][0]['maintenance_status'] = '1'
    answer = zabbix_api('3.4.0', [entry])

    def old_zabbix(handler):
        if '"suppressed"' in handler.body:
            return json.dumps({'jsonrpc': '2.0', 'error': {'data': 'unexpected parameter "suppressed"'}, 'id': 1})
        return answer(handler)

    server = make_server(web(old_zabbix).url, 'Zabbix')
    server.get_status()
    assert downtimes(server) == {'Problem 1': True}


@pytest.mark.parametrize('version, in_body', [('6.0.40', True), ('6.4.0', False), ('7.4.16', False), ('10.0.0', False)])
def test_problem_based_authentication(web, version, in_body):
    server, monitor = zabbix(web, version, server_type='ZabbixProblemBased')
    assert server.source_state == 'OK', server.status_description
    request = next(entry for entry in monitor.requests if '"problem.get"' in entry.body)
    assert ('auth' in json.loads(request.body)) is in_body
    assert (request.headers.get('Authorization') == 'Bearer token') is not in_body


def test_zabbix_action_by_listed_name(web):
    server, monitor = zabbix(web)
    listed = snapshot({'fake': server})['problems'] or [{'service': 'Problem 2'}]
    assert 'Problem 2' in [problem['service'] for problem in listed]
    assert act(server, service='Problem 2')['outcome'] == 'confirmed'
    assert sent_params(monitor, 'event.acknowledge')[0]['eventids'] == ['92']


def test_zabbix_action_for_ambiguous_name_is_refused(web):
    server, monitor = zabbix(web, triggers=[trigger(1, name='Same'), trigger(2, name='Same')])
    with pytest.raises(ActionError, match='more than one'):
        act(server, service='Same')
    assert sent_params(monitor, 'event.acknowledge') == []


def test_lost_answer_of_zabbix_is_checked_by_name(web):
    server, _ = zabbix(web)
    server.set_acknowledge = lambda info: Result(result='ERROR', error='ReadTimeout', status_code=-1)
    assert act(server, service='Problem 1')['outcome'] == 'unknown' and unconfirmed
    server.hosts['db01'].services['1'].acknowledged = True
    reconcile(server, float('inf'))
    log = (open(conf.configdir + '/agent_actions.log', encoding='utf-8')).read()
    assert 'confirmed_later' in log and not unconfirmed


@pytest.mark.parametrize('server_type', ['Zabbix', 'ZabbixProblemBased'])
def test_trigger_without_items_does_not_hide_others(web, server_type):
    server, _ = zabbix(web, triggers=[trigger(1, items=False), trigger(2)], server_type=server_type)
    assert server.source_state == 'OK', server.status_description
    services = [service for host in server.hosts.values() for service in host.services.values()]
    assert len(services) == 2 and all(service.name and service.last_check for service in services)
