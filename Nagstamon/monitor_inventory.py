# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
How much is fine, as the monitors tell it - beside the problems, never mixed with them

- only numbers the monitor sends are shown; nothing is counted as fine because it has no alert
- what a monitor can not tell is said so
- read at most every 15 minutes, only when switched on

No GUI imports here.
"""

import threading
import time

READ_SECONDS = 900


def parse_nagios(hosts, services):
    """
    numbers out of statusjson.cgi?query=hostcount and ?query=servicecount of Nagios 4
    """
    host_count = ((hosts or {}).get('data') or {}).get('count')
    service_count = ((services or {}).get('data') or {}).get('count')
    if not isinstance(host_count, dict) or not isinstance(service_count, dict):
        raise ValueError('The monitor did not send its numbers.')
    return {'hosts_up': int(host_count.get('up', 0)), 'hosts_total': sum(int(value) for value in host_count.values()),
            'services_ok': int(service_count.get('ok', 0)),
            'services_total': sum(int(value) for value in service_count.values()), 'note': ''}


def parse_zabbix(ok_triggers, all_triggers):
    return {'hosts_up': None, 'hosts_total': None, 'services_ok': int(ok_triggers), 'services_total': int(all_triggers),
            'note': 'Zabbix has no state for hosts: only triggers are counted'}


class Inventory:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        # {monitor: {numbers..., 'read', 'tried', 'error'}}
        self.monitors = {}

    def is_due(self, monitor):
        entry = self.monitors.get(monitor)
        return entry is None or self.clock() - entry['tried'] >= READ_SECONDS

    def store(self, monitor, numbers=None, error=''):
        with self.lock:
            entry = self.monitors.setdefault(monitor, {'read': None})
            entry.update(tried=self.clock(), error=str(error)[:300])
            if numbers is not None:
                entry.update(numbers, read=self.clock(), error='')

    def describe(self, monitor):
        entry = self.monitors.get(monitor)
        if not entry:
            return f'{monitor}: not read yet'
        parts = []
        if entry.get('read') is not None:
            if entry.get('hosts_total') is not None:
                parts.append(f'{entry["hosts_up"]} of {entry["hosts_total"]} hosts up')
            parts.append(f'{entry["services_ok"]} of {entry["services_total"]} '
                         f'{"triggers" if entry.get("hosts_total") is None else "services"} OK')
            if entry.get('note'):
                parts.append(entry['note'])
        if entry.get('error'):
            parts.append(f'last reading failed: {entry["error"]}' + (', the numbers are older' if entry.get('read') is not None
                                                                       else ''))
        return f'{monitor}: ' + ', '.join(parts)


inventory = Inventory()


def refresh(server, conf):
    """
    called after a good collection - errors are kept, never raised
    """
    if conf.inventory_enabled is not True or not inventory.is_due(server.name):
        return
    if not hasattr(server, 'read_inventory'):
        inventory.store(server.name, None, f'{server.TYPE} does not tell how much is fine')
        return
    try:
        inventory.store(server.name, server.read_inventory())
    except Exception as error:
        inventory.store(server.name, None, error)


# the list of what is fine is read only when asked for, never on a timer
LIST_LIMIT = 5000


def parse_nagios_list(hosts, services):
    """
    names out of statusjson.cgi?query=hostlist&hoststatus=up and ?query=servicelist&servicestatus=ok
    """
    host_list = ((hosts or {}).get('data') or {}).get('hostlist')
    service_list = ((services or {}).get('data') or {}).get('servicelist')
    if not isinstance(host_list, dict) or not isinstance(service_list, dict):
        raise ValueError('The monitor did not send its list.')
    items = [(host, '') for host in host_list]
    items += [(host, service) for host, names in service_list.items() if isinstance(names, dict) for service in names]
    return sorted(items)


def parse_zabbix_list(triggers):
    return sorted((host.get('host', ''), trigger.get('description', ''))
                  for trigger in triggers or [] for host in trigger.get('hosts') or [])


def describe_list(monitor, items):
    if not items:
        return f'{monitor}: the monitor told nothing is fine'
    shown = items[:LIST_LIMIT]
    head = f'{monitor}: ' + (f'first {LIST_LIMIT} of {len(items)} fine items' if len(items) > LIST_LIMIT
                             else f'{len(items)} fine items')
    return '\n'.join([head] + [f'{host} / {service}' if service else host for host, service in shown])


def read_list(server):
    """
    asked by hand, one monitor at a time - the text tells what went wrong instead of raising
    """
    if not hasattr(server, 'read_healthy'):
        return f'{server.name}: {server.TYPE} does not list what is fine'
    try:
        return describe_list(server.name, server.read_healthy())
    except Exception as error:
        return f'{server.name}: reading the list failed: {str(error)[:300]}'
