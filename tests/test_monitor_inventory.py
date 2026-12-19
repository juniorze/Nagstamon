"""
B-035 how much is fine, only as the monitors tell it, read when switched on, failures told
"""

from types import SimpleNamespace

import pytest

from Nagstamon.monitor_inventory import Inventory, parse_nagios, parse_zabbix, READ_SECONDS, refresh
from Nagstamon import monitor_inventory


def test_nagios_counts():
    hosts = {'data': {'count': {'up': 90, 'down': 2, 'unreachable': 1, 'pending': 0}}}
    services = {'data': {'count': {'ok': 700, 'warning': 5, 'critical': 3, 'unknown': 1, 'pending': 0}}}
    assert parse_nagios(hosts, services) == {'hosts_up': 90, 'hosts_total': 93, 'services_ok': 700,
                                             'services_total': 709, 'note': ''}
    with pytest.raises(ValueError):
        parse_nagios({'result': {}}, services)


def test_zabbix_has_no_host_state():
    numbers = parse_zabbix('950', '1000')
    assert numbers['hosts_up'] is None and numbers['services_ok'] == 950 and 'no state' in numbers['note']


def test_failure_keeps_old_numbers_and_says_so():
    clock = [0.0]
    inventory = Inventory(clock=lambda: clock[0])
    inventory.store('zbx', parse_zabbix(9, 10))
    clock[0] += 10
    inventory.store('zbx', None, 'timeout')
    text = inventory.describe('zbx')
    assert '9 of 10 triggers OK' in text and 'timeout' in text and 'older' in text
    assert not inventory.is_due('zbx')
    clock[0] += READ_SECONDS
    assert inventory.is_due('zbx')


def test_refresh_is_off_by_default_and_tells_unsupported(monkeypatch):
    monkeypatch.setattr(monitor_inventory, 'inventory', Inventory())
    server = SimpleNamespace(name='dt', TYPE='Dynatrace')
    refresh(server, SimpleNamespace(inventory_enabled=False))
    assert monitor_inventory.inventory.describe('dt') == 'dt: not read yet'
    refresh(server, SimpleNamespace(inventory_enabled=True))
    assert 'does not tell' in monitor_inventory.inventory.describe('dt')


def test_nagios_list_of_what_is_fine():
    from Nagstamon.monitor_inventory import parse_nagios_list
    hosts = {'data': {'hostlist': {'web1': 2, 'db1': 2}}}
    services = {'data': {'servicelist': {'web1': {'HTTP': 2, 'Disk': 2}, 'db1': {'MySQL': 2}}}}
    assert parse_nagios_list(hosts, services) == [('db1', ''), ('db1', 'MySQL'), ('web1', ''), ('web1', 'Disk'),
                                                  ('web1', 'HTTP')]
    with pytest.raises(ValueError):
        parse_nagios_list({'data': {}}, services)


def test_zabbix_list_of_what_is_fine():
    from Nagstamon.monitor_inventory import parse_zabbix_list
    triggers = [{'description': 'CPU high', 'hosts': [{'host': 'web1'}]},
                {'description': 'Disk full', 'hosts': [{'host': 'db1'}, {'host': 'db2'}]},
                {'description': 'No host'}]
    assert parse_zabbix_list(triggers) == [('db1', 'Disk full'), ('db2', 'Disk full'), ('web1', 'CPU high')]


def test_list_is_cut_and_says_so():
    from Nagstamon.monitor_inventory import describe_list, LIST_LIMIT
    items = [(f'h{number}', 'svc') for number in range(LIST_LIMIT + 5)]
    text = describe_list('nag', items)
    assert text.count('\n') == LIST_LIMIT and f'first {LIST_LIMIT} of {LIST_LIMIT + 5}' in text
    assert describe_list('nag', []) .startswith('nag: the monitor told nothing is fine')


def test_list_tells_unsupported():
    from Nagstamon.monitor_inventory import read_list
    assert 'does not list' in read_list(SimpleNamespace(name='dt', TYPE='Dynatrace'))
