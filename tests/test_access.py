"""
who may do what by the local API and by Telegram
"""
import http.client
import json

import pytest

import nagstamon_mcp
from Nagstamon import agent_api
from Nagstamon.agent_api import AgentApi, RateLimiter
from test_agent_api import DEFAULTS, FakeServer, tool
from test_telegram_bot import bot, callback, message  # noqa: F401 - fixture


@pytest.fixture
def running(tmp_path):
    server = FakeServer('nagios1')
    api = AgentApi({'nagios1': server}, tmp_path, DEFAULTS).start()
    yield api, server, tmp_path
    api.stop()


def send(api, method='POST', path='/v1/action', body=None, **headers):
    connection = http.client.HTTPConnection('127.0.0.1', api.port, timeout=10)
    data = body if isinstance(body, bytes) else json.dumps(
        body or {'action': 'recheck', 'server': 'nagios1', 'host': 'db01'}).encode()
    defaults = {'Authorization': f'Bearer {api.token}', 'Content-Type': 'application/json', 'X-Request-Id': 'id-1'}
    defaults.update({key.replace('_', '-'): value for key, value in headers.items()})
    connection.request(method, path, data if method == 'POST' else None,
                       {key: value for key, value in defaults.items() if value is not None})
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def log(directory):
    path = directory / 'agent_actions.log'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


ACTIONS = {'acknowledge': {}, 'recheck': {}, 'schedule_downtime': {'hours': 1}}


@pytest.mark.parametrize('name', ACTIONS)
def test_read_only_access_allows_no_action(running, name):
    api, server, directory = running
    api.access = 'read'
    for reading in ('get_status', 'list_problems'):
        assert not tool(directory, reading)[0]
    error, _, text = tool(directory, name, server='nagios1', host='db01', **ACTIONS[name])
    assert error and 'read only' in text and server.calls == []
    assert log(directory)[-1]['ok'] is False and log(directory)[-1]['request']['host'] == 'db01'
    api.access = 'actions'
    assert not tool(directory, name, server='nagios1', host='db01', **ACTIONS[name])[0]
    assert len(server.calls) == 1


def test_unknown_access_means_read_only(running):
    api, server, _ = running
    api.access = 'whatever'
    assert send(api)[0] == 403 and server.calls == []


def test_access_follows_the_setting_without_restart(monkeypatch, tmp_path):
    from Nagstamon.config import conf
    assert conf.agent_api_access == 'actions', 'existing clients keep working'
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    agent_api.apply_agent_api(True)
    try:
        token = agent_api.current.token
        monkeypatch.setattr(conf, 'agent_api_access', 'read')
        agent_api.apply_agent_api(True)
        assert agent_api.current.access == 'read' and agent_api.current.token == token
    finally:
        agent_api.apply_agent_api(False)


def test_request_is_executed_only_once(running):
    api, server, _ = running
    assert send(api)[0] == 200
    assert send(api)[0] == 409
    assert send(api, X_Request_Id=None)[0] == 400
    assert send(api, X_Request_Id='x' * 500)[0] == 400
    assert len(server.calls) == 1
    assert send(api, X_Request_Id='id-2')[0] == 200


@pytest.mark.parametrize('headers', [{'Origin': 'https://example.com'}, {'Host': 'example.com'},
                                     {'Host': 'example.com:80'}, {'Content_Type': 'text/plain'},
                                     {'Authorization': 'Bearer wrong'}, {'Authorization': None},
                                     {'Authorization': 'Bearer \xe9'}])
def test_requests_of_websites_and_strangers_are_refused(running, headers):
    api, server, _ = running
    assert send(api, **headers)[0] in (401, 403, 415)
    assert server.calls == []
    if 'Content_Type' not in headers:
        assert send(api, 'GET', '/v1/status', **headers)[0] in (401, 403)


@pytest.mark.parametrize('body, headers', [
    (b'[]', {}), (b'{', {}), (b'\xff', {}), (b'{}', {'Content_Length': '-1'}), (b'{}', {'Content_Length': 'x'}),
    (b'x' * 70000, {}),
    ({'action': ['recheck'], 'server': 'nagios1', 'host': 'db01'}, {}),
    ({'action': 'recheck', 'server': ['nagios1'], 'host': 'db01'}, {}),
    ({'action': 'recheck', 'server': 'nagios1', 'host': {'a': 1}}, {}),
    ({'action': 'acknowledge', 'server': 'nagios1', 'host': 'db01', 'sticky': 'false'}, {}),
    ({'action': 'acknowledge', 'server': 'nagios1', 'host': 'db01', 'comment': 'x' * 1001}, {}),
    ({'action': 'acknowledge', 'server': 'nagios1', 'host': 'db01', 'comment': 5}, {}),
    ({'action': 'downtime', 'server': 'nagios1', 'host': 'db01', 'hours': True}, {}),
])
def test_malformed_input_has_no_effect(running, body, headers):
    api, server, _ = running
    assert send(api, body=body, **headers)[0] == 400
    assert server.calls == []


def test_comment_stays_in_one_line(running):
    api, server, _ = running
    send(api, body={'action': 'acknowledge', 'server': 'nagios1', 'host': 'db01', 'comment': 'a\r\nb\x00c'})
    assert server.calls[0][1]['comment'] == 'a  b c'


def test_too_many_requests_are_refused(running):
    api, server, _ = running
    api.action_limit = RateLimiter(2, 60)
    codes = [send(api, X_Request_Id=f'r{number}')[0] for number in range(4)]
    assert codes == [200, 200, 429, 429] and len(server.calls) == 2
    api.read_limit = RateLimiter(1, 60)
    assert [send(api, 'GET', '/v1/status')[0] for _ in range(2)] == [200, 429]


def test_rate_limiter_window():
    now = [0]
    limiter = RateLimiter(2, 10, clock=lambda: now[0])
    assert [limiter.allow('a'), limiter.allow('a'), limiter.allow('a'), limiter.allow('b')] == [True, True, False, True]
    now[0] = 11
    assert limiter.allow('a')


# --- Telegram -----------------------------------------------------------------------------

def said(text, user=None, chat=-222):
    update = message(text, chat=chat)
    if user:
        update['message']['from'] = {'id': user}
    return update


def pressed(transport, user=None, chat=-222, button=0):
    data = [p for p in transport.sent() if 'reply_markup' in p][-1]['reply_markup']['inline_keyboard'][0][button]
    update = callback(data['callback_data'], chat=chat)
    if user:
        update['callback_query']['from'] = {'id': user}
    return update


def test_only_allowed_users_may_command(bot):  # noqa: F811
    instance, server, transport, directory = bot
    instance.user_ids = {'7'}
    for update in (said('/status', 8), said('/status')):
        instance.handle_update(update)
    assert transport.calls == []
    instance.handle_update(said('/problemas', 7))
    instance.handle_update(said('/recheck 1', 7))
    instance.handle_update(pressed(transport, 8))
    instance.handle_update(pressed(transport))
    assert server.calls == []
    # the attempt of somebody else does not use up the confirmation
    instance.handle_update(pressed(transport, 7))
    assert len(server.calls) == 1
    assert log(directory)[-1]['source'] == 'telegram:-222:7'


def test_confirmation_belongs_to_the_one_who_asked(bot):  # noqa: F811
    instance, server, transport, _ = bot
    instance.handle_update(said('/problemas', 7))
    instance.handle_update(said('/recheck 1', 7))
    instance.handle_update(pressed(transport, 8, button=1))
    instance.handle_update(pressed(transport, 8))
    assert server.calls == []
    instance.handle_update(pressed(transport, 7))
    instance.handle_update(pressed(transport, 7))
    assert len(server.calls) == 1


def test_confirmation_expires(bot, monkeypatch):  # noqa: F811
    instance, server, transport, _ = bot
    instance.handle_update(said('/problemas', 7))
    instance.handle_update(said('/recheck 1', 7))
    from Nagstamon import telegram_bot
    now = telegram_bot.time.time()
    monkeypatch.setattr(telegram_bot.time, 'time', lambda: now + telegram_bot.PENDING_TTL + 1)
    instance.handle_update(pressed(transport, 7))
    assert server.calls == []


def test_too_many_commands_are_answered_once(bot):  # noqa: F811
    instance, _, transport, _ = bot
    instance.limiter = RateLimiter(2, 60)
    for _ in range(5):
        instance.handle_update(said('/status', 7))
    assert len(transport.sent()) == 3 and 'Too many' in transport.sent()[-1]['text']
    instance.handle_update(said('/status', 7, chat=111))
    assert len(transport.sent()) == 4


def test_mcp_client_numbers_its_requests(running):
    _, _, directory = running
    for _ in range(2):
        nagstamon_mcp.call_api(directory, 'POST', '/v1/action',
                               {'action': 'recheck', 'server': 'nagios1', 'host': 'db01'})
