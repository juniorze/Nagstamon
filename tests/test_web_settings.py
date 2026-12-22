# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
Settings, monitors and custom actions in DashManage: everything the window has, except what starts a program or needs a
file, and secrets are never told
"""

import os

import pytest

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

WRITE = '''
import json, threading
from pathlib import Path
from PyQt6.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QKeySequenceEdit, QLineEdit, QListWidget, QPlainTextEdit,
                             QRadioButton, QSlider, QTableWidget)
from Nagstamon.qui import web_monitors, web_settings
from Nagstamon.qui.web_panel import web
def call(method, *arguments):
    answers = []
    def work():
        try:
            answers.append(method(*arguments))
        except Exception as error:
            answers.append(error)
    threading.Thread(target=work, daemon=True).start()
    wait(lambda: answers)
    return answers[0]
def write(path, request):
    return call(web.write, path, request)
def get_entries():
    return {entry['name']: entry for tab in web_settings.read()['tabs'] for entry in tab['entries'] if entry['name']}
def change(values, *confirmed):
    return write('/api/settings', {'values': values, 'confirmed': list(confirmed)})
integrations = dialogs.settings.integrations
'''


def run(script, folder):
    from test_alert_table import run as run_window
    from test_reports_window import SETUP
    run_window(SETUP + WRITE + script, folder)


def test_every_option_of_the_window_is_in_the_page(tmp_path):
    run('''
answer = web_settings.read()
window = dialogs.settings.window
assert [tab['title'] for tab in answer['tabs']] == [window.tabs.tabText(number) for number in range(window.tabs.count())]
offered = {id(widget) for *_, widget in web_settings.find_widgets()} | {
    id(widget) for widget in integrations.get_fields().values()}
missing = []
for widget in window.tabs.findChildren((QAbstractSpinBox, QCheckBox, QComboBox, QKeySequenceEdit, QLineEdit, QListWidget,
                                        QPlainTextEdit, QRadioButton, QSlider, QTableWidget)):
    if id(widget) not in offered and not widget.objectName().startswith('qt_'):
        missing.append(widget.objectName() or widget)
# lists with a page of their own, programs, files, other platforms and the text for agents, which is read only
allowed = {'list_servers', 'list_actions', 'input_lineedit_debug_file', 'input_checkbox_use_system_keyring',
           'input_checkbox_enable_position_fix', 'input_checkbox_hide_macos_dock_icon', 'input_checkbox_start_at_login',
           'input_checkbox_notification_desktop', 'input_lineedit_custom_browser',
           *(f'input_lineedit_notification_custom_sound_{state}' for state in ('warning', 'critical', 'down')),
           *(f'input_lineedit_notification_action_{state}_string' for state in ('ok', 'warning', 'critical', 'down')),
           'input_lineedit_notification_custom_action_string', integrations.mcp_client, integrations.mcp_config}
assert set(missing) <= allowed, set(missing) - allowed
entries = get_entries()
for name in ('theme', 'filter_duration_value', 'reminder_minutes_1', 'columns', 'shortcut_search', 'history_days', 'priority_rules',
             'sla_start', 'tg_token', 'jira_url', 'downtime_services', 'gmud_3_end', 'runbooks_access', 'font_family'):
    assert name in entries, name
# nobody should have to read names of the code
assert not [entry['label'] for entry in entries.values() if '_' in entry['label'] or not entry['label']]
json.dumps(answer)
''', tmp_path)


def test_settings_of_the_fork_are_stored_all_or_none(tmp_path):
    run('''
seen = []
dialogs.settings.changed.connect(lambda: seen.append(1))
before = dict(conf.__dict__)
columns = [[key, key != 'attempt'] for key, _ in reversed(get_entries()['columns']['value'])]
good = {'message_lines': 2, 'columns': columns, 'shortcut_refresh': 'F7', 'history_days': 33, 'sla_start': '07:30',
        'sla_acknowledge_1': 15, 'reminder_minutes_2': 9, 'filter_duration_enabled': True, 'filter_duration_value': 4,
        'priority_rules': [{**{key: '' for key in web_settings.PATTERNS}, 'host': '^db', 'impact': 'high'}],
        'downtime_services': 'disk\\ncpu', 'tg_chats': '12', 'long_display': True}
for bad in ({'message_lines': 99}, {'columns': columns[1:]}, {'columns': [[key, False] for key, _ in columns]},
            {'shortcut_refresh': 'Ctrl+F'}, {'theme': 'x'}, {'sla_start': '27:00'}, {'priority_rules': [{'host': 'x'}]},
            {'webhook_enabled': True, 'webhook_url': 'ftp://x'}, {'inbound_enabled': True, 'inbound_secret': 'short'},
            {'dashboard_token': 'short'}, {'tg_enabled': 'yes'}, {'downtime_enabled': True}, {'font_size': 500},
            {'font_family': 'no such font'}, {'gmud_1_enabled': True}, {'re_host_pattern': '('}):
    answer = change({**good, **bad})
    assert isinstance(answer, ValueError), (bad, answer)
assert conf.__dict__ == before and not seen
assert integrations.history_days.value() == before['history_days']
answer = change(good)
assert answer == {'ok': True, 'note': ''}, answer
assert seen and conf.history_days == 33 and conf.filter_duration_enabled is True and conf.telegram_chat_ids == '12'
entries = get_entries()
for name, value in good.items():
    assert entries[name]['value'] == value, (name, entries[name]['value'], value)
assert 'history_days = 33' in Path(conf.configfile).read_text(encoding='utf-8')
dialogs.settings.show()
assert isinstance(change({'history_days': 34}), ValueError) and conf.history_days == 33
dialogs.settings.window.close()
''', tmp_path)


def test_long_change_window_is_a_question(tmp_path):
    run('''
from datetime import datetime, timedelta
assert 'fake' in [key for key, _ in get_entries()['gmud_1_server']['choices']]
end = (datetime.now() + timedelta(days=20)).strftime('%Y-%m-%dT%H:%M:%S')
values = {'gmud_1_enabled': True, 'gmud_1_server': 'fake', 'gmud_1_number': 'GMUD1', 'gmud_1_keywords': 'disk', 'gmud_1_end': end}
question = change(values)['question']
assert 'days' in question and get_entries()['gmud_1_enabled']['value'] is False
assert 'question' in change(values, 'something else')
assert change(values, question).get('ok') is True
assert get_entries()['gmud_1_enabled']['value'] is True
''', tmp_path)


def test_nothing_else_is_lost_if_one_setting_changes(tmp_path):
    """
    the window was never opened, so its widgets do not show what is stored
    """
    run('''
from datetime import datetime, timedelta
from Nagstamon.automatic_downtime import DowntimeRule, GmudRule, load_gmud_rules, save_gmud_rules
end = (datetime.now() + timedelta(days=2)).replace(microsecond=0)
conf.gmud_downtime_rules = save_gmud_rules((GmudRule(True, 'fake', 'GMUD1', ('disk',), end.isoformat()),))
conf.automatic_downtime_rule = DowntimeRule(True, 'fake', ('cpu',), '21:00', '05:00').to_config()
assert load_gmud_rules(conf.gmud_downtime_rules)[0].number == 'GMUD1'
assert change({'message_lines': 3}).get('ok') is True
assert load_gmud_rules(conf.gmud_downtime_rules)[0].number == 'GMUD1'
assert DowntimeRule.from_config(conf.automatic_downtime_rule).services == ('cpu',)
# from now on everything has its complete form
after = dict(conf.__dict__)
assert change({'message_lines': 2}).get('ok') is True
assert {name for name in after if after[name] != conf.__dict__[name] and isinstance(after[name], (str, int))} == {'message_lines'}
''', tmp_path)


def test_secrets_are_set_but_never_told(tmp_path):
    run('''
secret = 'VerySecret-0123456789-VerySecret-0123456789'
values = {'tg_token': secret, 'jira_url': 'https://jira.example', 'jira_email': 'a@example.org', 'jira_token': secret,
          'webhook_url': f'https://hook.example/?key={secret}', 'teams_url': f'https://teams.example/{secret}',
          'dashboard_token': secret}
assert change(values).get('ok') is True
assert conf.jira_token == secret and conf.dashboard_token == secret
entries = get_entries()
assert secret not in json.dumps(web_settings.read())
assert all(entries[name]['kind'] == 'secret' and entries[name]['stored'] for name in values if name not in ('jira_url', 'jira_email'))
# whoever only has the page can not send a stored secret somewhere else
answer = change({'jira_url': 'https://evil.example'})
assert isinstance(answer, ValueError) and 'again' in str(answer) and conf.jira_url == 'https://jira.example'
assert change({'jira_url': 'https://other.example', 'jira_token': 'another'}).get('ok') is True
assert change({'jira_token': ''}).get('ok') is True and not conf.jira_token
assert change({'jira_url': 'https://third.example'}).get('ok') is True
''', tmp_path)


def test_monitors(tmp_path):
    run('''
def save(name, values, copy=False, *confirmed):
    return write('/api/form', {'kind': 'monitor', 'id': name, 'copy': copy, 'values': values, 'confirmed': list(confirmed)})
def read(name='', copied=''):
    return call(web.get_page, '/api/form/monitor', {'id': name, 'copy': copied})
fields = {entry['name']: entry for entry in read()['fields']}
# the defaults of a new monitor have a password which nobody entered
assert not [name for name, entry in fields.items() if entry.get('stored')]
assert save('', {'type': 'Nagios', 'name': 'no password', 'enabled': False, 'monitor_url': 'https://a.example',
                 'monitor_cgi_url': 'https://a.example/cgi'}).get('ok') is True
assert write('/api/delete', {'kind': 'monitor', 'id': 'no password'}) == {'ok': True}
assert fields['password']['kind'] == 'secret' and 'Basic' in fields['password']['needs']['authentication']
assert 'Zabbix' not in fields['monitor_cgi_url']['needs']['type']
assert all(entry['label'] and entry['label'] != name for name, entry in fields.items())
values = {'type': 'Nagios', 'name': 'new one', 'enabled': False, 'monitor_url': 'https://nagios.example/nagios/',
          'monitor_cgi_url': 'https://nagios.example/cgi', 'username': 'me', 'password': 'VerySecret', 'save_password': True}
assert save('', values).get('ok') is True
server = conf.servers['new one']
assert server.password == 'VerySecret' and server.monitor_url == 'https://nagios.example/nagios'
assert 'VerySecret' not in json.dumps(read('new one')) and 'VerySecret' not in json.dumps(read('new one', '1'))
for bad in ({'name': ''}, {'name': 'fake'}, {'type': 'x'}, {'timeout': -5}, {'password': 5}, {'nothing': 1},
            {'monitor_url': 'https://evil.example/nagios'}, {'custom_cert_ca_file': '//evil/share/ca.pem'}):
    assert isinstance(save('new one', bad), ValueError), bad
assert isinstance(save('new one', {'name': 'copy', 'monitor_cgi_url': 'https://evil.example'}, True), ValueError)
assert conf.servers['new one'].monitor_url == 'https://nagios.example/nagios' and 'copy' not in conf.servers
question = save('new one', {'ignore_cert': True})['question']
assert not conf.servers['new one'].ignore_cert
assert save('new one', {'ignore_cert': True}, False, question).get('ok') is True and conf.servers['new one'].ignore_cert
assert save('new one', {'name': 'renamed'}).get('ok') is True
assert 'new one' not in conf.servers and conf.servers['renamed'].password == 'VerySecret'
folder = Path(conf.configdir, 'servers')
assert [path.name for path in folder.glob('server_*') if 'renamed' in path.name] and not list(folder.glob('server_new*'))
assert write('/api/delete', {'kind': 'monitor', 'id': 'renamed'}) == {'ok': True}
assert 'renamed' not in conf.servers and not list(folder.glob('server_renamed*'))
assert isinstance(write('/api/delete', {'kind': 'monitor', 'id': 'renamed'}), ValueError)
''', tmp_path)


def test_custom_actions_never_start_a_program(tmp_path):
    run('''
def save(name, values, copy=False):
    return write('/api/form', {'kind': 'action', 'id': name, 'copy': copy, 'values': values})
assert save('', {'name': 'wiki', 'type': 'Browser', 'string': 'https://wiki.example/$HOST$'}).get('ok') is True
assert conf.actions['wiki'].type == 'browser' and conf.actions['wiki'].monitor_type == ''
for bad in ({'type': 'Command'}, {'string': 'calc.exe'}, {'string': 'file:///c:/x'}, {'string': 'javascript:1'},
            {'string': 'https://evil.example/$PASSWORD$'}, {'name': ''}):
    assert isinstance(save('wiki', bad), ValueError), bad
assert conf.actions['wiki'].string == 'https://wiki.example/$HOST$'
assert save('wiki', {'name': 'copy'}, True).get('ok') is True and {'wiki', 'copy'} <= set(conf.actions)
from Nagstamon.config import Action
conf.actions['program'] = Action(name='program', type='command', string='calc.exe')
assert isinstance(call(web.get_page, '/api/form/action', {'id': 'program'}), ValueError)
assert isinstance(save('program', {'description': 'x'}), ValueError)
table = web.get_page('/api/page/actions', {})['tables'][0]
assert 'calc.exe' not in json.dumps(table) and table['buttons'][table['ids'].index('program')] == []
# one of two: the page only sends the chosen one
windows = {field['name']: field for field in call(web.get_page, '/api/form/action', {'id': 'copy'})['fields'] if field['kind'] == 'radio'}
assert {name: field['value'] for name, field in windows.items()} == {'close_popwin': True, 'leave_popwin_open': False}, windows
assert len({field['set'] for field in windows.values()}) == 1 and all(field['label'] for field in windows.values())
assert isinstance(save('copy', {'close_popwin': False}), ValueError) and isinstance(save('copy', {'leave_popwin_open': 'yes'}), ValueError)
assert save('copy', {'leave_popwin_open': True}).get('ok') is True
assert conf.actions['copy'].leave_popwin_open is True and conf.actions['copy'].close_popwin is False
assert write('/api/delete', {'kind': 'action', 'id': 'copy'}) == {'ok': True} and 'copy' not in conf.actions
''', tmp_path)
