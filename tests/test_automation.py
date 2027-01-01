"""
Tests for the script automation engine in Nagstamon.automation
"""

import json
import os
import sys
import textwrap
import time

import pytest

from Nagstamon.automation import (AutomationEngine,
                                  Rule,
                                  build_command,
                                  run_limited,
                                  build_environment)
from Nagstamon.objects import GenericHost, GenericService


def make_hosts(*items):
    """
    items: (host, service, status, status_information[, visible]) - service '' means a host problem
    """
    hosts = {}
    for item in items:
        host_name, service_name, status, info = item[:4]
        visible = item[4] if len(item) > 4 else True
        host = hosts.setdefault(host_name, GenericHost())
        host.name = host_name
        if service_name == '':
            host.status = status
            host.status_information = info
            host.visible = visible
        else:
            if not host.status:
                host.status = 'UP'
            service = GenericService()
            service.host = host_name
            service.name = service_name
            service.status = status
            service.status_information = info
            service.duration = '1m'
            service.attempt = '3/3'
            service.visible = visible
            host.services[service_name] = service
    for host in hosts.values():
        if not host.status:
            host.status = 'UP'
    return hosts


RECORDER = textwrap.dedent("""
    import json, os, sys
    with open(os.environ['RECORD_FILE'], 'a', encoding='utf-8') as f:
        f.write(json.dumps({'args': sys.argv[1:],
                            'env': {k: v for k, v in os.environ.items() if k.startswith('NAGSTAMON_')}}) + '\\n')
    print('done ' + os.environ['NAGSTAMON_HOST'])
""")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    script = tmp_path / 'recorder.py'
    script.write_text(RECORDER, encoding='utf-8')
    record_file = tmp_path / 'record.jsonl'
    monkeypatch.setenv('RECORD_FILE', str(record_file))
    engine = AutomationEngine(tmp_path, synchronous=True)
    yield engine, tmp_path, script, record_file
    engine.close()


def write_rules(tmp_path, text):
    (tmp_path / 'automation_rules.yaml').write_text(textwrap.dedent(text), encoding='utf-8')


def records(record_file):
    if not record_file.exists():
        return []
    return [json.loads(line) for line in record_file.read_text(encoding='utf-8').splitlines()]


def log_lines(tmp_path):
    return [json.loads(line) for line in (tmp_path / 'automation.log').read_text(encoding='utf-8').splitlines()]


def rules_yaml(script, extra=''):
    return f"""
        rules:
          - name: critical-web
            host: '^web\\d+$'
            service: 'HTTP'
            status: 'CRITICAL'
            script: '{script}'
            args: ['$HOST$', '$SERVICE$', '$STATUS$', '$STATUS-INFO$']
            cooldown_seconds: 0
{textwrap.indent(textwrap.dedent(extra), '            ')}
        """


def test_no_rules_file_means_disabled(setup):
    engine, tmp_path, script, record_file = setup
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'down')))
    assert engine.enabled is False
    assert records(record_file) == []


def test_transition_fires_once_with_context(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script))
    # first poll only learns the baseline
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'OK', '')))
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'connection refused')))
    # same state again - no new transition
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'connection refused')))
    calls = records(record_file)
    assert len(calls) == 1
    assert calls[0]['args'] == ['web1', 'HTTP', 'CRITICAL', 'connection refused']
    env = calls[0]['env']
    assert env['NAGSTAMON_HOST'] == 'web1'
    assert env['NAGSTAMON_PREVIOUS_STATUS'] == 'OK'
    assert env['NAGSTAMON_STATUS_INFO'] == 'connection refused'
    assert env['NAGSTAMON_SERVER'] == 'nagios'
    assert env['NAGSTAMON_RULE'] == 'critical-web'
    # no credentials ever
    assert not any('PASS' in key or 'USER' in key for key in env)
    execution = [line for line in log_lines(tmp_path) if line['event'] == 'execution'][0]
    assert execution['exit_code'] == 0
    assert execution['stdout'] == 'done web1'
    assert execution['host'] == 'web1' and execution['status'] == 'CRITICAL'


def test_filters_by_regex(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script, "status_info: 'refused|timeout'"))
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('db1', 'HTTP', 'CRITICAL', 'refused'),        # host does not match
                                        ('web2', 'DISK', 'CRITICAL', 'refused'),       # service does not match
                                        ('web3', 'HTTP', 'WARNING', 'refused'),        # status does not match
                                        ('web4', 'HTTP', 'CRITICAL', 'slow answer'),   # status_info does not match
                                        ('web5', 'HTTP', 'CRITICAL', 'Timeout 10s')))  # match, case-insensitive
    calls = records(record_file)
    assert [c['env']['NAGSTAMON_HOST'] for c in calls] == ['web5']


def test_startup_problems_are_ignored_unless_configured(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script))
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert records(record_file) == []

    engine2 = AutomationEngine(tmp_path, synchronous=True)
    write_rules(tmp_path, rules_yaml(script, 'fire_on_startup: true'))
    engine2.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    engine2.close()
    assert len(records(record_file)) == 1


def test_cooldown_per_host_and_service(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script).replace('cooldown_seconds: 0', 'cooldown_seconds: 3600'))
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'OK', '')))
    # flapping back inside the cooldown does not fire again ...
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    # ... but another host has its own cooldown
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x'), ('web2', 'HTTP', 'CRITICAL', 'x')))
    assert [c['env']['NAGSTAMON_HOST'] for c in records(record_file)] == ['web1', 'web2']


def test_trigger_always_respects_cooldown(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script, 'trigger: always'))
    engine.process('nagios', {})
    for _ in range(3):
        engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert len(records(record_file)) == 3


def test_recovery_only_when_rule_asks_for_it(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, f"""
        rules:
          - name: recovered
            status: '^(OK|UP)$'
            script: '{script}'
            cooldown_seconds: 0
          - name: problems
            script: '{script}'
            cooldown_seconds: 0
        """)
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', '', 'DOWN', 'PING CRITICAL')))
    engine.process('nagios', make_hosts(('web1', '', 'UP', '')))
    calls = records(record_file)
    assert [(c['env']['NAGSTAMON_RULE'], c['env']['NAGSTAMON_STATUS']) for c in calls] == \
           [('problems', 'DOWN'), ('recovered', 'UP')]
    assert calls[1]['env']['NAGSTAMON_PREVIOUS_STATUS'] == 'DOWN'


def test_hidden_items_respect_filters(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script))
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x', False)))
    assert records(record_file) == []
    write_rules(tmp_path, rules_yaml(script, 'respect_filters: false'))
    # make sure the changed file gets a new mtime
    os.utime(tmp_path / 'automation_rules.yaml', (time.time() + 5, time.time() + 5))
    engine.process('nagios', make_hosts(('web2', 'HTTP', 'CRITICAL', 'x', False)))
    assert [c['env']['NAGSTAMON_HOST'] for c in records(record_file)] == ['web2']


def test_timeout_kills_script(setup):
    engine, tmp_path, script, record_file = setup
    sleeper = tmp_path / 'sleeper.py'
    sleeper.write_text('import time\ntime.sleep(30)\n', encoding='utf-8')
    write_rules(tmp_path, f"""
        rules:
          - name: slow
            script: '{sleeper}'
            timeout_seconds: 1
            cooldown_seconds: 0
        """)
    engine.process('nagios', {})
    started = time.monotonic()
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert time.monotonic() - started < 15
    execution = [line for line in log_lines(tmp_path) if line['event'] == 'execution'][0]
    assert 'timeout' in execution['error']


def test_invalid_rules_are_logged_and_skipped(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, f"""
        rules:
          - name: broken-regex
            host: '([unclosed'
            script: '{script}'
          - name: no-script
          - name: good
            script: '{script}'
            cooldown_seconds: 0
        """)
    engine.process('nagios', {})
    assert [r.name for r in engine.rules] == ['good']
    errors = [line for line in log_lines(tmp_path) if line['event'] == 'config_error']
    assert len(errors) == 2


def test_json_rules_file_is_supported(setup):
    engine, tmp_path, script, record_file = setup
    (tmp_path / 'automation_rules.json').write_text(json.dumps(
        {'rules': [{'name': 'json', 'script': str(script), 'cooldown_seconds': 0}]}), encoding='utf-8')
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'WARNING', 'x')))
    assert len(records(record_file)) == 1


def test_missing_script_is_logged_not_raised(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(tmp_path / 'does-not-exist.exe'))
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    execution = [line for line in log_lines(tmp_path) if line['event'] == 'execution'][0]
    assert execution['error'] and execution['exit_code'] is None


EVENT = {'server': 's', 'host': 'web1', 'service': 'HTTP', 'status': 'CRITICAL', 'previous_status': 'OK',
         'status_info': 'a & b | c > d "e" %PATH%', 'duration': '1m', 'attempt': '1/3', 'rule': 'r'}


def make_rule(script, **extra):
    return Rule(dict({'name': 'r', 'script': script, 'args': ['$HOST$', '$STATUS-INFO$']}, **extra), {})


def test_command_per_script_type():
    assert build_command(make_rule(r'C:\s\x.ps1'), EVENT)[:6] == \
           ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File']
    assert build_command(make_rule(r'C:\s\x.py'), EVENT)[:2] == [sys.executable, r'C:\s\x.py']
    assert build_command(make_rule(r'C:\s\x.exe'), EVENT) == [r'C:\s\x.exe', 'web1', EVENT['status_info']]
    assert build_command(make_rule(r'C:\s\x.py', interpreter='C:/py/python.exe'), EVENT)[0] == 'C:/py/python.exe'


def test_batch_arguments_are_sanitized():
    command = build_command(make_rule(r'C:\s\x.bat'), EVENT)
    assert command[:4] == ['cmd.exe', '/d', '/c', r'C:\s\x.bat']
    for character in '&|<>"%':
        assert character not in command[5]
    # environment keeps the raw value for scripts that need it
    assert build_environment(EVENT)['NAGSTAMON_STATUS_INFO'] == EVENT['status_info']


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows script types')
def test_real_batch_and_powershell_scripts(setup):
    engine, tmp_path, script, record_file = setup
    bat = tmp_path / 'echo.bat'
    bat.write_text('@echo off\r\necho BAT %1 %NAGSTAMON_STATUS%\r\nexit /b 3\r\n', encoding='utf-8')
    ps1 = tmp_path / 'echo.ps1'
    ps1.write_text('Write-Output "PS $($args[0]) $env:NAGSTAMON_STATUS"\nexit 4\n', encoding='utf-8')
    write_rules(tmp_path, f"""
        rules:
          - name: bat
            script: '{bat}'
            args: ['$HOST$']
            cooldown_seconds: 0
          - name: ps1
            script: '{ps1}'
            args: ['$HOST$']
            cooldown_seconds: 0
        """)
    engine.process('nagios', {})
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x & del *')))
    executions = {line['rule']: line for line in log_lines(tmp_path) if line['event'] == 'execution'}
    assert executions['bat']['exit_code'] == 3
    assert executions['bat']['stdout'] == 'BAT web1 CRITICAL'
    assert executions['ps1']['exit_code'] == 4
    assert executions['ps1']['stdout'] == 'PS web1 CRITICAL'


def test_asynchronous_mode_does_not_block(tmp_path):
    sleeper = tmp_path / 'sleeper.py'
    sleeper.write_text('import time\ntime.sleep(3)\n', encoding='utf-8')
    write_rules(tmp_path, f"""
        rules:
          - name: slow
            script: '{sleeper}'
            cooldown_seconds: 0
        """)
    engine = AutomationEngine(tmp_path)
    engine.process('nagios', {})
    started = time.monotonic()
    engine.process('nagios', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert time.monotonic() - started < 1
    engine.queue.join()
    execution = [line for line in log_lines(tmp_path) if line['event'] == 'execution'][0]
    assert execution['exit_code'] == 0 and execution['duration_ms'] >= 2500
    engine.close()


def test_hook_in_server_polling(setup, monkeypatch):
    """
    GenericServer.get_status() hands every poll to the engine, filters applied
    """
    import Nagstamon.servers.Generic as generic
    from Nagstamon.config import Server
    from Nagstamon.objects import Result as ServerResult
    from Nagstamon.servers import create_server

    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script))
    monkeypatch.setattr(generic, 'get_automation_engine', lambda: engine)

    server_conf = Server()
    server_conf.name = 'nagios-test'
    server_conf.type = 'Nagios'
    server_conf.enabled = True
    server_conf.monitor_url = 'http://localhost/nagios'
    server_conf.monitor_cgi_url = 'http://localhost/nagios/cgi-bin'
    server_conf.use_autologin = False
    server = create_server(server_conf)
    server.init_http = lambda: None

    polls = iter([make_hosts(('web1', 'HTTP', 'OK', '')),
                  make_hosts(('web1', 'HTTP', 'CRITICAL', 'refused'))])

    def fake_get_status():
        server.new_hosts = next(polls)
        for host in server.new_hosts.values():
            host.server = server.name
            for service in host.services.values():
                service.server = server.name
        return ServerResult()

    server._get_status = fake_get_status
    server.get_status()
    server.get_status()
    calls = records(record_file)
    assert len(calls) == 1
    assert calls[0]['env']['NAGSTAMON_SERVER'] == 'nagios-test'


def test_example_rules_file_is_valid(tmp_path):
    from pathlib import Path
    example = Path(__file__).parent.parent / 'Nagstamon' / 'resources' / 'automation_rules.example.yaml'
    text = example.read_text(encoding='utf-8').replace('enabled: false', 'enabled: true')
    (tmp_path / 'automation_rules.yaml').write_text(text, encoding='utf-8')
    engine = AutomationEngine(tmp_path, synchronous=True)
    engine.reload_if_changed()
    engine.close()
    assert [r.name for r in engine.rules] == ['restart-iis-on-http-critical', 'log-host-down', 'notify-recovery']
    assert not [l for l in log_lines(tmp_path) if l['event'] == 'config_error']


def test_output_decoding():
    from Nagstamon.automation import decode_output
    assert decode_output('ação'.encode('utf-8')) == 'ação'
    if sys.platform == 'win32':
        assert decode_output('já está'.encode('oem')) == 'já está'


# --- safe execution ----------------------------------------------------------------------

def errors(tmp_path, event='config_error'):
    return [line for line in log_lines(tmp_path) if line['event'] == event]


@pytest.mark.parametrize('extra', ["enabled: 'false'", "fire_on_startup: 'no'", 'timeout_seconds: 0',
                                   'timeout_seconds: .nan', 'timeout_seconds: .inf', 'cooldown_seconds: -1',
                                   'args: {a: 1}', 'interpreter: {a: 1}', 'cwd: [x]'])
def test_malformed_rule_is_refused(setup, extra):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script.as_posix(), extra).replace('cooldown_seconds: 0\n', '', 1)
                if 'cooldown' in extra else rules_yaml(script.as_posix(), extra))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert records(record_file) == [] and errors(tmp_path)


def test_numbers_are_still_switches(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script.as_posix(), 'enabled: 1'))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert len(records(record_file)) == 1 and not errors(tmp_path)


def test_switch_for_all_rules_has_to_be_boolean(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, "enabled: 'false'\n" + textwrap.dedent(rules_yaml(script.as_posix())))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert records(record_file) == [] and errors(tmp_path)


def test_misspelled_field_is_reported_but_rule_still_works(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script.as_posix(), 'hots: web1'))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert len(records(record_file)) == 1
    assert 'hots' in errors(tmp_path, 'config_warning')[0]['warning']


def test_only_scripts_of_allowed_paths_run(setup):
    engine, tmp_path, script, record_file = setup
    allowed = tmp_path / 'allowed'
    allowed.mkdir()
    (allowed / 'ok.py').write_text(script.read_text(encoding='utf-8'), encoding='utf-8')
    for number, (path, runs) in enumerate(((script, 0), (allowed / '..' / 'recorder.py', 0), ('recorder.py', 0),
                                           (allowed / 'ok.py', 1))):
        path = path if isinstance(path, str) else path.as_posix()
        write_rules(tmp_path, f"allowed_paths: ['{allowed.as_posix()}']\n" + textwrap.dedent(rules_yaml(path)))
        os.utime(tmp_path / 'automation_rules.yaml', (number + 1, number + 1))
        engine.process('s', make_hosts())
        engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
        assert len(records(record_file)) == runs, path


def test_minimal_environment(setup, monkeypatch):
    event = {'host': 'web1'}
    monkeypatch.setenv('SOME_TOKEN', 'fictitious')
    assert build_environment(event)['SOME_TOKEN'] == 'fictitious'
    environment = build_environment(event, minimal=True)
    assert 'SOME_TOKEN' not in environment
    assert environment['NAGSTAMON_HOST'] == 'web1' and 'PATH' in {key.upper() for key in environment}


def test_hostile_alert_reaches_the_script_as_plain_text(setup):
    engine, tmp_path, script, record_file = setup
    info = 'x" & echo INJECTED | $HOST$ %OS% `id` $(id)\nnext'
    write_rules(tmp_path, rules_yaml(script.as_posix()))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', info)))
    assert records(record_file)[0]['args'] == ['web1', 'HTTP', 'CRITICAL', info]


def test_null_character_is_no_crash(setup):
    engine, tmp_path, script, record_file = setup
    write_rules(tmp_path, rules_yaml(script.as_posix()))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'a\x00b')))
    assert records(record_file)[0]['args'][3] == 'a b'


def test_endless_output_is_limited(setup):
    engine, tmp_path, script, _ = setup
    script.write_text("import sys\nwhile True: sys.stdout.write('x' * 65536)", encoding='utf-8')
    write_rules(tmp_path, rules_yaml(script.as_posix(), 'timeout_seconds: 2'))
    engine.process('s', make_hosts())
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    record = errors(tmp_path, 'execution')[0]
    assert 'timeout' in record['error'] and len(record['stdout']) < 5000


def test_timeout_ends_the_children_too(setup):
    engine, tmp_path, script, _ = setup
    alive = tmp_path / 'alive.txt'
    child = f"import time; time.sleep(5); open({str(alive)!r}, 'w').close()"
    script.write_text(f'import subprocess, sys\nsubprocess.run([sys.executable, "-c", {child!r}])', encoding='utf-8')
    write_rules(tmp_path, rules_yaml(script.as_posix(), 'timeout_seconds: 2'))
    engine.process('s', make_hosts())
    started = time.monotonic()
    engine.process('s', make_hosts(('web1', 'HTTP', 'CRITICAL', 'x')))
    assert time.monotonic() - started < 4.5
    time.sleep(4)
    assert not alive.exists()


def test_queue_is_limited(tmp_path):
    engine = AutomationEngine(tmp_path)
    engine.max_workers = 0
    engine.queue.maxsize = 2
    rule = Rule({'name': 'r', 'script': 'x'}, {})
    event = {'server': 's', 'host': 'h', 'service': '', 'status': 'DOWN'}
    for _ in range(3):
        engine.submit(rule, event)
    assert engine.queue.qsize() == 2 and errors(tmp_path, 'dropped')
    engine.close()


# --- simulation

DOWN = ('web1', 'HTTP', 'CRITICAL', 'refused')


def simulate(engine, tmp_path, text, *polls):
    write_rules(tmp_path, text)
    engine.rules_mtime = None
    for hosts in polls or ((), (DOWN,)):
        engine.process('srv', make_hosts(*hosts))
    return errors(tmp_path, 'simulation')


def for_all(text, setting):
    return f'{setting}\n{textwrap.dedent(text)}'


@pytest.mark.parametrize('everywhere', (True, False))
def test_simulation_starts_nothing(setup, monkeypatch, everywhere):
    engine, tmp_path, script, record_file = setup
    monkeypatch.setattr('Nagstamon.automation.run_limited', lambda *_, **__: pytest.fail('something was started'))
    line, = simulate(engine, tmp_path, for_all(rules_yaml(script.as_posix()), 'dry_run: true') if everywhere else
                     rules_yaml(script.as_posix(), 'dry_run: true'))
    assert (line['server'], line['host'], line['service'], line['status']) == ('srv', *DOWN[:3])
    assert line['command'][1:] == [script.as_posix(), 'web1', 'HTTP', 'CRITICAL', 'refused']
    assert line['trigger'] == 'transition' and line['error'] == '' and 'exit_code' not in line
    assert not errors(tmp_path, 'execution') and not record_file.exists()


def test_a_rule_can_not_leave_the_simulation_of_all(setup):
    engine, tmp_path, script, record_file = setup
    assert len(simulate(engine, tmp_path, for_all(rules_yaml(script.as_posix(), 'dry_run: false'),
                                                  'dry_run: true'))) == 1
    assert not record_file.exists()


def test_broken_switch_never_starts_a_script(setup):
    engine, tmp_path, script, record_file = setup
    for text in (for_all(rules_yaml(script.as_posix()), "dry_run: 'yes'"),
                 rules_yaml(script.as_posix(), "dry_run: 'yes'")):
        assert simulate(engine, tmp_path, text) == []
        assert not engine.enabled and not record_file.exists()


def test_misspelled_switch_for_all_is_reported(setup):
    engine, tmp_path, script, record_file = setup
    simulate(engine, tmp_path, for_all(rules_yaml(script.as_posix()), 'dry-run: true'))
    assert 'dry-run' in errors(tmp_path, 'config_warning')[0]['warning']


def test_simulation_does_not_use_up_the_cooldown(setup):
    engine, tmp_path, script, record_file = setup
    rules = rules_yaml(script.as_posix(), 'dry_run: true').replace('cooldown_seconds: 0', 'cooldown_seconds: 300')
    # it has the same cooldown as the real one
    assert len(simulate(engine, tmp_path, rules, (), (DOWN,), (), (DOWN,), ())) == 1
    simulate(engine, tmp_path, rules.replace('dry_run: true', 'dry_run: false'), (DOWN,))
    assert len(records(record_file)) == 1


def test_simulation_tells_about_a_missing_script(setup):
    engine, tmp_path, script, record_file = setup
    line, = simulate(engine, tmp_path, rules_yaml((tmp_path / 'missing.py').as_posix(), 'dry_run: true'))
    assert 'not found' in line['error']


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows script types')
@pytest.mark.parametrize('argument', ['web1', 'disk is full'])
def test_batch_script_in_a_folder_with_spaces(tmp_path, argument):
    folder = tmp_path / 'my scripts'
    folder.mkdir()
    script = folder / 'echo.bat'
    script.write_text('@echo [%~1] [%~2]\r\n@exit /b 3\r\n', encoding='utf-8')
    command = build_command(make_rule(str(script)), dict(EVENT, host=argument, status_info='a b'))
    code, output, _, _ = run_limited(command, 20)
    assert (code, output.strip().decode()) == (3, f'[{argument}] [a b]')
