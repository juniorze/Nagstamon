"""
windows for people on call, the map of systems and steps which are executed one after the other
"""

import os

import pytest

from test_alert_table import run
from test_runbooks_window import SETUP

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

CATALOG = '''
save_catalog(conf.configdir, {'schema': 1, 'systems': [
    {'id': 'shop', 'name': 'Shop', 'match': [{'host': 'a'}], 'depends_on': [
        {'system': 'db', 'verified': True}, {'system': 'gone', 'verified': False}]},
    {'id': 'db', 'name': 'Database', 'match': [{'host': 'b'}]}, {'id': 'crm', 'name': 'CRM'}]})
'''


def test_people_on_call(tmp_path):
    run(SETUP + CATALOG + '''
from Nagstamon.oncall import get_oncall
from Nagstamon.qui.dialogs import oncall as module
module.QFileDialog.getSaveFileName = lambda *texts: (str(folder / 'out.json'), '')
module.QFileDialog.getOpenFileName = lambda *texts: (str(folder / 'out.json'), '')
dialog, oncall = dialogs.oncall, get_oncall(conf.configdir)
dialog.show_all()
assert 'Nobody is planned' in dialog.now.text() and dialog.calendar.rowCount() == 0 and not dialog.form.isEnabled()
dialog.person_table.load([{'name': 'ana', 'chat': '11'}, {'name': 'bob', 'chat': ''}])
dialog.add_schedule()
dialog.name.setText('N1')
dialog.people.setText('ana, joe')
dialog.ok()
assert 'joe is not one' in told.pop() and dialog.window.isVisible()
dialog.people.setText('ana, bob')
dialog.systems.setText('shop')
today = datetime.date.today()
dialog.start.setText(f'{today} 00:00')
dialog.days.setValue(1)
dialog.absent.load([{'person': 'bob', 'start': f'{today} 00:00', 'end': f'{today + datetime.timedelta(days=2)} 00:00'}])
dialog.tabs.setCurrentIndex(3)
dialog.tabs.setCurrentIndex(0)
assert 'Now: N1: ana (has the turn)' == dialog.now.text() and dialog.calendar.rowCount() == 14
assert [dialog.calendar.item(row, 1).text() for row in range(4)] == ['00:00 ana', '00:00 nobody', '00:00 ana', '00:00 bob']
dialog.move(14)
assert str(today + datetime.timedelta(days=14)) in dialog.calendar.item(0, 0).text()
dialog.add_policy()
dialog.policy_name.setText('Critical')
dialog.levels.load([{'minutes': 5, 'to': 'N1'}, {'minutes': 15, 'to': 'bob'}])
dialog.mode.setCurrentIndex(1)
dialog.ok()
assert not told, told
data = oncall.load()
assert data['mode'] == 'simulate' and data['schedules'][0]['systems'] == ['shop'] and data['people'][1]['absent']
assert data['policies'] == [{'name': 'Critical', 'priorities': [1, 2], 'systems': [],
                             'levels': [{'minutes': 5, 'to': 'N1'}, {'minutes': 15, 'to': 'bob'}]}]
# opening and storing changes nothing
dialog.show_all()
dialog.export_file()
dialog.import_file()
assert dialog.mode.currentData() == 'simulate' and dialog.person_table.get()[0] == {'name': 'ana', 'chat': ''}
dialog.show_all()
dialog.tabs.setCurrentIndex(4)
assert dialog.told.toPlainText() == 'Nothing yet.'
dialog.ok()
assert oncall.load() == data
conf.incidents_enabled = True
fill(A)
get_incidents(conf.configdir).observe('fake', server.hosts, conf)
dialogs.incidents.show_alert('fake', 'a', 'disk')
assert 'On call now\\n    N1: ana (has the turn)' in dialogs.incidents.context.toPlainText()
''', tmp_path)


def test_map(tmp_path):
    run(SETUP + CATALOG + '''
from Nagstamon.deploys import get_deploys
import time
fill(A)
for service in ('shop', 'printer'):
    get_deploys(conf.configdir).add({'id': service, 'source': 'ci', 'service': service, 'version': '7', 'digest': '',
                                     'environment': 'production', 'time': time.time() - 60, 'url': ''})
dialog = dialogs.systems
dialog.show_all()
dialog.tabs.setCurrentWidget(dialog.map_tab)
def boxes():
    return {item.data(0) for item in dialog.map.scene().items() if item.data(0)}
assert boxes() == {'shop', 'db', 'gone', 'crm'}
dialog.map.chosen.emit('db')
assert boxes() == {'shop', 'db'} and dialog.center.currentText() == 'Around Database (production)'
# what is not stored yet is shown too
dialog.map.opened.emit('db')
assert dialog.tabs.currentIndex() == 0 and dialog.name.text() == 'Database'
dialog.depends.load([{'system': 'Shop', 'verified': True}])
dialog.tabs.setCurrentWidget(dialog.map_tab)
assert 'in a circle' in dialog.map_note.text() and boxes() == {'shop', 'db', 'gone'}
dialog.map.zoom(2)
dialog.map.fit()
dialog.name.setText('')
dialog.show_map()
assert 'missing' in dialog.map_note.text() and boxes() == set()
dialog.name.setText('Database')
dialog.tabs.setCurrentWidget(dialog.check_text)
assert 'Deploy of printer 7' in dialog.check_text.toPlainText() and 'of shop' not in dialog.check_text.toPlainText()
''', tmp_path)


def test_steps_one_after_the_other(tmp_path):
    run(SETUP + '''
dialog, library = dialogs.runbooks, get_library(conf.configdir)
stored = library.save({**BOOK, 'parameters': [{'name': 'ticket', 'type': 'number', 'default': '1'}],
                       'permissions': ['acknowledge', 'recheck'],
                       'steps': BOOK['steps'] + [{'kind': 'recheck', 'needs': [2], 'on_failure': 'undo', 'wait': 5},
                                                 {'kind': 'recheck', 'undoes': 2}]})
library.release(stored['id'], 'ana')
fill(A)
dialog.show_alert('fake', 'a', 'disk')
# the form does not change anything
assert dialog.library.save(dialog.get_form())['version'] == 1
dialog.steps.selectRow(0)
assert not dialog.execute_chain.isEnabled()
dialog.steps.selectRow(3)
assert dialog.execute.isEnabled() and not dialog.execute_chain.isEnabled()
dialog.steps.selectRow(1)
shown = []
def answer(button):
    def act(box):
        shown.append((box.informativeText(), box.detailedText()))
        return button
    return act
Box.exec = answer(Box.StandardButton.Yes)
dialog.execute_chain.click()
assert 'only shown' in shown[-1][0] and dialog.chain is None and sent == []
conf.runbooks_access = 'actions'
Box.exec = answer(Box.StandardButton.No)
dialog.execute_chain.click()
assert dialog.chain is None and 'Comment: see 1' in shown[-1][1] and 'Can be undone by step 4' in shown[-1][1]
Box.exec = answer(Box.StandardButton.Yes)
dialog.execute_chain.click()
wait(lambda: sent)
assert dialog.stop.isVisible() and not dialog.execute.isEnabled()
dialog.show_result()
assert 'Step 2, acknowledge: running' in dialog.result.toPlainText()
# it goes on without the window
dialog.window.close()
dialog.show_alert('fake', 'a', 'disk')
assert dialog.chain is not None
dialog.stop.click()
wait(lambda: dialog.chain.outcome)
dialog.show_result()
text = dialog.result.toPlainText()
dialog.steps.selectRow(1)
assert 'Step 3, recheck: skipped' in text and 'have a look' in text, text
assert not dialog.stop.isVisible() and dialog.execute.isEnabled() and len(sent) == 1
''', tmp_path)
