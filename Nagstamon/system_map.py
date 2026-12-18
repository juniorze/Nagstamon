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
Places the systems of the catalog on a map: whatever depends on something stands above it

No GUI imports here: this module must stay importable without Qt.
"""

from Nagstamon.catalog import DOWN_STATES

# systems without any relation are put below in rows
ROW = 6


def find_circles(nodes, neighbours):
    """
    {node: number}, nodes of a circle have the same number - Tarjan without recursion
    """
    index, low, stack, groups, counter = {}, {}, [], {}, 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(neighbours[root]))]
        index[root] = low[root] = len(index)
        stack.append(root)
        while work:
            node, others = work[-1]
            for other in others:
                if other not in index:
                    index[other] = low[other] = len(index)
                    stack.append(other)
                    work.append((other, iter(neighbours[other])))
                    break
                if other not in groups:
                    low[node] = min(low[node], index[other])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    while True:
                        member = stack.pop()
                        groups[member] = counter
                        if member == node:
                            break
                    counter += 1
    return groups


def get_relation_edges(catalog, relations):
    """
    {(system, system it depends on): source} out of the accepted relations between hosts of the monitors
    """
    found = {}
    for entry in relations.all():
        if not entry['accepted'] or entry['circle']:
            continue
        child = catalog.find(entry['monitor'], entry['child'], '')[0]
        parent = catalog.find(entry['monitor'], entry['parent'], '')[0]
        if child and parent and child['id'] != parent['id']:
            found.setdefault((child['id'], parent['id']), f'{entry["source"]} of {entry["monitor"]}: '
                                                         f'{entry["child"]} > {entry["parent"]}')
    return found


def make_map(catalog, center='', environment='', relations=None):
    """
    {'nodes': {id: {'name', 'environment', 'missing', 'x', 'y'}},
     'edges': [{'from', 'to', 'verified', 'circle', 'source'}]}
    with center only what it depends on and what depends on it, relations are edges read from the monitors
    """
    relations = relations or {}
    if center in catalog.by_id:
        needed = {center, *catalog.causes(center, False)}
        wanted = needed | set(catalog.affected(center, False))
    else:
        center = ''
        needed = wanted = {system['id'] for system in catalog.systems if environment in ('', system['environment'])}
    edges = {(identifier, relation['system']): relation['verified'] for identifier in sorted(wanted)
             for relation in catalog.by_id[identifier]['depends_on']
             # what is missing only matters if it is needed here, and not by somebody above
             if not center or relation['system'] in wanted or
             identifier in needed and relation['system'] not in catalog.by_id}
    sources = {}
    for (source, target), told in relations.items():
        if source in wanted and target in wanted and (source, target) not in edges:
            edges[source, target] = True
            sources[source, target] = told
    nodes = sorted(wanted | {target for _, target in edges})
    below = {node: [] for node in nodes}
    above = {node: [] for node in nodes}
    for source, target in edges:
        below[source].append(target)
        above[target].append(source)
    groups = find_circles(nodes, below)
    # groups are numbered from the bottom, so everything above is numbered later
    members = {}
    for node, group in groups.items():
        members.setdefault(group, []).append(node)
    layer = {}
    for group in sorted(members, reverse=True):
        layer[group] = max((layer[groups[other]] + 1 for node in members[group] for other in above[node]
                            if groups[other] != group), default=0)
    single = [node for node in nodes if not below[node] and not above[node] and len(nodes) > 1]
    rows = {}
    for node in nodes:
        if node not in single:
            rows.setdefault(layer[groups[node]], []).append(node)
    place = {node: number for row in rows.values() for number, node in enumerate(row)}
    # shorter lines: move everybody near to its neighbours
    for number in range(4):
        others = below if number % 2 else above
        for _, row in sorted(rows.items(), reverse=bool(number % 2)):
            row.sort(key=lambda node: (sum(place[other] for other in others[node]) / len(others[node])
                                       if others[node] else place[node], node))
            place.update({node: position for position, node in enumerate(row)})
    widest = max([len(row) for row in rows.values()] or [0])
    spots = {node: (position + (widest - len(row)) / 2, height) for height, row in rows.items()
             for position, node in enumerate(row)}
    bottom = max(rows, default=-1) + 1
    spots.update({node: (number % ROW, bottom + number // ROW) for number, node in enumerate(single)})
    return {'nodes': {node: {
                'name': catalog.by_id[node]['name'] if node in catalog.by_id else node,
                'environment': catalog.by_id[node]['environment'] if node in catalog.by_id else '',
                'missing': node not in catalog.by_id, 'x': spots[node][0], 'y': spots[node][1]} for node in nodes},
            'edges': [{'from': source, 'to': target, 'verified': verified, 'source': sources.get((source, target), ''),
                       'circle': groups[source] == groups[target]} for (source, target), verified in edges.items()]}


def get_states(catalog, alerts):
    """
    {id: 'not working' or 'has alerts'} out of the open alerts, which are (monitor, host, service, status)
    a system above is never coloured because of one below, that would be a guess
    """
    states = {}
    for monitor, host, service, status in alerts:
        system, _ = catalog.find(monitor, host, service)
        if system and states.get(system['id']) != 'not working':
            states[system['id']] = 'not working' if status in DOWN_STATES else 'has alerts'
    return states
