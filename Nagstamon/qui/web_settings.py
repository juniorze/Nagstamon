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
All tabs of the settings as data for DashManage, taken from the window which knows their names and limits

Told by their names only and changed in the window only, because a page in the browser should not decide about them:
commands and programs which this computer starts, and files. Secrets may be set or removed, but are never told. All of
this runs in the thread of the window.
"""

import re
from urllib.parse import urlsplit

from Nagstamon import agent_api
from Nagstamon.config import conf, CONFIG_STRINGS
from Nagstamon.desk_options import DESKS
from Nagstamon.priority import IMPACTS, MAX_RULES, PATTERNS
from Nagstamon.qui.constants import HEADERS_HEADERS_KEYS, HEADERS_KEYS_HEADERS
from Nagstamon.qui.dialogs import dialogs
from Nagstamon.qui.dialogs.settings_integrations import default_config_dir
from Nagstamon.qui.globals import font_default
from Nagstamon.qui.qt import (QCheckBox,
                              QComboBox,
                              QDateTime,
                              QDateTimeEdit,
                              QFont,
                              QFontDatabase,
                              QFormLayout,
                              QGroupBox,
                              QKeySequence,
                              QKeySequenceEdit,
                              QLabel,
                              QLineEdit,
                              QListWidget,
                              QPlainTextEdit,
                              Qt,
                              QTableWidget,
                              QTime,
                              QTimeEdit,
                              QWidget)
from Nagstamon.shortcuts import load_shortcuts
from Nagstamon.table_columns import load_columns
from Nagstamon.web_forms import Question

KINDS = {'checkbox': 'check', 'radiobutton': 'radio', 'lineedit': 'text', 'spinbox': 'number', 'slider': 'number',
         'combobox': 'choice', 'button': 'color'}
ONLY_WINDOW = re.compile(r'custom_browser|debug_file|use_system_keyring|start_at_login|notification_custom_sound_.*|'
                         r'notification_action_.*_string|notification_custom_action_string')
COLOR = re.compile(r'#[0-9a-fA-F]{6}')
MAX_TEXT, MAX_LINES = 1000, 500
MIN_FONT, MAX_FONT = 5, 40
MIN_TOKEN = 32
MOMENT = "yyyy-MM-dd'T'HH:mm:ss"
# of widgets without a text of their own
LABELS = {'update_interval_seconds': 'Update interval, seconds', 'default_sort_field': 'Sort by',
          'default_sort_order': 'Sort order', 'systray_offset': 'Offset of the window',
          'fullscreen_display': 'Screen for fullscreen', 'grid_alternation_intensity': 'Intensity of alternation',
          'notification_custom_action_separator': 'Separator between events', 'theme': 'Theme',
          'columns': 'Shown columns, from left to right', 'mcp_access': 'Agents may',
          'sla_day_0': 'Service on Monday', 'sla_day_1': 'Service on Tuesday', 'sla_day_2': 'Service on Wednesday',
          'sla_day_3': 'Service on Thursday', 'sla_day_4': 'Service on Friday', 'sla_day_5': 'Service on Saturday',
          'sla_day_6': 'Service on Sunday', 'filter_duration_operator': 'Duration is',
          'filter_duration_value': 'Duration', 'filter_duration_unit': 'Unit of the duration',
          'filter_attempt_operator': 'Attempt is', 'filter_attempt_value': 'Attempt'}
# widgets of other platforms are hidden for good, others only because something is switched off
PLATFORM = ('enable_position_fix', 'hide_macos_dock_icon', 'notification_desktop')
# made in the browser, which can copy it - it is never told again
GENERATED = ('dashboard_token', 'inbound_secret')
# behind which field: (kind of request, its value, text, question)
SEND = 'This really sends something with the stored settings. Go on?'
BUTTONS = {
    'check_for_new_version': (('entry', 'check_version', 'Check for new version now', ''),),
    'notify_message_change': (('entry', 'history_backup', 'Save copy...', ''),
                              ('entry', 'history_restore', 'Restore copy...', ''),
                              ('do', 'clear_history', 'Delete history', 'The whole history will be deleted and can not be '
                                                                        'brought back. Continue?')),
    'tg_commands': (('test', 'telegram', 'Send test message', SEND),),
    'webhook_details': (('test', 'webhook', 'Send test event', SEND),),
    'teams_url': (('test', 'teams', 'Send test card', SEND),),
    'slack_channels': (('test', 'slack', 'Send test message', SEND),),
    'mail_graph_secret': (('test', 'mail', 'Send test e-mail', SEND),),
    'jira_issue_type': (('test', 'jira', 'Check login', ''),),
    'glpi_group': (('test', 'glpi', 'Check login', ''),),
    'servicenow_group': (('test', 'servicenow', 'Check login', ''),),
    'auto_resolve_minutes': (('test', 'auto_tickets', 'Show simulation', ''),),
    'runbooks_access': (('entry', 'automation_rules', 'Edit automation rules...', ''),),
    **{fields[-1][0]: (('test', platform, 'Check login', ''),) for platform, (_, fields) in DESKS.items()}}


class SettingsError(ValueError):
    pass


# filters by an expression are three widgets each
EXPRESSION = re.compile(r're_(.+)_(enabled|pattern|reverse)')
PARTS = {'enabled': 'Filter by {}', 'pattern': 'Expression for {}', 'reverse': 'Hide what does not fit to the {}'}


def get_label(name, kind, widget):
    expression = EXPRESSION.fullmatch(name)
    if expression:
        return PARTS[expression[2]].format(expression[1].replace('_', ' '))
    if name in LABELS:
        return LABELS[name]
    if kind in ('check', 'radio') and widget.text():
        return widget.text().replace('&', '')
    for start in ('color_', 'defaults_'):
        if name.startswith(start):
            return name[len(start):].replace('_', ' ').capitalize()
    return find_label(widget) or name.replace('_', ' ').capitalize()


def find_label(widget):
    """
    what stands beside it in the window, empty if nothing does
    """
    if widget.accessibleName():
        return widget.accessibleName()
    window = widget.parentWidget()
    label = next((label for label in window.findChildren(QLabel) if label.buddy() is widget), None)
    layout = window.layout()
    if label is None and isinstance(layout, QFormLayout):
        for row in range(layout.rowCount()):
            field = layout.itemAt(row, QFormLayout.ItemRole.FieldRole)
            title = layout.itemAt(row, QFormLayout.ItemRole.LabelRole)
            inside = field and (field.widget() is widget or field.layout() and field.layout().indexOf(widget) >= 0)
            if inside and title and title.widget():
                label = title.widget()
    return label.text().rstrip(':').replace('&', '') if label else ''


def get_group(widget, page):
    box = widget.parentWidget()
    while box is not page and not isinstance(box, QGroupBox):
        number = dialogs.settings.integrations.gmud_slots.index(box) + 1 \
            if box in dialogs.settings.integrations.gmud_slots else 0
        if number:
            return f'GMUD {number}'
        box = box.parentWidget()
    return box.title().rstrip(':') if box is not page else ''


def find_widgets():
    """
    [(tab, group, name, kind, widget)] in the order of the tabs - without those the window keeps for itself
    """
    window, found = dialogs.settings.window, []
    for number in range(window.tabs.count()):
        page = window.tabs.widget(number)
        for widget in page.findChildren(QWidget):
            _, _, rest = widget.objectName().partition('input_')
            part, _, name = rest.partition('_')
            if not widget.objectName().startswith('input_') or part not in KINDS or name not in conf.__dict__:
                continue
            if ONLY_WINDOW.fullmatch(name) or name in PLATFORM and widget.isHidden():
                continue
            found.append((window.tabs.tabText(number), get_group(widget, page), name, KINDS[part], widget))
    # an expression stands below its own switch
    places = {name: number for number, (_, _, name, _, _) in enumerate(found)}

    def get_place(entry):
        expression = EXPRESSION.fullmatch(entry[2])
        return (places[f're_{expression[1]}_enabled'], list(PARTS).index(expression[2])) if expression else (places[entry[2]], 0)
    return sorted(found, key=get_place)


# --- widgets of the fork, which have no name in the .ui

def get_kind(widget):
    if isinstance(widget, QCheckBox):
        return 'check'
    if isinstance(widget, QComboBox):
        return 'choice'
    if isinstance(widget, QListWidget):
        return 'order'
    if isinstance(widget, QTableWidget):
        return 'rows'
    if isinstance(widget, QKeySequenceEdit):
        return 'text'
    if isinstance(widget, QPlainTextEdit):
        return 'lines'
    if isinstance(widget, QTimeEdit):
        return 'time'
    if isinstance(widget, QDateTimeEdit):
        return 'datetime'
    if isinstance(widget, QLineEdit):
        return 'secret' if widget.echoMode() == QLineEdit.EchoMode.Password or has_secret(widget.text()) else 'text'
    return 'number'


def has_secret(text):
    """
    addresses of webhooks often have their key in it
    """
    if '://' not in text:
        return False
    try:
        address = urlsplit(text)
    except ValueError:
        return True
    return bool(address.query or address.username or address.password)


def get_choices(widget):
    """
    [(as text, as the user reads it)]
    """
    return [[str(widget.itemData(number)), widget.itemText(number)] for number in range(widget.count())]


def get_extra_value(kind, widget):
    if kind == 'check':
        return widget.isChecked()
    if kind == 'choice':
        return str(widget.currentData())
    if kind == 'order':
        return [[key, visible] for key, visible in dialogs.settings.integrations.selected_columns()]
    if kind == 'rows':
        return dialogs.settings.integrations.priority.get_rules()
    if kind == 'time':
        return widget.time().toString('HH:mm')
    if kind == 'datetime':
        return widget.dateTime().toString(MOMENT)
    if kind == 'number':
        return widget.value()
    if kind == 'secret':
        return ''
    if isinstance(widget, QKeySequenceEdit):
        return widget.keySequence().toString()
    return widget.toPlainText() if kind == 'lines' else widget.text()


def set_extra_value(kind, widget, value):
    if kind == 'check':
        widget.setChecked(value)
    elif kind == 'choice':
        widget.setCurrentIndex([key for key, _ in get_choices(widget)].index(value))
    elif kind == 'order':
        for row, (key, visible) in enumerate(value):
            widget.item(row).setData(Qt.ItemDataRole.UserRole, key)
            widget.item(row).setText(HEADERS_KEYS_HEADERS[key])
            widget.item(row).setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
    elif kind == 'rows':
        widget.setRowCount(0)
        for rule in value:
            dialogs.settings.integrations.priority.add_rule(rule)
    elif kind == 'time':
        widget.setTime(QTime.fromString(value, 'HH:mm'))
    elif kind == 'datetime':
        widget.setDateTime(QDateTime.fromString(value, MOMENT))
    elif kind == 'number':
        widget.setValue(value)
    elif isinstance(widget, QKeySequenceEdit):
        widget.setKeySequence(QKeySequence(value))
    elif kind == 'lines':
        widget.setPlainText(value)
    else:
        widget.setText(value)


def is_text(value, lines=False):
    return isinstance(value, str) and len(value) <= MAX_TEXT * (20 if lines else 1) and all(
        line.isprintable() for line in (value.split('\n') if lines else [value]))


def check_extra(name, kind, widget, value):
    label = get_label(name, kind, widget)
    if kind == 'check':
        fine = isinstance(value, bool)
    elif kind == 'choice':
        fine = value in [key for key, _ in get_choices(widget)]
    elif kind == 'order':
        known = sorted(key for key, _ in load_columns(''))
        fine = isinstance(value, list) and all(isinstance(entry, list) and len(entry) == 2 and isinstance(
            entry[0], str) and isinstance(entry[1], bool) for entry in value) and sorted(key for key, _ in value) == known
    elif kind == 'rows':
        fine = isinstance(value, list) and len(value) <= MAX_RULES and all(
            isinstance(rule, dict) and set(rule) == {*PATTERNS, 'impact'} and all(map(is_text, rule.values())) and
            rule['impact'] in IMPACTS for rule in value)
    elif kind == 'time':
        fine = is_text(value) and QTime.fromString(value, 'HH:mm').isValid()
    elif kind == 'datetime':
        fine = is_text(value) and QDateTime.fromString(value, MOMENT).isValid()
    elif kind == 'number':
        if type(value) is not int or not widget.minimum() <= value <= widget.maximum():
            raise SettingsError(f'{label}: a number from {widget.minimum()} to {widget.maximum()} is needed')
        fine = True
    elif isinstance(widget, QKeySequenceEdit):
        fine = is_text(value) and (not value or bool(QKeySequence(value).toString()))
    else:
        fine = is_text(value, kind == 'lines')
    if name == 'dashboard_token' and fine and value and len(value) < MIN_TOKEN:
        raise SettingsError(f'{label}: use "New", a short one could be guessed')
    if not fine:
        raise SettingsError(f'{label}: this can not be used')


def describe_extra(name, widget):
    kind = get_kind(widget)
    entry = {'name': name, 'kind': kind, 'label': get_label(name, kind, widget), 'value': get_extra_value(kind, widget),
             'help': widget.toolTip()}
    if kind == 'number':
        entry.update(min=widget.minimum(), max=widget.maximum(), unit=(widget.prefix() + widget.suffix()).strip())
        if widget.specialValueText():
            entry['unit'] = ', '.join(filter(None, (entry['unit'], f'{widget.minimum()}: {widget.specialValueText()}')))
    elif kind == 'choice':
        entry['choices'] = get_choices(widget)
    elif kind == 'order':
        entry.update(titles={key: HEADERS_KEYS_HEADERS[key] for key, _ in entry['value']},
                     default=[list(column) for column in load_columns('')])
    elif kind == 'rows':
        entry.update(limit=MAX_RULES, ordered=True, columns=[
            {'name': key, 'label': key.capitalize(), 'kind': 'text'} for key in PATTERNS] + [
            {'name': 'impact', 'label': 'Impact', 'kind': 'choice', 'choices': [[key, key] for key in IMPACTS]}])
    elif kind == 'secret':
        entry.update(stored=bool(widget.text()), generate=name in GENERATED)
    if name.startswith('shortcut_'):
        entry['default'] = load_shortcuts('')[name[len('shortcut_'):]]
    if kind in ('text', 'secret', 'lines') and hasattr(widget, 'placeholderText'):
        entry['hint'] = widget.placeholderText()
    return entry


def describe_notes(widget):
    """
    what the window tells between its fields
    """
    integrations = dialogs.settings.integrations
    if widget.objectName() or not widget.text() or widget.isHidden() or not (
            widget.wordWrap() or widget is integrations.mcp_state):
        return None
    title = find_label(widget)
    return {'name': '', 'kind': 'info', 'label': title, 'value': widget.text()}


# --- everything

def get_radio_group(widget):
    return widget.group().objectName() if widget.group() else widget.parentWidget().objectName()


def get_value(name, kind):
    value = conf.__dict__[name]
    if kind in ('check', 'radio'):
        return value is True
    if kind == 'number':
        return int(value)
    if name == 'default_sort_field':
        return HEADERS_KEYS_HEADERS.get(value, value)
    if name == 'default_sort_order':
        return value.title()
    return str(value)


def describe(name, kind, widget):
    entry = {'name': name, 'kind': kind, 'label': get_label(name, kind, widget), 'value': get_value(name, kind),
             'help': widget.toolTip()}
    if kind == 'number':
        entry.update(min=widget.minimum(), max=widget.maximum())
    elif kind == 'choice':
        entry['choices'] = [[widget.itemText(number)] * 2 for number in range(widget.count())]
    elif kind == 'radio':
        entry['set'] = get_radio_group(widget)
    elif kind == 'color':
        entry['default'] = conf.__dict__[f'default_{name}']
    return entry


def refuse_open_window():
    if dialogs.settings.window.isVisible():
        raise SettingsError('The settings are open in the window of Nagstamon, close it first')


def load_stored():
    """
    all widgets of the fork are stored together, so each of them has to show what is stored before one gets changed -
    somebody may have closed the window without storing what it shows, or never opened it
    """
    dialogs.settings.integrations.initialize()
    dialogs.settings.integrations.initialize_downtime()


def describe_font():
    font = dialogs.settings.font
    return [{'name': 'font_family', 'kind': 'choice', 'label': 'Font', 'value': font.family(), 'default': font_default.family(),
             'choices': [[name, name] for name in dict.fromkeys([font.family(), *QFontDatabase.families()])]},
            {'name': 'font_size', 'kind': 'number', 'label': 'Size of the font', 'value': font.pointSize(), 'default': font_default.pointSize(),
             'min': MIN_FONT, 'max': MAX_FONT}]


def list_only_window(page):
    """
    names of what has to be changed in the window
    """
    names = []
    for widget in page.findChildren(QWidget):
        _, _, rest = widget.objectName().partition('input_')
        part, _, name = rest.partition('_')
        if part in KINDS and ONLY_WINDOW.fullmatch(name) and not (name == 'start_at_login' and widget.isHidden()):
            names.append(get_label(name, KINDS[part], widget))
    return names


def read():
    refuse_open_window()
    integrations = dialogs.settings.integrations
    load_stored()
    window = dialogs.settings.window
    listed = {}
    for _, group, name, kind, widget in find_widgets():
        listed[id(widget)] = {**describe(name, kind, widget), 'group': group}
    extra = {id(widget): name for name, widget in integrations.get_fields().items()}
    tabs = []
    for number in range(window.tabs.count()):
        page = window.tabs.widget(number)
        entries, seen = [], set()
        ordered = [entry for tab, *_, widget in find_widgets() if tab == window.tabs.tabText(number)
                   for entry in [listed[id(widget)]]]
        for widget in page.findChildren(QWidget):
            entry = None
            if id(widget) in listed:
                # in their own order, see find_widgets()
                entry = ordered.pop(0)
            elif id(widget) in extra and id(widget) not in seen:
                seen.add(id(widget))
                entry = {**describe_extra(extra[id(widget)], widget), 'group': get_group(widget, page)}
            elif isinstance(widget, QLabel):
                entry = describe_notes(widget)
                entry = entry and {**entry, 'group': get_group(widget, page)}
            if entry is None:
                continue
            entries.append(entry)
            entries.extend({'name': '', 'kind': 'button', 'do': do, 'value': value, 'label': text, 'confirm': confirm,
                            'group': entry['group']} for do, value, text, confirm in BUTTONS.get(entry['name'], ()))
            if entry['name'] == 'mcp_access':
                command, args = agent_api.mcp_server_command(conf.configdir, default_config_dir())
                entries.append({'name': '', 'kind': 'snippets', 'label': 'Connect agent', 'group': entry['group'], 'value': {
                    client: agent_api.mcp_client_config(client, command, args) for client in agent_api.MCP_CLIENTS}})
        if window.tabs.tabText(number) == 'Display':
            entries += [{**entry, 'group': 'Font'} for entry in describe_font()]
        if page is integrations.gmud_tab:
            # tabs of a tab are found in any order
            entries.sort(key=lambda entry: entry['group'])
        tabs.append({'title': window.tabs.tabText(number), 'entries': entries, 'only': list_only_window(page)})
    return {'tabs': tabs}


def check(name, kind, widget, value):
    """
    the value as conf keeps it
    """
    label = get_label(name, kind, widget)
    if kind in ('check', 'radio'):
        if not isinstance(value, bool) or kind == 'radio' and not value:
            raise SettingsError(f'{label}: this is no choice')
        return value
    if kind == 'number':
        if type(value) is not int or not widget.minimum() <= value <= widget.maximum():
            raise SettingsError(f'{label}: a number from {widget.minimum()} to {widget.maximum()} is needed')
        return str(value) if name in CONFIG_STRINGS else value
    if not is_text(value):
        raise SettingsError(f'{label}: a text of at most {MAX_TEXT} characters is needed')
    if kind == 'choice' and widget.findText(value) < 0:
        raise SettingsError(f'{label}: this is no choice')
    if kind == 'color' and not COLOR.fullmatch(value):
        raise SettingsError(f'{label}: this is no color')
    if name.startswith('re_'):
        try:
            re.compile(value)
        except re.error as error:
            raise SettingsError(f'{label}: the expression can not be used: {error}') from error
    return HEADERS_HEADERS_KEYS[value] if name == 'default_sort_field' else value


def guard_addresses(values, fields):
    """
    whoever changes an address has to know the secrets which are sent there
    """
    for name, value in values.items():
        start, _, end = name.rpartition('_')
        if end not in ('url', 'host', 'region') or value == fields[name].text():
            continue
        for other, widget in fields.items():
            if other.startswith(f'{start}_') and other != name and get_kind(widget) == 'secret' and widget.text() \
                    and not values.get(other):
                raise SettingsError(f'{get_label(name, "text", fields[name])}: enter "{find_label(widget)}" again, it '
                                    'would be sent to the new address')


def take_font(values):
    """
    font of the values as conf keeps it, or None
    """
    family, size = values.pop('font_family', None), values.pop('font_size', None)
    if family is None and size is None:
        return None
    font = QFont(dialogs.settings.font)
    if family is not None:
        if family not in QFontDatabase.families():
            raise SettingsError('Font: this is no choice')
        font.setFamily(family)
    if size is not None:
        if type(size) is not int or not MIN_FONT <= size <= MAX_FONT:
            raise SettingsError(f'Size of the font: a number from {MIN_FONT} to {MAX_FONT} is needed')
        font.setPointSize(size)
    return font.toString()


def change(values, confirmed=()):
    """
    all of them or none, returns what the user should know
    """
    if not isinstance(values, dict) or not values:
        raise SettingsError('nothing was changed')
    refuse_open_window()
    values = dict(values)
    integrations = dialogs.settings.integrations
    load_stored()
    font = take_font(values)
    fields = integrations.get_fields()
    extra = {name: values.pop(name) for name in list(values) if name in fields}
    widgets = {name: (kind, widget) for _, _, name, kind, widget in find_widgets()}
    wanted = {} if font is None else {'font': font}
    for name, value in values.items():
        if name not in widgets:
            raise SettingsError('unknown setting')
        kind, widget = widgets[name]
        wanted[name] = check(name, kind, widget, value)
        if kind == 'radio':
            for other, (other_kind, other_widget) in widgets.items():
                if other != name and other_kind == 'radio' and get_radio_group(other_widget) == get_radio_group(widget):
                    if values.get(other):
                        raise SettingsError(f'{get_label(name, kind, widget)}: only one can be chosen')
                    wanted[other] = False
    kinds = {name: get_kind(fields[name]) for name in extra}
    for name, value in extra.items():
        check_extra(name, kinds[name], fields[name], value)
    guard_addresses(extra, fields)
    try:
        for name, value in extra.items():
            set_extra_value(kinds[name], fields[name], value)
        for title, text, _, _, question in integrations.find_problems() if extra else ():
            if not question:
                raise SettingsError(f'{title}: {text}')
            if f'{title}: {text}' not in confirmed:
                raise Question(f'{title}: {text}')
    except Exception:
        # the window must not show what was refused
        load_stored()
        raise
    return dialogs.settings.store(wanted, {name: values.get(name, False) for name in wanted if name != 'font'}, bool(extra))
