"""
what an alert comes from (GMUD, deploy) and which hypotheses were ruled out, kept in its history
"""

from datetime import datetime
import json
import time
from types import SimpleNamespace

import pytest

from Nagstamon.alert_evidence import describe_known, EvidenceError, find_origins, rule_out
from Nagstamon.catalog import Catalog, check
from Nagstamon.deploys import get_deploys
from Nagstamon.handover import finish, prepare
from Nagstamon.history import describe
from Nagstamon.alert_marks import AlertMarks
from test_history import alerts, clock, DISK, history, kinds, MINUTE, observe  # noqa: F401 - fixtures
from test_reports import HOUR, Settings, table

SHOP = {'id': 'shop', 'name': 'Shop', 'environment': 'production', 'match': [{'host': '^a$'}], 
        'depends_on': [{'system': 'db', 'verified': True}]}
DB = {'id': 'db', 'name': 'Db', 'environment': 'production', 'match': [{'host': '^db$'}]}
KEY = 'mon', 'a', 'disk'


def minute(seconds):
    return datetime.fromtimestamp(seconds).strftime('%Y-%m-%d %H:%M')


def make_catalog(*changes):
    return Catalog(check({'schema': 1, 'systems': [SHOP, DB], 'changes': list(changes)}))


def make_conf(folder, rules='[]'):
    return SimpleNamespace(configdir=str(folder), gmud_downtime_rules=rules, history_enabled=True,
                           priority_rules=Settings.priority_rules)


@pytest.mark.parametrize('start,end,text', [
    (-60, 60, 'the alert began during it'), (-60, -30, 'the alert began 30 min after its end'),
    (-600, -121, None), (5, 60, None)])
def test_change_of_the_system(tmp_path, start, end, text):
    begin = 1_000_000_000 // 60 * 60
    change = {'number': 'CHG1', 'start': minute(begin + start * 60), 'end': minute(begin + end * 60),
              'systems': ['db'], 'note': ''}
    found = find_origins(KEY, begin, begin, make_conf(tmp_path), make_catalog(change))
    if text:
        assert found[0].startswith('From GMUD: CHG1, ') and text in found[0] and 'Db (production)' in found[0]
        assert 'no proof' in found[0]
    else:
        assert found == []
    # an alert of no system belongs to no change
    assert find_origins(('mon', 'x', ''), begin, begin, make_conf(tmp_path), make_catalog(change)) == []


def test_deploy(tmp_path):
    begin = time.time()
    for number, before in enumerate((10, 300)):
        get_deploys(tmp_path).add({'id': str(number), 'source': 'ci', 'service': 'Shop', 'version': str(number), 'url': '',
                                   'environment': 'production', 'time': begin - before * 60, 'digest': ''})
    text, = find_origins(KEY, begin, begin, make_conf(tmp_path), make_catalog())
    assert text.startswith('From deploy: Shop 0 (production)') and '10 min after it' in text and 'no proof' in text


def test_gmud_rule_only_for_what_has_just_begun(tmp_path):
    begin = 1_000_000_000
    conf = make_conf(tmp_path, json.dumps([{'enabled': True, 'server': 'mon', 'number': 'GMUD77', 'keywords': ['DISK'],
                                            'end': datetime.fromtimestamp(begin + HOUR).isoformat()}]))
    text, = find_origins(KEY, begin, begin, conf, make_catalog())
    assert text.startswith('From GMUD: GMUD77, until ') and 'begin is not known' in text
    assert find_origins(('other', 'a', 'disk'), begin, begin, conf, make_catalog()) == []
    # nobody knows whether the GMUD was there already
    assert find_origins(KEY, begin - 5 * HOUR, begin, conf, make_catalog()) == []


def test_origin_is_kept_with_the_alert(history, clock):  # noqa: F811
    asked = []

    def explain(key, started, observed):
        asked.append((key, started, observed))
        return ['From GMUD: CHG1, password=geheim']
    history.observe('mon', {}, explain=explain)
    clock.now += MINUTE
    history.observe('mon', alerts((*DISK, {'duration': '0d 0h 0m 30s'})), explain=explain)
    clock.now += MINUTE
    history.observe('mon', alerts(DISK), explain=explain)
    assert history.flush(5) and kinds(history) == ['opened', 'change']
    assert asked == [(KEY, clock.now - MINUTE - 30, clock.now - MINUTE)]
    line = describe(history.timeline(*KEY)[1][1])
    assert 'From GMUD: CHG1' in line and 'geheim' not in line and '\n' not in line
    assert len(history.search('chg1')[0]) == 1


def test_broken_explanation_does_not_stop_the_history(history, clock):  # noqa: F811
    observe(history, clock)
    clock.now += MINUTE
    history.observe('mon', alerts(DISK), explain=lambda *_: 1 / 0)
    assert history.flush(5) and kinds(history) == ['opened']


def test_ruled_out_is_known_when_it_comes_back(history, clock, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr('Nagstamon.alert_evidence.get_history', lambda _: history)
    conf = make_conf(tmp_path)
    observe(history, clock, DISK)
    rule_out(conf, [KEY], ' full log\n folder ', 'only 2 GB, token=geheim', 'Ana')
    observe(history, clock, DISK)
    now, before = describe_known(history, *KEY)
    assert before == [] and len(now) == 1
    assert 'Ruled out by Ana: full log folder - only 2 GB' in now[0] and 'geheim' not in now[0]
    observe(history, clock)
    observe(history, clock, DISK)
    now, before = describe_known(history, *KEY)
    assert now == [] and 'full log folder' in before[0]
    assert describe_known(history, 'mon', 'a', 'other') == ([], [])


def test_what_can_not_be_ruled_out(history, clock, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr('Nagstamon.alert_evidence.get_history', lambda _: history)
    conf = make_conf(tmp_path)
    observe(history, clock, DISK)
    for keys, text in (([KEY], ' '), ([KEY], 'x' * 301), ([('mon', 'gone', '')], 'dns'), ([KEY, ('mon', 'b', '')], 'dns')):
        with pytest.raises(EvidenceError):
            rule_out(conf, keys, text, '', 'Ana')
    conf.history_enabled = False
    with pytest.raises(EvidenceError, match='switched off'):
        rule_out(conf, [KEY], 'dns', '', 'Ana')
    assert history.flush(5) and kinds(history) == ['opened']


def test_handover_tells_both(history, clock, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr('Nagstamon.alert_evidence.get_history', lambda _: history)
    observe(history, clock)
    clock.now += MINUTE
    history.observe('mon', alerts(DISK), explain=lambda *_: ['From GMUD: CHG1'])
    rule_out(make_conf(tmp_path), [KEY], 'dns', 'resolves', 'Ana')
    rule_out(make_conf(tmp_path), [KEY], 'full log folder', '', 'Bia')
    assert history.flush(5)
    found = prepare(history, clock.now - HOUR, clock.now, '', Settings, AlertMarks(tmp_path, clock), tmp_path)
    item, = found['items']
    assert item['origin'] == 'From GMUD: CHG1' and item['ruled_out'] == 'dns - resolves; full log folder'
    row, = table(finish(found, 'Ana', 'Bia', '', tmp_path), 'Open')
    assert row['Origin'] == item['origin'] and row['Ruled out'] == item['ruled_out']
