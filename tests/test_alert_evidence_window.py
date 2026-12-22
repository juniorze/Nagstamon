"""
ruled out hypotheses and origin of an alert in the window
"""

import os

import pytest

from test_alert_table import run
from test_reports_window import SETUP

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


def test_rule_out_and_see_it_again(tmp_path):
    run(SETUP + '''
from Nagstamon.qui.dialogs import ruled_out as module
told = []
module.QMessageBox = type('Box', (), {'warning': staticmethod(lambda parent, title, text: told.append(text))})
collect(('a', 'disk', 'CRITICAL', 'full'), at=-5)
statuswindow.update_window()
toparea.button_details.click()
select(('a', 'disk'))
details = statuswindow.details
table.action_rule_out()
dialog = dialogs.ruled_out
assert 'disk' in dialog.window.label_alerts.text()
dialog.ok()
assert 'Tell which' in told[-1]
dialog.window.lineedit_hypothesis.setText('log folder <b>')
dialog.window.lineedit_reason.setText('only 2 GB')
dialog.ok()
assert len(told) == 1
details.refresh()
wait(lambda: 'log folder <b> - only 2 GB' in details.timeline.toPlainText())
assert 'before:' not in details.timeline.toPlainText()
collect(at=1)
collect(('a', 'disk', 'CRITICAL', 'full'), at=2)
select(('a', 'disk'))
details.refresh()
wait(lambda: 'When it was there before:' in details.timeline.toPlainText())
assert 'log folder <b>' in details.timeline.toPlainText()
conf.history_enabled = False
assert 'rule_out' not in [key for key, _, _ in table.get_actions([('a', 'disk')])]
''', tmp_path)
