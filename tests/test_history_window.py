"""
timeline, search and settings of the history in the window
"""

from test_alert_table import pytestmark, run  # noqa: F401

SETUP = '''
import time
from Nagstamon.history import get_history
history = get_history(conf.configdir)
now = time.time()


def collect(*alerts, at, on='fake'):
    fill(*alerts, on=on)
    history.observe(on, vboxes[on].server.hosts, observed=now + at)
    assert history.flush(5)
    vboxes[on].table.worker.fill_data_array(0, 0)
    app.processEvents()

'''


def test_timeline_in_the_details(tmp_path):
    run(SETUP + '''
details = statuswindow.details
collect(A, at=-300)
collect(('a', 'disk', 'CRITICAL', 'a is <b>full</b>'), at=-200)
statuswindow.update_window()
toparea.button_details.click()
select(('a', 'disk'))
wait(lambda: 'WARNING → CRITICAL' in details.timeline.toPlainText())
text = details.timeline.toPlainText()
assert 'First seen as WARNING' in text and 'a is <b>full</b>' in text, text

# what is done in the window is told with author and result
server.set_acknowledge = lambda info: None
worker.acknowledge({'server': server, 'host': 'a', 'service': 'disk', 'author': 'ana', 'comment': 'on it',
                    'acknowledge_all_services': False, 'all_services': []})
def broken(info):
    raise OSError('no network')
server.set_recheck = broken
worker.recheck({'host': 'a', 'service': 'disk'})
details.refresh()
wait(lambda: 'Recheck (failed)' in details.timeline.toPlainText())
assert 'Acknowledge by ana (sent)' in details.timeline.toPlainText()

# the late answer about another alert is ignored
details.show_timeline(('fake', 'b', 'cpu'), [])
assert 'CRITICAL' in details.timeline.toPlainText()

conf.history_enabled = False
details.refresh()
assert 'switched off' in details.timeline.toPlainText()
''', tmp_path)


def test_changed_message_is_marked(tmp_path):
    run(SETUP + '''
from Nagstamon.qui.constants import HEADERS_KEYS_COLUMNS
collect(A, B, at=-300)
row = shown().index(('a', 'disk'))
assert not model.is_updated(row)
collect(('a', 'disk', 'WARNING', 'something new'), B, at=-200)
row = shown().index(('a', 'disk'))
assert model.is_updated(row) and not model.is_updated(shown().index(('b', 'cpu')))
conf.show_tooltips = True
column = HEADERS_KEYS_COLUMNS['status_information']
assert 'Message changed at' in model.data(model.index(row, column), Qt.ItemDataRole.ToolTipRole)
# copied and searched texts stay as the monitor told them
assert model.data(model.index(row, column), Qt.ItemDataRole.DisplayRole) == 'something new'
# pinning keeps the mark
select(('a', 'disk'))
table.action_pin()
wait(lambda: model.is_pinned(shown().index(('a', 'disk'))))
assert model.is_updated(shown().index(('a', 'disk')))
table.grab()
''', tmp_path)


def test_search_dialog(tmp_path):
    run(SETUP + '''
dialog = dialogs.history
window = dialog.window
def found():
    return [window.table_history.item(row, 3).text() for row in range(window.table_history.rowCount())]

for number in range(120):
    history.observe('fake', {}, observed=now - 100000 + 2 * number)
    fill((f'h{number}', 'disk', 'WARNING', 'full'))
    history.observe('fake', server.hosts, observed=now - 100000 + 2 * number + 1)
    # a slow disk must not be overrun
    assert history.flush(5)
collect(A, at=-300)
collect(B, at=-200, on='other')

dialog.show_all()
wait(lambda: len(found()) == 100)
assert found()[:3] == ['b', 'a', 'h119'] and window.button_more.isEnabled(), found()[:3]
window.button_more.click()
wait(lambda: len(found()) == 122)
assert not window.button_more.isEnabled() and len(set(found())) == 122

# the first one is selected
assert window.table_history.item(0, 1).text() == 'still there'
wait(lambda: 'First seen as CRITICAL' in window.text_timeline.toPlainText())
window.table_history.selectRow(2)
wait(lambda: 'Recovered' in window.text_timeline.toPlainText())

window.lineedit_search.setText('h11')
wait(lambda: len(found()) == 11)
window.combobox_period.setCurrentIndex(0)
# gone within this time, although it came before
wait(lambda: found() == ['h119'])
window.lineedit_search.setText('')
wait(lambda: found() == ['b', 'a', 'h119'])
window.combobox_monitor.setCurrentIndex(window.combobox_monitor.findData('fake'))
wait(lambda: found() == ['a', 'h119'])
window.close()

# from the menu of an alert
collect(A, at=-100)
select(('a', 'disk'))
assert 'history' in [key for key, _, _ in table.get_actions([('a', 'disk')])]
table.action_history()
wait(lambda: found() == ['a'])
assert window.isVisible() and window.lineedit_search.text() == 'a disk'
window.close()

# B-061 metrics of the alert: a monitor without series says so, nothing is drawn
assert 'metrics' in [key for key, _, _ in table.get_actions([('a', 'disk')])]
select(('a', 'disk'))
table.action_metrics()
metrics = table.metric_windows[-1]
wait(lambda: 'keeps no metric series' in metrics.text.text())
assert metrics.charts.count() == 0 and metrics.hours.isEnabled()
metrics.show_answer({'source': 'fake', 'hours': 6, 'note': '', 'series': [
    {'name': 'load', 'unit': '%', 'points': [(0, 1.0), (60, 2.0)], 'gaps': [], 'cut': False, 'note': ''},
    {'name': 'bytes', 'unit': 'B', 'points': [(0, 5.0)], 'gaps': [], 'cut': False, 'note': ''}]})
assert metrics.charts.count() == 2 and 'load (%)' in metrics.text.text()
metrics.window.close()

# B-072 the ticket window opens without a setup and can not write anything then
table.action_tickets()
jira = table.ticket_windows[-1]
assert 'No ticket system is set up' in jira.result.text() and not jira.create_button.isEnabled()
assert 'Linked: nothing yet' == jira.linked.text() and jira.title.text().endswith('disk on a')
jira.window.close()
''', tmp_path)


def test_settings(tmp_path):
    run(SETUP + '''
from pathlib import Path
from Nagstamon.qui.dialogs import settings_integrations as module
settings = dialogs.settings.integrations
collect(A, at=-300)
settings.initialize_display()
assert settings.history_enabled.isChecked() and settings.history_days.value() == 90
assert not settings.notify_message_change.isChecked() and 'MB' in settings.history_state.text()

class Box:
    StandardButton = module.QMessageBox.StandardButton
    told, answer = [], StandardButton.No
    question = classmethod(lambda cls, *args: cls.told.append(args[1]) or cls.answer)
    warning = information = classmethod(lambda cls, *args: cls.told.append(args[2]))
copy = str(Path(conf.configdir) / 'copy.sqlite3')
class Files:
    getSaveFileName = getOpenFileName = staticmethod(lambda *args: (copy, ''))
module.QMessageBox, module.QFileDialog = Box, Files

settings.history_backup.click()
assert Path(copy).exists() and Box.told == ['The copy has been saved.'], Box.told
settings.history_clear.click()
assert len(history.search()[0]) == 1
Box.answer = Box.StandardButton.Yes
settings.history_clear.click()
assert history.search()[0] == []
settings.history_restore.click()
assert len(history.search()[0]) == 1
Path(copy).write_bytes(b'nonsense' * 100)
settings.history_restore.click()
assert 'did not work' in Box.told[-1] and len(history.search()[0]) == 1

settings.history_enabled.setChecked(False)
assert not settings.notify_message_change.isEnabled()
settings.history_days.setValue(30)
settings.history_megabytes.setValue(50)
settings.ok()
assert (conf.history_enabled, conf.history_days, conf.history_megabytes) == (False, 30, 50)
''', tmp_path)
