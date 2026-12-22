"""
catalog of systems: names, tags, contacts, dependencies and processes
"""

from datetime import date
import json
import os

import pytest

from Nagstamon.catalog import Catalog, CatalogError, CATALOG_FILE, check, load, make_tags, save


def system(name, **others):
    return {'id': name.lower(), 'name': name, 'environment': 'production',
            'match': [{'monitor': '', 'host': f'^{name.lower()}', 'service': ''}], **others}


def make(*systems, **others):
    return Catalog(check({'schema': 1, 'systems': list(systems), **others}))


def test_one_system_in_two_monitors():
    catalog = make(system('Shop', match=[{'monitor': '^nagios$', 'host': '^web', 'service': ''},
                                         {'monitor': '^zabbix$', 'host': '^SRV-SHOP$', 'service': ''}]))
    assert catalog.find('nagios', 'web1', 'disk')[0]['name'] == 'Shop'
    assert catalog.find('zabbix', 'SRV-SHOP', '')[0]['name'] == 'Shop'
    assert catalog.find('zabbix', 'web1', '') == (None, '')


def test_conflict_is_told_and_maps_to_nothing():
    catalog = make(system('Shop'), system('Other', environment='test', match=[
        {'monitor': '', 'host': 'shop', 'service': ''}]))
    found, problem = catalog.find('m', 'shop1', '')
    assert found is None and 'Shop (production)' in problem and 'Other (test)' in problem


@pytest.mark.parametrize('systems, text', [
    ([system('Shop'), system('Two', aliases=['SHOP'])], 'SHOP'),
    ([system('Shop'), {**system('Two'), 'id': 'shop'}], 'id'),
    ([system('Shop', match=[{'monitor': '', 'host': '(', 'service': ''}])], 'expression'),
    ([system('Shop', match=[{'monitor': '', 'host': '', 'service': ''}])], 'everything'),
    ([system('Shop', criticality='huge')], 'criticality'),
    ([system('Shop', tags='a')], 'tags'),
    ([system('')], 'name'),
    (['x'], 'system'),
])
def test_invalid_imports_are_refused(systems, text):
    with pytest.raises(CatalogError, match='(?i)' + text):
        check({'schema': 1, 'systems': systems})


def test_same_name_in_another_environment():
    catalog = make(system('Shop'), {**system('Shop', environment='test', match=[
        {'monitor': '', 'host': '^qa-', 'service': ''}]), 'id': 'shop-test'})
    assert catalog.find('m', 'qa-1', '')[0]['environment'] == 'test'


def test_files(tmp_path):
    assert load(tmp_path).systems == ()
    save(tmp_path, {'schema': 1, 'systems': [system('Shop')]})
    assert load(tmp_path).find('m', 'shop', '')[0]['id'] == 'shop'
    (tmp_path / CATALOG_FILE).write_text('{', encoding='utf-8')
    broken = load(tmp_path)
    assert broken.systems == () and broken.problem
    # what might be repaired is not overwritten
    with pytest.raises(CatalogError):
        save(tmp_path, {'schema': 1, 'systems': []})
    (tmp_path / CATALOG_FILE).write_text(json.dumps({'schema': 2, 'systems': []}), encoding='utf-8')
    assert 'newer' in load(tmp_path).problem


def test_tags_of_different_origins_do_not_collide():
    shop = make(system('Shop', tags=['web', ' Web ', 'team=a'])).systems[0]
    assert make_tags(shop, 'web,db') == ('group:db', 'group:web', 'local:team=a', 'local:web')
    assert make_tags(None, '') == ()


def test_dependencies_survive_cycles_and_missing_ones():
    catalog = make(system('Shop', depends_on=[{'system': 'db', 'verified': True}]),
                   system('Db', depends_on=[{'system': 'net', 'verified': False}, {'system': 'gone', 'verified': True}]),
                   system('Net', depends_on=[{'system': 'shop', 'verified': True}]))
    assert catalog.causes('shop', verified=False) == {'db': ('shop', 'db'), 'net': ('shop', 'db', 'net')}
    # suggestions are no facts
    assert catalog.causes('shop') == {'db': ('shop', 'db')}
    assert catalog.affected('db') == {'shop': ('shop', 'db'), 'net': ('net', 'shop', 'db')}
    assert catalog.missing() == [('Db', 'gone')]


def test_processes():
    catalog = make(system('Shop', process='Sales', depends_on=[{'system': 'db', 'verified': True}]), system('Db'),
                   system('Mail', process='Sales', criticality='low'), system('Hr', process='People'))
    critical, warning = [('m', 'shop1', '', 'CRITICAL')], [('m', 'shop1', '', 'WARNING')]
    known = {'m'}

    def state(alerts, process='Sales', healthy=known, monitors=known):
        return {entry['process']: entry for entry in catalog.processes(alerts, healthy, monitors)}[process]
    assert state(critical)['state'] == 'impacted' and 'Shop' in state(critical)['evidence'][0]
    assert state(warning)['state'] == 'degraded'
    # the cause is elsewhere
    assert state([('m', 'db', '', 'DOWN')])['state'] == 'degraded'
    assert state([])['state'] == 'no known problem'
    assert state([], healthy=set())['state'] == 'unknown'
    assert state(critical, healthy=set())['state'] == 'impacted'
    assert state(critical, 'People')['state'] == 'no known problem'


def test_contacts():
    catalog = make(system('Shop', contacts=[{'name': 'Team', 'channel': '#shop', 'until': ''},
                                            {'name': 'Ana', 'channel': '1234', 'until': '2026-01-31'}]), system('Db'))
    assert catalog.contacts('shop', date(2026, 1, 31)) == ['Team: #shop', 'Ana: 1234']
    assert catalog.contacts('shop', date(2026, 2, 1)) == ['Team: #shop', 'Ana: expired at 2026-01-31']
    assert catalog.contacts('db', date(2026, 2, 1)) == ['No contact is known.']
    with pytest.raises(CatalogError, match='until'):
        make(system('Shop', contacts=[{'name': 'Ana', 'channel': '1', 'until': 'soon'}]))
    # people do not leave with the file
    assert 'Ana' not in json.dumps(catalog.export()) and 'shop' in json.dumps(catalog.export())


def test_changes():
    change = {'number': 'CHG1', 'start': '2026-01-01 10:00', 'end': '2026-01-01 11:00', 'systems': ['shop'], 'note': ''}
    assert make(system('Shop'), changes=[change]).changes[0]['number'] == 'CHG1'
    for wrong in ({'end': '2026-01-01 09:00'}, {'start': 'x'}, {'number': ''}, {'systems': []}):
        with pytest.raises(CatalogError, match='[Cc]hange'):
            make(system('Shop'), changes=[{**change, **wrong}])


def test_saved_change_counts_even_if_the_file_looks_the_same(tmp_path):
    """
    two changes within one tick of the clock, the file has the same size and time then
    """
    for name in ('one', 'two'):
        save(tmp_path, {'schema': 1, 'systems': [system(name)]})
        os.utime(tmp_path / CATALOG_FILE, ns=(1, 1))
        assert [entry['name'] for entry in load(tmp_path).systems] == [name]
