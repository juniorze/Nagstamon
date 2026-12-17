"""
the dialogs ask for an API token and not for a password if a token is used - run in a subprocess of their own
"""

from test_alert_table import pytestmark, run  # noqa: F401


def test_server_dialog_asks_for_a_token(tmp_path):
    run('''
w = dialogs.server.window
def use(kind, authentication):
    w.input_combobox_type.setCurrentText(kind)
    w.input_combobox_authentication.setCurrentText(authentication)
    dialogs.server.toggle_type(); dialogs.server.toggle_authentication()
hidden = lambda widget: widget.isHidden()
use('Zabbix', 'Bearer')
assert w.label_password.text() == 'API token:' and hidden(w.input_lineedit_username) and hidden(w.label_username)
assert not hidden(w.input_lineedit_password) and not hidden(w.input_checkbox_save_password)
assert not hidden(w.label_token_help) and 'read permission' in w.label_token_help.text()
use('Zabbix', 'Basic')
assert w.label_password.text() == 'Password:' and not hidden(w.input_lineedit_username) and hidden(w.label_token_help)
use('Dynatrace', 'Bearer')
assert w.label_password.text() == 'API token:' and hidden(w.label_token_help)
use('Nagios', 'Web') if w.input_combobox_authentication.findText('Web') >= 0 else None
use('Nagios', 'Kerberos') if w.input_combobox_authentication.findText('Kerberos') >= 0 else None
if w.input_combobox_authentication.currentText() in ('Web', 'Kerberos'):
    assert hidden(w.input_lineedit_username) and hidden(w.input_lineedit_password)
''', tmp_path)


def test_authentication_dialog_asks_for_a_token(tmp_path):
    run('''
d = dialogs.authentication; d.server = server
conf.servers[server.name].authentication = 'bearer'; server.login_problem = 'The API token has expired.'
d.initialize(); w = d.window
assert w.label_password.text() == 'API token:' and w.input_lineedit_username.isHidden() and w.label_username.isHidden()
assert 'expired' in w.windowTitle()
conf.servers[server.name].authentication = 'basic'; server.login_problem = ''
d.initialize()
assert w.label_password.text() == 'Password:' and not w.input_lineedit_username.isHidden()
''', tmp_path)
