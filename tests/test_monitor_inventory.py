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
