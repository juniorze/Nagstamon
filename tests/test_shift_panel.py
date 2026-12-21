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
B-165 the shift panel: queue of the open alerts by stage, incident, priority and responsible
"""

import os

import pytest

from Nagstamon.shift_panel import count, Entry, fits, make_queue, summarize


def entry(host, priority=3, stage='new', responsible='', incident=None, status='CRITICAL', remaining=float('inf'),
          seconds=60, handled=False, tickets=()):
    return Entry('mon', host, 'disk', status, priority, seconds, '', remaining, responsible, stage, handled,
                 tuple(tickets), incident)


def test_filters_and_counts():
    entries = [entry('a', responsible='Ana'), entry('b', stage='working', responsible='bob', tickets=('GLPI 7',)),
               entry('c', remaining=-5), entry('d', remaining=500, stage='done')]
    counts = count(entries, 'ana')
    assert counts['new'] == 2 and counts['working'] == 1 and counts['done'] == 1 and counts['seen'] == 0
    assert counts['mine'] == 1 and counts['nobody'] == 2 and counts['ticket'] == 1
    # the target is missed or ends soon - one without a target is never at risk
    assert counts['risk'] == 2
    assert [one.host for one in entries if fits(one, {'new', 'risk'}, 'ana')] == ['c']
    assert [one.host for one in entries if fits(one, {'new', 'working'}, 'ana')] == ['a', 'b', 'c']
    assert all(fits(one, set(), 'ana') for one in entries)


def test_queue_has_the_most_important_first_and_groups_incidents():
    entries = [entry('late', 3, seconds=900), entry('early', 3, seconds=60), entry('x', 4, incident='i1'),
               entry('y', 1, incident='i1'), entry('urgent', 3, remaining=10), entry('alone', 5, incident='i2'),
               entry('taken', 2, handled=True), entry('p2', 2)]
    queue = make_queue(entries)
    assert [[one.host for one in group.entries] for group in queue] == \
        [['y', 'x'], ['p2'], ['taken'], ['urgent'], ['late'], ['early'], ['alone']]
    # a single alert is no group, whatever incident it belongs to
    assert queue[0].incident == 'i1' and queue[-1].incident is None


def test_summary_of_a_group():
    group = make_queue([entry('a', 2, 'working', 'ana', 'i1', tickets=('7',)), entry('b', 1, 'new', '', 'i1')._replace(sla='Ack in 5m', remaining=300),
                        entry('c', 3, 'working', 'bob', 'i1', 'WARNING', tickets=('7',))])[0]
    assert summarize(group) == {'priority': 1, 'status': 'CRITICAL', 'seconds': 60, 'sla': 'Ack in 5m',
                                'stages': ('new', 'working'),
                                'responsibles': ('ana', 'bob'), 'nobody': 1, 'tickets': ('7',)}


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_window(tmp_path):
    from test_alert_table import run
    from test_reports_window import SETUP
    run(SETUP + '''
from getpass import getuser
from Nagstamon.alert_marks import get_marks
from Nagstamon.itsm import TicketRef
from Nagstamon.qui import menu
from Nagstamon.ticket_links import get_links
marks, panel = get_marks(conf.configdir), dialogs.shift_panel
fill(A, B)
fill(C, on='other')
get_links(conf.configdir).add(('fake', 'a', 'disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'ana')
menu.action_shift_panel.trigger()
def hosts():
    return [panel.tree.topLevelItem(row).text(1).split(' ')[0] for row in range(panel.tree.topLevelItemCount())]
wait(lambda: panel.window.isVisible() and len(hosts()) == 3)
# a window beside the others, it blocks nothing
assert not panel.window.isModal() and not dialogs.get_shown_dialogs()
assert panel.buttons['new'].text() == 'New  3' and panel.buttons['nobody'].text() == 'Nobody  3'
assert panel.buttons['ticket'].text() == 'With ticket  1'
def choose(*names):
    panel.tree.clearSelection()
    for row, host in enumerate(hosts()):
        if host in names:
            panel.tree.topLevelItem(row).setSelected(True)
# nothing chosen, nothing done
panel.tree.clearSelection()
assert not panel.button_take.isEnabled()
# alerts of several monitors at once
choose('a', 'c')
panel.button_take.click()
wait(lambda: panel.buttons['working'].text() == 'Working on it  2')
assert marks.get_responsible('fake', 'a', 'disk') == getuser()
assert marks.get_stage('other', 'c', 'disk') == 'working'
assert marks.get_stage('fake', 'b', 'cpu') == 'new'
assert panel.buttons['mine'].text() == 'Mine  2'
# the choice stays while new data comes
assert {one.host for one in panel.get_chosen()} == {'a', 'c'}
panel.buttons['nobody'].click()
wait(lambda: hosts() == ['b'])
fill(A)
wait(lambda: hosts() == [])
assert 'No alert' in panel.state.text()
panel.buttons['nobody'].click()
wait(lambda: len(hosts()) == 2)
# the windows for one alert know which one is chosen
choose('a')
panel.button_stage.click()
wait(lambda: dialogs.stage.window.isVisible())
assert 'a' in dialogs.stage.window.label_alerts.text()
dialogs.stage.window.combobox_stage.setCurrentIndex(dialogs.stage.window.combobox_stage.findData('done'))
dialogs.stage.ok()
wait(lambda: panel.buttons['done'].text() == 'Done  1')
# one of somebody else is only taken after a question
marks.set_responsible([('other', 'c', 'disk')], 'somebody')
panel.refresh()
choose('c')
panel.ask = lambda text: False
panel.button_take.click()
assert marks.get_responsible('other', 'c', 'disk') == 'somebody'
panel.ask = lambda text: True
panel.button_take.click()
assert marks.get_responsible('other', 'c', 'disk') == getuser()
panel.window.close()
assert not panel.timer.isActive()
''', tmp_path)


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_incidents_are_groups(tmp_path):
    from test_alert_table import run
    from test_reports_window import SETUP
    run(SETUP + '''
panel = dialogs.shift_panel
members = {('fake', 'a', 'disk'): 'i1', ('fake', 'b', 'cpu'): 'i1'}
panel.get_incidents = lambda: members
fill(A, B)
panel.show_all()
wait(lambda: panel.tree.topLevelItemCount() == 1)
group = panel.tree.topLevelItem(0)
assert group.childCount() == 2 and group.isExpanded() and 'Incident' in group.text(1)
# choosing the incident means all of its alerts
group.setSelected(True)
assert len(panel.get_chosen()) == 2
group.setExpanded(False)
panel.refresh()
assert not panel.tree.topLevelItem(0).isExpanded()
''', tmp_path)
