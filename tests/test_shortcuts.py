"""
configurable keyboard shortcuts
"""

import json
import os

import pytest

from Nagstamon.shortcuts import SHORTCUTS, find_problem, load_shortcuts, save_shortcuts
from test_alert_table import run

DEFAULTS = {key: default for key, (_, default) in SHORTCUTS.items()}


def test_defaults_are_usable():
    assert load_shortcuts('') == DEFAULTS
    assert find_problem(DEFAULTS) is None
    assert DEFAULTS['search'] == 'Ctrl+F'


def test_only_changes_are_stored():
    assert save_shortcuts(DEFAULTS) == ''
    text = save_shortcuts({**DEFAULTS, 'refresh': 'Ctrl+Shift+U', 'pin': ''})
    assert json.loads(text) == {'refresh': 'Ctrl+Shift+U', 'pin': ''}
    assert load_shortcuts(text) == {**DEFAULTS, 'refresh': 'Ctrl+Shift+U', 'pin': ''}


@pytest.mark.parametrize('keys, reason', [
    ('A', 'Ctrl'), ('Shift+A', 'Ctrl'), ('Return', 'Ctrl'), ('Down', 'Ctrl'), ('Ctrl+C', 'reserved'),
    ('ctrl+a', 'reserved'), ('Alt+F4', 'reserved'), ('Ctrl+Alt+Q', 'AltGr'), ('Ctrl+K, Ctrl+B', 'one'),
    (DEFAULTS['refresh'], 'twice')])
def test_conflicts_are_found(keys, reason):
    key, problem = find_problem({**DEFAULTS, 'pin': keys})
    assert key == 'pin' and reason in problem


@pytest.mark.parametrize('keys', ['', 'F8', 'Shift+F8', 'Ctrl+1', 'Alt+P', 'Ctrl++', 'Ctrl+,'])
def test_allowed(keys):
    assert find_problem({**DEFAULTS, 'pin': keys}) is None


@pytest.mark.parametrize('text', ['x', '5', 5, '[]', None, '{"pin": 5}', '{"pin": "A"}', '{"unknown": "F9"}'])
def test_broken_configuration_means_defaults(text):
    assert load_shortcuts(text) == DEFAULTS


def test_chosen_one_wins_against_a_default():
    shortcuts = load_shortcuts(json.dumps({'pin': DEFAULTS['refresh']}))
    assert shortcuts['pin'] == DEFAULTS['refresh'] and shortcuts['refresh'] == ''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_keyboard_only(tmp_path):
    run('''
from PyQt6.QtGui import QKeySequence
from PyQt6.QtTest import QTest
from Nagstamon.qui.widgets import statuswindow as module
questions, rechecked, refreshed = [], [], []
answer = module.QMessageBox.StandardButton.No
module.QMessageBox.question = lambda *args, **kwargs: (questions.append(args[2]), answer)[1]
for vbox in vboxes.values():
    vbox.table.recheck.disconnect()
    vbox.table.recheck.connect(lambda info, name=vbox.server.name: rechecked.append((name, info['host'])))


def press(keys, widget=None):
    QTest.keySequence(widget or app.focusWidget() or statuswindow, QKeySequence(keys))
    app.processEvents()


fill(A, B)
fill(C, on='other')
statuswindow.show_window()
statuswindow.activateWindow()
app.processEvents()
other = vboxes['other'].table

# without a target nothing happens
press('Ctrl+K')
assert not dialogs.acknowledge.window.isVisible()

press('Ctrl+F')
assert toparea.search.hasFocus()
press('F6')
assert table.hasFocus()
press('F6')
assert other.hasFocus()
press('F6')
assert table.hasFocus()

select(('a', 'disk'))
other.selectAll()
# the focused table decides, also while several have a selection
press('Ctrl+K')
assert dialogs.acknowledge.window.isVisible() and dialogs.acknowledge.server.name == 'fake'
dialogs.acknowledge.window.close()
# done by the window manager otherwise
statuswindow.activateWindow()
table.setFocus()
app.processEvents()

# a changing action without dialog asks first and tells the target
select(('a', 'disk'))
press('Ctrl+R')
assert len(questions) == 1 and 'a: disk' in questions[0] and 'fake' in questions[0] and rechecked == []
answer = module.QMessageBox.StandardButton.Yes
press('Ctrl+R')
assert rechecked == [('fake', 'a')]

# focus in the search field: several selections are ambiguous, a single one is clear
select(('a', 'disk'))
other.selectAll()
press('Ctrl+F')
press('Ctrl+D')
assert not dialogs.downtime.window.isVisible()
other.clearSelection()
press('Ctrl+D')
assert dialogs.downtime.window.isVisible() and dialogs.downtime.server.name == 'fake'
dialogs.downtime.window.close()
statuswindow.activateWindow()
toparea.search.setFocus()
app.processEvents()

# letters belong to the search field
press('a')
assert toparea.search.text() == 'a'
toparea.search.clear()

press('Ctrl+I')
assert conf.details_panel is True
press('Ctrl+I')
assert conf.details_panel is False

# a monitor hidden by the workspace can not be reached
toparea.workspaces.toggle_monitor('other')
table.setFocus()
press('F6')
assert table.hasFocus()
toparea.workspaces.toggle_monitor('other')

# settings
tab = dialogs.settings.integrations
dialogs.settings.show()
fields = tab.shortcut_fields
assert fields['refresh'].keySequence().toString() == 'F5'
module_settings = sys.modules['Nagstamon.qui.dialogs.settings_integrations']
warnings = []
module_settings.QMessageBox.warning = lambda *args: warnings.append(args[-1])
fields['refresh'].setKeySequence(QKeySequence('Ctrl+K'))
assert tab.validate() is False and 'twice' in warnings[0]
assert dialogs.settings.window.tabs.currentWidget() is tab.shortcuts_tab
fields['refresh'].setKeySequence(QKeySequence('F9'))
fields['search'].setKeySequence(QKeySequence('Ctrl+Shift+F'))
assert tab.validate() is True
tab.ok()
dialogs.settings.window.close()
dialogs.settings.changed.emit()
assert toparea.search.placeholderText() == 'Search (Ctrl+Shift+F)'
statuswindow.activateWindow()
table.setFocus()
app.processEvents()
press('Ctrl+F')
assert table.hasFocus()
press('Ctrl+Shift+F')
assert toparea.search.hasFocus()
dialogs.settings.show()
tab.shortcuts_default.click()
assert fields['refresh'].keySequence().toString() == 'F5'
dialogs.settings.window.close()
''', tmp_path)
