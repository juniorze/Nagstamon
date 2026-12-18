"""
B-151 customers in the catalog and B-145 stages of the team - local only, the monitor is never told
"""

import json

import pytest

from Nagstamon.alert_marks import AlertMarks, DONE, NEW, SEEN, STAGES, WORKING
from Nagstamon.catalog import Catalog, CatalogError, check, SCHEMA
from Nagstamon.dashboard import Alert, count_alerts, describe_team

SYSTEM = {'id': 'shop', 'name': 'Shop', 'match': [{'host': '^web'}]}


def make(systems, customers=()):
    return Catalog(check({'schema': SCHEMA, 'systems': systems, 'customers': list(customers)}))


# --- B-151

def test_old_catalog_stays_valid():
    data = check({'schema': SCHEMA, 'systems': [SYSTEM]})
    assert data['customers'] == [] and data['systems'][0]['customer'] == ''
    assert Catalog(data).customer('m', 'web1', 'http') == (None, '')


def test_same_name_for_different_customers_never_joins():
    catalog = make([{**SYSTEM, 'customer': 'a', 'match': [{'monitor': '^ma$'}]},
                    {**SYSTEM, 'id': 'shop-b', 'customer': 'b', 'match': [{'monitor': '^mb$'}]}],
                   [{'id': 'a', 'name': 'Alpha'}, {'id': 'b', 'name': 'Beta'}])
    assert catalog.customer('ma', 'web1', '')[0]['name'] == 'Alpha'
    assert catalog.customer('mb', 'web1', '')[0]['name'] == 'Beta'
    with pytest.raises(CatalogError):
        make([{**SYSTEM, 'customer': 'a'}, {**SYSTEM, 'id': 'x', 'customer': 'a'}], [{'id': 'a', 'name': 'Alpha'}])


def test_whole_monitors_and_unclear_ones():
    catalog = make([], [{'id': 'a', 'name': 'Alpha', 'monitors': ['Zabbix A', 'shared']},
                        {'id': 'b', 'name': 'Beta', 'monitors': ['shared']}])
    assert catalog.customer('zabbix a', 'h', '')[0]['id'] == 'a'
    customer, problem = catalog.customer('shared', 'h', '')
    assert customer is None and 'Alpha' in problem and 'Beta' in problem
    assert catalog.customer('other', 'h', '') == (None, '')


def test_conflict_between_system_and_monitor_is_visible():
    catalog = make([{**SYSTEM, 'customer': 'a'}], [{'id': 'a', 'name': 'Alpha'},
                                                   {'id': 'b', 'name': 'Beta', 'monitors': ['m']}])
    customer, problem = catalog.customer('m', 'web1', '')
    assert customer is None and 'Alpha' in problem and 'Beta' in problem


def test_renaming_keeps_the_id_and_unknown_ids_are_refused():
    before = make([{**SYSTEM, 'customer': 'a'}], [{'id': 'a', 'name': 'Alpha'}])
    after = make([{**SYSTEM, 'customer': 'a'}], [{'id': 'a', 'name': 'Alpha Corp'}])
    assert before.customer('m', 'web1', '')[0]['id'] == after.customer('m', 'web1', '')[0]['id'] == 'a'
    with pytest.raises(CatalogError):
        make([{**SYSTEM, 'customer': 'nobody'}])
    with pytest.raises(CatalogError):
        make([], [{'id': 'a', 'name': 'Alpha'}, {'id': 'b', 'name': 'alpha'}])


def test_customers_are_stored_and_read_again(tmp_path):
    from Nagstamon.catalog import load, save
    save(tmp_path, {'schema': SCHEMA, 'systems': [], 'customers': [{'id': 'a', 'name': 'Alpha'}]})
    assert load(tmp_path).customers[0]['name'] == 'Alpha'
    assert 'customers' in json.loads((tmp_path / 'catalog.json').read_text(encoding='utf-8'))


# --- B-145

KEY = ('mon', 'web1', 'http')


@pytest.fixture
def marks(tmp_path):
    return AlertMarks(tmp_path, clock=lambda: 1000.0)


def test_nothing_done_is_new(marks):
    assert marks.get_stage(*KEY) == NEW


def test_seen_keeps_who_and_when(marks):
    marks.set_stage([KEY], SEEN, 'ana')
    marks.set_stage([KEY], WORKING, 'bia')
    entry = marks.get_stage_entry(*KEY)
    assert (entry['stage'], entry['seen_by'], entry['seen_at'], entry['operator']) == (WORKING, 'ana', 1000.0, 'bia')


def test_back_to_new_needs_a_reason(marks):
    marks.set_stage([KEY], WORKING, 'ana')
    with pytest.raises(ValueError):
        marks.set_stage([KEY], NEW, 'ana')
    marks.set_stage([KEY], NEW, 'ana', 'handed over to the network team')
    assert marks.get_stage(*KEY) == NEW and marks.get_stage_entry(*KEY)['seen_by'] == ''
    with pytest.raises(ValueError):
        marks.set_stage([KEY], 'closed', 'ana')


def test_done_does_not_end_the_problem_but_a_new_occurrence_is_new(marks):
    marks.set_stage([KEY], DONE, 'ana')
    marks.update('mon', {('web1', 'http'): 'CRITICAL'})
    assert marks.get_stage(*KEY) == DONE
    marks.update('mon', {})
    assert marks.get_stage(*KEY) == NEW


def test_stages_survive_a_restart_and_are_logged(tmp_path):
    AlertMarks(tmp_path).set_stage([KEY], WORKING, 'ana', 'looking at it')
    assert AlertMarks(tmp_path).get_stage(*KEY) == WORKING
    lines = [json.loads(line) for line in (tmp_path / 'agent_actions.log').read_text(encoding='utf-8').splitlines()]
    assert lines[-1]['request']['action'] == 'stage' and 'ana' in lines[-1]['request']['comment']
    assert lines[-1]['source'] == 'window'


def test_unchanged_stage_writes_nothing(marks):
    assert marks.set_stage([KEY], SEEN, 'ana') == 1
    assert marks.set_stage([KEY], SEEN, 'bia') == 0


def test_old_marks_file_stays_usable(tmp_path):
    (tmp_path / 'alert_marks.json').write_text(json.dumps({'snoozes': [], 'pins': []}), encoding='utf-8')
    assert AlertMarks(tmp_path).get_stage(*KEY) == NEW
    (tmp_path / 'alert_marks.json').write_text(json.dumps({'stages': [{'server': 'mon', 'host': 'web1',
                                                                       'service': 'http', 'stage': 'nonsense'}]}),
                                               encoding='utf-8')
    assert AlertMarks(tmp_path).get_stage(*KEY) == NEW


def test_no_monitor_is_ever_called(marks, monkeypatch):
    import Nagstamon.agent_api as agent_api
    monkeypatch.setattr(agent_api, 'execute_action', lambda *args, **kwargs: pytest.fail('monitor called'))
    for stage in STAGES[1:]:
        marks.set_stage([KEY], stage, 'ana')


# --- counters

def test_counters_match_the_list():
    alerts = [Alert('m', 'a', 's', 'CRITICAL', 1, False, NEW, 'Alpha'),
              Alert('m', 'b', 's', 'WARNING', 2, False, WORKING, ''),
              Alert('m', 'c', 's', 'WARNING', 2, True)]
    counts = count_alerts(alerts)
    assert counts['stage'] == {NEW: 2, WORKING: 1}
    names = {stage: stage.capitalize() for stage in STAGES}
    assert describe_team(counts, names) == 'Stages: New 2, Working 1. Customers: Alpha 1, not mapped 2. Not attended: P1 1.'
    assert describe_team(count_alerts([Alert('m', 'a', 's', 'OK', 1, False)]), names) == 'Stages: New 1. Not attended: P1 1.'


def test_unattended_alerts_by_priority_and_oldest():
    names = {stage: stage.capitalize() for stage in STAGES}
    alerts = [Alert('m', 'a', 's', 'CRITICAL', 1, False, NEW, '', 4000),
              Alert('m', 'b', 's', 'WARNING', 3, False, NEW, '', 90),
              Alert('m', 'c', 's', 'WARNING', 3, False, NEW, '', None),
              Alert('m', 'd', 's', 'WARNING', 1, False, WORKING, '', 9999),
              Alert('m', 'e', 's', 'WARNING', 1, True, NEW, '', 9999)]
    counts = count_alerts(alerts)
    assert counts['unattended'] == {1: 1, 3: 2}
    assert counts['oldest_unattended'] == 4000
    assert describe_team(counts, names).endswith('Not attended: P1 1, P3 2, the oldest for 1h 6m.')


def test_stage_counts_split_by_monitor_when_there_are_several():
    names = {stage: stage.capitalize() for stage in STAGES}
    alerts = [Alert('zbx', 'a', 's', 'WARNING', 2, True, NEW),
              Alert('nag', 'b', 's', 'WARNING', 2, True, NEW),
              Alert('zbx', 'c', 's', 'WARNING', 2, True, NEW),
              Alert('zbx', 'd', 's', 'WARNING', 2, True, WORKING)]
    counts = count_alerts(alerts)
    assert counts['stage_monitor'][NEW, 'zbx'] == 2
    assert describe_team(counts, names) == 'Stages: New 3 (zbx 2, nag 1), Working 1 (zbx 1).'
    single = count_alerts([alert._replace(monitor='zbx') for alert in alerts])
    assert describe_team(single, names) == 'Stages: New 3, Working 1.'
