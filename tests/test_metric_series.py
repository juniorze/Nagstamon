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
B-061 metric series asked from the monitor when wanted: source, unit, time zone and gaps shown, nothing stored
"""

from types import SimpleNamespace

from Nagstamon.metric_series import (can_compare, describe, find_gaps, make_series, MAX_POINTS, read_series,
                                     read_zabbix)


def item(itemid='1', name='CPU load', units='%', value_type='0'):
    return {'itemid': itemid, 'name': name, 'units': units, 'value_type': value_type}


def test_series_has_unit_points_and_gaps():
    history = [{'clock': str(clock), 'value': str(value)} for clock, value in
               ((0, 1.5), (60, 2), (120, 2.5), (1200, 3), (1260, 3.5))]
    series = make_series(item(), history)
    assert series['unit'] == '%' and series['points'][0] == (0, 1.5) and series['points'][-1] == (1260, 3.5)
    assert series['gaps'] == [(120, 1200)] and not series['cut']


def test_gaps_need_a_rhythm():
    assert find_gaps([]) == [] and find_gaps([(0, 1)]) == []
    assert find_gaps([(0, 1), (60, 1), (120, 1)]) == []


def test_text_values_are_not_drawn():
    series = make_series(item(value_type='4'), [{'clock': '0', 'value': 'up'}])
    assert series['points'] == [] and 'not a number' in series['note']


def test_cut_is_told():
    history = [{'clock': str(number * 60), 'value': '1'} for number in range(MAX_POINTS)]
    assert make_series(item(), history)['cut']


def test_only_same_units_share_a_chart():
    groups = can_compare([{'unit': '%', 'name': 'a'}, {'unit': 'B', 'name': 'b'}, {'unit': '%', 'name': 'c'}])
    assert [[series['name'] for series in group] for group in groups] == [['a', 'c'], ['b']]


def test_description_tells_source_zone_and_gaps():
    series = make_series(item(), [{'clock': '0', 'value': '1'}, {'clock': '60', 'value': '1'},
                                  {'clock': '120', 'value': '1'}, {'clock': '3000', 'value': '1'}])
    text = describe({'source': 'zbx', 'hours': 6, 'series': [series]}, zone='UTC')
    assert 'zbx' in text and 'UTC' in text and 'CPU load (%)' in text and '1 gap' in text


class FakeZabbix:
    def __init__(self):
        self.asked = []

    def __call__(self, method, params):
        self.asked.append((method, params))
        if method == 'host.get':
            return [{'hostid': '10'}]
        if method == 'trigger.get':
            return [{'description': 'Other', 'items': [item('9')]},
                    {'description': 'CPU high', 'items': [item('1'), item('2', 'Text', '', '4')]}]
        if method == 'history.get':
            return [{'clock': '0', 'value': '1'}]
        raise AssertionError(method)


def test_zabbix_reads_only_the_items_of_the_trigger():
    ask = FakeZabbix()
    answer = read_zabbix(ask, 'web1', 'CPU high', 6, now=7 * 3600)
    assert [series['name'] for series in answer['series']] == ['CPU load', 'Text']
    history = [params for method, params in ask.asked if method == 'history.get']
    assert len(history) == 1 and history[0]['itemids'] == ['1'] and history[0]['time_from'] == 3600
    assert history[0]['limit'] == MAX_POINTS


def test_unknown_alert_and_unsupported_monitor_are_told():
    ask = FakeZabbix()
    assert 'not found' in read_zabbix(ask, 'web1', 'Missing', 6)['note']
    answer = read_series(SimpleNamespace(name='nag', TYPE='Nagios'), 'web1', 'HTTP', 6)
    assert answer['series'] == [] and 'keeps no metric series' in answer['note']
