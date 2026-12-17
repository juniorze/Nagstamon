"""
windows for runbooks and automation rules, settings of both and of received alerts
"""

import os

import pytest

from test_alert_table import run

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

SETUP = '''
import datetime, json
from pathlib import Path
from Nagstamon.incidents import get_incidents
from Nagstamon.catalog import save as save_catalog
from Nagstamon.objects import Result
from Nagstamon.qui.dialogs import dialogs, runbooks as runbooks_module, rules as rules_module
from Nagstamon.qui.dialogs import settings_integrations as settings_module
from Nagstamon.runbooks import get_library
folder, told, sent = Path(conf.configdir), [], []
Box = runbooks_module.QMessageBox
Box.warning = Box.information = lambda *texts: told.append(texts[2])
Box.question = lambda *texts: told.append(texts[2]) or Box.StandardButton.Yes
server.last_success = datetime.datetime.now()
server.set_acknowledge = lambda info: sent.append(info) or Result(result='ok', status_code=200)
server.action_confirmed = lambda response: True
BOOK = {'name': 'Disk', 'match': [{'host': '^a$'}], 'permissions': ['acknowledge'], 'diagnostics': ['alert', 'host'],
        'parameters': [{'name': 'ticket', 'default': '1'}],
        'steps': [{'kind': 'manual', 'text': 'Look'}, {'kind': 'acknowledge', 'comment': 'see $PARAM-ticket$'}]}
def names():
    return [dialog.listing.item(row).text() for row in range(dialog.listing.count())]
'''


def test_runbook_from_alert_to_result(tmp_path):
    run(SETUP + '''
dialog, library = dialogs.runbooks, get_library(conf.configdir)
library.save(BOOK)
library.save({**BOOK, 'name': 'Other', 'match': [{'host': '^b$'}]})
save_catalog(conf.configdir, {'schema': 1, 'systems': [{'id': 's', 'name': 'S', 'match': [{'host': 'a'}]}]})
conf.incidents_enabled = True
fill(A, B)
get_incidents(conf.configdir).observe('fake', server.hosts, conf)
select(('a', 'disk'))
dict((key, method) for key, _, method in table.get_actions([('a', 'disk')]))['runbook']()
assert dialog.window.isVisible() and names() == ['Disk (not released)'] and 'a disk on fake' in dialog.target.text()
# nothing is done by opening it, and only steps which act can be approved
assert not dialog.execute.isEnabled() and sent == []
dialog.steps.selectRow(1)
dialog.execute.click()
assert 'not released' in told.pop()
dialog.release.click()
assert 'Steps which act: acknowledge' in told.pop() and names() == ['Disk']
dialog.steps.selectRow(1)
dialog.execute.click()
assert 'only shown' in told.pop() and sent == []
conf.runbooks_access = 'actions'
dialog.parameters.item(0, 1).setText('42')
dialog.execute.click()
assert 'Comment: see 42' in told.pop()
wait(lambda: dialog.results)
assert [info['comment'] for info in sent] == ['see 42'], dialog.results
assert 'Result: checking' in dialog.result.toPlainText()
dialog.diagnose.click()
wait(lambda: 'State of the alert - ok' in dialog.result.toPlainText())
dialog.window.close()
assert not dialog.timer.isActive()
dialogs.incidents.show_alert('fake', 'a', 'disk')
assert 'Diagnosis of a disk with the runbook "Disk"' in dialogs.incidents.context.toPlainText()
''', tmp_path)


def test_edit_a_runbook(tmp_path):
    run(SETUP + '''
dialog, library = dialogs.runbooks, get_library(conf.configdir)
dialog.show_all()
assert names() == [] and not dialog.store.isEnabled() and not dialog.diagnose.isEnabled()
dialog.add()
dialog.name.setText('New')
dialog.store.click()
assert 'steps' in told.pop() and library.load() == []
dialog.step_table.load([{'kind': 'downtime', 'hours': '2', 'minutes': ''}])
dialog.permissions[1]['downtime'].setChecked(True)
dialog.store.click()
assert not told, told
stored = library.load()[0]
assert stored['steps'] == [{'kind': 'downtime', 'text': '', 'comment': '', 'hours': 2, 'minutes': 0}]
dialog.store.click()
assert library.load()[0]['version'] == 1
dialog.text.setPlainText('two\\nlines')
dialog.store.click()
assert library.load()[0]['version'] == 2 and '1 earlier' in dialog.version.text()
dialog.search.setText('nothing like this')
assert names() == [] and dialog.runbook is None
dialog.search.setText('LINES')
assert names() == ['New (not released)']
dialog.delete()
assert library.load() == []
''', tmp_path)


def test_edit_rules(tmp_path):
    run(SETUP + '''
from Nagstamon.automation import get_engine
path = folder / 'automation_rules.yaml'
TEXT = """# mine
rules:
  - name: web   # first
    enabled: 1
    host: ^a$
    script: web.py
    args: $HOST$
    cwd: C:\\\\x
  - script: x.py
"""
path.write_text(TEXT, encoding='utf-8')
dialog = dialogs.rules
dialogs.settings.integrations.edit_rules.click()
assert dialog.window.isVisible() and names() == ['web', 'unnamed'] and 'cwd' in dialog.kept.text()
for row in (1, 0):
    dialog.listing.setCurrentRow(row)
dialog.ok()
assert path.read_text(encoding='utf-8') == TEXT, path.read_text(encoding='utf-8')
fill(A, B)
dialog.show_all()
dialog.show_preview.click()
assert '1 open alert would fit' in dialog.result.toPlainText() and "'a'" in dialog.result.toPlainText()
dialog.fields['timeout_seconds'].setText('5')
dialog.trigger.setCurrentIndex(2)
dialog.add()
dialog.ok()
assert 'needs a name' in told.pop() and dialog.window.isVisible()
dialog.fields['name'].setText('new')
dialog.fields['script'].setText('C:\\\\n.ps1')
dialog.fields['verify_seconds'].setText('soon')
dialog.ok()
assert 'can not be used' in told.pop()
dialog.fields['verify_seconds'].setText('')
dialog.ok()
assert not told, told
text = path.read_text(encoding='utf-8')
assert '# first' in text and 'timeout_seconds: 5' in text and "trigger: 'manual'" in text
engine = get_engine()
engine.reload_if_changed()
assert [(rule.name, rule.dry_run, rule.trigger) for rule in engine.rules] == [
    ('web', False, 'manual'), ('unnamed', False, 'transition'), ('new', True, 'transition')]
''', tmp_path)


def test_settings(tmp_path):
    run(SETUP + '''
import socket
from Nagstamon import inbound
settings = dialogs.settings.integrations
settings.initialize()
assert not settings.inbound_enabled.isChecked() and settings.inbound_port.value() == 8642
assert settings.runbooks_access.currentData() == 'read' and settings.inbound_state.text() == 'Not running'
with socket.socket() as free:
    free.bind(('127.0.0.1', 0))
    port = free.getsockname()[1]
settings.inbound_enabled.setChecked(True)
settings.inbound_port.setValue(port)
settings.inbound_secret.setText('short')
assert not settings.validate() and '16' in told.pop()
settings.inbound_new.click()
settings.runbooks_access.setCurrentIndex(1)
assert settings.validate(), told
settings.ok()
settings.apply()
assert conf.runbooks_access == 'actions' and len(conf.inbound_secret) > 40 and inbound.current.port == port
settings.initialize()
assert settings.inbound_state.text() == f'Running on port {port}'
inbound.stop_inbound()
box = dialogs.server.window
box.input_combobox_type.setCurrentText('External')
dialogs.server.toggle_type()
assert box.label_password.text() == 'Secret:'
''', tmp_path)
