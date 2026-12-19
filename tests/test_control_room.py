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
B-152 control room: what the wall shows, never "all fine" with old data, rotation stops for a new critical
"""

from types import SimpleNamespace

from Nagstamon.control_room import is_critical, make_views, Rotation, summarize


class Catalog:
    def customer(self, monitor, host, service):
        return ({'name': 'ACME'}, '') if host.startswith('acme') else (None, '')


def problem(host, status, server='nag', service='svc'):
    return {'server': server, 'host': host, 'service': service, 'status': status}


SOURCES = {'nag': ('OK', '10:00:00'), 'zbx': ('STALE', '09:40:00')}


def test_views_and_header():
    incidents = [{'name': 'Shop', 'state': 'open', 'members': [{'status': 'CRITICAL', 'ended': None}]},
                 {'name': 'Old', 'state': 'closed', 'members': [{'status': 'DOWN', 'ended': 5}]},
                 {'name': 'Mail', 'state': 'open', 'members': [{'status': 'WARNING', 'ended': None}]}]
    integrations = [{'name': 'webhook', 'state': 'failing', 'age_seconds': 120, 'latency_ms': None, 'error': 'x'},
                    {'name': 'telegram', 'state': 'off', 'age_seconds': None, 'latency_ms': None, 'error': ''}]
    views = make_views([problem('acme1', 'CRITICAL'), problem('other', 'WARNING')], SOURCES, Catalog(), incidents,
                       integrations)
    titles = [view['title'] for view in views]
    assert titles == ['Customers', 'Critical incidents', 'Integrations', 'Monitors']
    customers, critical, integration, monitors = (view['lines'] for view in views)
    assert customers[0] == ('ACME: 1 alert, worst CRITICAL', 'CRITICAL')
    assert customers[1] == ('Not mapped: 1 alert, worst WARNING', 'WARNING')
    assert critical == [('Shop: CRITICAL', 'CRITICAL')]
    assert integration[0][1] == 'CRITICAL' and 'webhook' in integration[0][0] and len(integration) == 1
    assert monitors[1] == ('zbx: STALE, last valid collection 09:40:00 - the data is old', 'UNKNOWN')


def test_header_never_says_all_fine_with_old_data():
    assert 'old' in summarize([], SOURCES) and 'fine' not in summarize([], SOURCES)
    assert summarize([], {'nag': ('OK', '10:00')}) == 'No alerts reported.'
    assert summarize([problem('a', 'DOWN')], {'nag': ('OK', '10:00')}).startswith('1 alert, worst DOWN')


def test_critical_states():
    assert is_critical('DOWN') and is_critical('DISASTER') and is_critical('HIGH')
    assert not is_critical('WARNING') and not is_critical('UNKNOWN')


def test_rotation_turns_and_stops_for_a_new_critical():
    clock = [0.0]
    rotation = Rotation(4, seconds=20, pause_on_critical=True, clock=lambda: clock[0])
    assert rotation.step(set()) == 0
    clock[0] = 21
    assert rotation.step(set()) == 1
    clock[0] = 42
    # a new critical stops on the first view
    assert rotation.step({('nag', 'a', 'svc')}) == 0 and rotation.paused
    clock[0] = 63
    assert rotation.step({('nag', 'a', 'svc')}) == 0
    clock[0] += rotation.PAUSE_SECONDS
    assert rotation.step({('nag', 'a', 'svc')}) == 1 and not rotation.paused


def test_rotation_can_be_off():
    rotation = Rotation(4, seconds=0, pause_on_critical=False, clock=lambda: 100.0)
    assert rotation.step(set()) == 0 and rotation.step(set()) == 0


import os

import pytest


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_wall_opens_reads_and_closes_with_escape(tmp_path):
    from test_alert_table import run
    from test_reports_window import SETUP
    run(SETUP + '''
from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt
collect(A, B)
room = dialogs.control_room
room.show_all()
wait(lambda: room.title.text() == 'Customers')
assert 'alert' in room.header.text() and 'View 1 of 4' in room.header.text()
assert room.window.isFullScreen()
QTest.keyClick(room.window, Qt.Key.Key_Escape)
wait(lambda: not room.window.isVisible())
''', tmp_path)
