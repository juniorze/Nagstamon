"""
B-146 global triage rules: one effect per rule, predictable order, reason and end, simulation changes nothing
"""

from datetime import datetime
import json
import os
from types import SimpleNamespace

import pytest

from Nagstamon import triage
from Nagstamon.triage import Rules, TriageError, check, SCHEMA

NOW = datetime(2026, 12, 18, 12, 0)


def rule(name='r', effect='display', **others):
    return {'name': name, 'effect': effect, 'reason': 'noise', **others}


def make(*rules):
    return Rules(check({'schema': SCHEMA, 'rules': list(rules)}))


def facts(**others):
    return {'monitor': 'zbx', 'host': 'web1', 'service': 'disk', 'status': 'WARNING', 'group': 'linux',
            'customer': 'Alpha', 'environment': 'production', 'priority': 3, 'duration': 600, **others}


def test_one_effect_never_brings_another():
    rules = make(rule(host='^web'))
    assert rules.suppresses('display', facts(), NOW)
    for effect in ('notify', 'ticket', 'command'):
        assert rules.suppresses(effect, facts(), NOW) is None


def test_first_rule_decides_and_allow_makes_an_exception():
    rules = make(rule('keep criticals', action='allow', statuses=['CRITICAL']), rule('all web', host='^web'))
    assert rules.suppresses('display', facts(status='CRITICAL'), NOW) is None
    assert rules.decide('display', facts(status='CRITICAL'), NOW)['name'] == 'keep criticals'
    assert rules.suppresses('display', facts(), NOW)['name'] == 'all web'


def test_conditions():
    rules = make(rule(customer='alpha', environment='Production', group='lin', priorities=[3, 4], min_minutes=5))
    assert rules.suppresses('display', facts(), NOW)
    assert not rules.suppresses('display', facts(customer=''), NOW)
    assert not rules.suppresses('display', facts(priority=1), NOW)
    assert not rules.suppresses('display', facts(duration=60), NOW)
    # what is not known never fits
    assert not rules.suppresses('display', facts(duration=None), NOW)


def test_ended_and_switched_off_rules_do_nothing():
    rules = make(rule('old', host='web', until='2026-12-18 11:00'), rule('off', host='web', enabled=False))
    assert rules.suppresses('display', facts(), NOW) is None
    assert [entry['name'] for entry in rules.ended(NOW)] == ['old']
    assert make(rule(host='web', until='2026-12-18 13:00')).suppresses('display', facts(), NOW)


def test_every_rule_needs_a_reason_and_a_condition():
    for wrong in ({'name': 'r', 'effect': 'display', 'host': 'x'}, rule(),
                  rule(effect='hide', host='x'), rule(action='maybe', host='x'), rule(host='('),
                  rule(host='x', until='tomorrow'), rule(host='x', priorities=[9]), rule(host='x', min_minutes='5')):
        with pytest.raises(TriageError):
            make(wrong)
    with pytest.raises(TriageError):
        check({'schema': 2, 'rules': []})


def test_explain_tells_which_rule_and_why():
    rules = make(rule('quiet', effect='notify', host='web', reason='maintenance window'))
    assert rules.explain(facts(), NOW) == ['No notices - "quiet": maintenance window']


def test_simulation_changes_nothing(tmp_path):
    rules = make(rule(host='web'), rule('scripts', effect='command', host='web'))
    found = rules.simulate([facts(), facts(host='db1')], NOW)
    assert [(alert['host'], effect) for alert, effect, _ in found] == [('web1', 'display'), ('web1', 'command')]
    assert list(tmp_path.iterdir()) == []


def test_broken_file_hides_nothing(tmp_path):
    (tmp_path / triage.RULES_FILE).write_text('{broken', encoding='utf-8')
    rules = triage.load(tmp_path)
    assert rules.problem and rules.rules == ()


def test_saved_rules_are_read_again(tmp_path):
    triage.save(tmp_path, {'schema': SCHEMA, 'rules': [rule(host='web', author='ana')]})
    assert triage.load(tmp_path).rules[0]['author'] == 'ana'
    assert json.loads((tmp_path / triage.RULES_FILE).read_text(encoding='utf-8'))['schema'] == SCHEMA


def conf_for(tmp_path):
    return SimpleNamespace(configdir=str(tmp_path), priority_rules='')


def test_suppresses_uses_the_catalog_and_is_quick_without_rules(tmp_path, monkeypatch):
    conf = conf_for(tmp_path)
    called = []
    monkeypatch.setattr(triage, 'make_facts', lambda *args, **kwargs: called.append(1) or facts())
    assert triage.suppresses(conf, 'display', 'zbx', 'web1', 'disk', 'WARNING') is None and not called
    triage.save(tmp_path, {'schema': SCHEMA, 'rules': [rule(effect='notify', host='web')]})
    assert triage.suppresses(conf, 'display', 'zbx', 'web1', 'disk', 'WARNING') is None and not called
    assert triage.suppresses(conf, 'notify', 'zbx', 'web1', 'disk', 'WARNING')['name'] == 'r'


def test_facts_come_from_catalog_and_priority(tmp_path):
    from Nagstamon.catalog import save
    save(tmp_path, {'schema': 1, 'customers': [{'id': 'a', 'name': 'Alpha'}],
                    'systems': [{'id': 's', 'name': 'Shop', 'environment': 'staging', 'customer': 'a',
                                 'match': [{'host': '^web'}]}]})
    found = triage.make_facts(conf_for(tmp_path), 'zbx', 'web1', 'disk', 'WARNING', 'linux', '0d 0h 10m 0s')
    assert (found['customer'], found['environment'], found['duration'], found['group']) == \
        ('Alpha', 'staging', 600, 'linux')
    assert type(found['priority']) is int


def test_automation_skips_scripts_for_triaged_alerts(tmp_path, monkeypatch):
    from Nagstamon.automation import AutomationEngine
    monkeypatch.setattr(triage, 'suppresses', lambda conf, effect, *args, **kwargs:
                        {'name': 'no scripts'} if effect == 'command' else None)
    assert AutomationEngine.triaged_out({'server': 'zbx', 'host': 'web1', 'service': 'disk',
                                         'status': 'CRITICAL'})['name'] == 'no scripts'
    # a recovery is never kept from its script
    assert AutomationEngine.triaged_out({'server': 'zbx', 'host': 'web1', 'service': 'disk', 'status': 'OK'}) is None


def test_table_hides_and_counts_only_what_a_display_rule_takes(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
    from Nagstamon.config import conf
    from test_snooze import poll
    from test_source_state import make_server
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    try:
        server = make_server()
        alerts = {('web1', 'disk'): 'WARNING', ('db1', 'disk'): 'WARNING', ('web2', ''): 'DOWN'}
        triage.save(tmp_path, {'schema': SCHEMA, 'rules': [
            rule('quiet', effect='notify', host='db'),
            rule('web warnings', host='^web', statuses=['WARNING'])]})
        assert poll(server, alerts) == [('db1', 'disk'), ('web2', '')]
        assert server.triage_hidden == 1 and server.warning == 1
    finally:
        conf.servers.pop('fake', None)


def test_saved_order_counts_even_if_the_file_looks_the_same(tmp_path):
    """
    two changes within one tick of the clock, the file has the same size and time then
    """
    path = tmp_path / triage.RULES_FILE

    def save_at_once(*names):
        triage.save(tmp_path, {'schema': SCHEMA, 'rules': [rule(name, host='^web') for name in names]})
        os.utime(path, ns=(1, 1))

    save_at_once('one', 'two')
    assert [entry['name'] for entry in triage.load(tmp_path).rules] == ['one', 'two']
    save_at_once('two', 'one')
    assert [entry['name'] for entry in triage.load(tmp_path).rules] == ['two', 'one']
