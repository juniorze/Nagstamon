"""
settings and warnings of the limits for agents, Telegram, actions and keyring, in a throwaway profile
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

GUI_SCRIPT = '''
import os, sys, time
from pathlib import Path
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
conf.mcp_enabled = conf.agent_api_enabled = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == 'icon_in_systray')
conf.update_interval_seconds = 3600
server = Server()
server.name, server.type, server.enabled = 'one', 'Nagios', True
server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
conf.servers['one'] = server
from Nagstamon.qui import app, dialogs, statuswindow
from Nagstamon.qui.qt import QMessageBox

integrations = dialogs.settings.integrations
integrations.initialize()
assert integrations.mcp_access.currentData() == 'actions', 'existing clients keep working'
integrations.mcp_access.setCurrentIndex(integrations.mcp_access.findData('read'))
integrations.tg_users.setText('7, 8')
integrations.ok()
assert (conf.agent_api_access, conf.telegram_user_ids) == ('read', '7, 8')
conf.save_config()
saved = (Path(conf.configdir) / 'nagstamon.conf').read_text()
assert 'agent_api_access = read' in saved and 'telegram_user_ids = 7, 8' in saved
conf.agent_api_access = 'nonsense'
integrations.initialize()
assert integrations.mcp_access.currentData() == 'read'

questions = []
answer = QMessageBox.StandardButton.No
def warning(parent, title, text, *args):
    questions.append(text)
    return answer
QMessageBox.warning = staticmethod(warning)

action = dialogs.action
# nobody is there to close it
action.window.exec = lambda: 0
def save(name, kind, string):
    action.new()
    action.window.input_lineedit_name.setText(name)
    action.window.input_combobox_type.setCurrentText(kind)
    action.window.input_textedit_string.setPlainText(string)
    action.ok()
    app.processEvents()
kinds = [action.window.input_combobox_type.itemText(i) for i in range(action.window.input_combobox_type.count())]
command = next(kind for kind in kinds if kind.lower() == 'command')
save('safe', command, 'ping $HOST$')
assert 'safe' in conf.actions and not questions
save('risky', command, 'tool $PASSWORD$')
assert 'risky' not in conf.actions and len(questions) == 1
answer = QMessageBox.StandardButton.Yes
save('risky', command, 'tool $PASSWORD$')
assert 'risky' in conf.actions and len(questions) == 2

dialogs.settings.warn_about_keyring()
assert len(questions) == 2
conf.keyring_failed = True
dialogs.settings.warn_about_keyring()
dialogs.server.warn_about_keyring()
assert len(questions) == 3 and 'keyring' in questions[-1]

# text of an alert in a custom action and in a notification action
marker = Path(conf.configdir) / 'injected.txt'
text = 'x" & echo 1 > "' + str(marker) + '" & "$PASSWORD$'
info = dict.fromkeys(('host', 'service', 'address', 'monitor', 'monitor-cgi', 'username', 'comment-ack',
                      'comment-down', 'comment-submit'), 'x')
info.update({'status-info': text, 'password': 'fictitious'})
from Nagstamon.qui.widgets import treeview
started = []
real_popen = treeview.Popen
def popen(string, shell):
    started.append(string)
    return real_popen(string, shell=shell).wait()
treeview.Popen = popen
worker = statuswindow.servers_vbox.children()[0].table.worker
worker.execute_action({'string': 'echo "$STATUS-INFO$"', 'type': 'command', 'recheck': False}, info)
assert len(started) == 1 and 'fictitious' not in started[0] and not marker.exists(), started

# the debug log never gets the password, and only the monitor itself gets the login
from Nagstamon.servers import servers
logged, fetched = [], []
conf.debug_mode = True
worker.server.debug = lambda **options: logged.append(options['debug'])
servers['one'].fetch_url = lambda url, **options: fetched.append(options.get('no_auth', False))
info['server'] = 'one'
worker.execute_action({'string': 'echo -pw $PASSWORD$', 'type': 'command', 'recheck': False}, info)
for address in (servers['one'].monitor_url, 'https://other.example'):
    worker.execute_action({'string': address + '/$PASSWORD$', 'type': 'url', 'recheck': False}, info)
conf.debug_mode = False
del worker.server.debug, servers['one'].fetch_url
assert 'fictitious' in started[1] and len(logged) == 3 and 'fictitious' not in ''.join(logged), logged
assert fetched == [False, True], fetched

# services reached by a GMUD are shown before it is enabled
from datetime import datetime, timedelta
from Nagstamon.objects import GenericHost, GenericService
from Nagstamon.qui.qt import QDateTime
from Nagstamon.servers import servers
host = GenericHost()
host.name, host.status = 'db01', 'UP'
for number in range(10):
    item = GenericService()
    item.host, item.name, item.status = 'db01', f'Disk {number}', 'CRITICAL'
    item.server, item.scheduled_downtime, item.escalated = 'one', True, number == 0
    item.duration = item.last_check = '0d 0h 5m 0s'
    host.services[item.name] = item
servers['one'].hosts = {'db01': host}
conf.automatic_downtime_rule, conf.gmud_downtime_rules = '', '[]'
integrations.initialize()
slot = integrations.gmud_slots[0]
assert slot.preview.text().startswith('None right now')
slot.server.setCurrentIndex(slot.server.findData('one'))
slot.keywords.setPlainText('disk')
assert 'CRITICAL  db01: Disk 0' in slot.preview.text() and slot.preview.text().endswith('... and 2 more')

# a very long GMUD has to be confirmed
slot.enabled.setChecked(True)
slot.number.setText('GMUD-1')
asked = []
def question(parent, title, text, *args):
    asked.append(text)
    return answer
QMessageBox.question = staticmethod(question)
slot.end.setDateTime(QDateTime.currentDateTime().addDays(2))
assert integrations.validate() and not asked
slot.end.setDateTime(QDateTime.currentDateTime().addDays(400))
answer = QMessageBox.StandardButton.No
assert not integrations.validate() and len(asked) == 1
answer = QMessageBox.StandardButton.Yes
assert integrations.validate()

# an escalation is marked in the table
servers['one'].nagitems_filtered = {'hosts': {}, 'services': {'CRITICAL': list(host.services.values())}}
worker.fill_data_array(0, 0)
texts = [row[8] for row in worker.data_array]
assert len(texts) == 10 and len([text for text in texts if 'during automatic downtime' in text]) == 1, texts
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_gui_offers_limits_and_warns(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', GUI_SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
