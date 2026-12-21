"""
reports, columns for priority and SLA and their settings in the window
"""

import os

import pytest

from test_alert_table import run

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

SETUP = '''
import time
from Nagstamon.history import get_history
from Nagstamon.qui.constants import PRIORITY_COLUMN, ROW_REASON, SLA_COLUMN
history = get_history(conf.configdir)
now = time.time()
def collect(*alerts, at=0):
    if alerts:
        fill(*alerts)
    history.observe('fake', server.hosts if alerts else {}, observed=now + at)
    # a slow disk must not be overrun
    assert history.flush(5)
    if alerts:
        worker.fill_data_array(0, 0)
        app.processEvents()
def cells(column):
    return {row[0]: row[column] for row in model.data_array}
'''


def test_columns_are_off_until_wanted(tmp_path):
    run(SETUP + '''
collect(A, B)
assert set(cells(PRIORITY_COLUMN).values()) == set(cells(SLA_COLUMN).values()) == {''}
assert table.isColumnHidden(PRIORITY_COLUMN) and table.isColumnHidden(SLA_COLUMN)
assert 'priority' not in [key for key, _, _ in table.get_actions([('a', 'disk')])]
''', tmp_path)


def test_priority_and_sla_columns(tmp_path):
    run(SETUP + '''
import json
from Nagstamon.priority import save_rules
from Nagstamon.sla import save_targets
from Nagstamon.table_columns import load_columns, save_columns
conf.table_columns = save_columns([(key, True) for key, _ in load_columns('')])
conf.priority_rules = save_rules([{'monitor': 'fake', 'host': '^a$', 'service': '', 'impact': 'high'},
                                  {'monitor': '', 'host': '^b$', 'service': '', 'impact': 'low'}])
conf.sla_targets = save_targets({2: {'acknowledge': 900, 'resolve': 0, 'service_hours': False},
                                 3: {'acknowledge': 0, 'resolve': 36000, 'service_hours': False}})
collect(at=-330)
collect(A, B, at=-300)
assert cells(PRIORITY_COLUMN) == {'a': 'P2', 'b': 'P3'}
assert cells(SLA_COLUMN)['a'] in ('Ack in 5m', 'Ack in 4m') and cells(SLA_COLUMN)['b'].startswith('Solve in 9h')
# the monitor tells that they began 5 minutes before they were seen - the warning comes first, whatever the texts look like
table.header().setSortIndicator(SLA_COLUMN, Qt.SortOrder.AscendingOrder)
wait(lambda: shown()[0] == ('a', 'disk'))
table.header().setSortIndicator(SLA_COLUMN, Qt.SortOrder.DescendingOrder)
wait(lambda: shown()[0] == ('b', 'cpu'))
table.header().setSortIndicator(PRIORITY_COLUMN, Qt.SortOrder.AscendingOrder)
wait(lambda: shown()[0] == ('a', 'disk'))
row = shown().index(('a', 'disk'))
tip = model.data(model.index(row, PRIORITY_COLUMN), Qt.ItemDataRole.ToolTipRole) if conf.show_tooltips else 'rule 1'
assert 'rule 1' in tip, tip
# the status stays what the monitor said
assert model.data(model.index(row, 4), Qt.ItemDataRole.DisplayRole) == 'WARNING'

select(('b', 'cpu'))
assert 'priority' in [key for key, _, _ in table.get_actions([('b', 'cpu')])]
table.action_priority()
dialog = dialogs.priority
from PyQt6.QtWidgets import QDialogButtonBox
ok = dialog.window.button_box.button(QDialogButtonBox.StandardButton.Ok)
assert 'rule 2' in dialog.window.label_now.text() and ok.isEnabled()
dialog.window.combobox_priority.setCurrentIndex(1)
assert not ok.isEnabled()
dialog.window.lineedit_reason.setText('customer <b>waits</b>')
assert ok.isEnabled()
ok.click()
wait(lambda: cells(PRIORITY_COLUMN)['b'] == 'P1*')
reason = {row[0]: row[ROW_REASON] for row in model.data_array}['b']
assert 'customer <b>waits</b>' in reason and 'rule 2' in reason
statuswindow.update_window()
toparea.button_details.click()
select(('b', 'cpu'))
wait(lambda: 'customer' in statuswindow.details.values['Priority'].text())
select(('a', 'disk'))
wait(lambda: 'Ack in' in statuswindow.details.values['Priority'].text())
select(('b', 'cpu'))
wait(lambda: 'P1: customer' in statuswindow.details.timeline.toPlainText())
# pins keep it
table.action_pin()
wait(lambda: model.is_pinned(shown().index(('b', 'cpu'))))
assert cells(PRIORITY_COLUMN)['b'] == 'P1*'
table.grab()

# without history there is no SLA, and the reason tells it
conf.history_enabled = False
worker.fill_data_array(0, 0)
app.processEvents()
assert cells(SLA_COLUMN)['a'] == '' and 'switched off' in {row[0]: row[ROW_REASON] for row in model.data_array}['a']
''', tmp_path)


def test_reports_dialog(tmp_path):
    run(SETUP + '''
import json
from pathlib import Path
from Nagstamon.qui.dialogs import reports as module
hostile = ('=x<b>', 'disk', 'CRITICAL', 'full')
collect(at=-7200)
for number in range(3):
    collect(hostile, at=-7000 + 120 * number)
    collect(at=-6940 + 120 * number)
dialog = dialogs.reports
window = dialog.window
dialog.show_all()
text = window.text_report.toPlainText
wait(lambda: 'Shift report' in text() and 'Open at the beginning' in text())
assert window.button_export.isEnabled() and not window.datetime_from.isEnabled()
for index, words in enumerate(('Shift report', 'Occurrences in total: 3', 'Median time', 'Unavailable')):
    window.combobox_kind.setCurrentIndex(index)
    wait(lambda: words in text(), words)
    # response times are about priorities, the others name the alert
    assert 'Observed' in text() and ('=x<b>' in text()) == (index != 2), text()

window.combobox_kind.setCurrentIndex(1)
wait(lambda: 'Occurrences in total: 3' in text())
# free period
window.combobox_period.setCurrentIndex(window.combobox_period.count() - 1)
assert window.datetime_from.isEnabled()
from PyQt6.QtCore import QDateTime, QUrl
window.datetime_from.setDateTime(QDateTime.fromSecsSinceEpoch(int(now) - 6900))
wait(lambda: 'Occurrences in total: 2' in text())
window.datetime_from.setDateTime(QDateTime.fromSecsSinceEpoch(int(now) + 6900))
wait(lambda: 'later' in window.label_state.text())
assert not window.button_export.isEnabled() and not window.button_copy.isEnabled()
window.combobox_period.setCurrentIndex(0)
wait(lambda: 'Occurrences in total: 3' in text())

# files
class Box:
    StandardButton = module.QMessageBox.StandardButton
    told = []
    warning = classmethod(lambda cls, *args: cls.told.append(args[2]))
    question = classmethod(lambda cls, *args: cls.StandardButton.No)
class Files:
    answer = None
    getSaveFileName = classmethod(lambda cls, *args: cls.answer)
module.QMessageBox, module.QFileDialog = Box, Files
folder = Path(conf.configdir)
Files.answer = str(folder / 'one.csv'), 'CSV (*.csv)'
window.button_export.click()
assert "'=x<b>" in (folder / 'one.csv').read_text(encoding='utf-8-sig')
Files.answer = str(folder / 'two'), 'JSON (*.json)'
window.button_export.click()
assert json.loads((folder / 'two.json').read_text(encoding='utf-8'))['title'] == 'Recurrence'
Files.answer = str(folder / 'three.pdf'), 'PDF (*.pdf)'
window.button_export.click()
data = (folder / 'three.pdf').read_bytes()
assert data.startswith(b'%PDF') and data.rstrip().endswith(b'%%EOF'), data[:20]
assert not Box.told
Files.answer = str(folder / 'missing' / 'four.csv'), 'CSV (*.csv)'
window.button_export.click()
assert 'could not be exported' in Box.told[0]
# an ending of its own may hit an existing file
(folder / 'two.json').write_text('mine')
Files.answer = str(folder / 'two'), 'JSON (*.json)'
window.button_export.click()
assert (folder / 'two.json').read_text() == 'mine'

# copy beside export: the whole report, as a table and as text separated by tabs
from Nagstamon.qui.globals import clipboard
assert window.button_copy.isEnabled()
window.button_copy.click()
copied = clipboard.mimeData()
assert copied.text().startswith('Recurrence') and '\t' in copied.text() and '<table' in copied.html()
assert 'copied' in window.label_state.text()

# from the ranking to the events
assert 'alert:0:0' in window.text_report.toHtml()
dialog.show_alert(QUrl('alert:0:0'))
history_window = dialogs.history.window
wait(lambda: history_window.isVisible() and history_window.table_history.rowCount() == 3)
history_window.close()
window.close()
''', tmp_path)


def test_settings(tmp_path):
    run(SETUP + '''
from Nagstamon.priority import load_rules
from Nagstamon.qui.dialogs import settings_integrations as module
from Nagstamon.sla import load_calendar, load_targets
settings = dialogs.settings.integrations
tab = settings.priority
settings.initialize_display()
assert tab.rules.rowCount() == 0 and [box.isChecked() for box in tab.days] == [True] * 5 + [False] * 2
class Box:
    told = []
    warning = classmethod(lambda cls, *args: cls.told.append(args[2]))
module.QMessageBox = Box
tab.add.click()
tab.rules.item(0, 1).setText('(')
assert not settings.validate() and 'Rule 1' in Box.told[-1]
assert dialogs.settings.window.tabs.currentWidget() is tab
tab.rules.item(0, 1).setText('erp')
tab.rules.cellWidget(0, 3).setCurrentIndex(0)
tab.add.click()
tab.rules.item(1, 2).setText('disk')
tab.up.click()
tab.targets[1][0].setValue(15)
tab.targets[2][2].setCurrentIndex(1)
tab.holidays.setText('25.12.2026')
assert not settings.validate() and '25.12.2026' in Box.told[-1]
tab.holidays.setText('2026-12-25')
for box in tab.days:
    box.setChecked(False)
assert not settings.validate() and 'service day' in Box.told[-1]
tab.days[5].setChecked(True)
assert settings.validate()
settings.ok()
assert [(rule['host'], rule['service'], rule['impact']) for rule in load_rules(conf.priority_rules)] == \\
    [('', 'disk', 'medium'), ('erp', '', 'high')]
assert load_targets(conf.sla_targets)[1] == {'acknowledge': 900, 'resolve': 0, 'service_hours': False}
assert load_calendar(conf.sla_calendar).days == {5}
# survives the file
conf.save_config()
from Nagstamon.config import Config
again = Config()
assert (again.priority_rules, again.sla_targets, again.sla_calendar) == \\
    (conf.priority_rules, conf.sla_targets, conf.sla_calendar)
tab.remove.click()
settings.initialize_display()
assert tab.rules.rowCount() == 2
''', tmp_path)
