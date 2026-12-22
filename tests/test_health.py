"""
health of the process: commands whose answer got lost, heartbeat file and watchdog of stuck collections
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from Nagstamon import agent_api, health
from Nagstamon.objects import GenericHost, GenericService, Result
from test_agent_api import DEFAULTS
from test_source_state import engine, make_server, poll  # noqa: F401 - fixture

ROOT = str(Path(__file__).parent.parent)
ACK = {'action': 'acknowledge', 'server': 'fake', 'host': 'db01', 'service': 'Disk'}
DOWNTIME = dict(ACK, action='downtime', hours=1, minutes=0)


def answer(server, acknowledged=False, downtime=False, present=True):
    """
    one successful poll in which the service is acknowledged, in downtime or gone
    """
    def collect():
        server.new_hosts = {}
        if present:
            host = GenericHost()
            host.name, host.server, host.status = 'db01', server.name, 'UP'
            service = GenericService()
            service.host, service.name, service.server, service.status = 'db01', 'Disk', server.name, 'CRITICAL'
            service.acknowledged, service.scheduled_downtime = acknowledged, downtime
            host.services['Disk'] = service
            server.new_hosts['db01'] = host
        return Result()
    return poll(server, collect)


def lost(server, monkeypatch, sent):
    """
    the monitor executes the command, but its answer never arrives
    """
    def send(info):
        sent.append(info)
        return Result(result='ERROR', error='requests.exceptions.ReadTimeout: read timed out', status_code=-1)
    monkeypatch.setattr(server, 'set_acknowledge', send)
    monkeypatch.setattr(server, 'set_downtime', send)
    monkeypatch.setattr(server, 'get_start_end', lambda host: ('2026-12-14 10:00:00', '2026-12-14 12:00:00'))


def log(tmp_path):
    path = tmp_path / agent_api.ACTIONS_LOG
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


# --- B-022 commands whose answer got lost --------------------------------------------------

@pytest.mark.parametrize('request_', [ACK, DOWNTIME])
def test_lost_answer_is_unknown_and_never_sent_twice(engine, monkeypatch, tmp_path, request_):
    server = make_server()
    answer(server)
    sent = []
    lost(server, monkeypatch, sent)
    result = agent_api.run_action({'fake': server}, dict(request_), DEFAULTS, source='mcp', config_dir=tmp_path)
    assert result['outcome'] == 'unknown'
    # the same command again - from an agent, Telegram or the automatic downtime
    with pytest.raises(agent_api.ActionError, match='unknown') as refused:
        agent_api.run_action({'fake': server}, dict(request_), DEFAULTS, source='telegram:1', config_dir=tmp_path)
    assert not refused.value.sent
    assert len(sent) == 1


def test_next_refresh_confirms_the_command(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    lost(server, monkeypatch, sent := [])
    agent_api.run_action({'fake': server}, dict(ACK), DEFAULTS, source='mcp', config_dir=tmp_path)
    answer(server, acknowledged=True)
    assert [(line['outcome'], line['ok'], line['source']) for line in log(tmp_path)] == \
           [('confirmed_later', True, 'mcp')]
    # now it may be sent again, it is known what happened
    agent_api.run_action({'fake': server}, dict(ACK), DEFAULTS, source='mcp', config_dir=tmp_path)
    assert len(sent) == 2


def test_command_not_seen_twice_is_not_applied(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    lost(server, monkeypatch, [])
    agent_api.run_action({'fake': server}, dict(DOWNTIME), DEFAULTS, source='mcp', config_dir=tmp_path)
    # the monitor may need a moment, once is not enough
    answer(server)
    assert log(tmp_path) == []
    answer(server)
    assert [(line['outcome'], line['ok']) for line in log(tmp_path)] == [('not_applied', False)]
    assert not agent_api.unconfirmed


def test_problem_gone_cannot_be_verified(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    lost(server, monkeypatch, [])
    agent_api.run_action({'fake': server}, dict(ACK), DEFAULTS, source='mcp', config_dir=tmp_path)
    answer(server, present=False)
    assert [(line['outcome'], line['ok']) for line in log(tmp_path)] == [('unverifiable', None)]


def test_poll_started_before_the_command_proves_nothing(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    lost(server, monkeypatch, [])
    inside, release = threading.Event(), threading.Event()

    def slow():
        inside.set()
        release.wait(10)
        server.new_hosts = {}
        host = GenericHost()
        host.name, host.server, host.status = 'db01', 'fake', 'UP'
        service = GenericService()
        service.host, service.name, service.server, service.status = 'db01', 'Disk', 'fake', 'CRITICAL'
        host.services['Disk'] = service
        server.new_hosts['db01'] = host
        return Result()

    thread = threading.Thread(target=poll, args=(server, slow))
    thread.start()
    inside.wait(10)
    agent_api.run_action({'fake': server}, dict(ACK), DEFAULTS, source='mcp', config_dir=tmp_path)
    release.set()
    thread.join()
    answer(server)
    # only the poll after the command counts
    assert log(tmp_path) == []
    assert agent_api.unconfirmed


def test_commands_for_the_same_target_run_one_after_the_other(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    inside, overlap = [], []

    def acknowledge(info):
        inside.append(1)
        if len(inside) > 1:
            overlap.append(1)
        time.sleep(0.2)
        inside.pop()
        return Result(status_code=200)

    monkeypatch.setattr(server, 'set_acknowledge', acknowledge)
    monkeypatch.setattr(server, 'action_confirmed', lambda response: True)
    threads = [threading.Thread(target=agent_api.run_action, args=({'fake': server}, dict(ACK), DEFAULTS))
               for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert overlap == []


def test_recheck_is_harmless_and_never_blocked(engine, monkeypatch, tmp_path):
    server = make_server()
    answer(server)
    sent = []
    monkeypatch.setattr(server, 'set_recheck', lambda info: sent.append(info) or Result(status_code=-1,
                        error='requests.exceptions.ReadTimeout: read timed out'))
    for _ in range(2):
        agent_api.run_action({'fake': server}, dict(ACK, action='recheck'), DEFAULTS)
    assert len(sent) == 2


# --- B-027 heartbeat -----------------------------------------------------------------------

def test_heartbeat_tells_alive_process_from_healthy_collection(engine, tmp_path):
    server = make_server()
    answer(server)
    watchdog = health.Watchdog()
    path = health.write_heartbeat(tmp_path, {'fake': server}, watchdog, version='3.x')
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['running'] is True and data['pid'] == os.getpid() and data['version'] == '3.x'
    assert datetime.fromisoformat(data['written'])
    entry = data['servers']['fake']
    assert entry['state'] == 'OK' and entry['last_success'] and entry['last_attempt']
    assert entry['stalled'] is False and entry['restarts'] == 0 and entry['polling_since'] is None
    # nothing about the problems themselves and no addresses
    text = path.read_text(encoding='utf-8')
    assert 'db01' not in text and '127.0.0.1' not in text


def test_heartbeat_shows_stuck_and_failing_collection(engine, tmp_path, monkeypatch):
    server = make_server()
    answer(server)
    poll(server, Result(result='ERROR', error='requests.exceptions.ConnectionError: refused', status_code=-1))
    server.poll_started = time.monotonic() - health.STALL_SECONDS - 1
    path = health.write_heartbeat(tmp_path, {'fake': server}, health.Watchdog())
    entry = json.loads(path.read_text(encoding='utf-8'))['servers']['fake']
    assert entry['state'] == 'STALE' and entry['stalled'] is True and entry['polling_since']


def test_heartbeat_marks_a_closed_application(engine, tmp_path):
    server = make_server()
    health.write_heartbeat(tmp_path, {'fake': server}, health.Watchdog())
    health.mark_stopped()
    assert json.loads((tmp_path / health.HEARTBEAT_FILE).read_text(encoding='utf-8'))['running'] is False


def test_heartbeat_is_written_at_once(engine, tmp_path, monkeypatch):
    # a reader never sees half a file
    server = make_server()
    path = health.write_heartbeat(tmp_path, {'fake': server}, health.Watchdog())
    assert not list(tmp_path.glob('*.tmp'))
    json.loads(path.read_text(encoding='utf-8'))


# --- B-028 watchdog ------------------------------------------------------------------------

class Stuck:
    def __init__(self, name, since=None):
        self.name, self.enabled, self.poll_started, self.last_success = name, True, since, None


def test_watchdog_restarts_a_stuck_collection_with_growing_patience():
    watchdog = health.Watchdog()
    now = 10000.0
    server = Stuck('a', since=now - health.STALL_SECONDS - 1)
    assert watchdog.check({'a': server}, now) == [('a', 'restart')]
    # the new collection gets stuck again - it gets twice the time before the next restart
    server = Stuck('a', since=now)
    assert watchdog.check({'a': server}, now + health.STALL_SECONDS + 1) == []
    assert watchdog.check({'a': server}, now + 2 * health.STALL_SECONDS + 1) == [('a', 'restart')]
    server = Stuck('a', since=now)
    assert watchdog.check({'a': server}, now + 4 * health.STALL_SECONDS + 1) == [('a', 'restart')]
    # never endless - from now on it only warns
    server = Stuck('a', since=now)
    assert watchdog.check({'a': server}, now + 100 * health.STALL_SECONDS) == [('a', 'warn')]
    assert watchdog.restarts['a'] == health.MAX_RESTARTS


def test_watchdog_forgets_restarts_after_a_success():
    watchdog = health.Watchdog()
    now = 10000.0
    assert watchdog.check({'a': Stuck('a', since=now - health.STALL_SECONDS - 1)}, now) == [('a', 'restart')]
    recovered = Stuck('a')
    recovered.last_success = datetime.now()
    assert watchdog.check({'a': recovered}, now + 1) == []
    assert watchdog.restarts.get('a', 0) == 0


def test_watchdog_leaves_working_and_disabled_monitors_alone():
    watchdog = health.Watchdog()
    now = 10000.0
    busy, idle, disabled = Stuck('busy', since=now - 5), Stuck('idle'), Stuck('off', since=0)
    disabled.enabled = False
    assert watchdog.check({'busy': busy, 'idle': idle, 'off': disabled}, now) == []


def test_poll_marks_its_start_and_end(engine):
    server = make_server()
    seen = []

    def collect():
        seen.append(server.poll_started)
        server.new_hosts = {}
        return Result()

    poll(server, collect)
    assert seen[0] is not None and server.poll_started is None and server.last_attempt


WATCHDOG = '''
import os, sys, threading, time
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == 'icon_in_systray')
conf.update_interval_seconds = 1
conf.heartbeat_file = True
server = Server()
server.name, server.type, server.enabled = 'stuck', 'Nagios', True
server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
conf.servers['stuck'] = server
from Nagstamon.objects import Result
from Nagstamon.servers import servers
from Nagstamon import health
hang = threading.Event()
def prepare(server):
    server.init_http = lambda: None
    server._get_status = lambda: hang.wait() or Result()
    return server
for server in servers.values():
    prepare(server)
from Nagstamon.qui import app, statuswindow
import Nagstamon.qui.widgets.statuswindow as module
original = module.create_server
module.create_server = lambda configuration: prepare(original(configuration))
health.STALL_SECONDS = 0.5

def wait(condition, seconds=20):
    end = time.time() + seconds
    while not condition() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert condition()

def vboxes():
    return {vbox.server.name: vbox for vbox in statuswindow.servers_vbox.children() if hasattr(vbox, 'server')}

wait(lambda: servers['stuck'].poll_started is not None)
first = servers['stuck']
labels = []
time.sleep(0.6)
started = time.monotonic()
statuswindow.watchdog_tick()
assert time.monotonic() - started < 1, 'the window must not wait for the stuck collection'
assert servers['stuck'] is not first and list(vboxes()) == ['stuck']
assert vboxes()['stuck'].server is servers['stuck']
import json
data = json.loads(open(os.path.join(sys.argv[1], health.HEARTBEAT_FILE), encoding='utf-8').read())
assert data['servers']['stuck']['restarts'] == 1
# the new collection is stuck too, after the limit only a warning is left
for _ in range(health.MAX_RESTARTS + 2):
    wait(lambda: servers['stuck'].poll_started is not None)
    time.sleep(0.6 * 2 ** health.MAX_RESTARTS)
    statuswindow.watchdog_tick()
assert statuswindow.watchdog.restarts['stuck'] == health.MAX_RESTARTS
assert 'No progress' in vboxes()['stuck'].label_status.text()
# switched off, nothing happens at all
conf.watchdog_enabled = False
before = servers['stuck']
statuswindow.watchdog.restarts.clear()
statuswindow.watchdog_tick()
assert servers['stuck'] is before
statuswindow.exit()
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_window_restarts_stuck_collection_without_waiting(tmp_path):
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=ROOT)
    result = subprocess.run([sys.executable, '-c', WATCHDOG, str(tmp_path)], cwd=ROOT, env=environment,
                            capture_output=True, text=True, timeout=120)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
