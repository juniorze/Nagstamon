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
The current alerts as a tree: customer, environment, system, monitor and host, service - with the worst state on top

- only what the monitors report as a problem is in it; nothing becomes healthy because it is missing
- alerts which are not in the catalog stay visible in their own branch
- a monitor whose data is not current says so, and its branch never counts as fine

No GUI imports here.
"""

from Nagstamon.helpers import STATES

NOT_MAPPED = 'not in the catalog'
NO_CUSTOMER = 'no customer'


def get_severity(status):
    """
    higher is worse, STATES go from the best to the worst
    """
    return STATES.index(status) if status in STATES else 0


def worst(statuses):
    return max(statuses, key=get_severity, default='')


def make_node(name, level):
    return {'name': name, 'level': level, 'status': '', 'count': 0, 'children': {}, 'note': ''}


def build(alerts, catalog, sources):
    """
    alerts are (monitor, host, service, status), sources {monitor: source state} - 'OK' means current data
    returns the root node, children sorted with the worst first
    """
    root = make_node('All', 'all')
    for monitor, host, service, status in alerts:
        system = catalog.find(monitor, host, service)[0]
        customer = catalog.customer(monitor, host, service)[0]
        path = [(customer['name'] if customer else NO_CUSTOMER, 'customer'),
                (system['environment'] if system else NOT_MAPPED, 'environment'),
                (system['name'] if system else NOT_MAPPED, 'system'),
                (f'{host} ({monitor})', 'host')]
        node = root
        for name, level in path:
            node = node['children'].setdefault((level, name), make_node(name, level))
        if service:
            node = node['children'].setdefault(('service', service), make_node(service, 'service'))
        node['status'] = worst((node['status'], status) if node['status'] else (status,))
    # monitors without current data
    for monitor, state in sorted(sources.items()):
        if state != 'OK':
            stale = root['children'].setdefault(('source', monitor), make_node(monitor, 'source'))
            stale.update(status='UNKNOWN', note=f'data of {monitor} is not current ({state}): its problems may be '
                                                'missing here')
    finish(root)
    return root


def finish(node):
    """
    counts and worst states from below, children as a sorted list
    """
    children = list(node['children'].values())
    for child in children:
        finish(child)
    if children:
        node['status'] = worst([child['status'] for child in children if child['status']] +
                               ([node['status']] if node['status'] else []))
        node['count'] = sum(child['count'] for child in children)
    else:
        node['count'] = 0 if node['level'] == 'source' else 1
    node['children'] = sorted(children, key=lambda child: (-get_severity(child['status']), child['name'].lower()))
