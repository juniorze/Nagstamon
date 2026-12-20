"""
what the local API promises to other programs
"""

import http.client
import json
from pathlib import Path

import pytest

from Nagstamon.agent_api import AgentApi, MAX_READS
from Nagstamon.api_contract import CONTRACT, SCHEMAS
from test_agent_api import DEFAULTS, FakeServer, Item

TYPES = {'string': str, 'boolean': bool, 'integer': int, 'null': type(None), 'array': list, 'object': dict}


def fits(value, schema, where='answer'):
    """
    the part of JSON Schema which the contract uses - clients have to ignore unknown fields, but here they are told
    """
    if '$ref' in schema:
        schema = SCHEMAS[schema['$ref'].rpartition('/')[2]]
    if 'enum' in schema:
        assert value in schema['enum'], where
    if 'type' in schema:
        types = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        assert type(value) in [TYPES[name] for name in types], f'{where}: {value!r}'
    if 'minimum' in schema and value is not None:
        assert value >= schema['minimum'], where
    if isinstance(value, list):
        for entry in value:
            fits(entry, schema['items'], where)
    if 'properties' in schema:
        assert set(schema['required']) <= set(value) <= set(schema['properties']), where
        for name, entry in value.items():
            fits(entry, schema['properties'][name], f'{where}.{name}')
    elif isinstance(value, dict) and 'additionalProperties' in schema:
        for entry in value.values():
            fits(entry, schema['additionalProperties'], where)


@pytest.fixture
def api(tmp_path):
    api = AgentApi({'m': FakeServer('m')}, tmp_path, DEFAULTS, 'test').start()
    yield api
    api.stop()


def ask(api, path, method='GET', token=None, body=None, **headers):
    connection = http.client.HTTPConnection('127.0.0.1', api.port, timeout=10)
    connection.request(method, path, None if body is None else json.dumps(body),
                       {'Authorization': f'Bearer {token or api.read_token}', 'Content-Type': 'application/json',
                        **{name.replace('_', '-'): value for name, value in headers.items()}})
    response = connection.getresponse()
    text = response.read()
    connection.close()
    assert response.getheader('X-Nagstamon-Api-Version')
    return response.status, json.loads(text) if text else None


def schema_of(path, method='get'):
    return CONTRACT['paths'][path][method]['responses']['200']['content']['application/json']['schema']


def test_published_file_is_the_contract():
    published = Path(__file__).parent.parent / 'docs' / 'openapi.json'
    assert json.loads(published.read_text(encoding='utf-8')) == CONTRACT, 'run python -m Nagstamon.api_contract'


def test_every_answer_fits(api):
    for path, offer in CONTRACT['paths'].items():
        # the stream never ends, test_agent_api reads it
        if 'get' in offer and 'text/event-stream' not in offer['get']['responses']['200'].get('content', {}):
            status, data = ask(api, path)
            assert status == 200, path
            fits(data, schema_of(path))
    status, data = ask(api, '/v1/action', 'POST', api.token, {'action': 'recheck', 'server': 'm', 'host': 'db01'},
                       X_Request_Id='1')
    assert status == 200
    fits(data, schema_of('/v1/action', 'post'))


def test_what_the_first_version_had_is_still_there(api):
    """
    this must never be changed, programs made for 1.0 depend on it
    """
    _, status = ask(api, '/v1/status', token=api.token)
    assert {'generated_at', 'servers', 'problems'} <= set(status)
    assert {'name', 'type', 'state', 'last_success', 'error', 'counts'} <= set(status['servers'][0])
    _, problems = ask(api, '/v1/problems?min_severity=DOWN', token=api.token)
    assert {'problems', 'uncertain_servers'} <= set(problems)
    assert {'server', 'host', 'service', 'status', 'status_information', 'duration', 'last_check', 'attempt',
            'acknowledged', 'scheduled_downtime', 'escalated', 'flapping'} <= set(problems['problems'][0])
    # everything at once without asking for pages
    assert len(ask(api, '/v1/problems')[1]['problems']) == 3
    assert {'url', 'token', 'pid', 'version'} == set(json.loads(api.api_file.read_text()))


@pytest.mark.parametrize('path, method, code, name', (
    ('/v1/nothing', 'GET', 404, 'not_found'), ('/v2/status', 'GET', 404, 'not_found'),
    ('/v1/action', 'GET', 405, 'method_not_allowed'), ('/v1/status', 'POST', 405, 'method_not_allowed'),
    ('/v1/status', 'DELETE', 405, 'method_not_allowed'), ('/v1/problems?limit=0', 'GET', 400, 'bad_request'),
    ('/v1/problems?limit=x', 'GET', 400, 'bad_request'), ('/v1/problems?limit=1001', 'GET', 400, 'bad_request'),
    ('/v1/problems?limit=', 'GET', 400, 'bad_request'), ('/v1/problems?cursor=x', 'GET', 400, 'bad_request'),
    ('/v1/problems?cursor=W10=', 'GET', 400, 'bad_request'), ('/v1/problems?cursor=MQ==', 'GET', 400, 'bad_request'),
    ('/v1/problems?min_severity=BAD', 'GET', 400, 'bad_request'),
    ('/v1/problems?include_handled=no', 'GET', 400, 'bad_request')))
def test_errors_are_json(api, path, method, code, name):
    status, data = ask(api, path, method, body={} if method == 'POST' else None)
    assert status == code and data['code'] == name
    fits(data, SCHEMAS['Error'])


def test_unexpected_failure_tells_no_details(api):
    api.servers['m'].nagitems_filtered = {'hosts': None}
    status, data = ask(api, '/v1/status')
    assert status == 500 and data == {'error': 'reading failed', 'code': 'internal_error'}


def test_reading_token_never_acts(api, tmp_path):
    info = json.loads((tmp_path / 'agent_api_read.json').read_text())
    assert info['token'] == api.read_token != api.token
    request = {'action': 'recheck', 'server': 'm', 'host': 'db01'}
    status, data = ask(api, '/v1/action', 'POST', info['token'], request, X_Request_Id='1')
    assert status == 403 and data['code'] == 'forbidden' and api.servers['m'].calls == []
    assert 'only for reading' in (tmp_path / 'agent_actions.log').read_text()
    assert ask(api, '/v1')[1]['access'] == 'read' and ask(api, '/v1', token=api.token)[1]['access'] == 'actions'
    api.access = 'read'
    assert ask(api, '/v1', token=api.token)[1]['access'] == 'read'
    assert ask(api, '/v1', token='wrong')[0] == 401
    api.stop()
    assert not (tmp_path / 'agent_api_read.json').exists()


def test_reading_programs_have_their_own_limit(api):
    for _ in range(MAX_READS):
        api.read_limit.allow(False)
    status, data = ask(api, '/v1')
    assert status == 429 and data['code'] == 'too_many_requests' and ask(api, '/v1', token=api.token)[0] == 200


def fill(server, number):
    server.nagitems_filtered = {'hosts': {}, 'services': {'CRITICAL': [
        Item('h', f's{index // 3:03}', 'CRITICAL') for index in range(number)]}}


def test_pages(api):
    """
    three problems always have the same name here
    """
    server = api.servers['m']
    fill(server, 25)
    seen, cursor, pages = [], '', 0
    while cursor is not None:
        _, data = ask(api, f'/v1/problems?limit=10{"&cursor=" + cursor if cursor else ""}')
        assert data['total'] == 25 and len(data['problems']) <= 10
        seen += [problem['service'] for problem in data['problems']]
        cursor, pages = data['next_cursor'], pages + 1
    assert pages == 3 and seen == sorted(seen) and len(seen) == 25
    # what vanishes meanwhile does not move the next page
    _, data = ask(api, '/v1/problems?limit=12')
    del server.nagitems_filtered['services']['CRITICAL'][:6]
    _, after = ask(api, f'/v1/problems?limit=12&cursor={data["next_cursor"]}')
    assert after['problems'][0]['service'] == 's004'


def test_handled_ones_can_be_left_out(api):
    _, data = ask(api, '/v1/problems?include_handled=false')
    assert data['total'] == len(data['problems']) == 2


def test_health(api):
    api.servers['m'].last_success = None
    assert ask(api, '/v1/health')[1]['status'] == 'ok'
    api.servers['m'].source_state = 'STALE'
    _, data = ask(api, '/v1/health')
    assert data['status'] == 'degraded' and data['mode'] == 'desktop' and data['servers'][0]['state'] == 'STALE'


def test_running_collection_is_not_shown(api):
    server = api.servers['m']
    server.published_items = None
    _, data = ask(api, '/v1/problems')
    assert data['problems'] == [] and data['uncertain_servers'][0]['state'] == 'UNKNOWN'
    server.published_items, server.nagitems_filtered = server.nagitems_filtered, {'hosts': {}, 'services': {}}
    assert ask(api, '/v1/problems')[1]['total'] == 3
