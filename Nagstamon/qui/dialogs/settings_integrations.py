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
Fork settings built in code instead of settings_main.ui, so the upstream .ui file stays
mergeable: theme selector in Display, Integrations, Automation, and GMUD.

Widget names avoid the input_* prefix on purpose - the generic loader of DialogSettings
would map them 1:1 to conf, but theme and token need translation.
"""

from datetime import datetime, timedelta
import secrets
import sqlite3

from Nagstamon import desk_options
from Nagstamon import agent_api, flapping, inbound, integration_health, notifier, telegram_bot, webhook
from Nagstamon.alert_occurrences import MAX_WINDOW_HOURS, window_hours
from Nagstamon.alert_text import MAX_LINES, message_lines
from Nagstamon.automatic_downtime import (DowntimeRule,
                                          GmudRule,
                                          MAX_GMUDS,
                                          load_gmud_rules,
                                          matching_alerts,
                                          save_gmud_rules)
from Nagstamon.config import conf
from Nagstamon.history import (bounded,
                               DEFAULT_DAYS,
                               DEFAULT_MEGABYTES,
                               get_history,
                               HistoryError,
                               MAX_DAYS,
                               MAX_MEGABYTES,
                               MIN_MEGABYTES)
from Nagstamon.numeric_filters import UNITS
from Nagstamon.priority import PRIORITIES
from Nagstamon.qui.constants import HEADERS_KEYS_HEADERS
from Nagstamon.qui.qt import (QApplication,
                              QCheckBox,
                              QComboBox,
                              QDateTime,
                              QDateTimeEdit,
                              QFileDialog,
                              QFormLayout,
                              QGridLayout,
                              QGroupBox,
                              QHBoxLayout,
                              QKeySequence,
                              QKeySequenceEdit,
                              QLabel,
                              QLineEdit,
                              QListWidget,
                              QListWidgetItem,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QScrollArea,
                              QSpinBox,
                              Qt,
                              QTabWidget,
                              QTime,
                              QTimeEdit,
                              QVBoxLayout,
                              QWidget)
from Nagstamon.qui.widgets.settings_priority import PrioritySettings
from Nagstamon.servers import servers
from Nagstamon.shortcuts import find_problem, load_shortcuts, save_shortcuts, SHORTCUTS
from Nagstamon.status_files import get_status_files
from Nagstamon.table_columns import COLUMNS, load_columns, save_columns

THEMES = (('noc', 'NOC (dark)'), ('classic', 'Classic'))
# longer GMUDs are possible, but most probably a typo
LONG_GMUD = timedelta(days=7)
PREVIEW_LINES = 8
DATETIME_STORAGE_FORMAT = "yyyy-MM-dd'T'HH:mm:ss"


def default_config_dir():
    from pathlib import Path
    return str(Path.home() / '.nagstamon')


def fill_nagios_monitors(combo, selected):
    combo.clear()
    combo.addItem('Select a Nagios monitor', '')
    for name, server in conf.servers.items():
        if server.type == 'Nagios':
            combo.addItem(name, name)
    combo.setCurrentIndex(max(0, combo.findData(selected)))


# B-143 and B-144 rules which are plain texts
AUTO_TEXTS = ('auto_tickets_states', 'auto_tickets_priorities', 'auto_tickets_customers', 'auto_tickets_minutes',
              'auto_tickets_hourly', 'auto_resolve_minutes')
# B-077 settings of e-mail which are plain texts
MAIL_TEXTS = ('mail_from', 'mail_recipients', 'mail_smtp_host', 'mail_smtp_port', 'mail_smtp_user',
              'mail_graph_tenant', 'mail_graph_client')
# B-141 and B-073 settings of the ticket systems besides Jira
TICKET_OPTIONS = ('glpi_url', 'glpi_app_token', 'glpi_user_token', 'glpi_entity', 'glpi_category', 'glpi_group',
                  'servicenow_url', 'servicenow_user', 'servicenow_password', 'servicenow_group',
                  *desk_options.OPTIONS)

class GmudSlot(QWidget):
    def __init__(self):
        super().__init__()
        self.enabled = QCheckBox('Enable this GMUD')
        self.server = QComboBox()
        self.number = QLineEdit()
        self.keywords = QPlainTextEdit()
        self.keywords.setPlaceholderText('One keyword or phrase per line')
        self.end = QDateTimeEdit()
        self.end.setDisplayFormat('dd-MM-yyyy HH:mm:ss')
        self.end.setCalendarPopup(True)

        form = QFormLayout(self)
        form.addRow(self.enabled)
        form.addRow('Nagios monitor:', self.server)
        form.addRow('GMUD number:', self.number)
        form.addRow('Service keywords:', self.keywords)
        form.addRow('End date and time (local):', self.end)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        form.addRow('Current alerts in scope:', self.preview)
        self.server.currentIndexChanged.connect(self.show_preview)
        self.keywords.textChanged.connect(self.show_preview)

    def show_preview(self):
        alerts = matching_alerts(self.rule(), servers)
        lines = [f'{status}  {host}: {service}' for host, service, status in alerts[:PREVIEW_LINES]]
        if len(alerts) > PREVIEW_LINES:
            lines.append(f'... and {len(alerts) - PREVIEW_LINES} more')
        self.preview.setText('\n'.join(lines or ['None right now. Later alerts with a matching name are included.']))

    def load(self, rule):
        self.enabled.setChecked(rule.enabled)
        fill_nagios_monitors(self.server, rule.server)
        self.number.setText(rule.number)
        self.keywords.setPlainText('\n'.join(rule.keywords))
        end = QDateTime.fromString(rule.end, DATETIME_STORAGE_FORMAT)
        self.end.setDateTime(end if end.isValid() else QDateTime.currentDateTime())

    def rule(self):
        server = self.server.currentData() or ''
        number = self.number.text().strip()
        words = (line.strip() for line in self.keywords.toPlainText().splitlines())
        keywords = tuple(dict.fromkeys(word for word in words if word))
        enabled = self.enabled.isChecked()
        end = self.end.dateTime().toString(DATETIME_STORAGE_FORMAT) if enabled or server or number or keywords else ''
        return GmudRule(enabled=enabled, server=server, number=number, keywords=keywords, end=end)


class NumericFilter:
    """
    one row to hide alerts with less or more than a limit, stored as conf.filter_<name>_*
    """
    MAX_LIMIT = 9999

    def __init__(self, name, text, tooltip, units=()):
        self.name = name
        self.enabled = QCheckBox(text)
        self.operator = QComboBox()
        for operator in ('less', 'more'):
            self.operator.addItem(f'{operator} than', operator)
        self.value = QSpinBox()
        self.value.setRange(1, self.MAX_LIMIT)
        self.unit = QComboBox()
        for unit in units:
            self.unit.addItem(unit, unit)
        self.widgets = [self.operator, self.value] + ([self.unit] if units else [])
        for widget in [self.enabled] + self.widgets:
            widget.setToolTip(tooltip)
            widget.setAccessibleName(text)
        for widget in self.widgets:
            widget.setEnabled(False)
            self.enabled.toggled.connect(widget.setEnabled)

    def load(self):
        self.enabled.setChecked(conf.__dict__[f'filter_{self.name}_enabled'] is True)
        self.operator.setCurrentIndex(max(0, self.operator.findData(conf.__dict__[f'filter_{self.name}_operator'])))
        value = str(conf.__dict__[f'filter_{self.name}_value'])
        self.value.setValue(int(value) if value.isdecimal() else 1)
        if self.unit in self.widgets:
            self.unit.setCurrentIndex(max(0, self.unit.findData(conf.__dict__[f'filter_{self.name}_unit'])))

    def save(self):
        conf.__dict__[f'filter_{self.name}_enabled'] = self.enabled.isChecked()
        conf.__dict__[f'filter_{self.name}_operator'] = self.operator.currentData()
        conf.__dict__[f'filter_{self.name}_value'] = self.value.value()
        if self.unit in self.widgets:
            conf.__dict__[f'filter_{self.name}_unit'] = self.unit.currentData()


class IntegrationSettings:
    def __init__(self, window):
        self.window = window

        # --- theme, appended to the Appearance group of the Display tab ---
        layout = window.groupbox_appearance.layout()
        self.theme = QComboBox()
        for key, label in THEMES:
            self.theme.addItem(label, key)
        row = layout.rowCount()
        layout.addWidget(QLabel('Theme:'), row, 0)
        layout.addWidget(self.theme, row, 1)
        self.occurrence_hours = QSpinBox()
        self.occurrence_hours.setRange(1, MAX_WINDOW_HOURS)
        self.occurrence_hours.setSuffix(' h')
        occurrence_label = QLabel('Alert occurrence window:')
        occurrence_label.setBuddy(self.occurrence_hours)
        layout.addWidget(occurrence_label, row + 1, 0)
        layout.addWidget(self.occurrence_hours, row + 1, 1)
        self.message_lines = QSpinBox()
        self.message_lines.setRange(1, MAX_LINES)
        self.message_lines.setToolTip('More lines show more of a long status information, but fewer alerts at once.')
        lines_label = QLabel('Lines per alert:')
        lines_label.setBuddy(self.message_lines)
        layout.addWidget(lines_label, row + 2, 0)
        layout.addWidget(self.message_lines, row + 2, 1)
        self.flapping_enabled = QCheckBox('Mark unstable alerts')
        self.flapping_enabled.setToolTip('The status information of alerts which come and go or change their status '
                                         'all the time begins with [UNSTABLE]. Nothing is hidden by it, and it does '
                                         'not depend on the flapping the monitor tells about.')
        self.flapping_changes = QSpinBox()
        self.flapping_changes.setRange(flapping.MIN_CHANGES, flapping.MAX_CHANGES)
        self.flapping_changes.setSuffix(' changes')
        self.flapping_changes.setAccessibleName('Changes of an unstable alert')
        self.flapping_minutes = QSpinBox()
        self.flapping_minutes.setRange(1, flapping.MAX_MINUTES)
        self.flapping_minutes.setPrefix('within ')
        self.flapping_minutes.setSuffix(' min')
        self.flapping_minutes.setAccessibleName('Minutes in which an unstable alert changes')
        unstable = QHBoxLayout()
        for widget in (self.flapping_changes, self.flapping_minutes):
            self.flapping_enabled.toggled.connect(widget.setEnabled)
            unstable.addWidget(widget)
        layout.addWidget(self.flapping_enabled, row + 3, 0)
        layout.addLayout(unstable, row + 3, 1)

        # --- secondary sorting, below the default sorting of the Display tab ---
        layout = window.gridLayout_15
        self.secondary_sort_field = QComboBox()
        for key in COLUMNS:
            self.secondary_sort_field.addItem(HEADERS_KEYS_HEADERS[key], key)
        self.secondary_sort_order = QComboBox()
        for order in ('ascending', 'descending'):
            self.secondary_sort_order.addItem(order.title(), order)
        for text, combo in (('Then sort by:', self.secondary_sort_field),
                            ('Then sort order:', self.secondary_sort_order)):
            row = layout.rowCount()
            label = QLabel(text)
            label.setBuddy(combo)
            layout.addWidget(label, row, 0)
            layout.addWidget(combo, row, 1)

        # --- numeric filters, in the empty row below the regular expressions of the Filters tab ---
        self.duration_filter = NumericFilter('duration', 'Hide by duration',
                                             'Applies to hosts and services. Alerts without a known duration are '
                                             'always shown.', UNITS)
        self.attempt_filter = NumericFilter('attempt', 'Hide by attempt',
                                            'Applies to hosts and services of Nagios. Attention: "less than" also '
                                            'hides alerts of checks which are never tried that often.')
        numeric = QGridLayout()
        for row, numeric_filter in enumerate((self.duration_filter, self.attempt_filter)):
            for column, widget in enumerate([numeric_filter.enabled] + numeric_filter.widgets):
                numeric.addWidget(widget, row, column)
        numeric.setColumnStretch(4, 1)
        window.gridLayout_4.addLayout(numeric, 22, 0)

        # --- Columns tab ---
        self.columns_tab = QWidget()
        columns_layout = QVBoxLayout(self.columns_tab)
        columns_note = QLabel('Checked columns are shown in the alert table, from left to right in this order. '
                              'Copying "All information" always includes the hidden ones, except comments: '
                              'they need one more request per refresh and are only read while the column is shown.')
        columns_note.setWordWrap(True)
        columns_layout.addWidget(columns_note)
        self.columns = QListWidget()
        columns_layout.addWidget(self.columns)
        buttons = QHBoxLayout()
        self.column_up = QPushButton('Move up')
        self.column_down = QPushButton('Move down')
        self.columns_default = QPushButton('Restore default')
        self.column_up.clicked.connect(lambda: self.move_column(-1))
        self.column_down.clicked.connect(lambda: self.move_column(1))
        self.columns_default.clicked.connect(lambda: self.fill_columns(''))
        for button in (self.column_up, self.column_down, self.columns_default):
            buttons.addWidget(button)
        columns_layout.addLayout(buttons)
        window.tabs.addTab(self.columns_tab, 'Columns')

        # --- Shortcuts tab ---
        self.shortcuts_tab = QWidget()
        shortcuts_layout = QFormLayout(self.shortcuts_tab)
        shortcuts_note = QLabel('Click into a field and press the keys. Alert actions work on the selected alerts '
                                'of the focused monitor. An empty field switches the shortcut off.')
        shortcuts_note.setWordWrap(True)
        shortcuts_layout.addRow(shortcuts_note)
        self.shortcut_fields = {}
        for key, (text, _) in SHORTCUTS.items():
            field = QKeySequenceEdit()
            clear = QPushButton('Clear')
            clear.setAccessibleName(f'Clear shortcut: {text}')
            clear.clicked.connect(field.clear)
            row = QHBoxLayout()
            row.addWidget(field, 1)
            row.addWidget(clear)
            label = QLabel(f'{text}:')
            label.setBuddy(field)
            field.setAccessibleName(text)
            shortcuts_layout.addRow(label, row)
            self.shortcut_fields[key] = field
        self.shortcuts_default = QPushButton('Restore default')
        self.shortcuts_default.clicked.connect(lambda: self.fill_shortcuts(''))
        shortcuts_layout.addRow(self.shortcuts_default)
        window.tabs.addTab(self.shortcuts_tab, 'Shortcuts')

        # --- History tab ---
        self.history_tab = QWidget()
        history_layout = QFormLayout(self.history_tab)
        history_note = QLabel('The history stays on this computer, in the configuration folder. It remembers when '
                              'alerts came, changed and went, and what was done about them. Switching it off keeps '
                              'what is stored.')
        history_note.setWordWrap(True)
        history_layout.addRow(history_note)
        self.history_enabled = QCheckBox('Keep a history of alerts')
        history_layout.addRow(self.history_enabled)
        self.history_days = QSpinBox()
        self.history_days.setRange(1, MAX_DAYS)
        self.history_days.setSuffix(' days')
        self.history_megabytes = QSpinBox()
        self.history_megabytes.setRange(MIN_MEGABYTES, MAX_MEGABYTES)
        self.history_megabytes.setSuffix(' MB')
        for text, field in (('Keep for:', self.history_days), ('Maximum size:', self.history_megabytes)):
            label = QLabel(text)
            label.setBuddy(field)
            history_layout.addRow(label, field)
        self.notify_message_change = QCheckBox('Notify also if only the message of an alert has changed')
        self.notify_message_change.setToolTip('Messages which only differ in numbers do not count. The marks of '
                                              'changed messages need the history.')
        history_layout.addRow(self.notify_message_change)
        self.history_enabled.toggled.connect(self.notify_message_change.setEnabled)
        buttons = QHBoxLayout()
        self.history_backup = QPushButton('Save copy...')
        self.history_restore = QPushButton('Restore copy...')
        self.history_clear = QPushButton('Delete history...')
        for button, method in ((self.history_backup, self.backup_history),
                               (self.history_restore, self.restore_history),
                               (self.history_clear, self.clear_history)):
            button.clicked.connect(method)
            buttons.addWidget(button)
        history_layout.addRow(buttons)
        self.history_state = QLabel()
        self.history_state.setTextFormat(Qt.TextFormat.PlainText)
        self.history_state.setWordWrap(True)
        history_layout.addRow(self.history_state)
        window.tabs.addTab(self.history_tab, 'History')

        # --- Priority and SLA tab ---
        self.priority = PrioritySettings()
        window.tabs.addTab(self.priority, 'Priority and SLA')

        # --- Integrations tab ---
        tab = QWidget()
        tab.setObjectName('tab_integrations')
        box = QVBoxLayout(tab)

        mcp = QGroupBox('AI agents (MCP):')
        mcp_layout = QVBoxLayout(mcp)
        self.mcp_enabled = QCheckBox('Enable local API for AI agents (127.0.0.1 only)')
        self.mcp_state = QLabel()
        client_row = QHBoxLayout()
        self.mcp_client = QComboBox()
        self.mcp_client.addItems(agent_api.MCP_CLIENTS)
        self.mcp_copy = QPushButton('Copy')
        client_row.addWidget(QLabel('Connect agent:'))
        client_row.addWidget(self.mcp_client, 1)
        client_row.addWidget(self.mcp_copy)
        self.mcp_config = QPlainTextEdit()
        self.mcp_config.setReadOnly(True)
        self.mcp_config.setMaximumHeight(110)
        self.mcp_access = QComboBox()
        self.mcp_access.addItem('Read only', 'read')
        self.mcp_access.addItem('Read and actions (acknowledge, downtime, recheck)', 'actions')
        access_row = QHBoxLayout()
        access_row.addWidget(QLabel('Agents may:'))
        access_row.addWidget(self.mcp_access, 1)
        mcp_layout.addWidget(self.mcp_enabled)
        mcp_layout.addLayout(access_row)
        mcp_layout.addWidget(self.mcp_state)
        mcp_layout.addLayout(client_row)
        mcp_layout.addWidget(self.mcp_config)
        # B-124 dashboards like Grafana: a fixed port and a token which only reads /v1/grafana
        self.api_port = QSpinBox()
        self.api_port.setRange(0, 65535)
        self.api_port.setSpecialValueText('another one at every start')
        self.api_port.setAccessibleName('Port of the local API')
        self.dashboard_token = QLineEdit()
        self.dashboard_token.setReadOnly(True)
        self.dashboard_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.dashboard_token.setPlaceholderText('none - dashboards can not read')
        self.dashboard_token.setAccessibleName('Token for dashboards')
        self.dashboard_new = QPushButton('New token')
        self.dashboard_copy = QPushButton('Copy')
        self.dashboard_remove = QPushButton('Remove')
        self.dashboard_new.clicked.connect(lambda: self.dashboard_token.setText(secrets.token_urlsafe(32)))
        self.dashboard_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.dashboard_token.text()))
        self.dashboard_remove.clicked.connect(self.dashboard_token.clear)
        port_row, token_row = QHBoxLayout(), QHBoxLayout()
        port_row.addWidget(QLabel('Port:'))
        port_row.addWidget(self.api_port, 1)
        token_row.addWidget(QLabel('Token for dashboards (only /v1/grafana):'))
        for widget in (self.dashboard_token, self.dashboard_new, self.dashboard_copy, self.dashboard_remove):
            token_row.addWidget(widget, 1 if widget is self.dashboard_token else 0)
        mcp_layout.addLayout(port_row)
        mcp_layout.addLayout(token_row)

        telegram = QGroupBox('Telegram:')
        form = QFormLayout(telegram)
        self.tg_enabled = QCheckBox('Enable Telegram bot')
        self.tg_token = QLineEdit()
        self.tg_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.tg_token.setPlaceholderText('token from @BotFather')
        self.tg_chats = QLineEdit()
        self.tg_chats.setPlaceholderText('chat ids, comma separated')
        self.tg_users = QLineEdit()
        self.tg_users.setPlaceholderText('user ids, comma separated - empty: everybody in the allowed chats')
        self.tg_alerts = QCheckBox('Send alerts (same states as Notifications)')
        self.tg_commands = QCheckBox('Accept commands (/status, /problemas, /ack, /recheck, /downtime)')
        self.tg_test = QPushButton('Send test message')
        form.addRow(self.tg_enabled)
        form.addRow('Bot token:', self.tg_token)
        form.addRow('Allowed chats:', self.tg_chats)
        form.addRow('Users for commands:', self.tg_users)
        form.addRow(self.tg_alerts)
        form.addRow(self.tg_commands)
        form.addRow(self.tg_test)

        health = QGroupBox('Health:')
        health_layout = QVBoxLayout(health)
        self.heartbeat = QCheckBox('Write heartbeat.json in the config folder for an external monitor')
        self.watchdog = QCheckBox('Restart a collection without progress (up to 3 times)')
        health_layout.addWidget(self.heartbeat)
        health_layout.addWidget(self.watchdog)
        self.integrations_state = QLabel()
        self.integrations_state.setTextFormat(Qt.TextFormat.PlainText)
        self.integrations_state.setWordWrap(True)
        self.integrations_state.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        health_layout.addWidget(QLabel('Integrations, as known now:'))
        health_layout.addWidget(self.integrations_state)

        exported = QGroupBox('Other programs:')
        exported_layout = QVBoxLayout(exported)
        self.status_files = QCheckBox('Write status.json and events.jsonl in the config folder')
        self.status_files.setToolTip('The state after every collection and one line for every change. '
                                     'They have the names and messages of all alerts, also of the hidden ones.')
        self.status_files_problem = QLabel()
        self.status_files_problem.setTextFormat(Qt.TextFormat.PlainText)
        self.status_files_problem.setWordWrap(True)
        exported_layout.addWidget(self.status_files)
        exported_layout.addWidget(self.status_files_problem)

        box.addWidget(mcp)
        box.addWidget(telegram)
        box.addWidget(self.create_webhook())
        box.addWidget(self.create_inbound())
        box.addWidget(self.create_teams())
        box.addWidget(self.create_slack())
        box.addWidget(self.create_mail())
        box.addWidget(self.create_jira())
        box.addWidget(self.create_ticket_system('glpi', 'GLPI (tickets):', (
            ('glpi_url', 'Address:', 'https://glpi/apirest.php', False),
            ('glpi_app_token', 'App token:', 'optional, the App-Token of the API client', True),
            ('glpi_user_token', 'User token:', 'API token of a user who may create tickets', True),
            ('glpi_entity', 'Entity:', 'optional, number of the entity', False),
            ('glpi_category', 'Category:', 'optional, number of the ITIL category', False),
            ('glpi_group', 'Group:', 'optional, number of the group which gets them', False))))
        box.addWidget(self.create_ticket_system('servicenow', 'ServiceNow:', (
            ('servicenow_url', 'Address:', 'https://yours.service-now.com', False),
            ('servicenow_user', 'User:', 'user of the integration, only rights on incidents', False),
            ('servicenow_password', 'Password:', 'password of this user', True),
            ('servicenow_group', 'Group:', 'optional, sys_id of the assignment group', False))))
        # B-158 to B-164, experimental
        for platform, (name, fields) in desk_options.DESKS.items():
            box.addWidget(self.create_ticket_system(platform, f'{name} (experimental):',
                                                    tuple(field[:4] for field in fields)))
        box.addWidget(self.create_auto_tickets())
        box.addWidget(self.create_cmdb())
        box.addWidget(self.create_jobs())
        # in front of the empty space at the end
        notifications = window.tab_notifications.layout()
        notifications.insertWidget(notifications.count() - 1, self.create_messages())
        notifications.insertWidget(notifications.count() - 1, self.create_incidents())
        box.addWidget(health)
        box.addWidget(exported)
        box.addStretch(1)
        # higher than a small screen
        self.integrations_tab = QScrollArea()
        self.integrations_tab.setWidgetResizable(True)
        self.integrations_tab.setFrameShape(QScrollArea.Shape.NoFrame)
        self.integrations_tab.setWidget(tab)
        # the colors of the other tabs
        self.integrations_tab.viewport().setAutoFillBackground(False)
        tab.setAutoFillBackground(False)
        window.tabs.addTab(self.integrations_tab, 'Integrations')

        automation = QWidget()
        automation_layout = QVBoxLayout(automation)
        downtime = QGroupBox('Automatic downtime')
        downtime_form = QFormLayout(downtime)
        self.downtime_enabled = QCheckBox('Schedule downtime for WARNING alerts')
        self.downtime_server = QComboBox()
        self.downtime_services = QPlainTextEdit()
        self.downtime_services.setPlaceholderText('One exact service name per line')
        self.downtime_start = QTimeEdit()
        self.downtime_end = QTimeEdit()
        for time_edit in (self.downtime_start, self.downtime_end):
            time_edit.setDisplayFormat('HH:mm')
        downtime_form.addRow(self.downtime_enabled)
        downtime_form.addRow('Nagios monitor:', self.downtime_server)
        downtime_form.addRow('Services:', self.downtime_services)
        downtime_form.addRow('Start time (local):', self.downtime_start)
        downtime_form.addRow('End time (local):', self.downtime_end)
        note = QLabel('Matching warnings already open are checked on the next poll within the window. '
                      'Downtime ends at the configured end time.')
        note.setWordWrap(True)
        downtime_form.addRow(note)
        automation_layout.addWidget(downtime)
        scripts = QGroupBox('Scripts and runbooks')
        scripts_form = QFormLayout(scripts)
        self.edit_rules = QPushButton('Edit automation rules...')
        self.edit_rules.setToolTip('Which scripts are run for which alerts, stored in its own file')
        self.runbooks_access = QComboBox()
        self.runbooks_access.addItem('Only be read, with diagnosis', 'read')
        self.runbooks_access.addItem('Also execute single steps after approval', 'actions')
        scripts_form.addRow(self.edit_rules)
        scripts_form.addRow('Runbooks may:', self.runbooks_access)
        automation_layout.addWidget(scripts)
        automation_layout.addStretch(1)
        self.automation_tab = automation
        window.tabs.addTab(automation, 'Automation')

        self.gmud_tab = QWidget()
        gmud_layout = QVBoxLayout(self.gmud_tab)
        gmud_note = QLabel('Applies to WARNING and CRITICAL alerts when any keyword appears in the service name. '
                           'The GMUD number is used as the downtime comment.')
        gmud_note.setWordWrap(True)
        gmud_layout.addWidget(gmud_note)
        self.gmud_tabs = QTabWidget()
        self.gmud_slots = tuple(GmudSlot() for _ in range(MAX_GMUDS))
        for index, slot in enumerate(self.gmud_slots, start=1):
            self.gmud_tabs.addTab(slot, f'GMUD {index}')
        gmud_layout.addWidget(self.gmud_tabs)
        window.tabs.addTab(self.gmud_tab, 'GMUD')

        self.mcp_client.currentIndexChanged.connect(self.show_mcp_config)
        self.mcp_copy.clicked.connect(self.copy_mcp_config)
        self.tg_test.clicked.connect(self.send_test)

    def initialize(self):
        self.initialize_display()
        self.integrations_state.setText(integration_health.describe_all())
        self.mcp_enabled.setChecked(bool(conf.agent_api_enabled))
        self.status_files.setChecked(conf.status_files_enabled is True)
        files = get_status_files(conf.configdir, create=False)
        self.status_files_problem.setText(files.problem if files else '')
        self.status_files_problem.setVisible(bool(self.status_files_problem.text()))
        self.tg_enabled.setChecked(bool(conf.telegram_enabled))
        self.tg_token.setText(str(conf.telegram_bot_token or ''))
        self.tg_chats.setText(str(conf.telegram_chat_ids or ''))
        self.mcp_access.setCurrentIndex(self.mcp_access.findData(agent_api.valid_access(conf.agent_api_access)))
        self.api_port.setValue(int(conf.agent_api_port or 0))
        self.dashboard_token.setText(str(conf.dashboard_token or ''))
        self.tg_users.setText(str(conf.telegram_user_ids or ''))
        self.tg_alerts.setChecked(bool(conf.telegram_alerts))
        self.tg_commands.setChecked(bool(conf.telegram_commands))
        self.webhook_enabled.setChecked(conf.webhook_enabled is True)
        self.webhook_url.setText(str(conf.webhook_url or ''))
        self.webhook_url.setCursorPosition(0)
        self.webhook_secret.setText(str(conf.webhook_secret or ''))
        self.webhook_details.setChecked(conf.webhook_details is True)
        self.group_seconds.setValue(int(conf.notify_group_seconds))
        self.incidents_enabled.setChecked(conf.incidents_enabled is True)
        self.incident_minutes.setValue(int(conf.incident_minutes))
        self.storm_alerts.setValue(int(conf.storm_alerts))
        self.inhibit.setChecked(conf.inhibit_enabled is True)
        self.relations.setChecked(conf.monitor_relations_enabled is True)
        self.inventory.setChecked(conf.inventory_enabled is True)
        self.room_seconds.setValue(int(conf.control_room_seconds))
        self.room_pause.setChecked(conf.control_room_pause is True)
        for widget in (self.incident_minutes, self.storm_alerts, self.inhibit):
            widget.setEnabled(self.incidents_enabled.isChecked())
        self.delivery_minutes.setValue(int(conf.delivery_minutes))
        rules = notifier.load_reminders(conf.reminder_rules)
        for priority, (minutes, times) in self.reminders.items():
            rule = rules.get(priority, {'minutes': 0, 'times': 3})
            minutes.setValue(rule['minutes'])
            times.setValue(rule['times'])
        self.heartbeat.setChecked(bool(conf.heartbeat_file))
        self.watchdog.setChecked(bool(conf.watchdog_enabled))
        self.inbound_enabled.setChecked(conf.inbound_enabled is True)
        self.inbound_port.setValue(inbound.get_port(conf.inbound_port))
        self.inbound_secret.setText(str(conf.inbound_secret or ''))
        self.cmdb_enabled.setChecked(conf.cmdb_enabled is True)
        self.teams_enabled.setChecked(conf.teams_enabled is True)
        self.slack_enabled.setChecked(conf.slack_enabled is True)
        self.mail_enabled.setChecked(conf.mail_enabled is True)
        self.graph_names_enabled.setChecked(conf.graph_names_enabled is True)
        self.graph_names_domain.setText(str(conf.graph_names_domain or ''))
        for option in ('slack_token', 'slack_channels', 'mail_smtp_password', 'mail_graph_secret', *MAIL_TEXTS):
            getattr(self, option).setText(str(getattr(conf, option) or ''))
        for option in ('mail_method', 'mail_smtp_security'):
            box = getattr(self, option)
            box.setCurrentIndex(max(0, box.findData(getattr(conf, option))))
        for option in ('auto_tickets_enabled', 'auto_tickets_simulate', 'auto_resolve_enabled'):
            getattr(self, option).setChecked(getattr(conf, option) is True)
        for option in AUTO_TEXTS:
            getattr(self, option).setText(str(getattr(conf, option) or ''))
        self.auto_tickets_system.setCurrentIndex(max(0, self.auto_tickets_system.findData(conf.auto_tickets_system)))
        for option in ('jira_url', 'jira_email', 'jira_token', 'jira_project', 'jira_issue_type', *TICKET_OPTIONS):
            getattr(self, option).setText(str(getattr(conf, option) or ''))
        self.teams_url.setText(str(conf.teams_url or ''))
        self.cmdb_url.setText(str(conf.cmdb_url or ''))
        self.cmdb_app_token.setText(str(conf.cmdb_app_token or ''))
        self.cmdb_user_token.setText(str(conf.cmdb_user_token or ''))
        for option in ('jobs_allowed', 'rundeck_url', 'rundeck_token', 'awx_url', 'awx_token'):
            getattr(self, option).setText(str(getattr(conf, option) or ''))
        self.show_inbound_state()
        self.runbooks_access.setCurrentIndex(1 if conf.runbooks_access == 'actions' else 0)
        self.initialize_downtime()
        self.show_mcp_state()
        self.show_mcp_config()

    def initialize_display(self):
        index = self.theme.findData(str(conf.ui_theme).lower())
        self.theme.setCurrentIndex(max(index, 0))
        self.occurrence_hours.setValue(window_hours(conf.alert_occurrence_hours))
        self.message_lines.setValue(message_lines(conf.message_lines))
        self.flapping_enabled.setChecked(conf.flapping_enabled is True)
        for widget, value, default, lowest, highest in (
                (self.flapping_changes, conf.flapping_changes, flapping.DEFAULT_CHANGES, flapping.MIN_CHANGES,
                 flapping.MAX_CHANGES),
                (self.flapping_minutes, conf.flapping_minutes, flapping.DEFAULT_MINUTES, 1, flapping.MAX_MINUTES)):
            widget.setValue(flapping.bounded(value, default, lowest, highest))
            widget.setEnabled(self.flapping_enabled.isChecked())
        for combo, value in ((self.secondary_sort_field, conf.secondary_sort_field),
                             (self.secondary_sort_order, str(conf.secondary_sort_order).lower())):
            combo.setCurrentIndex(max(combo.findData(value), 0))
        self.fill_columns(conf.table_columns)
        self.fill_shortcuts(conf.shortcuts)
        self.history_enabled.setChecked(conf.history_enabled is True)
        self.history_days.setValue(bounded(conf.history_days, DEFAULT_DAYS, 1, MAX_DAYS))
        self.history_megabytes.setValue(bounded(conf.history_megabytes, DEFAULT_MEGABYTES, MIN_MEGABYTES,
                                                MAX_MEGABYTES))
        self.notify_message_change.setChecked(conf.notify_message_change is True)
        self.notify_message_change.setEnabled(conf.history_enabled is True)
        self.show_history_state()
        self.priority.load()
        self.duration_filter.load()
        self.attempt_filter.load()

    def show_history_state(self):
        history = get_history(conf.configdir)
        self.history_state.setText(f'Used at the moment: {history.size() / 1024 / 1024:.1f} MB. {history.problem}')

    def change_history(self, title, method):
        """
        returns if it worked
        """
        try:
            method(get_history(conf.configdir))
        except (HistoryError, sqlite3.Error, OSError) as error:
            QMessageBox.warning(self.window, title, f'This did not work: {error}')
            return False
        finally:
            self.show_history_state()
        return True

    def backup_history(self):
        path = QFileDialog.getSaveFileName(self.window, 'Save copy of the history', 'nagstamon-history.sqlite3',
                                           'SQLite (*.sqlite3)')[0]
        if path and self.change_history('Save copy', lambda history: history.backup(path)):
            QMessageBox.information(self.window, 'Save copy', 'The copy has been saved.')

    def restore_history(self):
        path = QFileDialog.getOpenFileName(self.window, 'Restore copy of the history', '', 'SQLite (*.sqlite3)')[0]
        if path and QMessageBox.question(self.window, 'Restore copy',
                                         'The copy replaces the whole current history. Continue?') \
                == QMessageBox.StandardButton.Yes \
                and self.change_history('Restore copy', lambda history: history.restore(path)):
            QMessageBox.information(self.window, 'Restore copy', 'The history has been restored.')

    def clear_history(self):
        if QMessageBox.question(self.window, 'Delete history',
                                'The whole history will be deleted and can not be brought back. Continue?') \
                == QMessageBox.StandardButton.Yes:
            self.change_history('Delete history', lambda history: history.clear())

    def fill_shortcuts(self, text):
        for key, keys in load_shortcuts(text).items():
            self.shortcut_fields[key].setKeySequence(QKeySequence(keys))

    def selected_shortcuts(self):
        # the portable text is the same for all languages
        return {key: field.keySequence().toString() for key, field in self.shortcut_fields.items()}

    def fill_columns(self, text):
        self.columns.clear()
        for key, visible in load_columns(text):
            item = QListWidgetItem(HEADERS_KEYS_HEADERS[key])
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
            self.columns.addItem(item)
        self.columns.setCurrentRow(0)

    def move_column(self, step):
        row = self.columns.currentRow()
        if row >= 0 and 0 <= row + step < self.columns.count():
            self.columns.insertItem(row + step, self.columns.takeItem(row))
            self.columns.setCurrentRow(row + step)

    def selected_columns(self):
        items = (self.columns.item(row) for row in range(self.columns.count()))
        return [(item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked) for item in items]

    def initialize_downtime(self):
        rule = DowntimeRule.from_config(conf.automatic_downtime_rule)
        self.downtime_enabled.setChecked(rule.enabled)
        fill_nagios_monitors(self.downtime_server, rule.server)
        self.downtime_services.setPlainText('\n'.join(rule.services))
        self.downtime_start.setTime(QTime.fromString(rule.start, 'HH:mm'))
        self.downtime_end.setTime(QTime.fromString(rule.end, 'HH:mm'))
        saved = load_gmud_rules(conf.gmud_downtime_rules)
        self.saved_gmuds = saved + (GmudRule(),) * (MAX_GMUDS - len(saved))
        for slot, gmud in zip(self.gmud_slots, self.saved_gmuds):
            slot.load(gmud)

    def refresh_downtime_servers(self, selected):
        fill_nagios_monitors(self.downtime_server, selected)
        for slot in self.gmud_slots:
            fill_nagios_monitors(slot.server, slot.server.currentData())

    def show_mcp_state(self):
        api = agent_api.current
        self.mcp_state.setText(f'Running on port {api.port}' if api else 'Not running')

    def show_mcp_config(self):
        command, args = agent_api.mcp_server_command(conf.configdir, default_config_dir())
        self.mcp_config.setPlainText(agent_api.mcp_client_config(self.mcp_client.currentText(), command, args))

    def copy_mcp_config(self):
        QApplication.clipboard().setText(self.mcp_config.toPlainText())

    def send_test(self):
        error = telegram_bot.send_test(self.tg_token.text().strip(), self.tg_chats.text())
        if error:
            QMessageBox.warning(self.window, 'Telegram', f'Test failed: {error}')
        else:
            QMessageBox.information(self.window, 'Telegram', 'Test message sent.')

    def create_webhook(self):
        group = QGroupBox('Webhook:')
        form = QFormLayout(group)
        self.webhook_enabled = QCheckBox('Send every change of an alert to another program')
        self.webhook_enabled.setToolTip('Shown alerts with the states which are notified, as JSON by HTTP POST. '
                                        'Names of hosts and services and the messages leave this computer.')
        self.webhook_url = QLineEdit()
        self.webhook_url.setPlaceholderText('https://server/path - http only for this computer')
        self.webhook_secret = QLineEdit()
        self.webhook_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.webhook_secret.setPlaceholderText('optional, signs every message (HMAC-SHA256)')
        self.webhook_details = QCheckBox('Also acknowledgements and downtimes')
        self.webhook_test = QPushButton('Send test event')
        self.webhook_test.clicked.connect(self.test_webhook)
        form.addRow(self.webhook_enabled)
        form.addRow('Address:', self.webhook_url)
        form.addRow('Secret:', self.webhook_secret)
        form.addRow(self.webhook_details)
        form.addRow(self.webhook_test)
        return group

    def create_inbound(self):
        group = QGroupBox('Alerts and events of other programs:')
        form = QFormLayout(group)
        self.inbound_enabled = QCheckBox('Receive signed messages (127.0.0.1 only)')
        self.inbound_enabled.setToolTip('Alerts need a monitor of the type External for every source, its secret signs '
                                        'them. Nothing can be acknowledged or executed this way.')
        self.inbound_port = QSpinBox()
        self.inbound_port.setRange(inbound.MIN_PORT, inbound.MAX_PORT)
        self.inbound_secret = QLineEdit()
        self.inbound_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.inbound_secret.setPlaceholderText('only needed for events which ask for an earlier collection')
        self.inbound_new = QPushButton('New secret, copied')
        self.inbound_new.setToolTip('Makes a random one and copies it to the clipboard')
        self.inbound_new.clicked.connect(self.make_inbound_secret)
        row = QHBoxLayout()
        row.addWidget(self.inbound_secret, 1)
        row.addWidget(self.inbound_new)
        self.inbound_state = QLabel()
        self.inbound_state.setTextFormat(Qt.TextFormat.PlainText)
        self.inbound_state.setWordWrap(True)
        form.addRow(self.inbound_enabled)
        form.addRow('Port:', self.inbound_port)
        form.addRow('Secret for events:', row)
        form.addRow(self.inbound_state)
        return group

    def create_jira(self):
        group = QGroupBox('Jira:')
        form = QFormLayout(group)
        self.jira_url = QLineEdit()
        self.jira_url.setPlaceholderText('https://yours.atlassian.net')
        self.jira_email = QLineEdit()
        self.jira_email.setPlaceholderText('e-mail of the Atlassian account')
        self.jira_token = QLineEdit()
        self.jira_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.jira_token.setPlaceholderText('API token of this account')
        self.jira_project = QLineEdit()
        self.jira_project.setPlaceholderText('key of the project, e.g. OPS')
        self.jira_issue_type = QLineEdit()
        self.jira_issue_type.setPlaceholderText('Task')
        check = QPushButton('Check login')
        check.clicked.connect(self.check_jira)
        for title, field in (('Address:', self.jira_url), ('E-mail:', self.jira_email), ('API token:', self.jira_token),
                             ('Project:', self.jira_project), ('Type of issue:', self.jira_issue_type)):
            form.addRow(title, field)
        form.addRow(check)
        group.setToolTip('Issues are only created from the menu of an alert, Jira..., after a confirmation.')
        return group

    def create_auto_tickets(self):
        from Nagstamon import tickets
        group = QGroupBox('Automatic tickets:')
        form = QFormLayout(group)
        self.auto_tickets_enabled = QCheckBox('Open tickets by these rules')
        self.auto_tickets_enabled.setToolTip('Never for acknowledged, in downtime, flapping, waiting for a known '
                                             'cause, already linked, or alerts of before; never with failed or '
                                             'stale data.')
        self.auto_tickets_simulate = QCheckBox('Only simulate: tell what would be opened, open nothing')
        self.auto_tickets_system = QComboBox()
        for platform, (name, _) in tickets.SYSTEMS.items():
            self.auto_tickets_system.addItem(name, platform)
        self.auto_tickets_states, self.auto_tickets_minutes = QLineEdit(), QLineEdit()
        self.auto_tickets_states.setPlaceholderText('CRITICAL,DOWN')
        self.auto_tickets_minutes.setPlaceholderText('10')
        self.auto_tickets_priorities, self.auto_tickets_customers = QLineEdit(), QLineEdit()
        self.auto_tickets_priorities.setPlaceholderText('all, or e.g. P1,P2')
        self.auto_tickets_customers.setPlaceholderText('all, or names of customers of the catalog')
        self.auto_tickets_hourly = QLineEdit()
        self.auto_tickets_hourly.setPlaceholderText('5')
        self.auto_resolve_enabled = QCheckBox('Propose to resolve linked tickets after so many minutes of OK')
        self.auto_resolve_enabled.setToolTip('Only proposed in the window Tickets..., resolving needs a confirmed '
                                             'click. Minutes of failed or stale collections do not count.')
        self.auto_resolve_minutes = QLineEdit()
        self.auto_resolve_minutes.setPlaceholderText('30')
        preview = QPushButton('Show simulation')
        preview.clicked.connect(self.show_auto_preview)
        form.addRow(self.auto_tickets_enabled)
        form.addRow(self.auto_tickets_simulate)
        for title, field in (('System:', self.auto_tickets_system), ('States:', self.auto_tickets_states),
                             ('Priorities:', self.auto_tickets_priorities), ('Customers:', self.auto_tickets_customers),
                             ('Lasting at least, min:', self.auto_tickets_minutes),
                             ('At most per hour:', self.auto_tickets_hourly)):
            form.addRow(title, field)
        form.addRow(self.auto_resolve_enabled)
        form.addRow('OK at least, min:', self.auto_resolve_minutes)
        form.addRow(preview)
        return group

    def show_auto_preview(self):
        from Nagstamon.auto_tickets import get_auto_tickets
        lines = get_auto_tickets(conf.configdir).preview()
        QMessageBox.information(self.window, 'Automatic tickets',
                                '\n'.join(lines[-20:]) if lines else 'The simulation would not have opened any yet.')

    def create_ticket_system(self, platform, title, fields):
        group = QGroupBox(title)
        form = QFormLayout(group)
        for option, label, hint, secret in fields:
            edit = QLineEdit()
            edit.setPlaceholderText(hint)
            if secret:
                edit.setEchoMode(QLineEdit.EchoMode.Password)
            setattr(self, option, edit)
            form.addRow(label, edit)
        check = QPushButton('Check login')
        check.clicked.connect(lambda: self.check_tickets(platform, [field[0] for field in fields]))
        form.addRow(check)
        group.setToolTip('Tickets are only created from the menu of an alert, Tickets..., after a confirmation.')
        return group

    def check_tickets(self, platform, options):
        from types import SimpleNamespace
        from Nagstamon import tickets
        from Nagstamon.itsm import ItsmError
        values = SimpleNamespace(**{option: getattr(self, option).text().strip() for option in options})
        try:
            text = tickets.get_adapter(values, platform).check()
        except ItsmError as error:
            text = f'This did not work: {error}'
        QMessageBox.information(self.window, tickets.SYSTEMS[platform][0], text)

    def check_jira(self):
        from types import SimpleNamespace
        from Nagstamon import tickets
        from Nagstamon.itsm import ItsmError
        values = SimpleNamespace(jira_url=self.jira_url.text().strip(), jira_email=self.jira_email.text().strip(),
                                 jira_token=self.jira_token.text(), jira_project=self.jira_project.text().strip(),
                                 jira_issue_type=self.jira_issue_type.text().strip())
        try:
            text = tickets.get_adapter(values, 'jira').check()
        except ItsmError as error:
            text = f'This did not work: {error}'
        QMessageBox.information(self.window, 'Jira', text)

    def create_slack(self):
        group = QGroupBox('Slack:')
        form = QFormLayout(group)
        self.slack_enabled = QCheckBox('Post every change of an alert into channels of Slack')
        self.slack_enabled.setToolTip('Needs a Slack app with the scope chat:write, invited into the channels. '
                                      'Names of hosts and services and the messages leave this computer.')
        self.slack_token = QLineEdit()
        self.slack_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.slack_token.setPlaceholderText('bot token of the app, xoxb-...')
        self.slack_channels = QLineEdit()
        self.slack_channels.setPlaceholderText('ids of the allowed channels, e.g. C012AB3CD, separated by commas')
        test = QPushButton('Send test message')
        test.clicked.connect(lambda: self.tell_test('Slack', __import__('Nagstamon.slack', fromlist=['send_test'])
                                                    .send_test(self.slack_token.text(), self.slack_channels.text())))
        form.addRow(self.slack_enabled)
        form.addRow('Bot token:', self.slack_token)
        form.addRow('Channels:', self.slack_channels)
        form.addRow(test)
        return group

    def create_mail(self):
        group = QGroupBox('E-mail:')
        form = QFormLayout(group)
        self.mail_enabled = QCheckBox('Send every change of an alert by e-mail')
        self.mail_method = QComboBox()
        self.mail_method.addItem('SMTP with TLS', 'smtp')
        self.mail_method.addItem('Microsoft Graph', 'graph')
        self.mail_from = QLineEdit()
        self.mail_from.setPlaceholderText('sender, for Graph the mailbox which sends')
        self.mail_recipients = QLineEdit()
        self.mail_recipients.setPlaceholderText('allowed recipients, separated by commas')
        self.mail_smtp_host, self.mail_smtp_port = QLineEdit(), QLineEdit()
        self.mail_smtp_host.setPlaceholderText('smtp.example.com')
        self.mail_smtp_port.setPlaceholderText('587')
        self.mail_smtp_security = QComboBox()
        self.mail_smtp_security.addItem('STARTTLS', 'starttls')
        self.mail_smtp_security.addItem('TLS from the start', 'tls')
        self.mail_smtp_user, self.mail_smtp_password = QLineEdit(), QLineEdit()
        self.mail_smtp_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.mail_graph_tenant, self.mail_graph_client, self.mail_graph_secret = QLineEdit(), QLineEdit(), QLineEdit()
        self.mail_graph_tenant.setPlaceholderText('id of the tenant')
        self.mail_graph_client.setPlaceholderText('id of the app, with the application permission Mail.Send')
        self.mail_graph_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.mail_graph_secret.setPlaceholderText('client secret of the app')
        self.graph_names_enabled = QCheckBox('Show names of operators from Microsoft Graph')
        self.graph_names_enabled.setToolTip('Uses the app of Graph above, which then also needs the application '
                                            'permission User.Read.All. Login@domain is asked, only the name is kept.')
        self.graph_names_domain = QLineEdit()
        self.graph_names_domain.setPlaceholderText('domain of the logins, e.g. example.com')
        test = QPushButton('Send test e-mail')
        test.clicked.connect(self.test_mail)
        form.addRow(self.mail_enabled)
        for title, field in (('Way:', self.mail_method), ('Sender:', self.mail_from),
                             ('Recipients:', self.mail_recipients), ('SMTP server:', self.mail_smtp_host),
                             ('SMTP port:', self.mail_smtp_port), ('Security:', self.mail_smtp_security),
                             ('SMTP user:', self.mail_smtp_user), ('SMTP password:', self.mail_smtp_password),
                             ('Graph tenant:', self.mail_graph_tenant), ('Graph app:', self.mail_graph_client),
                             ('Graph secret:', self.mail_graph_secret)):
            form.addRow(title, field)
        form.addRow(test)
        form.addRow(self.graph_names_enabled)
        form.addRow('Domain of logins:', self.graph_names_domain)
        return group

    def read_mail(self):
        from types import SimpleNamespace
        values = {option: getattr(self, option).text().strip() for option in MAIL_TEXTS}
        values.update(mail_method=self.mail_method.currentData(),
                      mail_smtp_security=self.mail_smtp_security.currentData(),
                      mail_smtp_password=self.mail_smtp_password.text(),
                      mail_graph_secret=self.mail_graph_secret.text())
        return SimpleNamespace(**values)

    def test_mail(self):
        from Nagstamon import mail
        self.tell_test('E-mail', mail.send_test(self.read_mail()))

    def tell_test(self, title, error):
        QMessageBox.information(self.window, title, error or 'Sent, look whether it arrived.')

    def create_teams(self):
        group = QGroupBox('Microsoft Teams:')
        form = QFormLayout(group)
        self.teams_enabled = QCheckBox('Post every change of an alert as a card into a channel')
        self.teams_enabled.setToolTip('Needs a flow of Workflows in Teams, "When a Teams webhook request is received". '
                                      'Names of hosts and services and the messages leave this computer.')
        self.teams_url = QLineEdit()
        self.teams_url.setEchoMode(QLineEdit.EchoMode.Password)
        self.teams_url.setPlaceholderText('address of the flow, it contains its key')
        self.teams_test = QPushButton('Send test card')
        self.teams_test.clicked.connect(self.test_teams)
        form.addRow(self.teams_enabled)
        form.addRow('Address:', self.teams_url)
        form.addRow(self.teams_test)
        return group

    def test_teams(self):
        from Nagstamon import notifier, teams
        error = teams.send_test(self.teams_url.text().strip(), notifier.get_monitor_links(conf))
        QMessageBox.information(self.window, 'Microsoft Teams', error or 'Sent, look into the channel.')

    def create_cmdb(self):
        group = QGroupBox('CMDB (GLPI):')
        form = QFormLayout(group)
        self.cmdb_enabled = QCheckBox('Read the computers of GLPI and show them in the details')
        self.cmdb_enabled.setToolTip('Only read, once an hour. Name, serial, state, location and the technical '
                                     'responsible of every computer the token may see are kept on this computer.')
        self.cmdb_url = QLineEdit()
        self.cmdb_url.setPlaceholderText('https://glpi/apirest.php')
        self.cmdb_app_token = QLineEdit()
        self.cmdb_app_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.cmdb_app_token.setPlaceholderText('optional, the App-Token of the API client in GLPI')
        self.cmdb_user_token = QLineEdit()
        self.cmdb_user_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.cmdb_user_token.setPlaceholderText('API token of a user who may only read')
        form.addRow(self.cmdb_enabled)
        form.addRow('Address:', self.cmdb_url)
        form.addRow('App token:', self.cmdb_app_token)
        form.addRow('User token:', self.cmdb_user_token)
        return group

    def create_jobs(self):
        group = QGroupBox('Jobs of Rundeck and AWX:')
        form = QFormLayout(group)
        self.jobs_allowed = QLineEdit()
        self.jobs_allowed.setPlaceholderText('rundeck:<id>, awx:<id of the job template> - nothing else can be started')
        self.jobs_allowed.setToolTip('Runbook steps of the kind job may only start these, always after an approval. '
                                     'The job gets the parameters of the runbook and monitor, host, service, status.')
        form.addRow('Allowed jobs:', self.jobs_allowed)
        for system, title, hint in (('rundeck', 'Rundeck', 'API token'), ('awx', 'AWX', 'OAuth2 token')):
            url, token = QLineEdit(), QLineEdit()
            url.setPlaceholderText(f'https://{system}')
            token.setEchoMode(QLineEdit.EchoMode.Password)
            token.setPlaceholderText(f'{hint} which may only run the allowed jobs')
            setattr(self, f'{system}_url', url)
            setattr(self, f'{system}_token', token)
            form.addRow(f'{title}:', url)
            form.addRow(f'{title} token:', token)
        return group

    def make_inbound_secret(self):
        self.inbound_secret.setText(secrets.token_urlsafe(32))
        QApplication.clipboard().setText(self.inbound_secret.text())

    def show_inbound_state(self):
        self.inbound_state.setText(inbound.problem or (
            f'Running on port {inbound.current.port}' if inbound.current else 'Not running'))

    def create_messages(self):
        """
        how the messages of the Telegram bot and the webhook are sent
        """
        group = QGroupBox('Telegram and webhook:')
        layout = QVBoxLayout(group)
        form = QFormLayout()
        self.group_seconds, self.delivery_minutes = QSpinBox(), QSpinBox()
        self.group_seconds.setRange(0, 3600)
        self.group_seconds.setSuffix(' s')
        self.group_seconds.setSpecialValueText('off')
        self.group_seconds.setToolTip('What comes after a message waits or is added to it. Critical and worse is '
                                      'always sent at once.')
        self.delivery_minutes.setRange(1, 1440)
        self.delivery_minutes.setSuffix(' min')
        self.delivery_minutes.setToolTip('A message which could not be sent is tried again until it is older.')
        form.addRow('Group messages for:', self.group_seconds)
        form.addRow('Try to send for:', self.delivery_minutes)
        layout.addLayout(form)
        note = QLabel('Remind of alerts which are neither acknowledged nor in downtime, 0 is off:')
        note.setWordWrap(True)
        layout.addWidget(note)
        grid = QGridLayout()
        grid.addWidget(QLabel('Every'), 1, 0)
        grid.addWidget(QLabel('At most'), 2, 0)
        self.reminders = {}
        for priority in PRIORITIES:
            minutes, times = QSpinBox(), QSpinBox()
            minutes.setRange(0, notifier.MAX_REMINDER_MINUTES)
            minutes.setSuffix(' min')
            minutes.setAccessibleName(f'Minutes between reminders of P{priority}')
            times.setRange(1, notifier.MAX_REMINDERS)
            times.setSuffix('x')
            times.setAccessibleName(f'Number of reminders of P{priority}')
            grid.addWidget(QLabel(f'P{priority}'), 0, priority)
            grid.addWidget(minutes, 1, priority)
            grid.addWidget(times, 2, priority)
            self.reminders[priority] = minutes, times
        layout.addLayout(grid)
        return group

    def create_incidents(self):
        """
        what is made out of the catalog of systems
        """
        group = QGroupBox('Systems and incidents:')
        form = QFormLayout(group)
        self.incidents_enabled = QCheckBox('Put alerts of the same system together')
        self.incidents_enabled.setToolTip('The menu "Systems..." tells which alerts belong to a system, "Incidents..." '
                                          'shows the result. The tables do not change.')
        self.incident_minutes, self.storm_alerts = QSpinBox(), QSpinBox()
        self.incident_minutes.setRange(1, 1440)
        self.incident_minutes.setSuffix(' min')
        self.storm_alerts.setRange(0, 1000)
        self.storm_alerts.setSpecialValueText('off')
        self.storm_alerts.setToolTip('New alerts of one system within 5 minutes. Meanwhile messages of Telegram and the '
                                     'webhook are grouped, except P1.')
        self.inhibit = QCheckBox('Telegram and webhook wait if a system it depends on does not work')
        self.inhibit.setToolTip('At most one hour, never for P1, and not if the alert gets worse. Only verified '
                                'dependencies count. Tables and notifications of the desktop do not change.')
        form.addRow(self.incidents_enabled)
        form.addRow('If they begin within:', self.incident_minutes)
        form.addRow('Storm of alerts from:', self.storm_alerts)
        form.addRow(self.inhibit)
        self.relations = QCheckBox('Read parents and dependencies from the monitors, once an hour')
        self.relations.setToolTip('Parents of Nagios 4 and trigger dependencies of Zabbix, only read. They hold a '
                                  'notice back only after being accepted in Incidents > Relations.')
        form.addRow(self.relations)
        self.inventory = QCheckBox('Read how much is fine from the monitors, every 15 minutes')
        self.inventory.setToolTip('Hosts up and services OK of Nagios 4, triggers OK of Zabbix, shown in Tree of '
                                  'alerts. Only read; nothing is counted as fine because it has no alert.')
        form.addRow(self.inventory)
        self.room_seconds = QSpinBox()
        self.room_seconds.setRange(0, 3600)
        self.room_seconds.setSuffix(' s')
        self.room_seconds.setSpecialValueText('do not turn')
        self.room_seconds.setAccessibleName('Seconds per view of the control room')
        form.addRow('Control room, each view for:', self.room_seconds)
        self.room_pause = QCheckBox('Control room: stay on the first view for 5 minutes when a new critical alert comes')
        form.addRow(self.room_pause)
        for widget in (self.incident_minutes, self.storm_alerts, self.inhibit):
            self.incidents_enabled.toggled.connect(widget.setEnabled)
        return group

    def test_webhook(self):
        error = webhook.send_test(self.webhook_url.text().strip(), self.webhook_secret.text())
        if error:
            QMessageBox.warning(self.window, 'Webhook', f'Test failed: {error}')
        else:
            QMessageBox.information(self.window, 'Webhook', 'Test event sent.')

    def downtime_rule(self):
        names = (line.strip() for line in self.downtime_services.toPlainText().splitlines())
        return DowntimeRule(enabled=self.downtime_enabled.isChecked(),
                            server=self.downtime_server.currentData() or '',
                            services=tuple(dict.fromkeys(name for name in names if name)),
                            start=self.downtime_start.time().toString('HH:mm'),
                            end=self.downtime_end.time().toString('HH:mm'))

    def find_problems(self):
        """
        (title, text, tab, field, question) of whatever can not be stored, a question only needs a yes
        """
        if not any(visible for _, visible in self.selected_columns()):
            yield 'Columns', 'Choose at least one column to be shown.', self.columns_tab, None, False

        conflict = find_problem(self.selected_shortcuts())
        if conflict:
            key, problem = conflict
            yield 'Shortcuts', f'The shortcut for "{SHORTCUTS[key][0]}" can not be used: {problem}.', \
                self.shortcuts_tab, self.shortcut_fields[key], False

        problem = self.webhook_enabled.isChecked() and webhook.find_problem(self.webhook_url.text().strip())
        if problem:
            yield 'Webhook', problem, self.integrations_tab, self.webhook_url, False

        if self.inbound_enabled.isChecked() and 0 < len(self.inbound_secret.text()) < inbound.MIN_SECRET:
            yield 'Events', f'The secret needs at least {inbound.MIN_SECRET} characters.', self.integrations_tab, \
                self.inbound_secret, False

        problem = self.priority.find_problem()
        if problem:
            yield 'Priority and SLA', problem, self.priority, None, False

        rule = self.downtime_rule()
        if rule.enabled and (not rule.server or not rule.services or rule.start == rule.end):
            yield 'Automatic downtime', 'Choose a Nagios monitor, enter at least one service, and set different start ' \
                'and end times.', self.automation_tab, None, False

        now = datetime.now()
        for index, (slot, saved) in enumerate(zip(self.gmud_slots, self.saved_gmuds)):
            gmud = slot.rule()
            if not gmud.enabled or gmud == saved:
                continue
            if not gmud.validate() or gmud.deadline <= now:
                yield f'GMUD {index + 1}', 'Choose a Nagios monitor, enter a GMUD number and at least one keyword, ' \
                    'and choose a future end date and time.', self.gmud_tab, slot, False
            elif gmud.deadline - now > LONG_GMUD:
                yield f'GMUD {index + 1}', f'This GMUD silences matching services for {(gmud.deadline - now).days} ' \
                    f'days, until {gmud.deadline:%d-%m-%Y %H:%M}. Is that correct?', self.gmud_tab, slot, True

    def validate(self):
        for title, text, tab, field, question in self.find_problems():
            if question and QMessageBox.question(self.window, title, text) == QMessageBox.StandardButton.Yes:
                continue
            self.window.tabs.setCurrentWidget(tab)
            if tab is self.gmud_tab:
                self.gmud_tabs.setCurrentWidget(field)
            elif field:
                field.setFocus()
                if tab is self.integrations_tab:
                    tab.ensureWidgetVisible(field)
            if not question:
                QMessageBox.warning(self.window, title, text)
            return False
        return True

    def get_fields(self):
        """
        name -> widget of everything which can be set here and has no name in the .ui, for DashManage
        """
        fields = {name: widget for name, widget in vars(self).items() if name not in ('mcp_client', 'mcp_config') and
                  isinstance(widget, (QCheckBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit, QSpinBox, QTimeEdit))}
        for part in (self.duration_filter, self.attempt_filter):
            fields.update({f'filter_{part.name}_enabled': part.enabled, f'filter_{part.name}_operator': part.operator,
                           f'filter_{part.name}_value': part.value})
            if part.unit in part.widgets:
                fields[f'filter_{part.name}_unit'] = part.unit
        for priority, (minutes, times) in self.reminders.items():
            fields.update({f'reminder_minutes_{priority}': minutes, f'reminder_times_{priority}': times})
        fields.update({f'shortcut_{key}': field for key, field in self.shortcut_fields.items()})
        fields.update(self.priority.get_fields())
        for number, slot in enumerate(self.gmud_slots, 1):
            fields.update({f'gmud_{number}_{key}': getattr(slot, key)
                           for key in ('enabled', 'server', 'number', 'keywords', 'end')})
        return fields

    def ok(self):
        """
        store values into conf - called by DialogSettings.ok() before saving;
        returns True if the theme changed, which needs a restart for every part to follow
        """
        old_theme = str(conf.ui_theme).lower()
        conf.ui_theme = self.theme.currentData()
        conf.alert_occurrence_hours = self.occurrence_hours.value()
        conf.message_lines = self.message_lines.value()
        conf.flapping_enabled = self.flapping_enabled.isChecked()
        conf.flapping_changes = self.flapping_changes.value()
        conf.flapping_minutes = self.flapping_minutes.value()
        conf.secondary_sort_field = self.secondary_sort_field.currentData()
        conf.secondary_sort_order = self.secondary_sort_order.currentData()
        conf.table_columns = save_columns(self.selected_columns())
        conf.shortcuts = save_shortcuts(self.selected_shortcuts())
        conf.history_enabled = self.history_enabled.isChecked()
        conf.history_days = self.history_days.value()
        conf.history_megabytes = self.history_megabytes.value()
        conf.notify_message_change = self.notify_message_change.isChecked()
        self.priority.save()
        self.duration_filter.save()
        self.attempt_filter.save()
        conf.agent_api_enabled = self.mcp_enabled.isChecked()
        conf.status_files_enabled = self.status_files.isChecked()
        conf.telegram_enabled = self.tg_enabled.isChecked()
        conf.telegram_bot_token = self.tg_token.text().strip()
        conf.telegram_chat_ids = self.tg_chats.text().strip()
        conf.agent_api_access = self.mcp_access.currentData()
        conf.agent_api_port = self.api_port.value()
        conf.dashboard_token = self.dashboard_token.text()
        conf.telegram_user_ids = self.tg_users.text().strip()
        conf.telegram_alerts = self.tg_alerts.isChecked()
        conf.telegram_commands = self.tg_commands.isChecked()
        conf.webhook_enabled = self.webhook_enabled.isChecked()
        conf.webhook_url = self.webhook_url.text().strip()
        conf.webhook_secret = self.webhook_secret.text()
        conf.webhook_details = self.webhook_details.isChecked()
        conf.inbound_enabled = self.inbound_enabled.isChecked()
        conf.inbound_port = self.inbound_port.value()
        conf.inbound_secret = self.inbound_secret.text()
        conf.cmdb_enabled = self.cmdb_enabled.isChecked()
        conf.teams_enabled = self.teams_enabled.isChecked()
        conf.slack_enabled, conf.mail_enabled = self.slack_enabled.isChecked(), self.mail_enabled.isChecked()
        conf.graph_names_enabled = self.graph_names_enabled.isChecked()
        conf.graph_names_domain = self.graph_names_domain.text().strip()
        conf.slack_token, conf.slack_channels = self.slack_token.text().strip(), self.slack_channels.text().strip()
        for option, value in vars(self.read_mail()).items():
            setattr(conf, option, value)
        for option in ('jira_url', 'jira_email', 'jira_project', 'jira_issue_type'):
            setattr(conf, option, getattr(self, option).text().strip())
        conf.jira_token = self.jira_token.text()
        for option in TICKET_OPTIONS:
            setattr(conf, option, getattr(self, option).text().strip())
        for option in ('auto_tickets_enabled', 'auto_tickets_simulate', 'auto_resolve_enabled'):
            setattr(conf, option, getattr(self, option).isChecked())
        for option in AUTO_TEXTS:
            setattr(conf, option, getattr(self, option).text().strip())
        conf.auto_tickets_system = self.auto_tickets_system.currentData()
        conf.teams_url = self.teams_url.text().strip()
        conf.cmdb_url = self.cmdb_url.text().strip()
        conf.cmdb_app_token = self.cmdb_app_token.text()
        conf.cmdb_user_token = self.cmdb_user_token.text()
        for option in ('jobs_allowed', 'rundeck_url', 'awx_url'):
            setattr(conf, option, getattr(self, option).text().strip())
        conf.rundeck_token, conf.awx_token = self.rundeck_token.text(), self.awx_token.text()
        conf.runbooks_access = self.runbooks_access.currentData()
        conf.notify_group_seconds = self.group_seconds.value()
        conf.incidents_enabled = self.incidents_enabled.isChecked()
        conf.incident_minutes = self.incident_minutes.value()
        conf.storm_alerts = self.storm_alerts.value()
        conf.inhibit_enabled = self.inhibit.isChecked()
        conf.monitor_relations_enabled = self.relations.isChecked()
        conf.inventory_enabled = self.inventory.isChecked()
        conf.control_room_seconds = self.room_seconds.value()
        conf.control_room_pause = self.room_pause.isChecked()
        conf.delivery_minutes = self.delivery_minutes.value()
        conf.reminder_rules = notifier.save_reminders({
            priority: {'minutes': minutes.value(), 'times': times.value()}
            for priority, (minutes, times) in self.reminders.items()})
        conf.heartbeat_file = self.heartbeat.isChecked()
        conf.watchdog_enabled = self.watchdog.isChecked()
        conf.automatic_downtime_rule = self.downtime_rule().to_config()
        conf.gmud_downtime_rules = save_gmud_rules(tuple(slot.rule() for slot in self.gmud_slots))
        return old_theme != conf.ui_theme

    def apply(self):
        """
        start/stop the services after the configuration was saved - errors never break settings
        """
        for action in (lambda: agent_api.apply_agent_api(conf.agent_api_enabled),
                       telegram_bot.apply_telegram,
                       inbound.apply_inbound,
                       notifier.apply_webhook,
                       integration_health.watch_services):
            try:
                action()
            except Exception:
                from Nagstamon.log_sanitizer import print_exc
                print_exc()
