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
Metric series of one alert, asked from the monitor when wanted - never collected nor stored here

- only the items behind the alert, at most MAX_POINTS values each, read in the background
- source, unit, time zone and gaps are told; series of other units are never drawn together
- a monitor without series says so

No GUI imports here.
"""

import statistics
import time

MAX_POINTS = 5000
HOURS = (1, 6, 24, 72)
# Zabbix value types which are numbers: float and unsigned
NUMBERS = {'0', '3'}
# a pause longer than this many usual steps is a gap
GAP_STEPS = 3


def find_gaps(points):
    if len(points) < 3:
        return []
    steps = [later[0] - earlier[0] for earlier, later in zip(points, points[1:])]
    usual = statistics.median(steps)
    if usual <= 0:
        return []
    return [(earlier[0], later[0]) for earlier, later in zip(points, points[1:])
            if later[0] - earlier[0] > GAP_STEPS * usual]


def make_series(item, history):
    series = {'name': item.get('name', ''), 'unit': item.get('units', ''), 'points': [], 'gaps': [],
              'cut': len(history or []) >= MAX_POINTS, 'note': ''}
    if str(item.get('value_type')) not in NUMBERS:
        series['note'] = 'not a number, so it is not drawn'
        return series
    points = []
    for value in history or []:
        try:
            points.append((int(value['clock']), float(value['value'])))
        except (KeyError, TypeError, ValueError):
            continue
    points.sort()
    series.update(points=points, gaps=find_gaps(points))
    return series


def can_compare(all_series):
    """
    groups of series which share a unit - only those share a chart
    """
    groups = {}
    for series in all_series:
        groups.setdefault(series.get('unit', ''), []).append(series)
    return list(groups.values())


def describe(answer, zone=None):
    zone = zone or time.strftime('%Z')
    lines = [f'Source: {answer.get("source", "")}, last {answer.get("hours", "")} hours, times in {zone}.']
    if answer.get('note'):
        lines.append(answer['note'])
    for series in answer.get('series', []):
        text = f'{series["name"]} ({series["unit"] or "no unit"}): {len(series["points"])} values'
        if series['gaps']:
            text += f', {len(series["gaps"])} gap' + ('s' if len(series['gaps']) > 1 else '')
        if series['cut']:
            text += f', only the first {MAX_POINTS} values'
        if series['note']:
            text += f', {series["note"]}'
        lines.append(text)
    return '\n'.join(lines)


def read_zabbix(ask, host, service, hours, now=None):
    """
    ask(method, params) is the API of the monitor - only items of the trigger behind the alert are read
    """
    now = time.time() if now is None else now
    answer = {'source': '', 'hours': hours, 'series': [], 'note': ''}
    hosts = ask('host.get', {'output': ['hostid'], 'filter': {'name': [host]}}) or \
        ask('host.get', {'output': ['hostid'], 'filter': {'host': [host]}})
    triggers = ask('trigger.get', {'hostids': [entry['hostid'] for entry in hosts or []], 'expandDescription': True,
                                   'output': ['description'],
                                   'selectItems': ['itemid', 'name', 'units', 'value_type']}) if hosts else []
    trigger = next((entry for entry in triggers or [] if entry.get('description') == service), None)
    if trigger is None:
        answer['note'] = f'The alert {host} / {service} was not found in the monitor.'
        return answer
    for item in trigger.get('items') or []:
        history = []
        if str(item.get('value_type')) in NUMBERS:
            history = ask('history.get', {'history': int(item['value_type']), 'itemids': [item['itemid']],
                                          'time_from': int(now - hours * 3600), 'sortfield': 'clock',
                                          'sortorder': 'ASC', 'limit': MAX_POINTS, 'output': ['clock', 'value']})
        answer['series'].append(make_series(item, history))
    return answer


def read_series(server, host, service, hours):
    """
    called in a thread when asked - what goes wrong is told, never raised
    """
    if not hasattr(server, 'read_series'):
        return {'source': server.name, 'hours': hours, 'series': [],
                'note': f'{server.TYPE} keeps no metric series which Nagstamon can read.'}
    try:
        answer = server.read_series(host, service, hours)
    except Exception as error:
        answer = {'series': [], 'note': f'Reading the series failed: {str(error)[:300]}'}
    answer.update(source=server.name, hours=hours)
    return answer
