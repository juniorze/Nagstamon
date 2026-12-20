"""
runbooks, approvals bound to one action and checks which only read
"""

import json
import threading
import time
from types import SimpleNamespace

import pytest

from Nagstamon import agent_api
from Nagstamon.agent_api import ACTIONS_LOG
from Nagstamon.approvals import Approvals, Denied
from Nagstamon.automation import AutomationEngine
from Nagstamon.catalog import CatalogError, save as save_catalog
from Nagstamon.comments import Comment
from Nagstamon.diagnostics import CHECKS, describe_results, diagnose
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.runbooks import check_runbook, describe_plan, export, find_fitting, is_released, Library, read, \
    RunbookError, Runner, search

DEFAULTS = {'acknowledge_comment': 'seen', 'acknowledge_sticky': True, 'acknowledge_notify': False,
            'acknowledge_persistent': False, 'downtime_hours': 2, 'downtime_minutes': 0,
            'downtime_comment': 'work', 'downtime_fixed': True}
TARGET = ('m', 'web1', 'HTTP')
STEPS = [{'kind': 'manual', 'text': 'Look at the site'}, {'kind': 'acknowledge', 'comment': 'ticket $PARAM-ticket$'},
         {'kind': 'script', 'rule': 'restart'}, {'kind': 'recheck'}, {'kind': 'downtime', 'hours': 1, 'minutes': 0}]


def runbook(**others):
    return {'name': 'Web', 'match': [{'host': '^web', 'status': 'CRITICAL'}], 'tags': ['shop'],
            'parameters': [{'name': 'ticket', 'default': '1', 'pattern': r'\d+'}],
            'permissions': ['acknowledge', 'script', 'recheck', 'downtime'], 'diagnostics': ['alert', 'host'],
            'steps': STEPS, **others}


class Monitor:
    TYPE, MENU_ACTIONS, HAS_COMMENTS = 'Nagios', ['Monitor', 'Recheck', 'Acknowledge', 'Downtime'], True
    enabled, username, source_state = True, 'bob', 'OK'
    last_attempt = last_success = None
    comments_wanted = [Comment('today', 'ana', 'known')]

    def __init__(self):
        self.name, self.sent = 'm', []
        host = GenericHost()
        host.name, host.status = 'web1', 'UP'
        for name, status in (('HTTP', 'CRITICAL'), ('Disk', 'WARNING')):
            service = GenericService()
            service.name, service.host, service.status = name, 'web1', status
            service.status_information, service.duration, service.attempt = f'{name} password=topsecret', '5m', '3/3'
            host.services[name] = service
        self.hosts = {'web1': host}

    def get_name(self):
        return self.name

    def get_comments(self, host, service):
        return self.comments_wanted

    def set_acknowledge(self, info):
        self.sent.append(info)
        return Result(result='ok', status_code=200)

    set_recheck = set_downtime = set_acknowledge

    def get_start_end(self, host):
        return 'n/a', 'n/a'

    def action_confirmed(self, response):
        return True


class Lab:
    def __init__(self, folder):
        self.folder, self.monitor = folder, Monitor()
        self.service = self.monitor.hosts['web1'].services['HTTP']
        self.conf = SimpleNamespace(configdir=folder, runbooks_access='actions', history_enabled=False)
        self.script = folder / 'restart.py'
        self.script.write_text('import sys, os; print(sys.argv[1:], os.environ["NAGSTAMON_PARAM_TICKET"])')
        self.write_rules()
        self.engine = AutomationEngine(folder, synchronous=True)
        self.library = Library(folder)
        self.runner = Runner({'m': self.monitor}, self.conf, self.engine, self.library, DEFAULTS)
        self.id = self.library.save(runbook())['id']
        self.library.release(self.id, 'ana')

    def write_rules(self, **others):
        (self.folder / 'automation_rules.json').write_text(json.dumps({
            'allowed_paths': [str(self.folder)], 'rules': [
                {'name': 'restart', 'trigger': 'manual', 'script': str(self.script),
                 'args': ['$HOST$', '$PARAM-ticket$', '$DURATION$'], **others}]}))

    def approve(self, step, **values):
        return self.runner.approve(self.runner.prepare(self.id, step, TARGET, values), 'ana')

    def execute(self, approval, step, by='ana', **values):
        return self.runner.execute(approval, self.id, step, TARGET, values, by)

    @property
    def log(self):
        return [json.loads(line) for line in (self.folder / ACTIONS_LOG).read_text(encoding='utf-8').splitlines()]


@pytest.fixture
def lab(tmp_path):
    lab = Lab(tmp_path)
    yield lab
    lab.engine.close()
    agent_api.unconfirmed.clear()


# --- library

@pytest.mark.parametrize('wrong, text', (
    ({'steps': []}, 'steps'), ({'steps': [{'kind': 'format'}]}, 'no known kind'), ({'colour': 1}, 'unknown fields'),
    ({'permissions': []}, 'permissions'), ({'permissions': ['submit']}, 'permissions'), ({'match': [{}]}, 'everything'),
    ({'match': [{'host': '('}]}, 'expression'), ({'diagnostics': ['shell']}, 'diagnostics'), ({'name': ''}, 'missing'),
    ({'steps': [{'kind': 'downtime'}]}, 'duration'), ({'steps': [{'kind': 'manual'}]}, 'has to be done'),
    ({'parameters': [{'name': 'a-b'}]}, 'letters'), ({'version': 0}, 'version')))
def test_wrong_ones_are_refused(wrong, text):
    with pytest.raises(CatalogError, match=text):
        check_runbook(runbook(**wrong))


def test_versions_and_release(lab):
    first = lab.library.get(lab.id)
    assert first['version'] == 1 and is_released(first) and first['released']['by'] == 'ana'
    assert lab.library.save(first)['version'] == 1 and is_released(lab.library.get(lab.id))
    second = lab.library.save({**first, 'text': 'New'})
    assert second['version'] == 2 and not is_released(second)
    assert [(old['version'], old['released']['by']) for old in second['earlier']] == [(1, 'ana')]
    with pytest.raises(RunbookError, match='not released'):
        lab.runner.prepare(lab.id, 1, TARGET)


def test_file_changed_by_hand_is_not_released(lab):
    data = json.loads(lab.library.path.read_text(encoding='utf-8'))
    data['runbooks'][0]['steps'][1]['comment'] = 'other'
    lab.library.path.write_text(json.dumps(data))
    assert not is_released(lab.library.get(lab.id))


def test_import_never_brings_a_release(lab, tmp_path):
    path = tmp_path / 'out.json'
    export(path, lab.library.load())
    data = json.loads(path.read_text(encoding='utf-8'))
    assert 'released' not in data['runbooks'][0]
    data['runbooks'][0].update(id='new', name='Other', released=lab.library.get(lab.id)['released'])
    path.write_text(json.dumps(data))
    assert lab.library.add(read(path)) == 1
    assert not is_released(lab.library.get('new')) and lab.monitor.sent == []


def test_import_is_all_or_nothing(lab):
    with pytest.raises(RunbookError, match='already'):
        lab.library.add([check_runbook(runbook(name='New')), check_runbook(runbook(name='web'))])
    assert [entry['name'] for entry in lab.library.load()] == ['Web']


def test_broken_file_is_kept(lab):
    lab.library.path.write_text('{broken')
    assert lab.library.load() == [] and lab.library.problem
    with pytest.raises(RunbookError, match='not changed'):
        lab.library.save(runbook())
    assert lab.library.path.read_text() == '{broken'


def test_search_and_fitting(lab, tmp_path):
    runbooks = lab.library.load()
    assert search(runbooks, 'WEB site') and not search(runbooks, 'web printer')
    assert find_fitting(runbooks, (*TARGET, 'CRITICAL')) and not find_fitting(runbooks, (*TARGET, 'WARNING'))
    save_catalog(tmp_path, {'schema': 1, 'systems': [{'id': 's', 'name': 'S', 'tags': ['Shop'],
                                                     'match': [{'host': '^db'}]}]})
    from Nagstamon.catalog import load
    assert find_fitting(runbooks, ('m', 'db1', 'x', 'WARNING'), load(tmp_path))


# --- approval

def test_approved_action_is_executed_once(lab):
    approval = lab.approve(1, ticket='42')
    assert lab.monitor.sent == []
    assert lab.execute(approval, 1, ticket='42')['outcome'] == 'confirmed'
    assert lab.monitor.sent[0]['comment'] == 'ticket 42' and lab.monitor.sent[0]['sticky'] is True
    with pytest.raises(RunbookError, match='already used'):
        lab.execute(approval, 1, ticket='42')
    assert len(lab.monitor.sent) == 1
    assert [entry['outcome'] for entry in lab.log] == ['approved', 'confirmed', 'denied']


def test_other_parameter_is_denied(lab):
    with pytest.raises(RunbookError, match='a parameter'):
        lab.execute(lab.approve(1, ticket='42'), 1, ticket='43')
    assert lab.monitor.sent == []


@pytest.mark.parametrize('change, text', (
    (lambda lab: setattr(lab.service, 'acknowledged', True), 'state of the alert'),
    (lambda lab: setattr(lab.service, 'status', 'WARNING'), 'state of the alert'),
    (lambda lab: lab.monitor.hosts['web1'].services.pop('HTTP'), 'not report'),
    (lambda lab: setattr(lab.monitor, 'source_state', 'STALE'), 'not up to date'),
    (lambda lab: lab.runner.defaults.update(acknowledge_sticky=False), 'sent to the monitor'),
    (lambda lab: lab.library.save({**lab.library.get(lab.id), 'text': 'New'}), 'not released'),
    (lambda lab: setattr(lab.conf, 'runbooks_access', 'read'), 'only be read')))
def test_every_change_after_the_approval_is_denied(lab, change, text):
    lab.runner.defaults = dict(DEFAULTS)
    approval = lab.approve(1)
    change(lab)
    with pytest.raises(RunbookError, match=text):
        lab.execute(approval, 1)
    assert lab.monitor.sent == []


def test_new_version_released_meanwhile_is_denied(lab):
    approval = lab.approve(1)
    lab.library.save({**lab.library.get(lab.id), 'text': 'New'})
    lab.library.release(lab.id, 'ana')
    with pytest.raises(RunbookError, match='version'):
        lab.execute(approval, 1)


def test_somebody_else_other_step_or_nothing_approved(lab):
    for approval, step, by, text in ((lab.approve(1), 1, 'eve', 'Somebody else'), (lab.approve(1), 3, 'ana', 'the step'),
                                     ('made-up', 1, 'ana', 'never approved')):
        with pytest.raises(RunbookError, match=text):
            lab.execute(approval, step, by)
    lab.conf.runbooks_access = 'nonsense'
    with pytest.raises(Denied, match='only be read'):
        lab.approve(1)
    assert lab.monitor.sent == []


def test_too_old():
    now = [0]
    approvals = Approvals(lambda: now[0])
    identifier = approvals.approve({'kind': 'x'}, 'ana', True, 60)
    now[0] = 60
    with pytest.raises(Denied, match='too old'):
        approvals.take(identifier, {'kind': 'x'}, 'ana', True)


def test_parallel_use_works_only_once():
    approvals, worked = Approvals(), []
    identifier = approvals.approve({'kind': 'x'}, 'ana', True)

    def take():
        try:
            approvals.take(identifier, {'kind': 'x'}, 'ana', True)
            worked.append(1)
        except Denied:
            pass
    threads = [threading.Thread(target=take) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert worked == [1]


def test_bad_parameter(lab):
    for value in ('x', '1\n2', '', '1; rm'):
        with pytest.raises(RunbookError, match='not allowed'):
            lab.runner.prepare(lab.id, 1, TARGET, {'ticket': value})


# --- scripts

def test_script_runs_exactly_what_was_approved(lab):
    plan = lab.runner.prepare(lab.id, 2, TARGET, {'ticket': '7'})
    text = describe_plan(plan)
    assert 'SHA-256' in text and '    7' in text and 'version 1, step 3' in text
    approval = lab.runner.approve(plan, 'ana')
    # goes on all the time and is no other state
    lab.service.duration = '6m'
    result = lab.execute(approval, 2, ticket='7')
    run = lab.engine.runs.get(result['run'])
    assert run['stdout'] == "['web1', '7', '5m'] 7" and lab.runner.validate(result) == 'succeeded'


def test_changed_script_is_denied(lab):
    approval = lab.approve(2)
    lab.script.write_text('print("other")')
    with pytest.raises(RunbookError, match='content of the script'):
        lab.execute(approval, 2)
    assert lab.engine.runs.latest() == []


def test_script_changed_while_waiting_is_not_run(lab):
    plan = lab.runner.prepare(lab.id, 2, TARGET)
    approval = lab.runner.approve(plan, 'ana')
    submit = lab.engine.submit

    def late(rule, event):
        lab.script.write_text('print("other")')
        return submit(rule, event)
    lab.engine.submit = late
    run = lab.engine.runs.get(lab.execute(approval, 2)['run'])
    assert run['state'] == 'failed' and 'changed after the approval' in run['error'] and not run['stdout']


def test_rules_need_allowed_paths_and_manual_ones_wait(lab):
    from test_automation import make_hosts
    for _ in range(2):
        lab.engine.process('m', make_hosts(('web1', 'HTTP', 'CRITICAL', '')))
        lab.engine.process('m', make_hosts())
    assert lab.engine.runs.latest() == []
    data = json.loads((lab.folder / 'automation_rules.json').read_text())
    del data['allowed_paths']
    (lab.folder / 'automation_rules.json').write_text(json.dumps(data, indent=3))
    with pytest.raises(RunbookError, match='allowed_paths'):
        lab.runner.prepare(lab.id, 2, TARGET)


def test_simulation_has_no_effect(lab):
    lab.write_rules(dry_run=True)
    result = lab.execute(lab.approve(2), 2)
    assert result['outcome'] == 'simulated' == lab.runner.validate(result) and lab.engine.runs.latest() == []


# --- reading

def test_diagnosis(lab):
    results = diagnose(['alert', 'host', 'comments', 'history', 'shell'], ['alert', 'host', 'history', 'shell'],
                       {'m': lab.monitor}, lab.conf, TARGET)
    assert [result['state'] for result in results] == ['ok', 'ok', 'denied', 'failed', 'denied']
    text = describe_results(results)
    assert 'CRITICAL for 5m' in text and 'WARNING Disk' in text and 'topsecret' not in text
    assert 'switched off' in text and 'last collection' in text and lab.monitor.sent == []


def test_diagnosis_is_partial_if_something_hangs_or_breaks(lab):
    def hang(context):
        time.sleep(5)

    def fail(context):
        raise OSError('password=topsecret')
    checks = {**CHECKS, 'hang': ('Hang', hang, ''), 'fail': ('Fail', fail, '')}
    started = time.monotonic()
    results = diagnose(list(checks), list(checks), {'m': lab.monitor}, lab.conf, TARGET, 0.5, checks)
    assert time.monotonic() - started < 3
    states = {result['check']: result['state'] for result in results}
    assert states['alert'] == states['comments'] == states['system'] == 'ok'
    assert states['hang'] == 'timeout' and states['fail'] == 'failed' and 'topsecret' not in str(results)


def test_whole_way(lab):
    """
    diagnosis, plan, approval, execution, recheck, validation and audit
    """
    from test_automation import make_hosts
    lab.write_rules(verify_seconds=60, recheck_after=True)
    lab.engine.recheck = lambda *alert: lab.monitor.set_recheck(alert) and 'confirmed'
    assert diagnose(['alert'], ['alert'], {'m': lab.monitor}, lab.conf, TARGET)[0]['state'] == 'ok'
    result = lab.execute(lab.approve(2), 2)
    assert lab.runner.validate(result) == 'checking' and lab.monitor.sent == [TARGET]
    lab.engine.process('m', make_hosts(('web1', 'Disk', 'WARNING', '')))
    assert lab.runner.validate(result) == 'recovered'
    assert [(entry['source'], entry['outcome']) for entry in lab.log] == [('runbook', 'approved'), ('runbook', 'started')]
    assert 'by ana' in lab.log[0]['request']['comment']


def test_validation_of_a_monitor_action(lab):
    from datetime import datetime, timedelta
    result = lab.execute(lab.approve(1), 1)
    assert lab.runner.validate(result) == 'checking'
    lab.monitor.last_attempt = datetime.now() + timedelta(seconds=1)
    lab.monitor.last_success = lab.monitor.last_attempt
    assert lab.runner.validate(result).startswith('not seen')
    lab.service.acknowledged = True
    assert lab.runner.validate(result) == 'confirmed'


@pytest.fixture
def job_lab(lab, monkeypatch):
    from Nagstamon import job_runners
    sent = []
    lab.conf.__dict__.update(jobs_allowed='rundeck:fix-web', rundeck_url='https://rundeck.example', rundeck_token='R',
                             awx_url='', awx_token='')
    monkeypatch.setattr(job_runners, 'send_request', lambda *arguments: sent.append(arguments) or sent_answers.pop(0))
    sent_answers = []
    lab.sent, lab.answers = sent, sent_answers
    lab.id = lab.library.save(runbook(name='Jobs', permissions=['job'], steps=[{'kind': 'job', 'job': 'rundeck:fix-web'}]))['id']
    lab.library.release(lab.id, 'ana')
    return lab


def test_job_is_started_once_with_what_was_approved(job_lab):
    plan = job_lab.runner.prepare(job_lab.id, 0, TARGET, {'ticket': '42'})
    assert 'Job: rundeck:fix-web' in describe_plan(plan) and 'ticket' in describe_plan(plan)
    approval = job_lab.runner.approve(plan, 'ana')
    job_lab.answers += [(200, {'id': 9}), (200, {'status': 'running'}), (200, {'abort': {'status': 'aborted'}})]
    result = job_lab.execute(approval, 0, ticket='42')
    assert result['outcome'] == 'started' and result['job'] == ['rundeck', 'fix-web', '9']
    options = json.loads(job_lab.sent[0][3])['options']
    assert options == {'ticket': '42', 'monitor': 'm', 'host': 'web1', 'service': 'HTTP', 'status': 'CRITICAL'}
    assert job_lab.runner.validate(result) == 'running'
    assert job_lab.runner.cancel(result) == 'canceled'
    with pytest.raises(RunbookError, match='already used'):
        job_lab.execute(approval, 0, ticket='42')
    assert len([asked for asked in job_lab.sent if asked[0] == 'POST']) == 1


def test_job_not_allowed_anymore_is_denied(job_lab):
    approval = job_lab.approve(0)
    job_lab.conf.jobs_allowed = 'rundeck:other'
    with pytest.raises(RunbookError, match='not allowed'):
        job_lab.execute(approval, 0)
    assert job_lab.sent == []


def test_lost_answer_of_a_job_is_unknown(job_lab, monkeypatch):
    import requests
    approval = job_lab.approve(0)
    job_lab.answers.append(requests.exceptions.ReadTimeout())

    def lost(*arguments):
        job_lab.sent.append(arguments)
        raise job_lab.answers.pop(0)
    from Nagstamon import job_runners
    monkeypatch.setattr(job_runners, 'send_request', lost)
    result = job_lab.execute(approval, 0)
    assert result['outcome'] == 'unknown' and 'may run' in result['text']
    assert job_lab.runner.validate(result) == 'unknown' and job_lab.runner.cancel(result) == 'unknown'


def test_job_step_needs_a_job_of_a_known_system():
    for wrong in ({'kind': 'job'}, {'kind': 'job', 'job': 'jenkins:1'}, {'kind': 'job', 'job': 'awx:a b'}):
        with pytest.raises(RunbookError, match='job'):
            check_runbook(runbook(permissions=['job'], steps=[wrong]))
