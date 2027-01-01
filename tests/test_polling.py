"""
a monitor which is broken, slow or answers strange things must neither block itself forever nor any other one
"""
import http.server
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from Nagstamon import http_session
from Nagstamon.config import conf
from Nagstamon.objects import Result
from Nagstamon.servers import Generic
from test_source_state import EMPTY_TABLE, TYPES, assert_alert_is_kept, engine, make_server, poll, valid_empty  # noqa: F401 - fixture

REFUSED = Result(result='ERROR', error='requests.exceptions.ConnectionError: refused', status_code=-1)


class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self):
        self.body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.server.requests.append((self.command, self.path, dict(self.headers), self.body))
        self.server.answer(self)

    do_GET = do_POST = answer

    def reply(self, code=200, body='', headers=(), length=None):
        self.send_response(code)
        for name, value in dict(headers).items():
            self.send_header(name, value)
        self.send_header('Content-Length', str(len(body) if length is None else length))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class QuietServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # clients which hang up are expected here
        pass


@pytest.fixture
def web():
    """
    start local web servers, every one answers with the given function
    """
    started = []

    def start(answer, address='127.0.0.1'):
        server = QuietServer((address, 0), Handler)
        server.answer, server.requests = answer, []
        server.url = f'http://{address}:{server.server_port}'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return server

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


def good(server_type):
    answer = valid_empty(server_type)
    return lambda handler: handler.reply(*answer(handler.body))


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 1000.0
    monkeypatch.setattr(Generic, 'monotonic', lambda: Clock.now)
    # no jitter, unless a test is about it
    monkeypatch.setattr(Generic.random, 'uniform', lambda low, high: high)
    monkeypatch.setattr(conf, 'update_interval_seconds', 60)
    return Clock


# --- time limits -------------------------------------------------------------------------

@pytest.mark.parametrize('server_type', TYPES)
def test_silent_monitor_runs_into_the_time_limit(engine, web, server_type):
    release = threading.Event()
    monitor = web(lambda handler: release.wait(20))
    server = make_server(monitor.url, server_type)
    poll(server)
    server.timeout = 0.3
    started = time.monotonic()
    server.get_status()
    release.set()
    assert time.monotonic() - started < 8
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE' and 'Timeout' in server.status_description


@pytest.mark.parametrize('server_type', TYPES)
def test_dripping_answer_runs_into_the_total_time_limit(engine, web, monkeypatch, server_type):
    # every single byte comes in time, but the answer never ends
    monkeypatch.setattr(http_session, 'MAX_SECONDS', 0.5)

    def drip(handler):
        handler.reply(body='[', length=10 ** 6)
        for _ in range(400):
            handler.wfile.write(b' ')
            time.sleep(0.05)

    server = make_server(web(drip).url, server_type)
    poll(server)
    started = time.monotonic()
    server.get_status()
    assert time.monotonic() - started < 8
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE'


# --- size and completeness ---------------------------------------------------------------

@pytest.mark.parametrize('encoding', ['', 'gzip'])
@pytest.mark.parametrize('server_type', TYPES)
def test_too_large_answer_is_an_error(engine, web, monkeypatch, server_type, encoding):
    import gzip
    monkeypatch.setattr(http_session, 'MAX_BYTES', 100_000)
    body = b' ' * 1_000_000
    body = gzip.compress(body) if encoding else body

    def answer(handler):
        handler.send_response(200)
        if encoding:
            handler.send_header('Content-Encoding', encoding)
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    server = make_server(web(answer).url, server_type)
    poll(server)
    server.get_status()
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE' and 'too large' in server.status_description


@pytest.mark.parametrize('server_type', TYPES)
def test_incomplete_answer_is_an_error(engine, web, server_type):
    def answer(handler):
        code, body = valid_empty(server_type)(handler.body)
        handler.reply(code, body, length=len(body) + 100)
        handler.close_connection = True

    server = make_server(web(answer).url, server_type)
    poll(server)
    server.get_status()
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE'


def test_cookies_and_compressed_answers_still_work(web):
    import gzip

    def answer(handler):
        body = gzip.compress(b'fine')
        handler.send_response(200)
        handler.send_header('Set-Cookie', 'session=1')
        handler.send_header('Content-Encoding', 'gzip')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    monitor = web(answer)
    server = make_server(monitor.url)
    assert server.fetch_url(monitor.url, giveback='raw').result == 'fine'
    server.fetch_url(monitor.url, giveback='raw')
    assert monitor.requests[1][2]['Cookie'] == 'session=1'
    conf.servers.pop('fake')


# --- redirects ---------------------------------------------------------------------------

@pytest.mark.parametrize('code', [302, 307])
@pytest.mark.parametrize('server_type', TYPES)
def test_redirect_to_another_server_is_refused(engine, web, server_type, code):
    other = web(good(server_type), '127.0.0.2')
    monitor = web(lambda handler: handler.reply(code, headers={'Location': other.url + handler.path}))
    server = make_server(monitor.url, server_type)
    poll(server)
    server.get_status()
    # neither password nor anything else arrives there
    assert other.requests == []
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE'
    assert 'redirects to another server: 127.0.0.2' in server.status_description


@pytest.mark.parametrize('server_type', TYPES)
def test_redirect_within_the_server_is_followed(engine, web, server_type):
    def answer(handler):
        if handler.path.startswith('/moved'):
            return good(server_type)(handler)
        handler.reply(307, headers={'Location': '/moved' + handler.path})

    server = make_server(web(answer).url, server_type)
    server.get_status()
    assert server.source_state == 'OK', server.status_description


def test_redirect_for_single_sign_on_is_followed(web):
    login = web(lambda handler: handler.reply(body='login'), '127.0.0.2')
    monitor = web(lambda handler: handler.reply(302, headers={'Location': login.url}))
    server = make_server(monitor.url)
    server.authentication = 'web'
    server.session = http_session.MonitorSession(server)
    assert server.fetch_url(monitor.url, giveback='raw').result == 'login'
    # but nothing is sent there
    monitor.answer = lambda handler: handler.reply(307, headers={'Location': login.url})
    result = server.fetch_url(monitor.url, giveback='raw', cgi_data={'a': 'b'})
    assert 'redirects to another server' in result.error and len(login.requests) == 1
    conf.servers.pop('fake')


def test_redirect_of_public_sites_is_followed(web):
    other = web(lambda handler: handler.reply(body='3.19'), '127.0.0.2')
    site = web(lambda handler: handler.reply(302, headers={'Location': other.url}))
    server = make_server(site.url)
    assert server.fetch_url(site.url, giveback='raw', no_auth=True, public=True).result == '3.19'
    conf.servers.pop('fake')


def test_redirect_must_not_switch_encryption_off():
    import requests
    session = http_session.MonitorSession(any_host=True)
    response = requests.Response()
    response.request = requests.Request('GET', 'https://monitor/').prepare()
    with pytest.raises(http_session.RedirectRefused, match='unencrypted'):
        session.rebuild_auth(requests.Request('GET', 'http://monitor/').prepare(), response)


# --- backoff -----------------------------------------------------------------------------

def test_failing_monitor_is_asked_less_and_less_often(engine, clock):
    server = make_server()
    waits = []
    for _ in range(6):
        poll(server, REFUSED)
        server.schedule_poll()
        waits.append(server.poll_wait)
    assert waits == [60, 120, 240, 300, 300, 300]
    server.thread_counter = 299
    assert not server.poll_due()
    server.thread_counter = 300
    assert server.poll_due()
    # everything is as usual after the first success
    poll(server)
    server.schedule_poll()
    server.thread_counter = 59
    assert not server.poll_due()
    server.thread_counter = 60
    assert server.poll_due()


def test_wait_is_spread_but_never_shorter_than_the_interval(engine, clock, monkeypatch):
    server = make_server()
    monkeypatch.setattr(Generic.random, 'uniform', lambda low, high: low)
    waits = []
    for _ in range(4):
        poll(server, REFUSED)
        server.schedule_poll()
        waits.append(server.poll_wait)
    assert waits[0] == 60 and 60 < waits[1] < 120 and 120 < waits[2] < 240 and waits[3] < 300


def test_long_interval_is_not_shortened(engine, clock):
    conf.update_interval_seconds = 900
    server = make_server()
    poll(server, REFUSED)
    poll(server, REFUSED)
    server.schedule_poll()
    assert server.poll_wait == 900


def test_user_does_not_have_to_wait(engine, clock):
    server = make_server()
    for _ in range(5):
        poll(server, REFUSED)
    server.schedule_poll()
    assert not server.poll_due()
    server.request_poll()
    assert server.poll_due()


@pytest.mark.parametrize('code', [429, 503])
@pytest.mark.parametrize('server_type', TYPES)
def test_retry_after_is_respected(engine, web, clock, server_type, code):
    monitor = web(lambda handler: handler.reply(code, '{}', {'Retry-After': '120'}))
    server = make_server(monitor.url, server_type)
    poll(server)
    server.get_status()
    assert_alert_is_kept(server, engine)
    assert server.source_state == 'STALE' and not server.refresh_authentication
    # nothing else is asked meanwhile, not even by the same poll
    assert len(monitor.requests) == 1
    server.schedule_poll()
    server.request_poll()
    clock.now += 119
    assert not server.poll_due()
    clock.now += 2
    assert server.poll_due()
    monitor.answer = good(server_type)
    server.get_status()
    assert server.source_state == 'OK', server.status_description


@pytest.mark.parametrize('value, wait', [
    ('5', 5), ('0', 0), ('-5', 0), ('', 0), ('soon', 0), ('999999999', 900), ('9' * 5000, 900),
    ('Wed, 21 Oct 2015 07:28:00 GMT', 0), ('Wed, 21 Oct 2199 07:28:00 GMT', 900), ('Wed, 99 Oct 2199', 0)])
def test_retry_after_values(value, wait):
    assert http_session.retry_after_seconds(value) == wait


@pytest.mark.parametrize('server_type', TYPES)
@pytest.mark.parametrize('code', [500, 502, 504])
def test_broken_monitor_does_not_ask_for_a_password(engine, web, server_type, code):
    server = make_server(web(lambda handler: handler.reply(code, 'broken')).url, server_type)
    server.get_status()
    assert server.source_state == 'ERROR' and not server.refresh_authentication
    assert server.status_code == code


@pytest.mark.parametrize('server_type', TYPES)
@pytest.mark.parametrize('code', [401, 403])
def test_refused_login_is_an_authentication_error(engine, web, server_type, code):
    server = make_server(web(lambda handler: handler.reply(code, 'no')).url, server_type)
    server.get_status()
    assert server.source_state == 'AUTH ERROR'


def test_login_is_tried_again_but_rarely(engine, web, clock):
    # a wrong password must not lock the account, a directory which was down must not need the user
    monitor = web(lambda handler: handler.reply(401))
    server = make_server(monitor.url)

    def logins():
        return len([request for request in monitor.requests if 'Authorization' in request[2]])

    for _ in range(5):
        server.get_status()
    assert logins() == 1 and server.source_state == 'AUTH ERROR'
    monitor.answer = good('Nagios')
    clock.now += 901
    server.get_status()
    assert server.source_state == 'OK' and logins() > 1 and not server.refresh_authentication


# --- nothing stops polling ---------------------------------------------------------------

def test_failure_while_evaluating_keeps_the_last_status(engine, monkeypatch):
    server = make_server()
    poll(server)
    last_success = server.last_success

    def broken(*args):
        raise re.error('bad expression')

    import re
    monkeypatch.setattr(Generic, 'host_is_filtered_out_by_re', broken)
    result = poll(server, hosts=('db02',))
    assert result.result == 'ERROR' and server.source_state == 'STALE' and server.last_success == last_success
    assert_alert_is_kept(server, engine)
    assert not server.isChecking
    monkeypatch.undo()


def test_stopped_poll_asks_nothing_more(engine, web):
    stopped = threading.Event()

    def answer(handler):
        stopped.set()
        handler.reply(*valid_empty('Zabbix')(handler.body))

    monitor = web(answer)
    server = make_server(monitor.url, 'Zabbix')
    server.get_status(stopped=stopped.is_set)
    assert len(monitor.requests) == 1
    # a command of the user is no poll and still goes out
    assert server.fetch_url(monitor.url, giveback='raw', cgi_data='{"method": "x"}').error == ''


def test_stuck_monitor_does_not_affect_another(engine, web):
    release = threading.Event()
    stuck = make_server(web(lambda handler: release.wait(30)).url)
    fine = make_server(web(lambda handler: handler.reply(body=EMPTY_TABLE)).url)
    thread = threading.Thread(target=stuck.get_status, daemon=True)
    thread.start()
    for _ in range(5):
        fine.get_status()
        assert fine.source_state == 'OK'
    assert thread.is_alive()
    release.set()


GUI_SCRIPT = '''
import ctypes, os, sys, time, threading
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == 'icon_in_systray')
conf.update_interval_seconds = 1
for name in ('broken', 'fine'):
    server = Server()
    server.name, server.type, server.enabled = name, 'Nagios', True
    server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
    conf.servers[name] = server
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import servers

polls = {'broken': 0, 'fine': 0}
hang = threading.Event()
def collect(name):
    polls[name] += 1
    if name == 'broken' and polls[name] == 2:
        hang.wait()
    return Result()
real = servers['broken'].get_status
def get_status(**kwargs):
    if polls['broken'] == 0:
        polls['broken'] += 1
        raise RuntimeError('surprise')
    return real(**kwargs)
servers['broken'].get_status = get_status
for server in servers.values():
    server.init_http = lambda: None
    server._get_status = lambda name=server.name: collect(name)
from Nagstamon.qui import app, statuswindow

def wait(condition):
    end = time.time() + 20
    while not condition() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert condition(), polls

# an exception in the first poll does not end the polling, the second one hangs
wait(lambda: polls['broken'] == 2)
before = polls['fine']
wait(lambda: polls['fine'] >= before + 3)
assert polls['broken'] == 2
hang.set()
# and it goes on by itself
wait(lambda: polls['broken'] >= 4 and servers['broken'].source_state == 'OK')

# rechecking all stops at once if the monitor is gone and can be started again
worker = {vbox.server.name: vbox for vbox in statuswindow.servers_vbox.children()}['fine'].table.worker
services = []
for number in range(5):
    service = GenericService()
    service.host, service.name = 'db01', str(number)
    services.append(service)
class Fake:
    name, rechecks = 'fine', []
    nagitems_filtered = {'hosts': {}, 'services': {'CRITICAL': services}}
    answer = Result(result='ERROR', error='gone', status_code=-1)
    def error(self, info):
        pass
    def action_confirmed(self, response):
        return response.status_code == 200
    def set_recheck(self, info):
        self.rechecks.append(info)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer
worker.server, server = Fake(), worker.server
worker.recheck_all()
assert len(Fake.rechecks) == 1 and not worker.rechecking_all
Fake.answer = RuntimeError('surprise')
worker.recheck_all()
assert not worker.rechecking_all
Fake.rechecks, Fake.answer = [], Result(status_code=200)
worker.recheck_all()
assert len(Fake.rechecks) == 5
worker.server = server
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_gui_keeps_polling(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', GUI_SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=90)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'


def test_own_url_is_the_host_of_the_monitor():
    server = Generic.GenericServer()
    server.monitor_url, server.monitor_cgi_url = 'https://mon.example/nagios', 'https://cgi.example/nagios/cgi-bin'
    for url in ('https://mon.example/x', 'https://MON.example:8443/x', 'https://cgi.example/cmd.cgi'):
        assert server.is_own_url(url), url
    for url in ('https://other.example/', 'http://mon.example/', 'https://mon.example.evil.example/',
                'https://mon.example@evil.example/', 'https://evil.example\\@mon.example/', 'https://[broken', ''):
        assert not server.is_own_url(url), url
