"""
starting, reconfiguring and quitting must neither crash nor wait for every stuck monitor in turn

The GUI runs in a subprocess with a throwaway configuration folder and the offscreen platform.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from Nagstamon import agent_api, automation
from Nagstamon.helpers import quit_process
from Nagstamon.objects import Result
from test_agent_api import DEFAULTS
from test_source_state import engine, make_server, poll

ROOT = str(Path(__file__).parent.parent)

GUI_SETUP = '''
import os, sys, threading, time
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == 'icon_in_systray')
conf.update_interval_seconds = 1
STUCK, FINE = int(os.environ['STUCK']), os.environ['FINE'].split(',') if os.environ['FINE'] else []
names = [f'stuck{number:02}' for number in range(STUCK)] + FINE
for name in names:
    server = Server()
    server.name, server.type, server.enabled = name, 'Nagios', True
    server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
    conf.servers[name] = server
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import create_server, servers

hang, asked, answers = threading.Event(), {}, {}

def collect(server):
    asked[server.name] = asked.get(server.name, 0) + 1
    if server.name.startswith('stuck'):
        hang.wait()
    server.new_hosts = {}
    status = answers.get(server.name, '')
    if status:
        host = GenericHost()
        host.name, host.server, host.status = 'db01', server.name, 'UP'
        service = GenericService()
        service.host, service.name, service.server, service.status = 'db01', 'Disk', server.name, status
        host.services['Disk'] = service
        server.new_hosts['db01'] = host
    return Result()

def prepare(server):
    server.init_http = lambda: None
    server._get_status = lambda: collect(server)
    return server

for server in servers.values():
    prepare(server)
from Nagstamon.qui import app, dialogs, statuswindow, systrayicon
from Nagstamon.qui.widgets.treeview import abandoned_worker_threads

def wait(condition, seconds=20):
    end = time.time() + seconds
    while not condition() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert condition()

def vboxes():
    return {vbox.server.name: vbox for vbox in statuswindow.servers_vbox.children() if hasattr(vbox, 'server')}

def icon():
    return next(key for key, value in systrayicon.icons.items() if systrayicon.icon().cacheKey() == value.cacheKey())

def timed(function, *args):
    started = time.monotonic()
    function(*args)
    return time.monotonic() - started

def finish():
    print('PASSED', flush=True)
    from Nagstamon.helpers import quit_process
    quit_process(0)

wait(lambda: all(asked.get(name) for name in names))
'''

QUIT = GUI_SETUP + '''
from Nagstamon.agent_api import start_agent_api
api = start_agent_api()
assert api.api_file.exists()
seconds = timed(statuswindow.exit)
print(f'SECONDS {seconds:.2f}', flush=True)
assert not api.api_file.exists(), 'nobody could know that the API is gone'
# the stuck ones are left behind, the others are really stopped
assert len(abandoned_worker_threads) <= STUCK
finish()
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
@pytest.mark.parametrize('stuck, fine', [(0, ''), (0, 'one'), (1, ''), (20, 'one')])
def test_quitting_does_not_wait_for_every_stuck_monitor(tmp_path, stuck, fine):
    started = time.monotonic()
    result = run_gui(QUIT, tmp_path, stuck, fine)
    seconds = float(result.stdout.split('SECONDS ')[1].split()[0])
    assert seconds < 4.5, seconds
    # nothing hangs on the way out either
    assert time.monotonic() - started < 40


RECONFIGURE = GUI_SETUP + '''
# a stuck monitor is edited - the window must not freeze meanwhile
assert timed(statuswindow.remove_previous_server_vbox, 'stuck00') < 0.5
assert 'stuck00' not in vboxes()
servers.pop('stuck00')
servers['stuck00'] = prepare(create_server(conf.servers['stuck00']))
answers['stuck00'] = 'CRITICAL'
statuswindow.create_server_vbox('stuck00')
assert list(vboxes()) == ['one', 'stuck00', 'stuck01']
hang.set()
# the edited monitor still tells the systray icon
wait(lambda: servers['stuck00'].critical == 1)
wait(lambda: icon() == 'CRITICAL')
hang.clear()

# the display mode is changed while a monitor is stuck
answers.clear()
asked.clear()
wait(lambda: asked.get('stuck01'))
assert timed(statuswindow.reinitialize) < 1
hang.set()
wait(lambda: icon() == 'OK')

# a notification of a monitor which has just been deleted
conf.notification = True
statuswindow.worker_notification.start('gone', 'CRITICAL', 'CRITICAL')

# every monitor is deleted, the last one with an error
servers['one'].has_error = True
systrayicon.set_error()
statuswindow.statusbar.set_error('ERROR')
for name in list(servers):
    dialogs.settings.server_deleted.emit(name)
    servers.pop(name)
    conf.servers.pop(name)
assert vboxes() == {}
assert statuswindow.statusbar.label_message.isHidden() and not systrayicon.error_shown
for _ in range(50):
    app.processEvents()
    time.sleep(0.02)
finish()
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_reconfiguring_neither_freezes_nor_crashes(tmp_path):
    run_gui(RECONFIGURE, tmp_path, 2, 'one')


ACTIONS = GUI_SETUP + '''
# a failing command of the window must not take the whole application down
vbox = vboxes()['one']
labels = []
vbox.table.worker.change_label_status.connect(lambda text, style: labels.append(text))
def broken(info):
    raise KeyError('gone meanwhile')
servers['one'].set_acknowledge = broken
dialogs.acknowledge.acknowledge.emit({'server': servers['one'], 'host': 'db01', 'service': ''})
wait(lambda: any(label.startswith('Action failed') for label in labels))

# the web login page asks every monitor once, but must not make it poll more often
asked.clear()
for _ in range(3):
    dialogs.weblogin.page_loaded.emit()
time.sleep(0.2)
wait(lambda: asked.get('one'))
asked.clear()
started = time.time()
wait(lambda: time.time() - started > 3.5)
assert asked['one'] <= 5, asked
finish()
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_actions_and_web_login_do_not_break_polling(tmp_path):
    run_gui(ACTIONS, tmp_path, 0, 'one')


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_start_without_and_with_unreachable_monitors(tmp_path):
    # nothing is asked successfully, the window still comes up and can be quit
    run_gui(GUI_SETUP.replace("wait(lambda: all(asked.get(name) for name in names))", "") +
            "assert len(vboxes()) == STUCK\nstatuswindow.exit()\nfinish()\n", tmp_path, 0, '')


def run_gui(script, tmp_path, stuck, fine):
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=ROOT, STUCK=str(stuck), FINE=fine)
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], cwd=ROOT,
                            env=environment, capture_output=True, text=True, timeout=90)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
    assert result.returncode == 0
    return result


# --- leaving the process -----------------------------------------------------------------

QUIT_PROCESS = '''
import socket, sys, threading
from Nagstamon.helpers import quit_process
# threads which wait for the network, like monitors which do not answer
listener = socket.socket()
listener.bind(('127.0.0.1', 0))
listener.listen()
for _ in range(20):
    client = socket.create_connection(listener.getsockname())
    threading.Thread(target=client.recv, args=(10,), daemon=True).start()
print('bye', end='')
sys.stderr.write('written')
quit_process(3)
'''


def test_quit_process_ends_at_once_with_everything_written():
    for _ in range(5):
        result = subprocess.run([sys.executable, '-c', QUIT_PROCESS], cwd=ROOT, capture_output=True, text=True,
                                timeout=30, env=dict(os.environ, PYTHONPATH=ROOT))
        assert (result.returncode, result.stdout, result.stderr) == (3, 'bye', 'written')


# --- background services -----------------------------------------------------------------

def event(status='CRITICAL'):
    return {'server': 'fake', 'host': 'db01', 'service': 'Disk', 'status': status, 'previous_status': 'OK',
            'status_info': ''}


def log_lines(path):
    return [json.loads(line) for line in (path / automation.LOG_FILE).read_text(encoding='utf-8').splitlines()]


def test_scripts_are_logged_when_quitting(tmp_path, monkeypatch):
    engine = automation.AutomationEngine(tmp_path)
    engine.max_workers = 1
    release = threading.Event()
    monkeypatch.setattr(engine, 'execute', lambda rule, item: release.wait(10))

    class Rule:
        name, dry_run = 'restart', False

    for _ in range(3):
        engine.submit(Rule(), event())
    started = time.monotonic()
    engine.stop(time.monotonic() + 0.5)
    assert time.monotonic() - started < 2
    # nothing waiting is started any more, and that is logged
    engine.submit(Rule(), event())
    lines = log_lines(tmp_path)
    assert [line['event'] for line in lines].count('dropped') == 3
    assert all('closed' in line['error'] for line in lines)
    release.set()


def test_running_script_may_finish_within_the_time_left(tmp_path, monkeypatch):
    engine = automation.AutomationEngine(tmp_path)
    done = []
    monkeypatch.setattr(engine, 'execute', lambda rule, item: time.sleep(0.3) or done.append(1))

    class Rule:
        name, dry_run = 'restart', False

    engine.submit(Rule(), event())
    time.sleep(0.05)
    engine.stop(time.monotonic() + 3)
    assert done == [1]


def test_actions_are_refused_and_awaited_when_quitting(engine, monkeypatch):
    server = make_server()
    poll(server)
    release, sent = threading.Event(), []

    def acknowledge(info):
        release.wait(10)
        sent.append(info)
        return Result(status_code=200)

    monkeypatch.setattr(server, 'set_acknowledge', acknowledge)
    request = {'action': 'acknowledge', 'server': 'fake', 'host': 'db01', 'service': 'Disk'}
    errors = []

    def act():
        try:
            agent_api.run_action({'fake': server}, request, DEFAULTS)
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=act)
    thread.start()
    time.sleep(0.1)
    threading.Timer(0.3, release.set).start()
    try:
        agent_api.begin_shutdown(time.monotonic() + 3)
        # the running command could finish and be logged
        assert sent and errors == []
        with pytest.raises(agent_api.ActionError, match='closing'):
            agent_api.run_action({'fake': server}, request, DEFAULTS)
    finally:
        agent_api.shutting_down.clear()
        release.set()
    thread.join()


# --- the same monitor asked twice ----------------------------------------------------------

def test_two_polls_of_the_same_monitor_do_not_mix(engine):
    server = make_server()
    inside, overlap = [], []

    def collect():
        inside.append(1)
        if len(inside) > 1:
            overlap.append(1)
        time.sleep(0.2)
        server.new_hosts = {}
        inside.pop()
        return Result()

    server._get_status, server.init_http = collect, lambda: None
    threads = [threading.Thread(target=server.get_status) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert overlap == [] and server.source_state == 'OK'


def test_stopped_poll_is_no_failure(engine):
    server = make_server()
    poll(server)
    server._get_status = lambda: Result(result='ERROR', error='stopped', status_code=-1)
    server.init_http = lambda: None
    server.get_status(stopped=lambda: True)
    assert server.source_state == 'OK' and server.failed_polls == 0
