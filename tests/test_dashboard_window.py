"""
the dashboard window: active alerts, numbers of the history and the map of hours
"""

import os

import pytest

from test_alert_table import run
from test_reports_window import SETUP

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

OPEN = SETUP + '''
import datetime
dashboard = dialogs.dashboard
window = dashboard.window
def listed():
    return [tuple(window.table_alerts.item(row, column).text() for column in range(5))
            for row in range(window.table_alerts.rowCount())]
def button(kind, value):
    return dashboard.buttons[kind, value]
def sources():
    return {window.table_monitors.item(row, 0).text(): [window.table_monitors.item(row, column).text()
                                                        for column in range(1, 4)]
            for row in range(window.table_monitors.rowCount())}
server.last_success = datetime.datetime.now()
'''


def test_active_alerts(tmp_path):
    run(OPEN + '''
fill(A, B, ('<b>x</b>', 'mem', 'CRITICAL', 'x'))
from Nagstamon.qui import menu
menu.action_dashboard.trigger()
wait(lambda: window.isVisible() and len(listed()) == 3)
# the other windows stay usable, and a visible dashboard does not count as a dialog which blocks the popup
assert not window.isModal() and not dialogs.get_shown_dialogs()
assert button('status', 'CRITICAL').text() == 'CRITICAL  2' and button('priority', 2).text() == 'P2  2'
assert button('priority', 1).text() == 'P1  0'
button('status', 'CRITICAL').click()
assert {row[2] for row in listed()} == {'<b>x</b>', 'b'}
# a monitor without any valid data has no number
assert sources()['fake'][1] == '3' and sources()['other'][1] == '?' and 'other' in window.label_now.text()

# new data comes by itself, also if the search of the main window hides it, and the choice stays
model.set_search(('nothing',))
fill(A, B)
wait(lambda: len(listed()) == 1)
assert button('status', 'CRITICAL').isChecked() and listed()[0][2] == 'b'
fill(A)
wait(lambda: listed() == [])
assert button('status', 'CRITICAL').text() == 'CRITICAL  0'
button('status', 'CRITICAL').click()
wait(lambda: len(listed()) == 1)

# another monitor
fill(C, on='other')
wait(lambda: len(listed()) == 2)
window.combobox_monitor.setCurrentIndex(window.combobox_monitor.findData('other'))
wait(lambda: [row[2] for row in listed()] == ['c'])

# the events of an alert, above the dashboard
window.table_alerts.cellClicked.emit(0, 2)
wait(lambda: dialogs.history.window.isVisible())
assert dialogs.history.window.lineedit_search.text() == 'c disk'
assert dialogs.history.window.windowHandle().transientParent() == window.windowHandle()
dialogs.history.window.close()

# nothing is done for a closed window
window.close()
before = listed()
fill(D, on='other')
for _ in range(60):
    app.processEvents()
    app.thread().msleep(5)
assert listed() == before and not dashboard.timer_history.isActive()
''', tmp_path)


def test_adjusted_priority(tmp_path):
    run(OPEN + '''
from Nagstamon.alert_marks import get_marks
fill(A, B)
# what the collection leaves at an acknowledged alert and at a host in downtime
server.hosts['a'].services['disk'].service_flags = 'A'
server.hosts['b'].services['cpu'].host_flags = 'D'
worker.fill_data_array(0, 0)
app.processEvents()
dashboard.show_all()
wait(lambda: len(listed()) == 2)
assert sources()['fake'][:2] == ['2', '0']
get_marks(conf.configdir).set_priority([('fake', 'a', 'disk')], 1, 'closing')
dialogs.priority.changed.emit()
wait(lambda: button('priority', 1).text() == 'P1  1')
assert listed()[0][0] == 'P1' and listed()[0][2] == 'a'
''', tmp_path)


def test_history_and_map(tmp_path):
    run(OPEN + '''
collect(at=-7200)
collect(A, at=-7140)
collect(at=-7080)
collect(A, at=-7020)
dashboard.show_all()
wait(lambda: dashboard.overview)
numbers = {name: label.text() for name, label in dashboard.numbers.items()}
assert numbers['New'] == '2' and numbers['Open at the end'] == '1'
assert 'Observed' in window.label_history.text()
heat = window.table_heatmap
cells = lambda: [heat.item(day, hour).text() for day in range(7) for hour in range(24)]
assert sum(int(text.rstrip('*')) for text in cells() if text.rstrip('*').isdigit()) == 2
# most of the week nobody observed anything, which is not the same as no alert
assert cells().count('-') > 100
marked = next(heat.item(day, hour) for day in range(7) for hour in range(24) if heat.item(day, hour).text() == '-')
assert 'not observed' in marked.toolTip()
window.combobox_metric.setCurrentIndex(1)
assert not any(text.rstrip('*').isdigit() and int(text.rstrip('*')) for text in cells())
window.combobox_metric.setCurrentIndex(0)
window.combobox_zone.setCurrentIndex(1)
assert sum(int(text.rstrip('*')) for text in cells() if text.rstrip('*').isdigit()) == 2
assert window.table_ranking.item(0, 2).text() == 'a'
window.grab()

# the history may be switched off, the active alerts stay
conf.history_enabled = False
window.button_refresh.click()
wait(lambda: dashboard.overview)
assert 'switched off' in window.label_history.text()

# a broken history is told
import sqlite3
def fail(*_):
    raise sqlite3.OperationalError('disk I/O error')
history.coverage = fail
window.button_refresh.click()
wait(lambda: 'not available' in window.label_history.text())
assert dashboard.numbers['New'].text() == '-' and cells().count('') == 168
''', tmp_path)
