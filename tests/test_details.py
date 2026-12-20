"""
panel with all details of the selected alert
"""

import os

import pytest

from test_alert_table import run

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


def test_panel_follows_the_selection(tmp_path):
    run('''
details = statuswindow.details
long_text = '<b>not bold</b> ' + 'word ' * 2000
fill(('a', 'disk', 'CRITICAL', long_text), B)
fill(('z', 'ping', 'WARNING', 'z slow'), on='other')
statuswindow.update_window()
select(('b', 'cpu'))
assert details.isHidden() and conf.details_panel is False

# opening neither takes the focus nor the selection and is remembered
table.setFocus()
app.processEvents()
focused = app.focusWidget()
toparea.button_details.click()
assert details.isVisible() and conf.details_panel is True
assert app.focusWidget() is focused and selected() == [('b', 'cpu')]
assert (details.title.text(), details.status.text()) == ('b: cpu', 'CRITICAL')

# complete and plain text
select(('a', 'disk'))
assert details.title.text() == 'a: disk'
assert details.message.toPlainText() == long_text
assert details.values['Monitor'].text() == 'fake'
assert details.values['Duration'].text() == '0d 0h 5m 0s'

# another table
other = vboxes['other'].table
other.selectAll()
assert details.title.text() == 'z: ping' and details.values['Monitor'].text() == 'other'

# new data of the first table, where an alert is still selected, changes nothing
fill(('a', 'disk', 'CRITICAL', 'shorter'), B)
assert details.title.text() == 'z: ping'
# but its own data does
fill(('z', 'ping', 'CRITICAL', 'z dead'), on='other')
assert details.status.text() == 'CRITICAL' and details.message.toPlainText() == 'z dead'

# the search hides the alert from the table, not from the panel
toparea.search.setText('nowhere')
toparea.search_now()
assert details.title.text() == 'z: ping' and details.message.toPlainText() == 'z dead'
assert not any(button.isEnabled() for button in details.buttons.values())
toparea.search.clear()
toparea.search_now()
assert details.buttons['acknowledge'].isEnabled()

# a recovered alert is not shown any longer
fill(on='other')
assert details.message.toPlainText() == '' and 'recovered' in details.hint.text(), details.hint.text()
assert not details.body.isVisible()

toparea.button_details.click()
assert details.isHidden() and conf.details_panel is False
''', tmp_path)


def test_actions_belong_to_the_shown_alert(tmp_path):
    run('''
details = statuswindow.details
fill(A, B, C)
statuswindow.update_window()
toparea.button_details.click()
select(('a', 'disk'), ('c', 'disk'))
shown_alert = details.alert
asked = []
table.recheck.connect(asked.append)
details.buttons['recheck'].click()
assert asked == [{'host': shown_alert[0], 'service': shown_alert[1]}], asked
# still there for the next action
assert details.alert == shown_alert and details.buttons['acknowledge'].isEnabled()

opened = []
table.action_acknowledge_triggered_show.disconnect()
table.action_acknowledge_triggered_initialize.connect(lambda server, hosts, services: opened.append((hosts, services)))
details.buttons['acknowledge'].click()
assert opened == [([shown_alert[0]], [shown_alert[1]])], opened

# only what the monitor is able to do
server.MENU_ACTIONS = ['Monitor', 'Acknowledge']
select(('b', 'cpu'))
assert details.buttons['acknowledge'].isVisible() and details.buttons['downtime'].isHidden()
''', tmp_path)


def test_stale_data_is_told(tmp_path):
    run('''
import datetime
details = statuswindow.details
fill(A)
statuswindow.update_window()
toparea.button_details.click()
server.last_success = datetime.datetime.now()
select(('a', 'disk'))
assert details.values['Source'].text().startswith('Current'), details.values['Source'].text()
server.last_failed = True
fill(A)
assert details.values['Source'].text().startswith('Stale'), details.values['Source'].text()
''', tmp_path)


def test_left_click_selects_while_the_panel_is_open(tmp_path):
    run('''
from PyQt6.QtTest import QTest
fill(A, B)
statuswindow.update_window()
app.processEvents()
opened = []
table.action_menu.show_at_cursor = lambda: opened.append(True)

def click(alert, button):
    QTest.mouseClick(table.viewport(), button, pos=table.visualRect(model.index(shown().index(alert), 0)).center())

click(('a', 'disk'), Qt.MouseButton.LeftButton)
assert opened == [True]
toparea.button_details.click()
conf.close_details_clicking_somewhere = True
click(('b', 'cpu'), Qt.MouseButton.LeftButton)
assert opened == [True] and statuswindow.details.title.text() == 'b: cpu' and statuswindow.isVisible()
click(('b', 'cpu'), Qt.MouseButton.RightButton)
assert opened == [True, True]
''', tmp_path)


def test_popup_window_has_space_for_the_panel(tmp_path):
    run('''
from Nagstamon.qui.globals import statuswindow_properties
conf.windowed, conf.statusbar_floating = False, True
fill(A)
statuswindow.show_window()
wait(lambda: statuswindow_properties.is_shown)
app.processEvents()
size = statuswindow.size()
toparea.button_details.click()
app.processEvents()
assert statuswindow.width() >= size.width() and statuswindow.height() > size.height()
assert statuswindow.details.isVisible()
# one alert only: the panel still gets the height it needs, so nothing is squeezed
details = statuswindow.details
select(('a', 'disk'))
app.processEvents()
needed = details.sizeHint().height()
assert statuswindow.get_real_height() >= needed + toparea.sizeHint().height(), (statuswindow.get_real_height(), needed)
available = statuswindow.screen().availableGeometry().height()
assert details.height() >= min(needed, available - toparea.height() - 10), (details.height(), needed)
# the screen of the test is rather small
width = min(statuswindow.screen().availableGeometry().width(), statuswindow.get_real_width())
assert statuswindow.width() >= width and table.get_real_width() + statuswindow.details.width() <= statuswindow.get_real_width()
toparea.button_details.click()
app.processEvents()
assert statuswindow.size() == size, (statuswindow.size(), size)
''', tmp_path)
