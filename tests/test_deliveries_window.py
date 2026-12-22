"""
sent notifications, webhook and reminders in the settings, the responsible and the shift handover in the window
"""

import os

import pytest

from test_alert_table import run
from test_reports_window import SETUP

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

BOX = '''
class Box:
    StandardButton = module.QMessageBox.StandardButton
    told = []
    warning = information = classmethod(lambda cls, *args: cls.told.append(args[2]))
module.QMessageBox = Box
'''


def test_deliveries_are_listed_and_sent_again(tmp_path):
    run(SETUP + '''
from Nagstamon.deliveries import DeliveryError, get_deliveries
from Nagstamon.qui import menu
queue = get_deliveries(conf.configdir)
class Sender:
    edits, single, error = False, True, DeliveryError('HTTP 400', permanent=True)
    fit = staticmethod(lambda entries, previous: len(entries))
    def send(self, *args):
        if self.error:
            raise self.error
sender = Sender()
dialog = dialogs.deliveries
window = dialog.window
menu.action_deliveries.trigger()
wait(lambda: 'Nothing was sent' in window.label_state.text())
queue.add('webhook', 'example.test 1234', [{'id': name, 'summary': f'<b>{name}</b>', 'urgent': False, 'payload': {}}
                                           for name in 'ab'])
queue.start('webhook', sender)
wait(lambda: 'failed' in window.label_state.text() and window.table_deliveries.rowCount() == 2)
assert [window.table_deliveries.item(0, column).text() for column in (1, 2, 3, 4, 6)] == \\
    ['webhook', 'example.test 1234', '<b>b</b>', 'failed', 'HTTP 400']
assert not window.button_retry.isEnabled()
window.table_deliveries.selectAll()
dialog.refresh()
app.processEvents()
assert len(dialog.get_selected()) == 2
sender.error = None
window.button_retry.click()
wait(lambda: '2 sent' in window.label_state.text())
window.checkbox_problems.setChecked(True)
assert window.table_deliveries.rowCount() == 0
window.close()
assert not dialog.timer.isActive()
''', tmp_path)


def test_settings(tmp_path):
    run(SETUP + '''
from Nagstamon.qui.dialogs import settings_integrations as module
''' + BOX + '''
from Nagstamon.notifier import load_reminders
from Nagstamon.config import Config
integrations = dialogs.settings.integrations
integrations.initialize()
assert not integrations.webhook_enabled.isChecked() and integrations.delivery_minutes.value() == 60
assert integrations.group_seconds.text() == 'off'
integrations.webhook_enabled.setChecked(True)
integrations.webhook_url.setText('http://example.test/x')
assert not integrations.validate() and 'https' in Box.told[-1]
integrations.webhook_test.click()
assert 'https' in Box.told[-1]
integrations.webhook_url.setText(' https://example.test/x?sig=geheim ')
integrations.webhook_secret.setText('12345')
integrations.group_seconds.setValue(30)
integrations.reminders[1][0].setValue(15)
assert integrations.validate()
integrations.ok()
assert conf.webhook_enabled is True and conf.webhook_url == 'https://example.test/x?sig=geheim'
assert load_reminders(conf.reminder_rules) == {1: {'minutes': 15, 'times': 3}} and conf.notify_group_seconds == 30
# neither the address nor the secret can be read in the file
conf.use_system_keyring = False
conf.save_config()
text = open(conf.configfile, encoding='utf-8').read()
assert 'geheim' not in text and '12345' not in text
integrations.reminders[1][0].setValue(0)
integrations.webhook_enabled.setChecked(False)
integrations.initialize()
assert integrations.reminders[1][0].value() == 15 and integrations.webhook_enabled.isChecked()
assert integrations.webhook_secret.text() == '12345'
''', tmp_path)


def test_responsible(tmp_path):
    run(SETUP + '''
from getpass import getuser
from Nagstamon.alert_marks import get_marks
from Nagstamon.qui.constants import RESPONSIBLE_COLUMN
from Nagstamon.table_columns import load_columns, save_columns
collect(A, B)
assert table.isColumnHidden(RESPONSIBLE_COLUMN)
assert 'responsible' not in [key for key, _, _ in table.get_actions([('a', 'disk')])]
conf.table_columns = save_columns([(key, True) for key, _ in load_columns('')])
collect(A, B)
select(('b', 'cpu'))
table.action_responsible()
dialog = dialogs.responsible
box = dialog.window.combobox_responsible
assert box.currentText() == getuser() and not dialog.window.label_now.isVisible()
assert 'colleagues' in dialog.window.label_note.text()
box.setEditText('Ana <b>')
dialog.ok()
wait(lambda: cells(RESPONSIBLE_COLUMN)['b'] == 'Ana <b>')
assert cells(RESPONSIBLE_COLUMN)['a'] == ''
for order, first in ((Qt.SortOrder.DescendingOrder, 'a'), (Qt.SortOrder.AscendingOrder, 'b')):
    table.header().setSortIndicator(RESPONSIBLE_COLUMN, order)
    wait(lambda: shown()[0][0] == first)
statuswindow.update_window()
toparea.button_details.click()
select(('b', 'cpu'))
wait(lambda: statuswindow.details.values['Responsible'].text() == 'Ana <b>')
table.grab()
# handed over to nobody
table.action_responsible()
assert 'Ana <b>' in dialog.window.label_now.text() and box.findText('Ana <b>') >= 0
box.setEditText('')
dialog.ok()
wait(lambda: cells(RESPONSIBLE_COLUMN)['b'] == '')
assert get_marks(conf.configdir).responsibles() == []
''', tmp_path)


def test_handover(tmp_path):
    run(SETUP + '''
import json
from pathlib import Path
from Nagstamon.qui.dialogs import handover as module, reports
''' + BOX + '''
collect(at=-600)
collect(A, B, at=-540)
dialogs.reports.show_all()
button = dialogs.reports.window.button_handover
wait(lambda: button.isEnabled() and button.isVisible())
dialogs.reports.window.combobox_kind.setCurrentIndex(1)
assert not button.isVisible()
dialogs.reports.window.combobox_kind.setCurrentIndex(0)
button.click()
dialog = dialogs.handover
window = dialog.window
wait(lambda: window.table_alerts.rowCount() == 2)
assert window.isVisible() and window.lineedit_from.text() and dialog.button_save.isEnabled()
titles = [window.table_alerts.horizontalHeaderItem(column).text() for column in range(window.table_alerts.columnCount())]
assert len(titles) == len(module.COLUMNS) and titles[7:10] == ['Origin', 'Ruled out', 'Next step']
host, step = module.COLUMNS.index('host'), module.COLUMNS.index('next_step')
assert not window.table_alerts.item(0, host).flags() & Qt.ItemFlag.ItemIsEditable
names = [window.table_alerts.item(row, host).text() for row in range(2)]
window.table_alerts.item(0, step).setText('call <b>Bia</b>')
window.table_alerts.item(0, step + 1).setText('tomorrow')
dialog.button_save.click()
assert 'who takes over' in Box.told[-1]
window.lineedit_to.setText('Bia')
dialog.button_save.click()
assert 'no time' in Box.told[-1]
window.table_alerts.item(0, step + 1).setText('2026-12-31 08:00')
class Files:
    answer = '', ''
    getSaveFileName = classmethod(lambda cls, *args: cls.answer)
reports.QFileDialog = Files
dialog.button_save.click()
assert window.isVisible() and 'not exported' in window.label_state.text()
path = Path(conf.configdir) / 'handover.json'
Files.answer = str(path), 'JSON (*.json)'
dialog.button_save.click()
assert not window.isVisible() and dialogs.reports.window.isVisible()
report = json.loads(path.read_text(encoding='utf-8'))
assert report['title'] == 'Shift handover' and 'To: Bia' in report['notes']
assert [row[2] for row in report['tables'][1]['rows']] == names and 'call <b>Bia</b>' in report['tables'][1]['rows'][0]
# prepared again it knows what was agreed
button.click()
wait(lambda: window.table_alerts.rowCount() == 2)
assert window.table_alerts.item(0, step).text() == 'call <b>Bia</b>'
''', tmp_path)
