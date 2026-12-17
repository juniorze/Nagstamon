"""
option for status.json and events.jsonl - run in a subprocess of its own
"""

from test_alert_table import pytestmark, run  # noqa: F401


def test_option_is_off_and_gets_saved(tmp_path):
    run('''
tab = dialogs.settings.integrations
tab.initialize()
assert conf.status_files_enabled is False and not tab.status_files.isChecked()
assert tab.status_files_problem.isHidden()
tab.status_files.setChecked(True)
tab.ok()
assert conf.status_files_enabled is True
from Nagstamon.status_files import get_status_files
get_status_files(conf.configdir).problem = 'The files can not be written: full'
tab.initialize()
assert tab.status_files.isChecked() and 'full' in tab.status_files_problem.text()
assert not tab.status_files_problem.isHidden()
''', tmp_path)
