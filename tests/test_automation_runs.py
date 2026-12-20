"""
what becomes of started scripts: history of runs, limits, pauses after failures and if the alert is really over
"""

import json
import sqlite3
import threading
import time

import pytest

from Nagstamon import automation, automation_runs
from Nagstamon.agent_api import ActionError
from Nagstamon.automation import AutomationEngine
from Nagstamon.automation_runs import Runs
from Nagstamon.config import conf
from Nagstamon.objects import Result
from Nagstamon.servers import servers
from test_automation import DOWN, errors, make_hosts, rules_yaml, setup, write_rules  # noqa: F401 - fixture
from test_source_state import engine as fake_engine, make_server, poll  # noqa: F401 - fixture

CPU = ('web1', 'HTTP2', 'CRITICAL', 'slow')


def prepare(engine, tmp_path, script, code=0, extra='', top=''):
    script.write_text(f'import sys\nprint("done")\nsys.exit({code})', encoding='utf-8')
    import textwrap
    write_rules(tmp_path, f'{top}\n{textwrap.dedent(rules_yaml(script.as_posix(), extra))}')
    engine.rules_mtime = None


def again(engine, *alerts):
    """
    the alert goes and comes back
    """
    engine.process('srv', make_hosts())
    engine.process('srv', make_hosts(*alerts))


def fail_and_return(engine, times):
    engine.process('srv', make_hosts())
    for _ in range(times):
        again(engine, DOWN)


# --- history

@pytest.mark.parametrize('code, state', ((0, 'succeeded'), (3, 'failed')))
def test_run_is_kept(setup, code, state):
    engine, tmp_path, script, _ = setup
    engine.find_incident = lambda *alert: 'incident of ' + '/'.join(alert)
    prepare(engine, tmp_path, script, code)
    fail_and_return(engine, 1)
    run, = Runs(tmp_path).latest()
    assert (run['rule'], run['origin'], run['monitor'], run['host'], run['service'], run['status']) == (
        'critical-web', 'transition', 'srv', 'web1', 'HTTP', 'CRITICAL')
    assert (run['state'], run['exit_code'], run['stdout']) == (state, code, 'done')
    assert run['incident'] == 'incident of srv/web1/HTTP'
    assert run['command'][1:3] == [script.as_posix(), 'web1']
    assert run['queued'] <= run['started'] <= run['ended']
    assert [step['text'] for step in run['steps']] == ['waiting', 'started', f'ended with exit code {code}']
    assert errors(tmp_path, 'execution')[0]['run'] == run['id']


def test_secrets_are_not_kept(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script)
    script.write_text('print("password=geheim123")', encoding='utf-8')
    fail_and_return(engine, 1)
    assert b'geheim123' not in b''.join(path.read_bytes() for path in tmp_path.glob('automation_runs*'))


def test_timeout_and_missing_program_are_failures(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, extra="interpreter: ['no-such-program']")
    fail_and_return(engine, 1)
    run, = Runs(tmp_path).latest()
    assert run['state'] == 'failed' and run['exit_code'] is None and 'NotFound' in run['error']


def test_restart_in_the_middle_is_unknown(tmp_path):
    runs = Runs(tmp_path)
    for state in automation_runs.STATES:
        runs.save(automation_runs.make_run('r', 'transition', {'server': 's', 'host': state}, state=state))
    checked = automation_runs.make_run('r', 'transition', {'server': 's', 'host': 'x'}, state='succeeded')
    checked['result'] = 'checking'
    runs.save(checked)
    runs.close()
    found = {run['host']: run for run in Runs(tmp_path).latest()}
    assert found['running']['state'] == 'unknown' and found['waiting']['state'] == 'canceled'
    assert found['failed']['state'] == 'failed' and found['x']['result'] == 'unverifiable'
    # reading beside a working Nagstamon changes nothing
    runs = Runs(tmp_path)
    runs.save(automation_runs.make_run('r', 'transition', {'server': 's', 'host': 'now'}, state='running'))
    assert Runs(tmp_path, owner=False).latest()[0]['state'] == 'running'


def test_dropped_run_is_canceled(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script)
    engine.closed = True
    fail_and_return(engine, 1)
    run, = Runs(tmp_path, owner=False).latest()
    assert run['state'] == 'canceled' and 'closed' in run['error']


def test_simulation_is_no_run(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, extra='dry_run: true')
    fail_and_return(engine, 1)
    assert Runs(tmp_path, owner=False).latest() == []


def test_old_runs_are_forgotten(tmp_path, monkeypatch):
    monkeypatch.setattr(automation_runs, 'MAX_RUNS', 10)
    now = [1e9]
    runs = Runs(tmp_path, clock=lambda: now[0])
    runs.save(automation_runs.make_run('old', 'always', {}, now=now[0]))
    now[0] += 91 * 86400
    for number in range(30):
        runs.save(automation_runs.make_run(str(number), 'always', {}, now=now[0] + number))
    runs.prune()
    assert [run['rule'] for run in runs.latest()] == [str(number) for number in range(29, 19, -1)]


@pytest.mark.parametrize('content', (b'no database', None))
def test_unusable_database_does_not_stop_scripts(setup, content):
    engine, tmp_path, script, record_file = setup
    path = tmp_path / automation_runs.DATABASE
    path.write_bytes(content) if content else path.mkdir()
    import textwrap
    write_rules(tmp_path, textwrap.dedent(rules_yaml(script.as_posix())))
    fail_and_return(engine, 1)
    assert record_file.exists()
    assert engine.runs.problem or Runs(tmp_path).latest()


# --- is the alert over?

def test_exit_code_is_no_recovery(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, extra='verify_seconds: 60')
    fail_and_return(engine, 1)
    assert engine.runs.latest()[0]['result'] == 'checking'
    engine.process('srv', make_hosts(DOWN))
    assert engine.runs.latest()[0]['result'] == 'checking'
    engine.check_deadlines(time.monotonic() + 61)
    run, = engine.runs.latest()
    assert (run['state'], run['result']) == ('succeeded', 'not_recovered')
    assert errors(tmp_path, 'verification')[0]['attention'] is True


def test_recovery_is_told(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, extra='verify_seconds: 60')
    fail_and_return(engine, 1)
    # a collection which began before the end of the script says nothing
    engine.process('srv', make_hosts(), started=time.monotonic() - 100)
    assert engine.runs.latest()[0]['result'] == 'checking'
    engine.process('other', make_hosts())
    assert engine.runs.latest()[0]['result'] == 'checking'
    engine.process('srv', make_hosts(CPU))
    assert engine.runs.latest()[-1]['result'] == 'recovered'


def test_silent_monitor_is_no_recovery(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, extra='verify_seconds: 60')
    fail_and_return(engine, 1)
    engine.check_deadlines(time.monotonic() + 61)
    assert engine.runs.latest()[0]['result'] == 'unverifiable'


def test_nothing_is_checked_by_default_or_after_a_failure(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script)
    fail_and_return(engine, 1)
    prepare(engine, tmp_path, script, 1, 'verify_seconds: 60')
    again(engine, DOWN)
    assert [run['result'] for run in engine.runs.latest()] == ['', '']


def test_recheck_is_only_sent_if_wanted(setup):
    engine, tmp_path, script, _ = setup
    sent = []
    engine.recheck = lambda *alert: sent.append(alert) or 'confirmed'
    prepare(engine, tmp_path, script, extra='verify_seconds: 60')
    fail_and_return(engine, 1)
    assert sent == []
    prepare(engine, tmp_path, script, extra='verify_seconds: 60\nrecheck_after: true')
    again(engine, DOWN)
    assert sent == [('srv', 'web1', 'HTTP')]
    assert 'recheck: confirmed' in [step['text'] for step in engine.runs.latest()[0]['steps']]


def test_failed_recheck_does_not_hurt(setup):
    engine, tmp_path, script, _ = setup

    def refuse(*_):
        raise ValueError('not supported')
    engine.recheck = refuse
    prepare(engine, tmp_path, script, extra='verify_seconds: 60\nrecheck_after: true')
    fail_and_return(engine, 1)
    run, = engine.runs.latest()
    assert run['state'] == 'succeeded' and 'recheck: not supported' in [step['text'] for step in run['steps']]


def test_recheck_goes_the_same_way_as_all_actions(fake_engine, monkeypatch, tmp_path):  # noqa: F811
    server = make_server()
    poll(server)
    sent = []
    monkeypatch.setattr(server, 'set_recheck', lambda info: sent.append(info) or Result(status_code=200))
    monkeypatch.setitem(servers, 'fake', server)
    assert automation.send_recheck('fake', 'db01', 'Disk') in ('confirmed', 'unknown')
    assert [(info['host'], info['service']) for info in sent] == [('db01', 'Disk')]
    entry = json.loads((tmp_path / 'agent_actions.log').read_text(encoding='utf-8').splitlines()[-1])
    assert entry['source'] == 'automation' and entry['request']['action'] == 'recheck'
    with pytest.raises(ActionError):
        automation.send_recheck('fake', 'db01', 'gone')
    assert len(sent) == 1
    # the run belongs to the incident of the history
    assert automation.find_incident('fake', 'db01', 'Disk')
    assert automation.find_incident('fake', 'db01', 'gone') == ''


def test_collection_marks_unstable_alerts(fake_engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(conf, 'flapping_enabled', True)
    monkeypatch.setattr(conf, 'flapping_changes', 2)
    server = make_server()
    for names in ((), ('db01',), (), ('db01',)):
        poll(server, hosts=names)
    assert server.hosts['db01'].services['Disk'].unstable == 3
    monkeypatch.setattr(conf, 'flapping_enabled', False)
    poll(server)
    assert server.hosts['db01'].services['Disk'].unstable == 0


# --- pause after failures

def test_failing_rule_is_paused_for_this_alert_only(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, 1, 'breaker_failures: 2')
    fail_and_return(engine, 4)
    assert len(errors(tmp_path, 'execution')) == 2
    assert len(errors(tmp_path, 'breaker_open')) == 1
    again(engine, DOWN, ('web2', 'HTTP', 'CRITICAL', 'x'))
    assert len(errors(tmp_path, 'execution')) == 3
    paused, = engine.runs.paused()
    assert (paused['rule'], paused['monitor'], paused['host'], paused['service']) == (
        'critical-web', 'srv', 'web1', 'HTTP')


def test_rules_are_not_paused_by_default(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, 1)
    fail_and_return(engine, 8)
    assert len(errors(tmp_path, 'execution')) == 8 and engine.runs.paused() == []


def test_one_attempt_after_the_pause(setup):
    engine, tmp_path, script, _ = setup
    now = [time.time()]
    engine.runs.clock = lambda: now[0]
    prepare(engine, tmp_path, script, 1, 'breaker_failures: 2\nbreaker_seconds: 600')
    fail_and_return(engine, 3)
    now[0] += 601
    # the attempt fails too
    for _ in range(2):
        again(engine, DOWN)
    assert len(errors(tmp_path, 'execution')) == 3 and len(engine.runs.paused()) == 1
    now[0] += 601
    prepare(engine, tmp_path, script, 0, 'breaker_failures: 2\nbreaker_seconds: 600')
    for _ in range(2):
        again(engine, DOWN)
    assert len(errors(tmp_path, 'execution')) == 5 and engine.runs.paused() == []
    assert len(errors(tmp_path, 'breaker_closed')) == 1


def test_pause_survives_a_restart_and_can_be_ended_by_hand(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, 1, 'breaker_failures: 1')
    fail_and_return(engine, 1)
    engine.runs.close()
    later = AutomationEngine(tmp_path, synchronous=True)
    fail_and_return(later, 2)
    paused, = later.runs.paused()
    assert len(errors(tmp_path, 'execution')) == 1
    later.resume(paused, 'alice')
    entry, = errors(tmp_path, 'breaker_reset')
    assert (entry['rule'], entry['host'], entry['author']) == ('critical-web', 'web1', 'alice')
    again(later, DOWN)
    assert len(errors(tmp_path, 'execution')) == 2
    later.close()


def test_missing_recovery_counts_as_failure(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, 0, 'verify_seconds: 60\nbreaker_failures: 1')
    fail_and_return(engine, 1)
    engine.process('srv', make_hosts(DOWN))
    engine.check_deadlines(time.monotonic() + 61)
    assert len(engine.runs.paused()) == 1


def test_canceled_attempt_does_not_block_forever(setup):
    engine, tmp_path, script, _ = setup
    prepare(engine, tmp_path, script, 1, 'breaker_failures: 1\nbreaker_seconds: 0')
    fail_and_return(engine, 1)
    engine.closed = True
    again(engine, DOWN)
    engine.closed = False
    again(engine, DOWN)
    assert len(errors(tmp_path, 'execution')) == 2


# --- limits

class Scripts:
    """
    instead of real scripts, tells how many run at the same time
    """

    def __init__(self, engine, monkeypatch):
        self.lock, self.active, self.most, self.order = threading.Lock(), {}, {}, []
        self.release = threading.Event()
        monkeypatch.setattr('Nagstamon.automation.run_limited', self.run)

    def run(self, command, timeout, env, cwd):
        keys = ('all', env['NAGSTAMON_SERVER'], (env['NAGSTAMON_SERVER'], env['NAGSTAMON_HOST'],
                                                 env['NAGSTAMON_SERVICE']))
        with self.lock:
            self.order.append(keys[2])
            for key in keys:
                self.active[key] = self.active.get(key, 0) + 1
                self.most[key] = max(self.most.get(key, 0), self.active[key])
        self.release.wait(0.15)
        with self.lock:
            for key in keys:
                self.active[key] -= 1
        return 0, b'', b'', False


TWO_RULES = '''
{top}
cooldown_seconds: 0
rules:
  - {{name: one, script: 'C:/x/one.exe'}}
  - {{name: two, script: 'C:/x/two.exe'}}
'''


@pytest.mark.parametrize('top, each, alone', (('max_workers: 8', 4, 2), ('{max_workers: 8, max_per_target: 1}', 2, 1),
                                              ('{max_workers: 8, max_per_server: 1}', 1, 1)))
def test_limits(tmp_path, monkeypatch, top, each, alone):
    engine = AutomationEngine(tmp_path)
    scripts = Scripts(engine, monkeypatch)
    write_rules(tmp_path, TWO_RULES.format(top=top.strip('{}').replace(', ', '\n')))
    for server in ('a', 'b'):
        engine.process(server, make_hosts())
    for server in ('a', 'b'):
        engine.process(server, make_hosts(DOWN, CPU))
    engine.queue.join()
    assert len(scripts.order) == 8 and len(engine.runs.latest()) == 8
    assert scripts.most['a'] == each and scripts.most['a', 'web1', 'HTTP'] == alone
    # a busy monitor does not keep others from running
    assert scripts.most['all'] > each
    engine.close()


def test_waiting_too_long_is_canceled(tmp_path, monkeypatch):
    engine = AutomationEngine(tmp_path)
    Scripts(engine, monkeypatch)
    write_rules(tmp_path, TWO_RULES.format(top='max_workers: 1\nmax_wait_seconds: 0.05'))
    engine.process('a', make_hosts())
    engine.process('a', make_hosts(DOWN, CPU))
    engine.queue.join()
    states = sorted(run['state'] for run in engine.runs.latest())
    assert states == ['canceled', 'canceled', 'canceled', 'succeeded']
    assert 'waited' in errors(tmp_path, 'dropped')[0]['error']
    engine.close()


def test_broken_script_frees_its_place(tmp_path, monkeypatch):
    engine = AutomationEngine(tmp_path)
    monkeypatch.setattr(engine, 'execute', lambda *_: 1 / 0)
    write_rules(tmp_path, TWO_RULES.format(top='max_per_target: 1'))
    engine.process('a', make_hosts())
    engine.process('a', make_hosts(DOWN))
    engine.queue.join()
    assert not engine.queue.active and {run['state'] for run in engine.runs.latest()} == {'failed'}
    engine.close()


@pytest.mark.parametrize('setting', ('max_per_target: -1', 'max_per_server: x', 'max_wait_seconds: -2',
                                     'max_workers: many'))
def test_broken_limit_starts_nothing(setup, setting):
    engine, tmp_path, script, record_file = setup
    prepare(engine, tmp_path, script, top=setting)
    fail_and_return(engine, 1)
    assert not engine.enabled and errors(tmp_path, 'config_error')


# --- numbers

def test_summary_counts_every_result(tmp_path):
    runs = Runs(tmp_path, clock=lambda: 1050)
    for state, result, monitor in (('succeeded', 'recovered', 'a'), ('succeeded', 'not_recovered', 'a'),
                                   ('succeeded', '', 'a'), ('failed', '', 'a'), ('canceled', '', 'a'),
                                   ('unknown', '', 'a'), ('succeeded', 'unverifiable', 'b')):
        run = automation_runs.make_run('r', 'transition', {'server': monitor}, state=state, now=1000)
        run.update(result=result, started=1000 if state != 'canceled' else None, ended=1004)
        runs.save(run)
    found = runs.summarize(900, 1100)
    assert found == {'runs': 7, 'succeeded': 4, 'failed': 1, 'canceled': 1, 'unknown': 1, 'waiting': 0, 'running': 0,
                     'checking': 0, 'recovered': 1, 'not_recovered': 1, 'unverifiable': 1, 'seconds': 4.0}
    assert runs.summarize(900, 1100, 'b')['runs'] == 1 and runs.summarize(0, 900)['runs'] == 0


def test_many_waiting_runs_do_not_slow_down_the_collection(tmp_path, monkeypatch):
    engine = AutomationEngine(tmp_path)
    scripts = Scripts(engine, monkeypatch)
    write_rules(tmp_path, TWO_RULES.format(top='max_workers: 1'))
    engine.process('a', make_hosts())
    many = make_hosts(*((f'web{number}', 'HTTP', 'CRITICAL', 'x') for number in range(400)))
    started = time.monotonic()
    engine.process('a', many)
    # 800 runs one after the other take at least 120 s while the scripts are slow: a collection which waited for
    # them would take that long, so a loose bound tells it apart also on a slow runner of the CI
    assert time.monotonic() - started < 15
    scripts.release.set()
    engine.stop(time.monotonic() + 5)
    with sqlite3.connect(tmp_path / automation_runs.DATABASE) as db:
        assert db.execute("SELECT COUNT(*) FROM runs WHERE state IN ('waiting', 'running')").fetchone() == (0,)
    engine.close()
