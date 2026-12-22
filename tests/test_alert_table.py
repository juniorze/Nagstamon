"""
selection, search and comments of the alert table

The GUI boots in a subprocess with a throwaway configuration folder and the offscreen platform.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

BOOT = '''
import sys
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
conf.statusbar_floating = conf.icon_in_systray = conf.fullscreen = False
conf.windowed = True
conf.position_width, conf.position_height = 1200, 500
for name in ('fake', 'other'):
    server = Server()
    server.name, server.type, server.enabled = name, 'Nagios', True
    server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
    conf.servers[name] = server
from Nagstamon.helpers import quit_process
from Nagstamon.objects import GenericHost, GenericService
from Nagstamon.servers.Generic import GenericServer
# no collection, the tests tell what the monitor reports
GenericServer.poll_due = lambda self: False
from Nagstamon.qui import app, dialogs, statuswindow
from Nagstamon.qui.constants import HEADERS
from PyQt6.QtCore import QItemSelectionModel, Qt

vboxes = {vbox.server.name: vbox for vbox in statuswindow.servers_vbox.children()}
table = vboxes['fake'].table
worker, server, model = table.worker, vboxes['fake'].server, table.model()
toparea = statuswindow.toparea


def fill(*alerts, on='fake'):
    """
    let the monitor report these alerts: (host, service, status, status information)
    """
    target = vboxes[on]
    target.server.nagitems_filtered = {'hosts': {}, 'services': {}}
    target.server.hosts = {}
    for host_name, service_name, status, text in alerts:
        host = target.server.hosts.setdefault(host_name, GenericHost())
        host.name, host.server, host.status = host_name, on, 'UP'
        service = GenericService()
        service.name = service.service = service_name
        service.host, service.server, service.status = host_name, on, status
        service.duration, service.last_check, service.attempt = '0d 0h 5m 0s', '12-13-2026 10:00:00', '3/3'
        service.status_information = text
        host.services[service_name] = service
        target.server.nagitems_filtered['services'].setdefault(status, []).append(service)
    target.server.all_ok = not alerts
    target.table.worker.fill_data_array(0, 0)
    app.processEvents()


def wait(condition, message='nothing happened'):
    for _ in range(1000):
        app.processEvents()
        if condition():
            return
        app.thread().msleep(5)
    raise AssertionError(message)


def shown(view=table):
    return [(row[0], row[2]) for row in view.model().data_array]


def selected(view=table):
    return [shown(view)[row] for row in sorted({index.row() for index in view.selectedIndexes()})]


def select(*alerts):
    table.clearSelection()
    for alert in alerts:
        table.selectionModel().select(model.index(shown().index(alert), 0),
                                      QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)

A, B, C, D = (('a', 'disk', 'WARNING', 'a full'), ('b', 'cpu', 'CRITICAL', 'b busy'),
              ('c', 'disk', 'WARNING', 'c full'), ('d', 'mem', 'CRITICAL', 'd swaps'))
statuswindow.show()
'''

END = '''
print('PASSED', flush=True)
quit_process(0)
'''


def run(script, folder):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, PYTHONPATH=root, PYTHONIOENCODING='utf-8')
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    result = subprocess.run([sys.executable, '-c', BOOT + script + END, str(folder)], cwd=root, env=environment,
                            capture_output=True, text=True, encoding='utf-8', timeout=90)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'


pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


def test_selection_and_focus_follow_the_alert(tmp_path):
    run('''
fill(B, C, D)
select(('c', 'disk'), ('d', 'mem'))
table.selectionModel().setCurrentIndex(model.index(shown().index(('c', 'disk')), 0),
                                        QItemSelectionModel.SelectionFlag.NoUpdate)

# a new alert takes the row of the selected one
fill(A, B, C, D)
assert sorted(selected()) == [('c', 'disk'), ('d', 'mem')], selected()
assert shown()[table.currentIndex().row()] == ('c', 'disk')

# sorted the other way round
table.header().setSortIndicator(0, Qt.SortOrder.DescendingOrder)
wait(lambda: shown()[0] == ('d', 'mem'))
assert selected() == [('d', 'mem'), ('c', 'disk')], selected()
assert shown()[table.currentIndex().row()] == ('c', 'disk')

# a recovered alert hands its selection over to nobody
fill(A, B, D)
assert selected() == [('d', 'mem')], selected()
fill(A, B)
assert selected() == [], selected()
fill(A, B, C, D)
assert selected() == [], selected()
''', tmp_path)


def test_alerts_with_the_same_name_do_not_join_the_selection(tmp_path):
    run('''
twins = ('a', 'disk', 'WARNING', 'first'), ('a', 'disk', 'WARNING', 'second')
fill(*twins)
table.setCurrentIndex(model.index(0, 0))
fill(*twins)
assert len(selected()) == 1, selected()
''', tmp_path)


def test_open_menu_keeps_table_and_target(tmp_path):
    run('''
fill(A, B, C)
select(('b', 'cpu'))
targets = []
table.action_acknowledge_triggered_initialize.disconnect()
table.action_acknowledge_triggered_show.disconnect()
table.action_acknowledge_triggered_initialize.connect(lambda server, hosts, services: targets.append((hosts, services)))
menu = table.action_menu
menu.clear()
menu.addAction('Acknowledge').triggered.connect(table.action_acknowledge)
menu.popup(statuswindow.pos())
wait(menu.isVisible)

# data collected just before the menu was opened arrives now, without the selected alert
rows = [row for row in model.data_array if row[0] != 'b']
worker.worker_data_array_filled.emit(rows, {'hosts_flags_column_needed': False, 'services_flags_column_needed': False})
app.processEvents()
assert sorted(shown()) == [('a', 'disk'), ('b', 'cpu'), ('c', 'disk')], shown()

# what is collected while the menu is open does not empty the table afterwards
server.nagitems_filtered['services']['CRITICAL'].clear()
worker.fill_data_array(0, 0)
assert worker.data_array, 'the worker forgot its data'

menu.setActiveAction(menu.actions()[0])
from PyQt6.QtCore import QEvent
from PyQt6.QtGui import QKeyEvent
app.sendEvent(menu, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
wait(lambda: targets)
assert targets == [(['b'], ['cpu'])], targets
wait(lambda: shown() == [('a', 'disk'), ('c', 'disk')], 'the new data was lost')
''', tmp_path)


def test_search_in_all_tables_tells_what_it_hides(tmp_path):
    run('''
def search(text):
    toparea.search.setText(text)
    toparea.search_now()
    app.processEvents()

fill(A, B, ('srv-São', 'Serviço', 'WARNING', 'Memória alta'))
fill(('x', 'disk', 'CRITICAL', 'x full'), on='other')
other = vboxes['other'].table
statusbar_before = server.nagitems_filtered
saved = open(conf.configfile).read() if __import__('os').path.exists(conf.configfile) else None
assert toparea.search_count.text() == '' and toparea.search_count.isHidden()

search('disk')
assert shown() == [('a', 'disk')] and shown(other) == [('x', 'disk')], (shown(), shown(other))
assert toparea.search_count.text() == '2 of 4, 2 hidden', toparea.search_count.text()
assert not toparea.search_count.isHidden()

# every word has to be found, no matter in which column, in upper or lower case or without accents
for text, found in (('DISK warning', [('a', 'disk')]), ('servico memoria', [('srv-São', 'Serviço')]),
                    ('SERVIÇO', [('srv-São', 'Serviço')]), ('  ', None), ('busy', [('b', 'cpu')]), ('nowhere', [])):
    search(text)
    assert found is None and len(shown()) == 3 or sorted(shown()) == found, (text, shown())
assert toparea.search_count.text() == '0 of 4, 4 hidden', toparea.search_count.text()

# the name of the monitor is the origin of an alert
search('other')
assert shown() == [] and shown(other) == [('x', 'disk')]

# new data stays searched, the count follows
search('full')
fill(A, B, C)
assert sorted(shown()) == [('a', 'disk'), ('c', 'disk')]
assert toparea.search_count.text() == '3 of 4, 1 hidden', toparea.search_count.text()

# only displayed alerts may be selected and acted on
select(('a', 'disk'), ('c', 'disk'))
search('c full')
assert selected() == [('c', 'disk')], selected()
table.sort_columns(0, Qt.SortOrder.DescendingOrder)
wait(lambda: worker.sort_order == 1)
assert shown() == [('c', 'disk')]

# neither counters nor saved filters know about the search
assert len([s for state in server.nagitems_filtered['services'].values() for s in state]) == 3
assert saved == (open(conf.configfile).read() if __import__('os').path.exists(conf.configfile) else None)

# stripes follow the displayed rows
search('full')
brushes = [model.data(model.index(row, 0), Qt.ItemDataRole.BackgroundRole).name() for row in range(2)]
assert brushes[0] != brushes[1], brushes

search('')
assert len(shown()) == 3 and toparea.search_count.isHidden()
''', tmp_path)


def test_search_keeps_columns_wide_enough(tmp_path):
    run('''
def widths():
    return [table.columnWidth(column) for column in range(len(HEADERS) - 1)]

def search(text):
    toparea.search.setText(text)
    toparea.search_now()
    app.processEvents()

long = ('a-host-with-a-remarkably-long-name', 'disk', 'WARNING', 'x')
fill(A, B, long)
before = widths()
search('busy')
assert widths() == before, (before, widths())
# collected while the long one is hidden
fill(A, B, long)
assert shown() == [('b', 'cpu')]
search('')
assert widths() == before, (before, widths())
''', tmp_path)


def test_search_by_keyboard(tmp_path):
    run('''
from PyQt6.QtTest import QTest
fill(A, B)
statuswindow.activateWindow()
wait(statuswindow.isActiveWindow)
table.setFocus()
QTest.keyClick(table, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
assert toparea.search.hasFocus()
QTest.keyClicks(toparea.search, 'busy')
# not at every single key
assert len(shown()) == 2, shown()
wait(lambda: shown() == [('b', 'cpu')])
# a refresh takes neither focus nor text away
fill(A, B, C)
statuswindow.update_window()
app.processEvents()
assert toparea.search.hasFocus() and toparea.search.text() == 'busy' and shown() == [('b', 'cpu')]
QTest.keyClick(toparea.search, Qt.Key.Key_Escape)
assert toparea.search.text() == ''
wait(lambda: len(shown()) == 3)
''', tmp_path)


def test_search_stays_fluid_with_5000_alerts(tmp_path):
    run('''
from time import monotonic
fill(*((f'host{number}', 'Disk C:', 'WARNING', f'Espaço crítico {number}') for number in range(5000)))
times = []
for text in ('e', 'es', 'espaco 4', 'espaco 4999', ''):
    start = monotonic()
    toparea.search.setText(text)
    toparea.search_now()
    app.processEvents()
    times.append(round(monotonic() - start, 3))
print(times)
assert toparea.search_count.isHidden()
assert max(times) < 0.5, times
''', tmp_path)


def test_search_in_the_popup_of_the_statusbar(tmp_path):
    run('''
from Nagstamon.qui.globals import statuswindow_properties
conf.windowed, conf.statusbar_floating = False, True
fill(A, B, C, D, ('a-rather-long-host-name', 'x', 'WARNING', 'an even longer status information ' * 4))
statuswindow.show_window()
wait(lambda: statuswindow_properties.is_shown and toparea.isVisible())
app.processEvents()
size = statuswindow.size()

def search(text):
    toparea.search.setText(text)
    toparea.search_now()
    app.processEvents()

for text in ('cpu', 'nowhere'):
    search(text)
    assert statuswindow.size() == size, (text, statuswindow.size(), size)
    # a refresh does not change that
    statuswindow.update_window()
    app.processEvents()
    assert statuswindow.size() == size, (text, statuswindow.size(), size)
assert toparea.search_count.text() == '0 of 5, 5 hidden'
search('')
assert statuswindow.size() == size and len(shown()) == 5

# back to the small statusbar
search('cpu')
statuswindow_properties.is_shown_timestamp = statuswindow_properties.is_hiding_timestamp = 0
statuswindow.hide_window()
app.processEvents()
assert toparea.isHidden() and statuswindow.statusbar.isVisible() and statuswindow.height() < size.height()
# what the search hides is still told when the window comes back
statuswindow.show_window()
app.processEvents()
assert toparea.search_count.isVisible() and toparea.search_count.text() == '1 of 5, 4 hidden'
''', tmp_path)


def test_author_leads_to_the_project(tmp_path):
    run('''
from Nagstamon.config import AppInfo
from Nagstamon.qui.widgets import toparea as module
opened = []
module.webbrowser_open = opened.append
label = toparea.label_author
assert 'by: ' in label.text() and 'José Wilson' in label.text()
assert toparea.hbox.indexOf(label) == toparea.hbox.indexOf(toparea.search) - 1
from PyQt6.QtCore import QPoint
from PyQt6.QtTest import QTest
conf.windowed = True
statuswindow.show_window()
statuswindow.resize(3000, 400)
app.processEvents()
# only the name is a link
for x in (3, label.width() - 10):
    QTest.mouseClick(label, Qt.MouseButton.LeftButton, pos=QPoint(x, label.height() // 2))
assert opened == ['https://github.com/juniorze/Nagstamon'], opened
''', tmp_path)


def test_flashing_does_not_get_faster_with_every_refresh(tmp_path):
    '''
    the open window stops the flashing and a new alert starts it again within milliseconds
    '''
    run('''
from time import monotonic
from Nagstamon.qui.globals import statuswindow_properties

def spend(seconds):
    end = monotonic() + seconds
    while monotonic() < end:
        app.processEvents()
        app.thread().msleep(5)

conf.windowed, conf.icon_in_systray = False, True
# there is no icon which could tell its position
statuswindow_properties.icon_x = statuswindow_properties.icon_y = 300
conf.notification = conf.notification_flashing = conf.notify_if_critical = True
conf.notification_sound = conf.notification_desktop = conf.notification_actions = False
fill(('a', 'disk', 'CRITICAL', 'x'))
statuswindow_properties.is_shown = True
bar, icons = [], []
statuswindow.statusbar.labels_invert.connect(lambda: bar.append(1))
icon = statuswindow.injected_systrayicon
show_icon = icon.setIcon
icon.setIcon = lambda new: (icons.append(new is icon.icons['EMPTY']), show_icon(new))
shown = []
statuswindow.showing.connect(lambda: shown.append(1))
for _ in range(6):
    server.events_history['x'], server.worst_status_diff = True, 'CRITICAL'
    table.refresh()
    spend(0.1)
assert len(shown) == 6 and statuswindow_properties.is_notifying
bar.clear(), icons.clear()
spend(2.2)
# once a second
assert 1 <= len(bar) <= 3 and 1 <= icons.count(True) <= 3, (len(bar), icons)
statuswindow.worker_notification.stop()
spend(0.1)
bar.clear(), icons.clear()
spend(1.2)
assert not bar and not any(icons)

# looking for the mouse is not repeated by every refresh either
looked = []
statuswindow.hide_window_if_not_under_mouse = lambda: looked.append(1)
for _ in range(5):
    statuswindow.periodically_check_window_under_mouse_and_hide()
looked.clear()
spend(1.5)
assert len(looked) == 1, looked
''', tmp_path)
