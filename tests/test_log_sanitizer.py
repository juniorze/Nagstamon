"""
no credential may reach a log - all secrets in here are made up
"""
import copy
import io
import json
import logging
import sys

import pytest

from Nagstamon.log_sanitizer import MASK, SanitizedQueue, SanitizingFilter, print_exc, sanitize, sanitize_text

SECRET = 'S3cr3t-Fict1tious'
HEX_TOKEN = '0123456789abcdef' * 2


@pytest.mark.parametrize('text', [
    f'https://monitor/cgi?user=bob&password={SECRET}&host=web',
    f'https://monitor/cgi?autologin_key={SECRET}',
    f'https://bob:{SECRET}@monitor/nagios',
    f'proxy http://bob:a@{SECRET}@proxy:3128 refused',
    f'https://sso/?next=https%3A%2F%2Fmonitor%3Ftoken%3D{SECRET}%26a%3D1',
    f'Authorization: Digest username="bob", response="{SECRET}"',
    f'Authorization: Basic {SECRET}',
    f'Cookie: a=1; nagiosxi={SECRET}; b=2',
    f'Set-Cookie: sid={SECRET}; Path=/; HttpOnly',
    f'sent Bearer {SECRET} to server',
    f"{{'X-Auth-Token': '{SECRET}', 'Accept': '*/*'}}",
    f'{{"user": "bob", "password": "{SECRET}"}}',
    f'{{"password": "a\\"{SECRET}"}}',
    f'{{"body": "{{\\"password\\": \\"{SECRET}\\"}}"}}',
    f'{{"user": "bob", "password": "{SECRET}',
    f'{{"password": ["x", {{"y": "{SECRET}"}}',
    f"{{'password': b'{SECRET}'}}",
    f"[('username', 'bob'), ('password', '{SECRET}')]",
    f'script.exe --password {SECRET} --host web',
    f"['script.exe', '--api-key', '{SECRET}']",
    f'plink.exe -ssh web -l bob -pw {SECRET}',
    f'tool -p "{SECRET} x" web',
    f'sshpass -p{SECRET} ssh web',
    f'curl -u bob:{SECRET} https://web',
    f'curl --user "bob:{SECRET}" https://web',
    f'xfreerdp /u:bob /p:{SECRET} /v:web',
    f'password = {SECRET}',
    f'server.web01.password={SECRET}',
    f'see...password={SECRET}',
    'x.' * 300 + f'password={SECRET}',
    f'form%5Bpassword%5D={SECRET}&a=1',
    'x' * 100 + f'_password={SECRET}',
    f'smtp://bob:{SECRET}@mail refused, then token: {SECRET}',
    f'PROXY_PASSWORD={SECRET}',
    f'{{"jsonrpc": "2.0", "auth": "{SECRET}", "id": 1}}',
    f'{{"sessionid": "{SECRET}"}}',
])
def test_secret_in_text_is_masked(text):
    result = sanitize_text(text)
    assert SECRET not in result
    assert MASK in result


@pytest.mark.parametrize('text, secret', [
    (f"{{'jsonrpc': '2.0', 'result': '{HEX_TOKEN}', 'id': 1}}", HEX_TOKEN),
    ('https://api.telegram.org/bot123456789:AAFictitious_Token-0123456789abcdefg/getMe', 'AAFictitious'),
    ('Api-Token dt0c01.FICTITIOUS.ABCDEFGHIJKLMNOP', 'FICTITIOUS'),
    ('got eyJhbGciOiJub25lIn0.eyJzdWIiOiJmaWN0In0.c2lnbmF0dXJl back', 'eyJzdWIi'),
])
def test_token_without_telling_name_is_masked(text, secret):
    assert secret not in sanitize_text(text)


@pytest.mark.parametrize('text', [
    'DEBUG: 2026-12-14 10:00:00 Nagios web01 HTTP CRITICAL - Socket timeout after 10 seconds',
    'Filter: PASSIVEONLY web01;Disk C:',
    'fetch_url: https://monitor/nagios/cgi-bin/status.cgi?host=all&servicestatustypes=28 CGI Data: None',
    "{'jsonrpc': '2.0', 'result': '7.4.0', 'id': 1}",
    "{'auth': None, 'id': 1}",
    'Basic authentication failed, mail admin@example.org',
])
def test_harmless_text_stays_readable(text):
    assert sanitize_text(text) == text


def test_context_around_the_secret_survives():
    assert sanitize_text(f'GET https://monitor/cgi?password={SECRET}&host=web01 failed') == \
        f'GET https://monitor/cgi?password={MASK}&host=web01 failed'


def test_nested_data_is_masked_and_the_original_untouched():
    payload = {'user': 'bob', 'list': [{'api_token': SECRET}, ('password', SECRET), f'password={SECRET}'],
               'headers': {'Authorization': SECRET, b'Cookie': SECRET.encode()},
               'cookies': {'any': SECRET}, 'command': ['x.exe', '--password', SECRET, 'web01'], 'count': 3}
    before = copy.deepcopy(payload)
    result = sanitize(payload)
    assert SECRET not in repr(result)
    assert payload == before
    assert (result['user'], result['count'], result['command'][3]) == ('bob', 3, 'web01')
    json.dumps(sanitize({'command': ['a', '--token', SECRET]}))


def test_unsanitizable_data_is_omitted():
    class Broken:
        def __str__(self):
            raise ValueError(SECRET)

    endless = {'password': SECRET}
    endless['self'] = endless
    assert SECRET not in repr(sanitize(endless))
    assert 'omitted' in sanitize_text(Broken())


def test_long_text_does_not_block():
    from time import monotonic
    started = monotonic()
    for text in ('a' * 300000, 'password' * 40000, '\\' * 100000, '"password": "' * 20000, 'a.' * 150000,
                 'a-' * 150000, 'a.password' * 30000, '--password' * 30000):
        sanitize_text(text)
    assert monotonic() - started < 10


def test_queue_masks_whatever_is_added():
    queue = SanitizedQueue()
    queue.append(f'password={SECRET}')
    queue.extend([f'token={SECRET}'])
    queue.insert(0, f'secret={SECRET}')
    assert len(queue) == 3 and SECRET not in repr(queue)


def test_exception_is_printed_without_secret():
    output = io.StringIO()
    try:
        raise ValueError(f'https://bob:{SECRET}@monitor refused')
    except ValueError:
        print_exc(file=output)
    assert SECRET not in output.getvalue() and 'ValueError' in output.getvalue()


def test_logging_filter():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(SanitizingFilter())
    logger = logging.Logger('fictitious')
    logger.addHandler(handler)
    logger.error('sent %s', {'password': SECRET})
    try:
        raise ValueError(f'token={SECRET}')
    except ValueError:
        logger.exception('failed')
    assert SECRET not in stream.getvalue() and 'ValueError' in stream.getvalue()


# --- the places which really log ------------------------------------------------------------


@pytest.fixture
def debug_log(monkeypatch):
    from Nagstamon.config import conf, debug_queue
    monkeypatch.setattr(conf, 'debug_mode', True)
    debug_queue.clear()
    yield debug_queue
    debug_queue.clear()


@pytest.mark.parametrize('cgi_data', [
    {'username': 'bob', 'password': SECRET, 'nested': {'token': SECRET}},
    json.dumps({'method': 'user.login', 'params': {'username': 'bob', 'password': SECRET}}),
    f'username=bob&password={SECRET}',
])
def test_fetch_url_logs_no_secret_and_sends_the_original(debug_log, cgi_data):
    from Nagstamon.servers.Generic import GenericServer
    sent = []

    class Session:
        def post(self, url, data=None, **kwargs):
            sent.append(copy.deepcopy(data))
            raise ConnectionError(f'https://bob:{SECRET}@monitor refused')

    server = GenericServer(name='fake')
    server.session, server.encoding, server.authentication = Session(), None, 'basic'
    server.refresh_authentication = False
    before = copy.deepcopy(cgi_data)
    server.fetch_url(f'https://monitor/?token={SECRET}', cgi_data=cgi_data)
    assert sent == [before] and cgi_data == before
    log = '\n'.join(debug_log)
    assert 'fetch_url' in log and 'refused' in log and SECRET not in log


def test_zabbix_problem_based_login_response_is_not_logged(debug_log, monkeypatch, capsys):
    from Nagstamon.servers.ZabbixProblemBased import ZabbixLightApi

    class Response:
        status_code = 200

        def json(self):
            return {'jsonrpc': '2.0', 'result': SECRET, 'id': 1}

    stream = io.StringIO()
    monkeypatch.setattr(sys, 'stderr', stream)
    api = ZabbixLightApi('fictitious', 'https://monitor', True)
    sent = []
    monkeypatch.setattr(api.r_session, 'post', lambda url, json, **kwargs: sent.append(json) or Response())
    assert api.do_request('user.login', {'username': 'bob', 'password': SECRET}) == SECRET
    assert sent[0]['params']['password'] == SECRET
    assert 'user.login' in stream.getvalue() and SECRET not in stream.getvalue()


def test_automation_log_has_no_secret(tmp_path):
    from Nagstamon.automation import AutomationEngine
    engine = AutomationEngine(tmp_path)
    engine.log({'event': 'execution', 'command': ['x.exe', '--token', SECRET], 'stdout': f'password={SECRET}',
                'host': 'web01'})
    engine.close()
    content = (tmp_path / 'automation.log').read_text(encoding='utf-8')
    assert SECRET not in content
    assert json.loads(content.splitlines()[-1])['host'] == 'web01'


def test_action_log_has_no_secret(tmp_path):
    from Nagstamon.agent_api import ACTIONS_LOG, append_action_log
    append_action_log(tmp_path, {'action': 'recheck', 'host': 'web01', 'comment': f'password={SECRET}'},
                      error=f'https://bob:{SECRET}@monitor refused', source='mcp')
    content = (tmp_path / ACTIONS_LOG).read_text(encoding='utf-8')
    assert SECRET not in content
    assert 'web01' in content and 'refused' in content
