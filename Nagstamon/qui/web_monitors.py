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
Forms of the monitors and of the custom actions for DashManage, taken from the windows which know them

Secrets may be set or removed, but are never told. What starts a program is only changed in the window. All of this runs
in the thread of the window.
"""

from copy import deepcopy
from urllib.parse import quote, urlsplit

from Nagstamon.config import Action, conf, Server
from Nagstamon.qui.dialogs import dialogs
from Nagstamon.qui.dialogs.dialog import KEYRING_WARNING
from Nagstamon.qui.qt import QGroupBox, QLineEdit
from Nagstamon.qui.web_settings import get_radio_group, has_secret, is_text, KINDS, refuse_open_window, SettingsError
from Nagstamon.web_forms import Question

# switches which only fold the window
SKIPPED = ('show_options',)
# the window shows it as text, but whoever knows it is logged in
SECRETS = ('password', 'proxy_password', 'autologin_key')
FILES = ('custom_cert_ca_file', 'client_cert_file', 'client_key_file')
# secret -> addresses it is sent to
SENT_TO = {'password': ('monitor_url', 'monitor_cgi_url', 'idp_ecp_endpoint'), 'autologin_key': ('monitor_url',),
           'proxy_password': ('proxy_address',)}
LABELS = {'client_cert_file': 'Client certificate, PEM file on this computer',
          'client_key_file': 'Client key, PEM file without password', 'custom_cert_ca_file': 'CA file on this computer',
          'authentication': 'Authentication', 'type': 'Type', 'timeout': 'Timeout, seconds', 'string': 'URL',
          'description': 'Description', 'monitor_type': 'Monitor type', 'name': 'Name'}
# the window has them in this order, but its widgets are found in any
FIRST = ('enabled', 'type', 'name', 'description', 'monitor_type', 'string', 'monitor_url', 'monitor_cgi_url', 'authentication',
         'username', 'password', 'save_password', 'idp_ecp_endpoint', 'use_autologin', 'autologin_key', 'timeout', 'ignore_cert',
         'custom_cert_use', 'custom_cert_ca_file', 'client_cert_file', 'client_key_file', 'use_proxy', 'use_proxy_from_os',
         'proxy_address', 'proxy_username', 'proxy_password')
WITHOUT_LOGIN = ('Kerberos', 'Web')
COMMAND = 'Command'
IGNORE = 'Without checking the certificate somebody between this computer and the monitor can read the password. ' \
         'Ignore it nevertheless?'


def find_fields(dialog):
    """
    [(name, kind, widget)] in the order of the window
    """
    found = []
    for attribute, widget in vars(dialog.window).items():
        _, _, rest = attribute.partition('input_')
        part, _, name = rest.partition('_')
        if attribute.startswith('input_') and name not in SKIPPED:
            # an address may have a user and a password
            secret = name in SECRETS or part == 'lineedit' and name != 'name' and has_secret(widget.text())
            found.append((name, 'secret' if secret else 'lines' if part == 'textedit' else KINDS[part], widget))
    # what belongs to a group is there together anyway
    return sorted(found, key=lambda entry: (get_group(entry[2], dialog.window) != '', FIRST.index(entry[0]) if entry[0] in FIRST
                                            else len(FIRST), entry[0].endswith('_reverse')))


def get_needs(dialog):
    """
    widget -> {name of another field: values it needs to have}
    """
    names = {id(widget): name for name, _, widget in find_fields(dialog)}
    needs = {}

    def add(widget, name, values):
        inside = [widget] if id(widget) in names else [other for _, _, other in find_fields(dialog)
                                                       if widget.isAncestorOf(other)]
        for other in inside:
            needs.setdefault(names[id(other)], {})[name] = values
    for widget, types in dialog.VOLATILE_WIDGETS.items():
        add(widget, 'type', types)
    for box, widgets in dialog.TOGGLE_DEPS.items():
        for widget in widgets if id(box) in names else ():
            add(widget, names[id(box)], [box not in dialog.TOGGLE_DEPS_INVERTED])
    return needs


def get_label(dialog, name, kind, widget):
    if name in LABELS:
        return LABELS[name]
    if kind in ('check', 'radio'):
        return widget.text().replace('&', '')
    label = dialog.window.__dict__.get(f'label_{name}')
    return label.text().rstrip(':').replace('&', '') if label else name.replace('_', ' ').capitalize()


def get_group(widget, window):
    box = widget.parentWidget()
    while box is not None and box is not window and not (isinstance(box, QGroupBox) and box.title()):
        box = box.parentWidget()
    return box.title().rstrip(':') if isinstance(box, QGroupBox) else ''


def get_value(kind, widget):
    if kind in ('check', 'radio'):
        return widget.isChecked()
    if kind == 'choice':
        return widget.currentText()
    if kind == 'number':
        return widget.value()
    return '' if kind == 'secret' else widget.toPlainText() if kind == 'lines' else widget.text()


def describe(dialog, name, kind, widget, needs):
    entry = {'name': name, 'kind': kind, 'label': get_label(dialog, name, kind, widget), 'value': get_value(kind, widget),
             'help': widget.toolTip(), 'group': get_group(widget, dialog.window), 'needs': needs.get(name, {})}
    if kind == 'choice':
        entry['choices'] = [[widget.itemText(number)] * 2 for number in range(widget.count())]
    elif kind == 'number':
        entry.update(min=widget.minimum(), max=widget.maximum())
    elif kind == 'radio':
        entry['set'] = get_radio_group(widget)
    elif kind == 'secret':
        entry['stored'] = bool(widget.text())
    elif isinstance(widget, QLineEdit):
        entry['hint'] = widget.placeholderText()
    return entry


def store_values(dialog, values):
    """
    checked and put into the widgets, all of them or none
    """
    fields = {name: (kind, widget) for name, kind, widget in find_fields(dialog)}
    if not isinstance(values, dict):
        raise SettingsError('nothing was changed')
    for name, value in values.items():
        if name not in fields:
            raise SettingsError('unknown setting')
        kind, widget = fields[name]
        if kind == 'check':
            fine = isinstance(value, bool)
        elif kind == 'radio':
            # the others of its group are switched off by the chosen one
            fine = value is True
        elif kind == 'choice':
            fine = isinstance(value, str) and widget.findText(value) >= 0
        elif kind == 'number':
            fine = type(value) is int and widget.minimum() <= value <= widget.maximum()
        else:
            fine = is_text(value, kind == 'lines')
        if not fine:
            raise SettingsError(f'{get_label(dialog, name, kind, widget)}: this can not be used')
    for name, value in values.items():
        kind, widget = fields[name]
        if kind in ('check', 'radio'):
            widget.setChecked(value)
        elif kind == 'choice':
            widget.setCurrentText(value)
        elif kind == 'number':
            widget.setValue(value)
        elif kind == 'lines':
            widget.setPlainText(value)
        else:
            widget.setText(value)


# --- monitors

def load_monitor(name, copied):
    refuse_open_window()
    dialog = dialogs.server
    if dialog.window.isVisible():
        raise SettingsError('A monitor is open in the window of Nagstamon, close it first')
    if name and name not in conf.servers:
        raise SettingsError('This monitor does not exist anymore')
    dialog.previous_server_conf = None
    dialog.mode = 'copy' if copied else 'edit' if name else 'new'
    if dialog.mode == 'edit':
        dialog.server_conf = conf.servers[name]
        dialog.previous_server_conf = deepcopy(dialog.server_conf)
    else:
        dialog.server_conf = deepcopy(conf.servers[name]) if name else Server()
        if name:
            dialog.server_conf.name = f'Copy of {name}'
        else:
            # the default ones were entered by nobody, so the page must not call them stored
            dialog.server_conf.password = dialog.server_conf.proxy_password = ''
    dialog.fill_widgets()
    return dialog


def read_monitor(name, copied):
    dialog = load_monitor(name, copied)
    needs = get_needs(dialog)
    # the same as DialogServer.toggle_authentication()
    ways = [dialog.window.input_combobox_authentication.itemText(number)
            for number in range(dialog.window.input_combobox_authentication.count())]
    login = [way for way in ways if way not in WITHOUT_LOGIN]
    for field, allowed in (('password', login), ('save_password', login),
                           ('username', [way for way in login if way != 'Bearer']), ('idp_ecp_endpoint', ['ECP']),
                           ('custom_cert_use', [way for way in ways if way != 'Web'])):
        needs.setdefault(field, {})['authentication'] = allowed
    return {'title': f'Copy of {name}' if copied else name or 'New monitor',
            'note': 'With the authentication Bearer the password is the API token, for the type External it is the '
                    'secret of the messages. Files are chosen more easily in the window.',
            'fields': [describe(dialog, *field, needs) for field in find_fields(dialog)]}


def get_host(address):
    try:
        parts = urlsplit(address)
        return parts.scheme, parts.netloc
    except ValueError:
        return None


def save_monitor(name, copied, values, confirmed=()):
    dialog = load_monitor(name, copied)
    before = {field: widget.text() for field, _, widget in find_fields(dialog) if isinstance(widget, QLineEdit)}
    ignored = dialog.window.input_checkbox_ignore_cert.isChecked()
    store_values(dialog, values)
    window = dialog.window
    if not dialog.get_name():
        raise SettingsError('Name: every monitor needs one')
    if dialog.is_name_used():
        raise SettingsError(f'The name "{dialog.get_name()}" is already used')
    for secret, addresses in SENT_TO.items():
        for address in addresses:
            changed = values.get(address, before[address])
            if before[secret] and not values.get(secret) and secret not in values and \
                    get_host(changed) != get_host(before[address]):
                raise SettingsError(f'{get_label(dialog, address, "text", window.__dict__[f"input_lineedit_{address}"])}: '
                                    'enter the password or key again, it would be sent to the new address')
    for field in FILES:
        if values.get(field, '').replace('\\', '/').startswith('//'):
            raise SettingsError(f'{LABELS[field]}: files of other computers have to be chosen in the window')
    if window.input_checkbox_ignore_cert.isChecked() and not ignored and IGNORE not in confirmed:
        raise Question(IGNORE)
    note = dialog.store()
    return ' '.join(filter(None, (note, KEYRING_WARNING if conf.__dict__.get('keyring_failed') else '')))


def delete_monitor(name):
    refuse_open_window()
    if name not in conf.servers:
        raise SettingsError('This monitor does not exist anymore')
    dialogs.settings.remove_server(name)
    dialogs.settings.update_list.emit('list_servers', 'servers', '')


# --- custom actions

def load_action(name, copied):
    refuse_open_window()
    dialog = dialogs.action
    if dialog.window.isVisible():
        raise SettingsError('An action is open in the window of Nagstamon, close it first')
    if name and name not in conf.actions:
        raise SettingsError('This action does not exist anymore')
    if name and conf.actions[name].type.lower() == 'command':
        raise SettingsError('Actions which start a program are only changed in the window')
    dialog.previous_action_conf = None
    dialog.mode = 'copy' if copied else 'edit' if name else 'new'
    if dialog.mode == 'edit':
        dialog.action_conf = conf.actions[name]
        dialog.previous_action_conf = deepcopy(dialog.action_conf)
    else:
        dialog.action_conf = deepcopy(conf.actions[name]) if name else Action()
        if name:
            dialog.action_conf.name = f'Copy of {name}'
    dialog.fill_widgets()
    return dialog


def read_action(name, copied):
    dialog = load_action(name, copied)
    needs, fields = get_needs(dialog), []
    for field in find_fields(dialog):
        entry = describe(dialog, *field, needs)
        if entry['name'] == 'type':
            entry['choices'] = [choice for choice in entry['choices'] if choice[0] != COMMAND]
        fields.append(entry)
    return {'title': f'Copy of {name}' if copied else name or 'New action',
            'note': 'It is offered in the menu of the alerts in Nagstamon. Names like $HOST$ and $SERVICE$ are filled in. '
                    'Actions which start a program are only changed in the window.', 'fields': fields}


def save_action(name, copied, values, confirmed=()):
    dialog = load_action(name, copied)
    store_values(dialog, values)
    window, wanted = dialog.window, dialog.window.input_lineedit_name.text().strip()
    text = window.input_textedit_string.toPlainText().strip()
    if window.input_combobox_type.currentText() == COMMAND:
        raise SettingsError('Actions which start a program are only changed in the window')
    if not text.lower().startswith(('http://', 'https://', '$monitor$', '$monitor-cgi$')):
        raise SettingsError('URL: it has to begin with http:// or https://')
    if '$PASSWORD$' in text and '$PASSWORD$' not in dialog.action_conf.string:
        raise SettingsError('URL: a password is only put into an address in the window')
    if not wanted:
        raise SettingsError('Name: every action needs one')
    if wanted in conf.actions and not (dialog.mode == 'edit' and wanted == name):
        raise SettingsError(f'The name "{wanted}" is already used')
    if '$PASSWORD$' in text and get_host(text) != get_host(dialog.action_conf.string):
        raise SettingsError('URL: with a password in it, it is only changed in the window')
    dialog.store()
    return ''


def delete_action(name):
    refuse_open_window()
    if name not in conf.actions:
        raise SettingsError('This action does not exist anymore')
    conf.actions.pop(name)
    dialogs.settings.update_list.emit('list_actions', 'actions', '')
    conf.delete_file('actions', f'action_{quote(name, safe="")}.conf')


FORMS = {'monitor': (read_monitor, save_monitor, delete_monitor), 'action': (read_action, save_action, delete_action)}
