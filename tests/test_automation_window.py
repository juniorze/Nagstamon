"""
the window of started scripts, their numbers in the dashboard and the mark of alerts which change all the time
"""

import json
import os
import time

import pytest

from Nagstamon.automation_runs import describe_run, describe_summary, make_run, Runs
from test_alert_table import run
from test_reports_window import SETUP

RUNS = SETUP + '''
from Nagstamon.automation import get_engine
from Nagstamon.automation_runs import make_run
engine = get_engine()
def start(rule, state, result='', host='a', **values):
    item = make_run(rule, 'transition', {'server': 'fake', 'host': host, 'service': 'disk', 'status': 'CRITICAL'},
                    state=state)
    item.update(result=result, started=item['queued'], ended=item['queued'] + 2, **values)
    engine.runs.save(item)
    return item
dialog = dialogs.automation_runs
window = dialog.window
def listed():
    return [[window.table_runs.item(row, column).text() for column in range(7)]
            for row in range(window.table_runs.rowCount())]
'''

needs_windows = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


def test_run_is_described(tmp_path):
    item = make_run('restart', 'transition', {'server': 's', 'host': 'h', 'service': 'x', 'status': 'CRITICAL'}, now=0)
    item.update(state='succeeded', result='not_recovered', exit_code=0, stdout='done', command=['a.exe', 'two words'])
    text = describe_run(item)
    assert item['id'] in text and 'a.exe "two words"' in text and 'done' in text
    assert 'still exists' in text and 'somebody has to have a look' in text


def test_summary_never_calls_an_exit_code_a_recovery(tmp_path):
    runs = Runs(tmp_path)
    for result in ('', 'not_recovered', 'recovered'):
        item = make_run('r', 'always', {}, state='succeeded')
        item.update(result=result, started=item['queued'], ended=item['queued'] + 3)
        runs.save(item)
    text = describe_summary(runs.summarize(0, time.time() + 1))
    assert '3 runs' in text and '3 worked' in text and '1 alert recovered' in text and '1 not recovered' in text
    assert '1 not checked' in text and '3 s' in text
    assert describe_summary(Runs(tmp_path / 'none').summarize(0, 1)) == 'No script was started.'


@needs_windows
def test_runs_are_listed(tmp_path):
    run(RUNS + '''
from Nagstamon.qui import menu
menu.action_automation_runs.trigger()
wait(lambda: 'No script' in window.label_state.text())
assert window.isVisible() and not window.group_paused.isVisible()
first = start('restart', 'succeeded', 'not_recovered', stdout='<b>output</b>', exit_code=0)
start('cleanup', 'failed', exit_code=3)
window.button_refresh.click()
wait(lambda: len(listed()) == 2)
assert [row[1] for row in listed()] == ['cleanup', 'restart']
assert listed()[0][5] == 'failed' and 'still exists' in listed()[1][6]
window.table_runs.selectRow(1)
assert '<b>output</b>' in window.text_details.toPlainText() and first['id'] in window.text_details.toPlainText()

# a new one does not change what somebody is reading
start('third', 'waiting')
dialog.refresh()
wait(lambda: len(listed()) == 3)
assert first['id'] in window.text_details.toPlainText() and window.table_runs.currentRow() == 2

# to the alert it was about
collect(A)
window.button_alert.click()
wait(lambda: dialogs.history.window.isVisible())
assert dialogs.history.window.lineedit_search.text() == 'a disk'
dialogs.history.window.close()
window.close()
assert not dialog.timer.isActive()
''', tmp_path)


@needs_windows
def test_pause_is_ended_by_hand(tmp_path):
    run(RUNS + '''
engine.runs.report(('restart', 'fake', 'a', 'disk'), False, 1, 600)
engine.runs.report(('restart', 'fake', 'b', 'disk'), False, 1, 600)
dialog.show_all()
wait(lambda: window.table_paused.rowCount() == 2)
assert window.group_paused.isVisible() and not window.button_resume.isEnabled()
window.table_paused.selectRow(0)
window.button_resume.click()
wait(lambda: window.table_paused.rowCount() == 1)
assert [entry['host'] for entry in engine.runs.paused()] == ['b']
assert 'breaker_reset' in open(conf.configdir + '/automation.log', encoding='utf-8').read()
''', tmp_path)


@needs_windows
def test_dashboard_tells_about_scripts(tmp_path):
    run(RUNS + '''
board = dialogs.dashboard.window
dialogs.dashboard.show_all()
wait(lambda: 'Observed' in board.label_history.text())
assert 'No script' in board.label_automation.text()
start('restart', 'succeeded')
start('restart', 'failed')
board.button_refresh.click()
wait(lambda: '2 runs' in board.label_automation.text())
assert '1 failed' in board.label_automation.text() and '1 not checked' in board.label_automation.text()
board.combobox_monitor.setCurrentIndex(board.combobox_monitor.findData('other'))
wait(lambda: 'No script' in board.label_automation.text())
board.button_runs.click()
wait(lambda: window.isVisible())
''', tmp_path)


@needs_windows
def test_unstable_alert_is_marked(tmp_path):
    run(SETUP + '''
from Nagstamon.qui.constants import HEADERS_KEYS_COLUMNS
fill(A, B)
server.hosts['a'].services['disk'].unstable = 5
for host in server.nagitems_filtered['services'].values():
    for service in host:
        service.unstable = 5 if service.get_host_name() == 'a' else 0
worker.fill_data_array(0, 0)
app.processEvents()
messages = cells(HEADERS_KEYS_COLUMNS['status_information'])
assert messages['a'].startswith('[UNSTABLE, 5 changes] ') and 'UNSTABLE' not in messages['b']

part = dialogs.settings.integrations
part.initialize()
assert not part.flapping_enabled.isChecked() and not part.flapping_minutes.isEnabled()
part.flapping_enabled.setChecked(True)
part.flapping_minutes.setValue(30)
part.flapping_changes.setValue(6)
part.ok()
assert (conf.flapping_enabled, conf.flapping_minutes, conf.flapping_changes) == (True, 30, 6)
''', tmp_path)


def test_collection_marks_unstable_alerts(tmp_path, monkeypatch):
    """
    the mark is there as soon as the alert is shown
    """
    from Nagstamon import flapping
    from Nagstamon.config import conf
    from test_status_files import hosts
    monkeypatch.setattr(conf, 'flapping_enabled', True)
    monkeypatch.setattr(conf, 'flapping_changes', 2)
    disk = ('db01', 'Disk', 'CRITICAL')
    for number, alerts in enumerate(([], [disk], [], [disk])):
        found = hosts(*alerts)
        flapping.update('marks', found, conf, now=number * 60)
    assert json.dumps(found['db01'].services['Disk'].unstable) == '3'
