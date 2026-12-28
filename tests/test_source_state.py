"""
a monitor which can not be asked must never look like a monitor without problems
"""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from Nagstamon.agent_api import ActionError, run_action, snapshot
from Nagstamon.config import Server, conf
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import create_server
from Nagstamon.servers import Generic
from Nagstamon.telegram_bot import TelegramBot

TYPES = ('Nagios', 'Zabbix', 'ZabbixProblemBased', 'Dynatrace')
EMPTY_TABLE = '<html><body><table class="status"><tr><th>Host</th></tr></table></body></html>'


class Engine:
    def __init__(self):
        self.polls = []

    def process(self, name, hosts, started=None):
        self.polls.append(sorted(hosts))


@pytest.fixture
def engine(monkeypatch, tmp_path):
    engine = Engine()
    monkeypatch.setattr(Generic, 'get_automation_engine', lambda: engine)
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield engine
    conf.servers.pop('fake', None)


@pytest.fixture
def monitor():
    """
    local web server which answers like told by .answer(request body) -> status code, body
    """
    class Handler(http.server.BaseHTTPRequestHandler):
        def answer(self):
            request = self.rfile.read(int(self.headers.get('Content-Length') or 0))
            code, body = self.server.answer(request)
            self.send_response(code)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.url = f'http://127.0.0.1:{server.server_port}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def make_server(url='http://127.0.0.1:9', server_type='Nagios'):
    server_conf = Server()
    server_conf.name, server_conf.type, server_conf.enabled = 'fake', server_type, True
    server_conf.monitor_url = server_conf.monitor_cgi_url = url
    server_conf.username, server_conf.password = 'bob', 'fictitious'
    server_conf.authentication = 'basic'
    conf.servers['fake'] = server_conf
    server = create_server(server_conf)
    server.init_config()
    return server


def poll(server, result=None, hosts=('db01',)):
    """
    one poll with a made-up answer of the connector
    """
    def collect():
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return result()
        server.new_hosts = {}
        for name in hosts:
            host = GenericHost()
            host.name, host.server, host.status = name, server.name, 'UP'
            service = GenericService()
            service.host, service.name, service.server, service.status = name, 'Disk', server.name, 'CRITICAL'
            host.services['Disk'] = service
            server.new_hosts[name] = host
        return result or Result()

    server._get_status, server.init_http = collect, lambda: None
    returned = server.get_status()
    del server._get_status, server.init_http
    return returned


FAILURES = {
    'connection': Result(result='ERROR', error='requests.exceptions.ConnectionError: refused', status_code=-1),
    'timeout': Result(result='ERROR', error='requests.exceptions.ReadTimeout: too slow', status_code=-1),
    'certificate': Result(result='ERROR', error='requests.exceptions.SSLError: self-signed', status_code=-1),
    'authentication': Result(result='ERROR', error='HTTP Error 401: Unauthorized', status_code=401),
    'http status only': Result(result='', error='', status_code=503),
    'surprise in connector': KeyError('unexpected'),
    'no answer at all': lambda: None,
}


def assert_alert_is_kept(server, engine, polls=1):
    assert list(server.hosts) == ['db01']
    assert server.critical == 1 and not server.all_ok
    assert len(server.nagitems_filtered['services']['CRITICAL']) == 1
    assert server.get_worst_status_current() == 'CRITICAL'
    assert list(server.events_history) == list(server.events_current) != []
    # nothing which could be taken as a recovery
    assert engine.polls == [['db01']] * polls


@pytest.mark.parametrize('failure', FAILURES)
def test_failure_keeps_the_last_valid_snapshot(engine, failure):
    server = make_server()
    poll(server)
    last_success = server.last_success
    poll(server, FAILURES[failure], hosts=())
    assert_alert_is_kept(server, engine)
    assert server.source_state == ('AUTH ERROR' if failure == 'authentication' else 'STALE')
    assert server.last_success == last_success
    assert server.status == 'ERROR' and server.status_description
    assert not server.isChecking
    # the same alert is not announced again by every failed poll
    assert server.worst_status_diff == 'UP'


@pytest.mark.parametrize('failure', FAILURES)
def test_failure_before_any_success_is_not_ok(engine, failure):
    server = make_server()
    assert server.source_state == 'UNKNOWN'
    poll(server, FAILURES[failure], hosts=())
    assert server.source_state == ('AUTH ERROR' if failure == 'authentication' else 'ERROR')
    assert server.last_success is None and engine.polls == []


def test_recovery_and_valid_empty_answer(engine):
    server = make_server()
    poll(server)
    poll(server, FAILURES['certificate'], hosts=())
    poll(server)
    assert_alert_is_kept(server, engine, polls=2)
    assert server.source_state == 'OK' and not server.tls_error and server.status_description == ''
    poll(server, hosts=())
    assert server.source_state == 'OK' and server.all_ok and server.hosts == {}
    assert engine.polls[-1] == []


def test_recovery_is_announced_only_once(engine):
    server = make_server()
    poll(server)
    poll(server, hosts=())
    assert (server.worst_status_last, server.worst_status_current) == ('CRITICAL', 'UP')
    poll(server, FAILURES['connection'], hosts=())
    assert (server.worst_status_last, server.worst_status_current) == ('UP', 'UP')


def test_rest_of_a_failed_poll_is_not_mixed_into_the_next(engine):
    server = make_server()
    poll(server)

    def partial():
        server.new_hosts = {'gone': GenericHost()}
        return FAILURES['connection']

    poll(server, partial)

    def collect_without_reset():
        assert server.new_hosts == {}
        return Result()

    poll(server, collect_without_reset)


def test_successful_second_login_is_used_at_once(engine):
    server = make_server()
    poll(server)
    answers = [FAILURES['authentication'], Result()]
    poll(server, lambda: answers.pop(0))
    assert answers == []
    assert server.source_state == 'OK' and server.hosts == {} and not server.refresh_authentication


@pytest.mark.parametrize('glitch', ['BadStatusLine', 'ConnectionResetError'])
def test_only_a_single_glitch_is_ignored(engine, glitch):
    server = make_server()
    failure = Result(result='ERROR', error=f'requests.exceptions.ConnectionError: {glitch}', status_code=-1)
    poll(server, failure, hosts=())
    assert server.source_state == 'ERROR'
    poll(server)
    last_success = server.last_success
    poll(server, failure, hosts=())
    assert server.source_state == 'OK' and server.status == server.status_description == ''
    assert server.status_code < 400 and server.last_success == last_success
    poll(server, failure, hosts=())
    assert server.source_state == 'STALE'
    assert_alert_is_kept(server, engine)


def test_disabled_server_is_not_asked(engine):
    server = make_server()
    server.enabled = False
    poll(server)
    assert server.hosts == {} and engine.polls == []


# --- real connectors ---------------------------------------------------------------------

BAD_ANSWERS = {
    'server error': (500, 'broken'),
    'unavailable': (503, ''),
    'not found': (404, '<html><body>nothing here</body></html>'),
    'bad request': (400, '{}'),
    'unauthorized': (401, ''),
    'login page': (200, '<html><body><form><table class="login"><tr><td>Login</td></tr></table></form></body></html>'),
    'empty body': (200, ''),
    'empty object': (200, '{}'),
    'list': (200, '[]'),
    'null': (200, 'null'),
    'api error': (200, '{"jsonrpc": "2.0", "error": {"code": -32500, "message": "x", "data": "no"}, "id": 1}'),
    'null result': (200, '{"jsonrpc": "2.0", "result": null, "problems": null, "id": 1}'),
}


@pytest.mark.parametrize('server_type', TYPES)
@pytest.mark.parametrize('answer', BAD_ANSWERS)
def test_connector_does_not_take_a_bad_answer_for_empty(engine, monitor, server_type, answer):
    server = make_server(monitor.url, server_type)
    poll(server)
    monitor.answer = lambda request: BAD_ANSWERS[answer]
    server.get_status()
    assert_alert_is_kept(server, engine)
    assert server.source_state in ('STALE', 'AUTH ERROR')


@pytest.mark.parametrize('server_type', TYPES)
def test_connector_is_stale_when_the_monitor_is_gone(engine, monitor, server_type):
    server = make_server(monitor.url, server_type)
    poll(server)
    monitor.shutdown()
    monitor.server_close()
    server.timeout = 5
    server.get_status()
    assert_alert_is_kept(server, engine)
    assert server.source_state in ('STALE', 'AUTH ERROR')


def valid_empty(server_type):
    def answer(request):
        if server_type == 'Nagios':
            return 200, EMPTY_TABLE
        if server_type == 'Dynatrace':
            return 200, '{"totalCount": 0, "problems": []}'
        method = json.loads(request)['method']
        result = {'apiinfo.version': '7.0.0', 'user.login': 'token'}.get(
            method, {'userid': '1', 'authenticated': True} if method == 'user.checkAuthentication' else [])
        return 200, json.dumps({'jsonrpc': '2.0', 'result': result, 'id': 1})
    return answer


@pytest.mark.parametrize('server_type', TYPES)
def test_connector_accepts_a_valid_empty_answer(engine, monitor, server_type):
    server = make_server(monitor.url, server_type)
    poll(server)
    monitor.answer = valid_empty(server_type)
    server.get_status()
    assert server.source_state == 'OK', server.status_description
    assert server.hosts == {} and server.all_ok


# --- consumers ---------------------------------------------------------------------------

def test_snapshot_tells_the_state_of_the_source(engine):
    server = make_server()
    assert snapshot({'fake': server})['servers'][0]['state'] == 'UNKNOWN'
    assert snapshot({'fake': server})['servers'][0]['last_success'] is None
    poll(server)
    assert snapshot({'fake': server})['servers'][0]['state'] == 'OK'
    poll(server, FAILURES['certificate'], hosts=())
    data = snapshot({'fake': server})
    assert data['servers'][0]['state'] == 'STALE'
    assert data['servers'][0]['last_success'] == server.last_success.astimezone().strftime('%Y-%m-%dT%H:%M:%S%z')
    assert len(data['problems']) == 1


def test_actions_are_refused_while_the_state_is_uncertain(engine, monkeypatch):
    server = make_server()
    calls = []
    monkeypatch.setattr(server, 'set_recheck', calls.append)
    request = {'action': 'recheck', 'server': 'fake', 'host': 'db01'}
    poll(server)
    poll(server, FAILURES['connection'], hosts=())
    with pytest.raises(ActionError, match='STALE'):
        run_action({'fake': server}, request, {})
    assert calls == []
    poll(server)
    run_action({'fake': server}, request, {})
    assert len(calls) == 1


def test_telegram_does_not_call_an_unreachable_monitor_ok(engine, tmp_path):
    server = make_server()
    bot = TelegramBot('1:token', ['1'], {'fake': server}, tmp_path, {}, ['CRITICAL'], transport=lambda *args, **kwargs: None)
    poll(server, hosts=())
    assert bot.answer('1', 'status', []) == 'fake: OK'
    assert bot.answer('1', 'problems', []) == 'No problems.'
    poll(server, FAILURES['connection'], hosts=())
    assert 'OK' not in bot.answer('1', 'status', [])
    assert 'STALE' in bot.answer('1', 'status', [])
    assert 'fake' in bot.answer('1', 'problems', []) and 'STALE' in bot.answer('1', 'problems', [])


GUI_SCRIPT = '''
import os, sys, time
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == 'icon_in_systray')
conf.update_interval_seconds = 3600
for name in ('one', 'two'):
    server = Server()
    server.name, server.type, server.enabled = name, 'Nagios', True
    server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
    conf.servers[name] = server
from Nagstamon.objects import Result
from Nagstamon.servers import servers
from Nagstamon.qui import app, statuswindow, systrayicon
from Nagstamon.qui.globals import statuswindow_properties

vboxes = {vbox.server.name: vbox for vbox in statuswindow.servers_vbox.children()}
# the workers ask once at start, afterwards the interval is too long for another attempt
end = time.time() + 30
while not all(server.has_error for server in servers.values()) and time.time() < end:
    app.processEvents()
    time.sleep(0.05)
for _ in range(20):
    app.processEvents()
    time.sleep(0.05)

def poll(name, error=''):
    server = servers[name]
    server.init_http = lambda: None
    server._get_status = lambda: Result(result='ERROR' if error else '', error=error, status_code=200)
    server.thread_counter = 99999
    vboxes[name].table.worker.get_status()
    app.processEvents()

def icon():
    return next(key for key in ('ERROR', 'UNKNOWN', 'OK') if systrayicon.icon().cacheKey() ==
                systrayicon.icons[key].cacheKey())

def green():
    return not statuswindow.statusbar.color_labels['OK'].isHidden()

for server in servers.values():
    server.last_success, server.last_failed, server.has_error = None, False, False
    server.status = server.status_description = ''
statuswindow.statusbar.reset_error()
systrayicon.reset_error()
statuswindow.statusbar.summarize_states()
assert not green()
poll('one')
assert icon() == 'UNKNOWN' and not green(), 'the second monitor was not asked yet'
statuswindow.show_window_systrayicon()
assert not statuswindow_properties.status_ok
poll('two')
assert icon() == 'OK' and green()
poll('two', 'requests.exceptions.ConnectionError: refused')
text = vboxes['two'].label_status.text().strip()
assert icon() == 'ERROR' and not green()
assert text.startswith('Connection error') and 'stale' in text and servers['two'].last_success.strftime('%X') in text
poll('one')
assert icon() == 'ERROR' and not green(), 'another monitor hides the error'
poll('two')
assert icon() == 'OK' and green()
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_gui_is_only_green_if_every_monitor_was_asked(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', GUI_SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'


@pytest.mark.parametrize('server_type', TYPES)
def test_nothing_after_the_collection_fails_unnoticed(engine, monkeypatch, server_type):
    """
    what follows a valid collection only logs its errors, so nobody sees that it does not work
    """
    from Nagstamon.auto_tickets import AutoTickets
    errors, seen = [], []
    observe = AutoTickets.observe
    monkeypatch.setattr(AutoTickets, 'observe', lambda self, monitor, hosts, conf, healthy:
                        seen.append((monitor, sorted(hosts), healthy)) or observe(self, monitor, hosts, conf, healthy))
    server = make_server(server_type=server_type)
    monkeypatch.setattr(server, 'error', lambda error: errors.append(error) or ('ERROR', repr(error[1])))
    poll(server)
    assert errors == []
    poll(server, FAILURES['timeout'])
    poll(server, hosts=())
    assert errors == []
    assert seen == [('fake', ['db01'], True), ('fake', [], False), ('fake', [], True)]
