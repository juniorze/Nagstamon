"""
B-150 relations the monitors know: read only, kept on failure, used only after the user accepted them
"""

from types import SimpleNamespace

import pytest

from Nagstamon import monitor_relations
from Nagstamon.monitor_relations import find_circles, get_relations, parse_nagios, parse_zabbix, Relations


def test_nagios_parents():
    answer = {'data': {'hostlist': {'web1': {'parents': ['switch1']}, 'switch1': {'parents': ['router']},
                                    'router': {'parents': []}, 'odd': {'parents': ['odd']}}}}
    assert parse_nagios(answer) == [('router', 'switch1'), ('switch1', 'web1')]
    with pytest.raises(ValueError):
        parse_nagios({'result': {'type_text': 'Error'}})


def test_zabbix_trigger_dependencies_become_host_relations():
    triggers = [{'triggerid': '1', 'hosts': [{'host': 'router'}], 'dependencies': []},
                {'triggerid': '2', 'hosts': [{'host': 'web1'}], 'dependencies': [{'triggerid': '1'}]},
                {'triggerid': '3', 'hosts': [{'host': 'web1'}], 'dependencies': [{'triggerid': '2'}]},
                {'triggerid': '4', 'hosts': [{'host': 'db'}], 'dependencies': [{'triggerid': '99'}]}]
    assert parse_zabbix(triggers) == [('router', 'web1')]


def test_circle_is_found():
    assert find_circles([('a', 'b'), ('b', 'c'), ('c', 'a'), ('x', 'y')]) == {'a', 'b', 'c'}


def test_failed_reading_keeps_what_was_read(tmp_path):
    clock = [1000.0]
    relations = Relations(tmp_path, clock=lambda: clock[0])
    relations.store('nag', 'Nagios', [('router', 'web1')])
    clock[0] += 10
    relations.store('nag', 'Nagios', None, 'HTTP 500')
    reading = relations.readings()['nag']
    assert (reading['read'], reading['error']) == (1000.0, 'HTTP 500')
    assert [entry['child'] for entry in Relations(tmp_path).all()] == ['web1']
    assert not relations.is_due('nag')
    clock[0] += monitor_relations.READ_SECONDS
    assert relations.is_due('nag')


def test_only_accepted_and_never_circled_parents_count(tmp_path):
    relations = Relations(tmp_path)
    relations.store('nag', 'Nagios', [('router', 'web1'), ('a', 'b'), ('b', 'a')])
    assert relations.accepted_parents('nag', 'web1') == []
    relations.accept('nag', 'router', 'web1')
    relations.accept('nag', 'a', 'b')
    assert relations.accepted_parents('nag', 'web1') == ['router']
    assert relations.accepted_parents('nag', 'b') == []
    assert [entry['circle'] for entry in relations.all() if entry['child'] == 'b'] == [True]
    relations.accept('nag', 'router', 'web1', False)
    assert relations.accepted_parents('nag', 'web1') == []


def test_refresh_is_off_by_default_and_never_raises(tmp_path):
    class Server:
        name, TYPE = 'nag', 'Nagios'
        asked = 0

        def read_relations(self):
            self.asked += 1
            raise RuntimeError('no JSON CGI')
    server = Server()
    monitor_relations.refresh(server, SimpleNamespace(monitor_relations_enabled=False, configdir=str(tmp_path)))
    assert server.asked == 0
    monitor_relations.refresh(server, SimpleNamespace(monitor_relations_enabled=True, configdir=str(tmp_path)))
    assert server.asked == 1
    assert get_relations(str(tmp_path)).readings()['nag']['error'] == 'no JSON CGI'


def test_accepted_parent_down_holds_the_child_back(tmp_path):
    from test_incidents import Conf, Lab, alert
    lab = Lab(tmp_path, systems=(), conf=Conf(inhibit_enabled=True))
    relations = get_relations(str(tmp_path))
    relations.store('m', 'Nagios', [('router', 'web1')])
    lab.see('m', alert('router', 'DOWN'), alert('web1', 'DOWN'))
    assert lab.incidents.why_inhibited('m', 'web1', '') == ''
    relations.accept('m', 'router', 'web1')
    lab.see('m', alert('router', 'DOWN'), alert('web1', 'DOWN'))
    assert 'router is down' in lab.incidents.why_inhibited('m', 'web1', '')
    # the parent is fine again: told
    lab.see('m', alert('web1', 'DOWN'))
    assert lab.incidents.why_inhibited('m', 'web1', '') == ''


def test_accepted_relations_join_systems_in_the_map(tmp_path):
    from Nagstamon.catalog import Catalog, check
    from Nagstamon.system_map import get_relation_edges, make_map
    catalog = Catalog(check({'schema': 1, 'systems': [
        {'id': 'shop', 'name': 'Shop', 'environment': 'production', 'match': [{'host': '^web'}]},
        {'id': 'net', 'name': 'Network', 'environment': 'production', 'match': [{'host': '^router'}]}]}))
    relations = Relations(tmp_path)
    relations.store('m', 'Nagios', [('router', 'web1')])
    assert get_relation_edges(catalog, relations) == {}
    relations.accept('m', 'router', 'web1')
    edges = get_relation_edges(catalog, relations)
    assert list(edges) == [('shop', 'net')] and 'web1 > router' in edges['shop', 'net']
    found = make_map(catalog, relations=edges)
    assert [(edge['from'], edge['to'], bool(edge['source'])) for edge in found['edges']] == [('shop', 'net', True)]
