"""
snoozed alerts in collections, counters, notifications and the window
"""

import os
import time

import pytest

from Nagstamon.alert_marks import get_marks
from Nagstamon.config import conf
from Nagstamon.objects import GenericHost, GenericService, Result
from test_alert_table import run
from test_source_state import make_server


@pytest.fixture(autouse=True)
def profile(monkeypatch, tmp_path):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield
    conf.servers.pop('fake', None)


def poll(server, alerts, failure=None):
    """
    displayed alerts after the monitor told {(host, service): status}
    """
    def collect():
        if failure:
            return Result(error=failure, status_code=500)
        server.new_hosts = {}
        for (host_name, service_name), status in alerts.items():
            host = server.new_hosts.setdefault(host_name, GenericHost())
            host.name, host.server = host_name, server.name
            host.status = host.status or 'UP'
            item = host
            if service_name:
                item = host.services[service_name] = GenericService()
                item.name, item.host, item.server = service_name, host_name, server.name
            item.status, item.status_type = status, 'hard'
        return Result()
    server._get_status, server.init_http = collect, lambda: None
    server.get_status()
    found = server.nagitems_filtered
    return sorted((item.name if item.is_host() else item.host, '' if item.is_host() else item.name)
                  for category in found.values() for state in category.values() for item in state)


def test_hidden_not_counted_not_notified(tmp_path):
    server = make_server()
    alerts = {('a', 'disk'): 'WARNING', ('a', 'cpu'): 'WARNING', ('h', ''): 'DOWN'}
    assert len(poll(server, alerts)) == 3
    marks = get_marks(str(tmp_path))
    marks.snooze([(server.name, 'a', 'disk', 'WARNING'), (server.name, 'h', '', 'DOWN')], 3600, '')
    assert poll(server, alerts) == [('a', 'cpu')]
    assert (server.warning, server.down, server.worst_status_current) == (1, 0, 'WARNING')
    assert not any('disk' in event for event in server.events_current)

    # worse: shown, counted and notified again
    alerts['a', 'disk'] = 'CRITICAL'
    assert ('a', 'disk') in poll(server, alerts)
    assert server.critical == 1 and server.worst_status_diff == 'CRITICAL'
    assert [entry['host'] for entry in marks.snoozed()] == ['h']

    # expired: the same
    marks.clock = lambda: time.time() + 3601
    assert ('h', '') in poll(server, alerts)
    assert server.worst_status_diff == 'DOWN' and marks.snoozed() == []


def test_failed_collection_is_no_recovery(tmp_path):
    server = make_server()
    poll(server, {('a', 'disk'): 'WARNING'})
    marks = get_marks(str(tmp_path))
    marks.snooze([(server.name, 'a', 'disk', 'WARNING')], 3600, '')
    poll(server, {}, failure='broken')
    assert len(marks.snoozed()) == 1
    assert poll(server, {}) == [] and marks.snoozed() == []
    # a new problem with the same name
    assert poll(server, {('a', 'disk'): 'WARNING'}) == [('a', 'disk')]


gui = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


@gui
def test_dialogs_and_indicator(tmp_path):
    run('''
from Nagstamon.alert_marks import get_marks
marks = get_marks(conf.configdir)
asked = []
server.request_poll = lambda: asked.append(True)
fill(A, B, C)
statuswindow.update_window()
app.processEvents()
assert toparea.button_snoozed.isHidden()

select(('a', 'disk'), ('b', 'cpu'))
table.action_snooze()
dialog = dialogs.snooze
assert dialog.window.isVisible()
assert 'a: disk' in dialog.window.label_alerts.text() and 'b: cpu' in dialog.window.label_alerts.text()
# one is critical
assert dialog.window.label_warning.isVisible() and 'critical' in dialog.window.label_warning.text()
dialog.window.spinbox_value.setValue(2)
dialog.window.combobox_unit.setCurrentIndex(dialog.window.combobox_unit.findData('hours'))
dialog.window.lineedit_reason.setText('known <b>problem</b>')
dialog.ok()
assert asked == [True]
entries = marks.snoozed()
assert {(entry['host'], entry['status']) for entry in entries} == {('a', 'WARNING'), ('b', 'CRITICAL')}
assert all(entry['until'] - entry['created'] == 7200 for entry in entries)
fill(C)
app.processEvents()
assert toparea.button_snoozed.isVisible() and toparea.button_snoozed.text() == '2 snoozed'

# everything else is fine, which must not look like all is fine
fill()
statuswindow.update_window()
app.processEvents()
assert '2 alerts snoozed' in statuswindow.label_all_ok.text()
import datetime
for vbox in vboxes.values():
    vbox.server.last_success = datetime.datetime.now()
statuswindow.statusbar.summarize_states()
assert '2 snoozed' in statuswindow.statusbar.color_labels['OK'].text()

toparea.button_snoozed.click()
listing = dialogs.snoozed.window
assert listing.isVisible() and listing.table_snoozed.rowCount() == 2
texts = [listing.table_snoozed.item(0, column).text() for column in range(5)]
assert texts[0] == 'fake' and texts[4] == 'known <b>problem</b>', texts
listing.table_snoozed.selectRow([listing.table_snoozed.item(row, 1).text() for row in (0, 1)].index('b: cpu'))
listing.button_wake.click()
assert [entry['host'] for entry in marks.snoozed()] == ['a'] and len(asked) == 2
assert listing.table_snoozed.rowCount() == 1 and toparea.button_snoozed.text() == '1 snoozed'
listing.table_snoozed.selectAll()
listing.button_wake.click()
assert toparea.button_snoozed.isHidden() and statuswindow.label_all_ok.text() == 'OK'
listing.close()

# only an ordinary alert
fill(A)
select(('a', 'disk'))
table.action_snooze()
assert dialog.window.label_warning.isHidden()
dialog.cancel()
assert marks.snoozed() == []
''', tmp_path)


@gui
def test_popup_still_opens_if_everything_is_snoozed(tmp_path):
    run('''
from Nagstamon.alert_marks import get_marks
from Nagstamon.qui.globals import statuswindow_properties
import datetime
conf.windowed, conf.statusbar_floating = False, True
statuswindow_properties.is_shown = False
for vbox in vboxes.values():
    vbox.server.last_success = datetime.datetime.now()
fill()
fill(on='other')
statuswindow.show_window()
app.processEvents()
assert not statuswindow_properties.is_shown

get_marks(conf.configdir).snooze([('fake', 'a', 'disk', 'WARNING')], 3600, '')
fill()
statuswindow.show_window()
app.processEvents()
assert statuswindow_properties.is_shown and toparea.button_snoozed.isVisible()
''', tmp_path)
