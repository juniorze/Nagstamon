"""
end to end tests: fake monitor server -> agent_api (local HTTP) -> nagstamon_mcp (MCP stdio)

No GUI, no real configuration folder, no network beyond 127.0.0.1.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from Nagstamon.agent_api import AgentApi, snapshot

sys.path.insert(0, str(Path(__file__).parent.parent))
import nagstamon_mcp  # noqa: E402

DEFAULTS = {'acknowledge_comment': 'acknowledged', 'acknowledge_sticky': False, 'acknowledge_notify': False,
            'acknowledge_persistent': False, 'downtime_hours': 2, 'downtime_minutes': 0,
            'downtime_comment': 'scheduled downtime', 'downtime_fixed': True}


class Item:
    def __init__(self, host, service, status, acknowledged=False):
        self.host, self.name = host, service or host
        self._is_host = not service
        self.status = status
        self.status_information = f'{status} info'
        self.duration, self.last_check, self.attempt = '5m', 'now', '3/3'
        self.acknowledged, self.scheduled_downtime, self.flapping = acknowledged, False, False

    def is_host(self):
        return self._is_host


class FakeHost:
    def __init__(self, services):
        self.services = {s: object() for s in services}


class FakeServer:
    TYPE = 'Nagios'
    MENU_ACTIONS = ['Recheck', 'Acknowledge', 'Downtime']
    enabled = True
    username = 'operator'
    status_description = ''

    def __init__(self, name):
        self.name = name
        self.calls = []
        self.hosts = {'db01': FakeHost([]), 'web02': FakeHost(['HTTP'])}
        self.nagitems_filtered = {'hosts': {'DOWN': [Item('db01', '', 'DOWN')]},
                                  'services': {'WARNING': [Item('web02', 'HTTP', 'WARNING', acknowledged=True)],
                                               'CRITICAL': [Item('web02', 'HTTP', 'CRITICAL')]}}

    def get_name(self):
        return self.name

    def action_confirmed(self, response):
        return response == 'confirmed'

    def set_recheck(self, info):
        self.calls.append(('recheck', info))
        return 'confirmed'

    def set_acknowledge(self, info):
        self.calls.append(('acknowledge', info))
        return 'confirmed'

    def set_downtime(self, info):
        self.calls.append(('downtime', info))
        return 'confirmed'

    def get_start_end(self, host):
        return '12-11-2026 21:00:00', '12-11-2026 23:00:00'


@pytest.fixture
def api(tmp_path):
    server = FakeServer('nagios1')
    instance = AgentApi({'nagios1': server}, tmp_path, DEFAULTS, 'test').start()
    yield instance, server, tmp_path
    instance.stop()


def call(directory, method, params=None, request_id=1):
    return nagstamon_mcp.handle(directory, {'jsonrpc': '2.0', 'id': request_id, 'method': method,
                                            'params': params or {}})


def tool(directory, name, **arguments):
    response = call(directory, 'tools/call', {'name': name, 'arguments': arguments})['result']
    return response['isError'], response.get('structuredContent'), response['content'][0]['text']


def test_snapshot_sorted_worst_first():
    data = snapshot({'nagios1': FakeServer('nagios1')})
    assert [p['status'] for p in data['problems']] == ['CRITICAL', 'DOWN', 'WARNING']
    assert data['servers'][0]['counts'] == {'DOWN': 1, 'WARNING': 1, 'CRITICAL': 1}


def test_api_file_written_and_removed(api):
    instance, _, directory = api
    info = json.loads((directory / 'agent_api.json').read_text())
    assert info['url'].startswith('http://127.0.0.1:') and info['token'] == instance.token
    instance.stop()
    assert not (directory / 'agent_api.json').exists()


def test_wrong_token_rejected(api):
    _, _, directory = api
    info = json.loads((directory / 'agent_api.json').read_text())
    info['token'] = 'wrong'
    (directory / 'agent_api.json').write_text(json.dumps(info))
    error, _, text = tool(directory, 'get_status')
    assert error and 'unauthorized' in text


def test_initialize_and_tools_list(api):
    _, _, directory = api
    init = call(directory, 'initialize', {'protocolVersion': '2025-06-18'})['result']
    assert init['serverInfo']['name'] == 'nagstamon' and 'tools' in init['capabilities']
    names = {t['name'] for t in call(directory, 'tools/list')['result']['tools']}
    assert names == {'get_status', 'list_problems', 'acknowledge', 'schedule_downtime', 'recheck'}
    assert nagstamon_mcp.handle(directory, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}) is None


def test_list_problems_filters(api):
    _, _, directory = api
    _, data, _ = tool(directory, 'list_problems', min_severity='DOWN')
    assert [p['status'] for p in data['problems']] == ['CRITICAL', 'DOWN']
    _, data, _ = tool(directory, 'list_problems', include_handled=False)
    assert all(not p['acknowledged'] for p in data['problems']) and data['count'] == 2


def test_uncertain_servers_are_reported(api):
    _, server, directory = api
    assert tool(directory, 'list_problems')[1]['uncertain_servers'] == []
    server.source_state = 'STALE'
    _, data, _ = tool(directory, 'list_problems', server='nagios1')
    assert data['count'] == 3
    assert data['uncertain_servers'] == [{'name': 'nagios1', 'state': 'STALE', 'last_success': None}]
    assert tool(directory, 'list_problems', server='other')[1]['uncertain_servers'] == []
    error, _, text = tool(directory, 'recheck', server='nagios1', host='db01')
    assert error and 'uncertain' in text and server.calls == []


def test_actions_reach_server_and_are_logged(api):
    _, server, directory = api
    assert not tool(directory, 'acknowledge', server='nagios1', host='web02', service='HTTP', comment='on it')[0]
    assert not tool(directory, 'recheck', server='nagios1', host='db01')[0]
    assert not tool(directory, 'schedule_downtime', server='nagios1', host='db01', hours=3)[0]
    kinds = [c[0] for c in server.calls]
    assert kinds == ['acknowledge', 'recheck', 'downtime']
    assert server.calls[0][1]['comment'] == 'on it' and server.calls[0][1]['author'] == 'operator'
    # end follows the requested duration, not the monitor's suggested +2h
    assert server.calls[2][1]['end_time'] == '12-12-2026 00:00:00'
    log = [json.loads(line) for line in (directory / 'agent_actions.log').read_text().splitlines()]
    assert len(log) == 3 and all(entry['ok'] for entry in log)


@pytest.mark.parametrize('arguments, message', [
    ({'server': 'other', 'host': 'db01'}, 'unknown or disabled server'),
    ({'server': 'nagios1', 'host': 'nope'}, 'host is not among'),
    ({'server': 'nagios1', 'host': 'web02', 'service': 'SSH'}, 'service is not among'),
])
def test_invalid_targets_are_refused(api, arguments, message):
    _, server, directory = api
    error, _, text = tool(directory, 'recheck', **arguments)
    assert error and message in text and server.calls == []


def test_invalid_downtime_duration(api):
    _, server, directory = api
    error, _, text = tool(directory, 'schedule_downtime', server='nagios1', host='db01', hours=0)
    assert error and 'duration' in text and server.calls == []


def test_not_running_gives_clear_error(tmp_path):
    error, _, text = tool(tmp_path, 'get_status')
    assert error and 'not running' in text


def test_stdio_roundtrip(api):
    _, _, directory = api
    messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                 'params': {'name': 'get_status', 'arguments': {}}}]
    script = Path(__file__).parent.parent / 'nagstamon_mcp.py'
    output = subprocess.run([sys.executable, str(script), '--config-dir', str(directory)],
                            input='\n'.join(json.dumps(m) for m in messages) + '\n',
                            capture_output=True, text=True, timeout=30, encoding='utf-8').stdout
    responses = [json.loads(line) for line in output.splitlines()]
    assert [r['id'] for r in responses] == [1, 2]
    assert responses[1]['result']['structuredContent']['total_problems'] == 3


def read_events(instance, count, token=None, last=None):
    """
    the first events of one stream, as a local program reads them
    """
    import http.client
    connection = http.client.HTTPConnection('127.0.0.1', instance.port, timeout=10)
    headers = {'Authorization': f'Bearer {token or instance.read_token}', 'Host': f'127.0.0.1:{instance.port}'}
    if last is not None:
        headers['Last-Event-ID'] = str(last)
    connection.request('GET', '/v1/events', headers=headers)
    response = connection.getresponse()
    if response.status != 200:
        return response.status, []
    events, event = [], {}
    while len(events) < count:
        line = response.fp.readline().decode().rstrip('\n')
        if not line:
            if event:
                events.append(event)
            event = {}
        elif not line.startswith(':'):
            key, _, value = line.partition(': ')
            event[key] = value
    connection.close()
    return 200, events


def test_event_stream_snapshot_changes_and_resume(api):
    instance, server, _ = api
    instance.event_seconds = 0.05
    code, events = read_events(instance, 1)
    assert code == 200 and events[0]['event'] == 'snapshot'
    first = int(events[0]['id'])
    assert len(json.loads(events[0]['data'])['problems']) == 3
    # a problem goes away while nobody listens: coming back gets just that
    server.nagitems_filtered['hosts'] = {}
    instance.update_events()
    code, events = read_events(instance, 1, last=first)
    assert events[0]['event'] == 'problem.gone' and int(events[0]['id']) == first + 1
    assert json.loads(events[0]['data'])['host'] == 'db01'
    # a number never given out brings a new snapshot instead of a gap
    code, events = read_events(instance, 1, last=first + 50)
    assert events[0]['event'] == 'snapshot'


def test_event_stream_needs_token_and_has_a_limit(api):
    instance, _, _ = api
    assert read_events(instance, 1, token='wrong')[0] == 401
    for _ in range(instance.streams.limit):
        assert instance.streams.enter()
    assert read_events(instance, 1)[0] == 503


def test_grafana_table_tells_age_and_errors():
    from datetime import datetime, timedelta
    from Nagstamon.agent_api import grafana_table
    good, old = FakeServer('nag'), FakeServer('zbx')
    good.source_state, good.last_success = 'OK', datetime.now() - timedelta(seconds=30)
    old.source_state, old.last_success, old.status_description = 'STALE', datetime.now() - timedelta(minutes=20), 'timeout'
    table = grafana_table({'nag': good, 'zbx': old})
    assert table['schema_version'] == 1
    rows = {row['monitor']: row for row in table['rows']}
    assert rows['nag']['current'] is True and 25 <= rows['nag']['age_seconds'] <= 60
    assert rows['nag']['problems'] == 3 and rows['nag']['critical'] == 2 and rows['nag']['warning'] == 1
    assert rows['nag']['worst'] in ('CRITICAL', 'DOWN')
    # old data is never shown as current, and the reason is there
    assert rows['zbx']['current'] is False and rows['zbx']['error'] == 'timeout' and rows['zbx']['age_seconds'] >= 1200


def test_grafana_table_is_read_with_the_read_token(api):
    import http.client
    instance, _, _ = api
    connection = http.client.HTTPConnection('127.0.0.1', instance.port, timeout=10)
    connection.request('GET', '/v1/grafana', headers={'Authorization': f'Bearer {instance.read_token}',
                                                      'Host': f'127.0.0.1:{instance.port}'})
    answer = json.loads(connection.getresponse().read())
    assert answer['rows'][0]['monitor'] == 'nagios1'


def test_dashboard_token_only_reads_the_grafana_table(tmp_path):
    import http.client
    import socket
    probe = socket.socket()
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()
    instance = AgentApi({'nagios1': FakeServer('nagios1')}, tmp_path, DEFAULTS, 'test', port=port,
                        dashboard_token='d' * 40).start()
    try:
        assert instance.port == port

        def ask(path, token):
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            connection.request('GET', path, headers={'Authorization': f'Bearer {token}', 'Host': f'127.0.0.1:{port}'})
            return connection.getresponse().status

        assert ask('/v1/grafana', 'd' * 40) == 200
        assert ask('/v1/status', 'd' * 40) == 403 and ask('/v1/events', 'd' * 40) == 403
        assert ask('/v1/grafana', 'e' * 40) == 401
        # the dashboard never gets the token for actions
        assert ask('/v1/status', instance.read_token) == 200
    finally:
        instance.stop()


def test_short_dashboard_token_is_not_accepted(tmp_path):
    instance = AgentApi({}, tmp_path, DEFAULTS, 'test', dashboard_token='short').start()
    try:
        assert instance.dashboard_token == ''
    finally:
        instance.stop()


def test_example_dashboard_reads_what_the_table_has():
    from Nagstamon.agent_api import grafana_table
    dashboard = json.loads((Path(__file__).parent.parent / 'docs/grafana/nagstamon-dashboard.json').read_text())
    row = grafana_table({'nagios1': FakeServer('nagios1')})['rows'][0]
    for panel in dashboard['panels']:
        for target in panel['targets']:
            assert target['url'].endswith('/v1/grafana') and target['root_selector'] == 'rows'
            assert {column['selector'] for column in target['columns']} <= set(row)
    # no token in the file, it belongs to the data source
    assert 'Bearer ' not in json.dumps(dashboard['panels'])
