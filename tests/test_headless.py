"""
collecting and answering without Qt, every process with its own throwaway config folder and made-up monitors
"""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).parent.parent

# as on a computer where Qt is not installed
NO_QT = '''
import sys
class NoQt:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in ('PyQt5', 'PyQt6') or name.startswith('Nagstamon.qui'):
            raise ImportError(f'{name} is not available here')
sys.meta_path.insert(0, NoQt())
'''

SAVE = '''
import sys
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = False
conf.update_interval_seconds = 1
conf.heartbeat_file = True
for name, enabled in (('good', True), ('bad', True), ('off', False)):
    server = Server()
    server.name, server.type, server.enabled = name, 'Nagios', enabled
    server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
    conf.servers[name] = server
conf.save_config()
'''

START = '''
import json, os, runpy, threading, time, urllib.request
from pathlib import Path
folder = Path(sys.argv[1])
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import servers, Nagios
asked, hang = {}, threading.Event()

def collect(server):
    asked[server.name] = asked.get(server.name, 0) + 1
    if server.name == 'bad':
        return Result(result='ERROR', error='no route password=secret123')
    host, service = GenericHost(), GenericService()
    host.name, host.server, host.status = 'db01', server.name, 'UP'
    service.host, service.name, service.server, service.status = 'db01', 'Disk', server.name, 'CRITICAL'
    host.services['Disk'] = service
    server.new_hosts = {'db01': host}
    return Result()

Nagios.NagiosServer.init_http = lambda server: None
Nagios.NagiosServer._get_status = collect

def wait(condition, seconds=20):
    end = time.time() + seconds
    while not condition():
        assert time.time() < end
        time.sleep(0.05)

def ask(path):
    info = json.loads((folder / 'agent_api_read.json').read_text())
    with urllib.request.urlopen(urllib.request.Request(info['url'] + path, headers={
            'Authorization': f'Bearer {info["token"]}'}), timeout=5) as response:
        return json.loads(response.read())

def check():
    try:
        work()
        print('PASSED', flush=True)
    except BaseException:
        import traceback
        traceback.print_exc()
    import signal
    signal.raise_signal(signal.SIGINT)

threading.Thread(target=check, daemon=True).start()
runpy.run_path('nagstamon_headless.py', run_name='__main__')
'''


def run(script, *arguments):
    environment = {name: value for name, value in os.environ.items() if name != 'QT_QPA_PLATFORM'}
    environment.update(PYTHONPATH=str(ROOT), PYTHONIOENCODING='utf-8')
    return subprocess.run([sys.executable, '-c', script, *map(str, arguments)], cwd=ROOT, env=environment,
                          capture_output=True, text=True, encoding='utf-8', timeout=90)


@pytest.fixture
def folder(tmp_path):
    result = run(NO_QT + SAVE, tmp_path)
    assert result.returncode == 0, result.stderr
    return tmp_path


def test_collects_and_answers_without_qt(folder):
    result = run(NO_QT + '''
def work():
    wait(lambda: (folder / 'agent_api_read.json').exists() and asked.get('good', 0) > 1)
    data = ask('/v1/problems')
    assert [(p['server'], p['service'], p['status']) for p in data['problems']] == [('good', 'Disk', 'CRITICAL')]
    assert [s['name'] for s in data['uncertain_servers']] == ['bad'], data
    health = ask('/v1/health')
    assert health['mode'] == 'headless' and health['status'] == 'degraded' and len(health['servers']) == 2
    # reading never asks a monitor
    polls, began = dict(asked), time.time()
    for _ in range(100):
        ask('/v1/status')
    assert asked['good'] - polls['good'] <= time.time() - began + 1
    assert 'off' not in asked
    assert json.loads((folder / 'heartbeat.json').read_text())['running'] is True
    assert not [name for name in sys.modules if name.startswith(('PyQt', 'Nagstamon.qui'))]
''' + START, folder)
    assert 'PASSED' in result.stdout and result.returncode == 0, result.stdout + result.stderr
    # only changes are told, without secrets
    assert result.stdout.count('good: OK') == 1 and result.stdout.count('bad: ERROR') == 1
    assert 'secret123' not in result.stdout + result.stderr
    assert not (folder / 'agent_api.json').exists() and not (folder / 'agent_api_read.json').exists()
    assert json.loads((folder / 'heartbeat.json').read_text())['running'] is False


def test_stuck_collection_is_restarted_and_does_not_delay_the_end(folder):
    result = run(NO_QT + '''
def work():
    from Nagstamon import headless, health
    wait(lambda: asked.get('good', 0) > 0 and (folder / 'agent_api_read.json').exists())
    stuck = servers['good']
    Nagios.NagiosServer._get_status = lambda server: (asked.update(stuck=1), hang.wait())
    wait(lambda: 'stuck' in asked and stuck.poll_started)
    Nagios.NagiosServer._get_status = collect
    health.STALL_SECONDS = 0.1
    health.Watchdog.check.__globals__['STALL_SECONDS'] = 0.1
    headless.CHECK_SECONDS = 1
    wait(lambda: servers['good'] is not stuck)
    health.STALL_SECONDS = 300
    wait(lambda: servers['good'].source_state == 'OK')
    assert stuck.enabled is False

''' + START, folder)
    assert 'PASSED' in result.stdout and result.returncode == 0, result.stdout + result.stderr
    assert 'good: collection had no progress and was restarted' in result.stdout


def test_only_one_instance_and_wrong_folders(folder, tmp_path):
    script = 'import runpy; runpy.run_path("nagstamon_headless.py", run_name="__main__")'
    from Nagstamon.helpers import lock_config_folder
    assert lock_config_folder(str(folder))
    result = run(NO_QT + script, folder)
    assert result.returncode == 1 and 'already running' in result.stdout
    empty = tmp_path / 'empty'
    for arguments, code, text in (([empty], 2, 'no nagstamon.conf'), ([folder, 'x'], 2, 'nagstamon_headless.py'),
                                  (['--help'], 0, 'without a window')):
        result = run(NO_QT + script, *arguments)
        assert result.returncode == code and text in result.stdout, result.stdout + result.stderr
    assert not empty.exists()


def test_task_script_of_windows_is_valid_and_keeps_no_secret():
    """
    only read and parsed - registering a task would change this computer
    """
    import subprocess
    script = Path(__file__).parent.parent / 'tools' / 'windows' / 'headless-task.ps1'
    text = script.read_text(encoding='utf-8')
    for needed in ('-AtStartup', '-RestartCount 3', 'IgnoreNew', 'nagstamon_headless.py', 'headless.log',
                   'Unregister-ScheduledTask', '-RunLevel Limited'):
        assert needed in text, needed
    # the password goes from the prompt of Windows to Windows, never into a file or the log
    assert 'Out-File' not in text and 'Set-Content' not in text and 'ConvertFrom-SecureString' not in text
    if os.name == 'nt':
        check = subprocess.run(['powershell', '-NoProfile', '-Command',
                                f'$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('
                                f'"{script}", [ref]$null, [ref]$e) | Out-Null; $e.Count'],
                               capture_output=True, text=True, timeout=60)
        assert check.stdout.strip() == '0', check.stdout + check.stderr
