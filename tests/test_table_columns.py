"""
sorting, order and visibility of the alert table columns

The GUI boots in a subprocess with a throwaway configuration folder and the offscreen platform.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from Nagstamon.table_columns import COLUMNS, load_columns, save_columns

# comments need extra requests and the others rules of the user, so they have to be asked for
DEFAULT = [(key, key not in ('comment', 'priority', 'sla', 'stage', 'responsible', 'customer', 'system', 'tags'))
           for key in COLUMNS]


def test_default_and_round_trip():
    assert load_columns('') == DEFAULT
    # a configuration made before there were comments stays as it was
    assert ('comment', False) in load_columns('status,-attempt,host')
    # new columns come where they belong
    assert load_columns('status,host')[:3] == [('status', True), ('priority', False), ('sla', False)]
    columns = load_columns('status,-attempt,host')
    assert [key for key, _ in columns if key in ('status', 'attempt', 'host')] == ['status', 'attempt', 'host']
    assert {key for key, _ in columns} == set(COLUMNS)
    assert load_columns(save_columns(columns)) == columns


def test_broken_values_stay_usable():
    assert load_columns('nonsense,host,host,-host')[0] == ('host', True)
    assert len(load_columns('nonsense,host,host')) == len(COLUMNS)
    # never hide everything
    assert load_columns(','.join(f'-{key}' for key in COLUMNS)) == DEFAULT


SCRIPT = '''
import os, sys
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
conf.statusbar_floating = conf.icon_in_systray = conf.fullscreen = False
conf.windowed = True
conf.position_width, conf.position_height = 1100, 400
server = Server()
server.name, server.type, server.enabled = 'fake', 'Nagios', True
server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
conf.servers['fake'] = server
from Nagstamon.objects import GenericHost, GenericService
from Nagstamon.qui import app, dialogs, statuswindow
from Nagstamon.qui.constants import DUMMY_COLUMN
from Nagstamon.qui.globals import clipboard
from Nagstamon.qui.qt import Qt

vbox = statuswindow.servers_vbox.children()[0]
table, worker, server = vbox.table, vbox.table.worker, vbox.server
server.get_status = lambda *args: None
server.thread_counter = -10000
for host_name, status, duration in (('a', 'WARNING', '0d 0h 5m 0s'), ('b', 'CRITICAL', '2d 0h 0m 0s'),
                                    ('c', 'WARNING', '1d 0h 0m 0s'), ('d', 'CRITICAL', '0d 0h 1m 0s'),
                                    ('e', 'CRITICAL', '0d 3h 0m 0s')):
    host = GenericHost()
    host.name, host.server, host.status = host_name, 'fake', 'UP'
    service = GenericService()
    service.name = service.service = 'disk'
    service.host, service.server, service.status = host_name, 'fake', status
    service.duration, service.last_check, service.attempt = duration, '12-13-2026 10:00:00', '3/3'
    service.status_information, service.acknowledged = 'info of ' + host_name, host_name == 'b'
    host.services['disk'] = service
    server.hosts[host_name] = host
    server.nagitems_filtered['services'].setdefault(status, []).append(service)
server.all_ok = False

def expect(order):
    # sorting happens in the worker thread
    for _ in range(2000):
        app.processEvents()
        rows = ''.join(row[0] for row in table.model().data_array)
        if rows == order:
            return
        app.thread().msleep(5)
    raise AssertionError(f'{rows} instead of {order}')

def shown():
    header = table.header()
    logical = [header.logicalIndex(i) for i in range(header.count())]
    return [c for c in logical if not header.isSectionHidden(c) and c != DUMMY_COLUMN]

statuswindow.show()
worker.fill_data_array(worker.sort_column, worker.sort_order)

# default: worst first, newest first among equals, no click needed
expect('debac')
assert table.header().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
assert shown() == [0, 2, 3, 4, 5, 6, 7, 8, 9] or shown() == [0, 2, 4, 5, 6, 7, 8, 9], shown()

# clicked sorting still works and remembers the column before
table.header().setSortIndicator(0, Qt.SortOrder.DescendingOrder)
expect('edcba')
table.header().setSortIndicator(4, Qt.SortOrder.DescendingOrder)
expect('edbca')

# through the settings dialog, without restart
integrations = dialogs.settings.integrations
# unset in a fresh profile - a changed screen counts as changed display mode, which recreates all tables
conf.fullscreen_display = dialogs.settings.window.input_combobox_fullscreen_display.currentText()
dialogs.settings.show()
items = integrations.columns
items.setCurrentRow(2)
integrations.move_column(-1)
integrations.move_column(-1)
for row in range(items.count()):
    if items.item(row).text() in ('Host', 'Last Check', 'Attempt', 'Occurrences', 'Status Information'):
        items.item(row).setCheckState(Qt.CheckState.Unchecked)
integrations.secondary_sort_order.setCurrentIndex(integrations.secondary_sort_order.findData('descending'))
dialogs.settings.ok()
expect('bedca')
assert [c for c in shown() if c != 3] == [4, 2, 6], shown()
assert table.first_column == 4

# a refresh must not bring hidden columns back
worker.fill_data_array(worker.sort_column, worker.sort_order)
expect('bedca')
assert [c for c in shown() if c != 3] == [4, 2, 6], shown()

# copying is complete although most columns are hidden
table.selectRow = lambda row: table.setCurrentIndex(table.model().index(row, 4))
table.selectRow(0)
table.action_clipboard_action_all()
text = clipboard.text()
for expected in ('Host: b', 'Service: disk', 'Status: CRITICAL', 'Last check: 12-13-2026 10:00:00',
                 'Duration: 2d 0h 0m 0s', 'Attempt: 3/3', 'Occurrences: ', 'Status information: info of b'):
    assert expected in text, text

# saved for the next start
saved = open(conf.configfile).read()
assert 'table_columns = status,-host,service' in saved, saved
assert 'secondary_sort_order = descending' in saved
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_table_follows_settings_and_copies_hidden_columns(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, PYTHONPATH=root)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    result = subprocess.run([sys.executable, '-c', SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=90)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
