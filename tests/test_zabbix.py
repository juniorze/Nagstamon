"""
API tokens, severity, several problems and big lists of both Zabbix connectors

The answers are those Zabbix 7.0.32 and 7.4.16 gave in a lab.
"""

import json
import logging

import pytest

from Nagstamon.config import conf
from test_monitor_versions import make_server, profile, trigger, web, zabbix_api  # noqa: F401 - fixtures

KINDS = ('Zabbix', 'ZabbixProblemBased')
TOKEN = 'fictitious-token-0123456789abcdef'
NOT_VALID = {'code': -32602, 'message': 'Invalid params.', 'data': 'Not authorized.'}
EXPIRED = {'code': -32500, 'message': 'Application error.', 'data': 'API token expired.'}
DENIED = {'code': -32500, 'message': 'Application error.', 'data': 'No permissions to call "{}".'}


def api(version='7.4.16', triggers=None, refuse=None):
    """
    the API as it answers to the token in the place this version wants to have it, refuse(request) gives an error
    """
    answer = zabbix_api(version, triggers or [trigger(1), trigger(2)])

    def handle(handler):
        request = json.loads(handler.body)
        if request['method'] == 'user.login':
            raise AssertionError('a token needs no login')
        if request['method'] != 'apiinfo.version':
            old = tuple(map(int, version.split('.')[:2])) < (6, 4)
            found = request.get('auth') if old else (handler.headers.get('Authorization') or '').partition('Bearer ')[2]
            error = NOT_VALID if found != TOKEN or old and handler.headers.get('Authorization') else \
                refuse(request) if refuse else None
            if error:
                return json.dumps({'jsonrpc': '2.0', 'error': error, 'id': 1})
            # the rest is the same as with a session
            request['auth' if old else 'ignored'] = 'token'
            handler.headers.replace_header('Authorization', 'Bearer token') if not old else None
            request.pop('ignored', None)
            handler.body = json.dumps(request)
        return answer(handler)
    return handle


def connect(url, kind, token=TOKEN):
    server = make_server(url, kind)
    conf.servers['fake'].authentication = server.authentication = 'bearer'
    server.username, server.password = '', token
    return server


def services(server):
    return [service for host in server.hosts.values() for service in host.services.values()]


# --- tokens

@pytest.mark.parametrize('version', ('5.4.0', '6.0.30', '6.4.0', '7.0.32', '7.4.16'))
@pytest.mark.parametrize('kind', KINDS)
def test_token_works_without_login(web, kind, version):
    server = connect(web(api(version)).url, kind)
    for _ in range(2):
        server.get_status()
        assert server.source_state == 'OK', server.status_description
        assert len(services(server)) == 2


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('error, text, state', ((NOT_VALID, 'not valid', 'AUTH ERROR'),
                                                (EXPIRED, 'expired', 'AUTH ERROR'),
                                                (DENIED, 'permission', 'ERROR')))
def test_problems_of_a_token_are_told_apart(web, kind, error, text, state):
    def refuse(request):
        return {**error, 'data': error['data'].format(request['method'])}
    server = connect(web(api(refuse=refuse)).url, kind)
    server.get_status()
    assert server.source_state == state and text in server.status_description, server.status_description
    assert TOKEN not in server.status_description and 'Traceback' not in server.status_description
    assert (server.login_problem != '') == (state == 'AUTH ERROR')
    assert not server.hosts


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('version, token, text', (('7.4.16', '', 'missing'), ('5.2.0', TOKEN, '5.4')))
def test_impossible_token_is_told(web, kind, version, token, text):
    monitor = web(api(version))
    server = connect(monitor.url, kind, token)
    server.get_status()
    assert text in server.status_description
    assert {json.loads(request.body)['method'] for request in monitor.requests} <= {'apiinfo.version'}


@pytest.mark.parametrize('kind', KINDS)
def test_a_new_token_is_used(web, kind):
    server = connect(web(api()).url, kind, 'old')
    server.get_status()
    assert server.source_state == 'AUTH ERROR'
    # what the dialog does
    server.password, server.refresh_authentication = TOKEN, False
    server.reset_http()
    server.get_status()
    assert server.source_state == 'OK' and server.login_problem == ''


@pytest.mark.parametrize('version', ('6.0.30', '7.4.16'))
@pytest.mark.parametrize('kind', KINDS)
def test_token_is_never_logged(web, monkeypatch, caplog, capsys, kind, version):
    from Nagstamon.config import debug_queue
    monkeypatch.setattr(conf, 'debug_mode', True)
    debug_queue.clear()
    with caplog.at_level(logging.DEBUG):
        server = connect(web(api(version)).url, kind)
        server.get_status()
    written = capsys.readouterr()
    assert TOKEN not in '\n'.join(map(str, debug_queue)) + written.out + written.err
    debug_queue.clear()


def test_refused_password_is_not_tried_twice(web):
    """
    Zabbix blocks accounts after some attempts
    """
    answer = zabbix_api('7.4.16', [trigger(1)])

    def handle(handler):
        if json.loads(handler.body)['method'] == 'user.login':
            return json.dumps({'jsonrpc': '2.0', 'id': 1, 'error': {
                'code': -32500, 'message': 'Application error.',
                'data': 'Incorrect user name or password or account is temporarily blocked.'}})
        if json.loads(handler.body)['method'] == 'user.checkAuthentication':
            return json.dumps({'jsonrpc': '2.0', 'id': 1, 'error': NOT_VALID})
        return answer(handler)
    monitor = web(handle)
    server = make_server(monitor.url, 'Zabbix')
    server.get_status()
    assert sum('user.login' in request.body for request in monitor.requests) == 1
    assert server.refresh_authentication and server.source_state != 'OK'
    assert 'KeyError' not in server.status_description


@pytest.mark.parametrize('kind', KINDS)
def test_ended_session_is_renewed(web, kind):
    """
    Zabbix answers with an error to a session it does not know any more
    """
    answer, sessions = zabbix_api('7.4.16', [trigger(1)]), []

    def handle(handler):
        method = json.loads(handler.body)['method']
        if method == 'user.login':
            sessions.append(True)
        elif method == 'user.checkAuthentication' and not sessions[-1:] == [True]:
            return json.dumps({'jsonrpc': '2.0', 'error': {'code': -32602, 'message': 'Invalid params.',
                                                           'data': 'Session terminated, re-login, please.'}, 'id': 1})
        return answer(handler)
    server = make_server(web(handle).url, kind)
    server.get_status()
    logins = len(sessions)
    sessions.append(False)
    server.get_status()
    assert server.source_state == 'OK', server.status_description
    assert sessions.count(True) == logins + 1


# --- severity, names and several problems of one trigger

def problem(number, trigger_number=1, severity='2', acknowledged='0', suppressed='0', name=None):
    return {'eventid': str(number), 'objectid': str(trigger_number), 'severity': severity, 'acknowledged': acknowledged,
            'suppressed': suppressed, 'clock': '1765000000', 'name': name or f'Problem {trigger_number}', 'opdata': ''}


def fake(triggers, problems, fail=lambda method, params, count: None, seen=None):
    """
    API which really filters, sorts and limits - fail() may refuse a request
    """
    counts = {}

    def handle(handler):
        request = json.loads(handler.body)
        method, params = request['method'], request['params']
        counts[method] = counts.get(method, 0) + 1
        error = fail(method, params, counts[method])
        if error:
            return json.dumps({'jsonrpc': '2.0', 'error': {'code': -32500, 'message': 'x', 'data': error}, 'id': 1})
        if method == 'trigger.get':
            ids = params.get('triggerids')
            ids = None if ids is None else {ids} if isinstance(ids, str) else set(ids)
            result = [entry for entry in triggers if ids is None or entry['triggerid'] in ids]
            if 'selectHosts' not in params:
                result = [{'triggerid': entry['triggerid']} for entry in result]
        elif method == 'problem.get':
            result = sorted((entry for entry in problems
                             if ('objectids' not in params or entry['objectid'] in params['objectids']) and
                             int(entry['eventid']) >= int(params.get('eventid_from', 0))),
                            key=lambda entry: int(entry['eventid']))[:params.get('limit')]
        else:
            result = {'apiinfo.version': '7.4.16', 'user.login': 'token', 'user.checkAuthentication': True}.get(method, [])
        if seen is not None:
            seen.append((method, params))
        return json.dumps({'jsonrpc': '2.0', 'result': result, 'id': 1})
    return handle


def test_changed_severity_is_the_same_problem(web):
    triggers, problems = [trigger(1)], [problem(91)]
    server = make_server(web(fake(triggers, problems)).url, 'Zabbix')
    server.get_status()
    before, = services(server)
    problems[0]['severity'] = triggers[0]['lastEvent']['severity'] = '5'
    server.get_status()
    after, = services(server)
    assert (before.status, after.status) == ('WARNING', 'DISASTER')
    assert (before.eventid, before.name) == (after.eventid, after.name)


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('name', ('Service is down on db01', 'Disk is full', 'CPU on host'))
def test_names_stay_as_they_are(web, kind, name):
    entry = trigger(1, items=False, name=name)
    server = make_server(web(fake([entry], [problem(91, name=name)])).url, kind)
    server.get_status()
    service, = services(server)
    assert service.name == name


def several(web, *problems, last):
    entry = trigger(1)
    entry['lastEvent'] = {**entry['lastEvent'], **last}
    server = make_server(web(fake([entry], list(problems))).url, 'Zabbix')
    server.get_status()
    return services(server)[0]


def test_closing_the_newest_problem_does_not_hide_the_others(web):
    """
    the last event is the recovery of the closed one and has the severity 0
    """
    service = several(web, problem(17, severity='4'), problem(18, severity='2'),
                      last={'eventid': '21', 'value': '0', 'severity': '0'})
    assert (service.eventid, service.status) == ('18', 'WARNING')
    assert '1 more open problem' in service.status_information


def test_acknowledged_problem_does_not_hide_the_others(web):
    service = several(web, problem(17, severity='4'), problem(18, acknowledged='1'),
                      last={'eventid': '18', 'acknowledged': '1'})
    assert (service.eventid, service.status, service.acknowledged) == ('17', 'HIGH', False)
    service = several(web, problem(17, acknowledged='1'), problem(18, acknowledged='1'),
                      last={'eventid': '18', 'acknowledged': '1'})
    assert (service.eventid, service.acknowledged) == ('18', True)


def test_single_problem_is_not_counted(web):
    assert 'more open' not in several(web, problem(91), last={}).status_information


def test_trigger_without_event_has_its_own_severity(web):
    entry = trigger(1)
    entry.update(lastEvent=[], priority='3')
    server = make_server(web(fake([entry], [])).url, 'Zabbix')
    server.get_status()
    assert services(server)[0].status == 'AVERAGE'


# --- big lists

@pytest.mark.parametrize('kind', KINDS)
def test_thousands_of_problems_come_complete(web, kind):
    seen = []
    triggers = [trigger(number) for number in range(1, 2501)]
    server = make_server(web(fake(triggers, [problem(90000 + n, n) for n in range(1, 2501)], seen=seen)).url, kind)
    server.get_status()
    assert server.source_state == 'OK', server.status_description
    assert len({service.eventid for service in services(server)}) == len(services(server)) == 2500
    assert len(seen) < 45
    assert all(len(params.get('triggerids', ())) <= 200 for method, params in seen)


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('method, count', (('trigger.get', 4), ('problem.get', 2)))
def test_failure_in_the_middle_resolves_nothing(web, kind, method, count):
    broken = []
    triggers = [trigger(number) for number in range(1, 1501)]
    server = make_server(web(fake(triggers, [problem(90000 + n, n) for n in range(1, 1501)],
                                  lambda name, params, times: 'timeout' if broken and name == method and
                                  broken.append(1) is None and len(broken) > count else None)).url, kind)
    server.get_status()
    assert len(services(server)) == 1500
    broken.append(1)
    server.get_status()
    if kind == 'ZabbixProblemBased' or method == 'trigger.get':
        assert server.source_state != 'OK' and 'timeout' in server.status_description
    assert len(services(server)) == 1500


def test_big_lists_are_not_asked_at_once(monkeypatch):
    from Nagstamon import zabbix_api
    monkeypatch.setitem(zabbix_api.CHUNKS, 'problem.get', 2)
    known = [{'eventid': str(number)} for number in (5, 7, 8, 12, 30)]
    assert zabbix_api.get_problems(
        lambda method, params: [entry for entry in known if int(entry['eventid']) >= int(params.get('eventid_from', 0))]
        [:params['limit']], {}) == known


@pytest.mark.parametrize('kind', ('Zabbix', 'ZabbixProblemBased'))
def test_tags_are_only_asked_for_if_shown(web, monkeypatch, kind):
    from Nagstamon.config import conf
    seen, tagged = [], {**trigger(1), 'tags': [{'tag': 'team', 'value': 'db'}, {'tag': 'web', 'value': ''}]}
    server = make_server(web(fake([tagged], [problem(91)], seen=seen)).url, kind)
    server.get_status()
    assert not any('selectTags' in params for _, params in seen)
    monkeypatch.setattr(conf, 'table_columns', 'host,tags')
    server.get_status()
    item, = services(server)
    assert item.native_tags == ('zabbix:team=db', 'zabbix:web')
    assert any('selectTags' in params for method, params in seen if method == 'trigger.get')
