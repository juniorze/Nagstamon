"""
windows for systems and incidents, columns for system and tags
"""

import os

import pytest

from test_alert_table import run

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

SETUP = '''
from Nagstamon.catalog import load, save
from Nagstamon.incidents import get_incidents
from Nagstamon.qui.dialogs import dialogs
from Nagstamon.qui.dialogs import incidents as incidents_module, systems as systems_module
from Nagstamon.qui.constants import SYSTEM_COLUMN, TAGS_COLUMN
from Nagstamon.qui.qt import QMessageBox
warnings = []
for module in incidents_module, systems_module:
    module.QMessageBox.warning = lambda *texts: warnings.append(texts[2])
conf.incidents_enabled = True
def collect(*alerts):
    fill(*alerts)
    get_incidents(conf.configdir).observe('fake', server.hosts, conf)
    worker.fill_data_array(0, 0)
    app.processEvents()
def store(**others):
    save(conf.configdir, {'schema': 1, 'systems': [
        {'id': 'shop', 'name': 'Shop', 'tags': ['web'], 'process': 'Sales', 'owners': ['Team'],
         'match': [{'monitor': '', 'host': '^[ab]$', 'service': ''}],
         'contacts': [{'name': 'Desk', 'channel': '1234', 'until': '2020-01-01'}]}], **others})
def lines(widget):
    return [[widget.item(row, column).text() for column in range(widget.columnCount())] for row in range(widget.rowCount())]
'''


def test_columns(tmp_path):
    run(SETUP + '''
store()
collect(A, C)
assert table.isColumnHidden(SYSTEM_COLUMN) and {row[SYSTEM_COLUMN] for row in model.data_array} == {''}
conf.table_columns = 'host,service,status,system,tags'
collect(A, C)
found = {row[0]: (row[SYSTEM_COLUMN], row[TAGS_COLUMN]) for row in model.data_array}
assert found == {'a': ('Shop (production)', 'local:web'), 'c': ('', '')}, found
''', tmp_path)


def test_edit_systems(tmp_path):
    run(SETUP + '''
dialog = dialogs.systems
dialog.show_all()
dialog.add_system()
dialog.name.setText('Shop')
dialog.match.add_row({'host': '('})
dialog.ok()
assert 'expression' in warnings.pop() and load(conf.configdir).systems == ()
dialog.match.load([{'host': '^a$'}])
dialog.contacts.load([{'name': 'Desk', 'channel': '1', 'until': ''}])
dialog.add_system()
dialog.name.setText('Db')
dialog.systems.setCurrentRow(0)
dialog.depends.load([{'system': 'db', 'verified': True}])
dialog.add_checklist()
dialog.checklist_name.setText('Basics')
dialog.steps.load([{'text': 'Look', 'required': True}])
dialog.changes.load([{'number': 'C1', 'start': '2026-01-01 10:00', 'end': '2026-01-01 11:00', 'systems': 'Shop'}])
dialog.ok()
assert not warnings, warnings
catalog = load(conf.configdir)
assert [system['id'] for system in catalog.systems] == ['shop-production', 'db-production']
assert catalog.systems[0]['depends_on'] == [{'system': 'db-production', 'verified': True}]
assert catalog.changes[0]['systems'] == ['shop-production'] and catalog.checklists[0]['version'] == 1
# only another content is another version
for text, version in (('Look', 1), ('Look again', 2)):
    dialog.show_all()
    dialog.steps.load([{'text': text, 'required': True}])
    dialog.ok()
    assert load(conf.configdir).checklists[0]['version'] == version
fill(A, B)
dialog.show_all()
dialog.tabs.setCurrentWidget(dialog.check_text)
text = dialog.check_text.toPlainText()
assert 'fake: b cpu' in text and 'a disk' not in text, text
dialog.window.close()
''', tmp_path)


def test_incident(tmp_path):
    run(SETUP + '''
store(checklists=[{'name': 'Basics', 'steps': [{'text': 'Look', 'required': True}]}])
collect()
collect(A, B, C)
dialog = dialogs.incidents
assert 'incident' in [key for key, _, _ in table.get_actions([('a', 'disk')])]
dialog.show_alert('fake', 'a', 'disk')
assert len(dialog.rows) == 1 and len(lines(dialog.members)) == 2
assert 'Shop (production)' in lines(dialog.members)[0][7]
context = dialog.context.toPlainText()
assert 'expired' in context and '1234' not in context and 'Sales: impacted' in context, context
dialog.use_checklist()
incident = get_incidents(conf.configdir)
from Nagstamon.qui.dialogs.incidents import QMessageBox as box
box.question = lambda *texts: box.StandardButton.Yes
dialog.toggle_closed()
assert 'Look' in warnings.pop()
dialog.steps.item(0, 0).setCheckState(Qt.CheckState.Checked)
assert incident.get(dialog.identifier)['checklist']['steps'][0]['done']
dialog.texts['cause'].setPlainText('disk')
# what is written stays while the window looks again
dialog.refresh()
assert dialog.texts['cause'].toPlainText() == 'disk'
dialog.store_review()
assert incident.get(dialog.identifier)['review']['cause'] == 'disk'
assert not dialog.copy.isEnabled() and 'missing' in dialog.message_note.text()
for key, text in (('service', 'Shop'), ('impact', 'slow'), ('next_update', '15:00')):
    dialog.fields[key].setText(text)
dialog.draft()
assert dialog.copy.isEnabled(), dialog.message_note.text()
dialog.approve('copied')
assert 'slow' in app.clipboard().text() and len(incident.get(dialog.identifier)['messages']) == 1
dialog.members.selectRow(0)
dialog.split_chosen()
assert len(dialog.rows) == 2 and not warnings, warnings
dialog.table.selectAll()
dialog.merge_chosen()
assert warnings or len(dialog.rows) == 1
dialog.show_alert('fake', 'c', 'disk')
assert 'belongs to no incident' in dialog.state.text()
dialog.window.close()
conf.incidents_enabled = False
assert 'incident' not in [key for key, _, _ in table.get_actions([('a', 'disk')])]
dialog.refresh()
assert dialog.rows == [] and 'switched off' in dialog.state.text()
''', tmp_path)


def test_storm_is_told_on_top(tmp_path):
    run(SETUP + '''
conf.storm_alerts = 2
store()
collect()
collect(A, B)
button = toparea.button_storm
assert not button.isHidden() and 'Shop (production)' in button.text()
conf.storm_alerts = 0
collect(A, B)
assert button.isHidden()
''', tmp_path)


def test_settings(tmp_path):
    run(SETUP + '''
settings = dialogs.settings.integrations
conf.incidents_enabled = False
settings.initialize()
assert not settings.incidents_enabled.isChecked() and not settings.storm_alerts.isEnabled()
settings.incidents_enabled.setChecked(True)
settings.storm_alerts.setValue(7)
settings.inhibit.setChecked(True)
settings.ok()
assert conf.incidents_enabled is True and conf.storm_alerts == 7 and conf.inhibit_enabled is True
''', tmp_path)
