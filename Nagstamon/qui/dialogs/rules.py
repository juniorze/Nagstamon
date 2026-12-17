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

from copy import deepcopy

from Nagstamon.automation import TRIGGERS
from Nagstamon.config import conf
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QCheckBox,
                              QComboBox,
                              QFormLayout,
                              QHBoxLayout,
                              QLabel,
                              QLineEdit,
                              QListWidget,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QScrollArea,
                              Qt,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.rules_file import preview, RulesError, RulesFile
from Nagstamon.servers import servers

TITLE = 'Automation rules'
MAX_SHOWN = 20
# key, label and what an empty field means
TEXTS = (('name', 'Name:', ''), ('server', 'Monitor:', 'every monitor'), ('host', 'Host:', 'every host'),
         ('service', 'Service:', 'every service, ^$ for the host itself'),
         ('status', 'Status:', 'every problem, ^(OK|UP)$ for recoveries'),
         ('status_info', 'Status information:', 'every text'), ('script', 'Script:', ''))
NUMBERS = (('cooldown_seconds', 'Seconds between runs:', '300'), ('timeout_seconds', 'Stop after seconds:', '120'),
           ('verify_seconds', 'Wait for recovery, seconds:', '0, do not wait'),
           ('breaker_failures', 'Pause after failures:', '0, never'))
FLAGS = (('enabled', 'Active', True), ('dry_run', 'Only simulate, write it to automation.log', False),
         ('recheck_after', 'Ask for a new check after the script', False))
EDITED = {key for key, *_ in TEXTS + NUMBERS + FLAGS} | {'trigger', 'args'}


class DialogRules(Dialog):
    """
    form for the file of the automation rules, only what is changed here is changed there
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_rules')
        self.file, self.rules, self.row = None, [], -1
        layout = self.window.layout()
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        layout.insertWidget(0, self.note)
        common = QHBoxLayout()
        self.active, self.simulate = QCheckBox('Automation is active'), QCheckBox('Only simulate all rules')
        self.folders = QLineEdit()
        self.folders.setPlaceholderText('every folder; several are separated by ;')
        self.folders.setAccessibleName('Folders of scripts')
        common.addWidget(self.active)
        common.addWidget(self.simulate)
        common.addWidget(QLabel('Scripts only from:'))
        common.addWidget(self.folders, 1)
        layout.insertLayout(1, common)
        content = QHBoxLayout()
        layout.insertLayout(2, content, 1)
        box = QVBoxLayout()
        self.listing = QListWidget()
        self.listing.setAccessibleName(TITLE)
        self.listing.currentRowChanged.connect(self.choose)
        box.addWidget(self.listing)
        buttons = QHBoxLayout()
        for text, method in (('New', self.add), ('Delete', self.remove)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, run=method: run())
            buttons.addWidget(button)
        box.addLayout(buttons)
        content.addLayout(box, 1)
        self.form = QWidget()
        form = QFormLayout(self.form)
        self.fields = {}
        for key, label, empty in TEXTS + NUMBERS:
            field = self.fields[key] = QLineEdit()
            field.setPlaceholderText(empty)
            form.addRow(label, field)
        self.fields['name'].editingFinished.connect(self.store)
        for key, _, _ in TEXTS[1:6]:
            self.fields[key].setToolTip('Regular expression, found anywhere in the text')
        self.args = QPlainTextEdit()
        self.args.setPlaceholderText('One argument per line, for example $HOST$')
        self.args.setMaximumHeight(80)
        self.args.setTabChangesFocus(True)
        form.insertRow(len(TEXTS), 'Arguments:', self.args)
        self.trigger = QComboBox()
        for key, text in zip(TRIGGERS, ('when the state changes', 'at every collection', 'only by a runbook')):
            self.trigger.addItem(text, key)
        form.insertRow(len(TEXTS) + 1, 'Runs:', self.trigger)
        self.flags = {}
        for key, text, _ in FLAGS:
            self.flags[key] = QCheckBox(text)
            form.addRow(self.flags[key])
        self.kept = QLabel()
        self.kept.setTextFormat(Qt.TextFormat.PlainText)
        self.kept.setWordWrap(True)
        form.addRow(self.kept)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        right = QVBoxLayout()
        right.addWidget(scroll, 3)
        self.show_preview = QPushButton('Preview')
        self.show_preview.setToolTip('Which open alerts fit now and what would be run for them, nothing is started')
        self.show_preview.setAutoDefault(False)
        self.show_preview.clicked.connect(lambda checked=False: self.preview())
        right.addWidget(self.show_preview)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName('Preview')
        right.addWidget(self.result, 1)
        content.addLayout(right, 3)

    @Slot()
    def show_all(self):
        try:
            self.file = RulesFile(conf.configdir)
        except RulesError as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return
        self.note.setText(f'{self.file.path} - comments and everything not shown here stay as they are.')
        settings = self.file.settings
        self.active.setChecked(settings.get('enabled', True) in (True, 1))
        self.simulate.setChecked(settings.get('dry_run', False) in (True, 1))
        self.folders.setText(self.get_folders())
        self.rules, self.row = [(number, deepcopy(rule)) for number, rule in enumerate(self.file.rules)], -1
        self.listing.blockSignals(True)
        self.listing.clear()
        self.listing.addItems([str(rule.get('name') or 'unnamed') for _, rule in self.rules])
        self.listing.setCurrentRow(0 if self.rules else -1)
        self.listing.blockSignals(False)
        self.choose(self.listing.currentRow())
        self.show()

    def get_folders(self):
        folders = self.file.settings.get('allowed_paths')
        return ';'.join(map(str, folders if isinstance(folders, list) else [folders] if folders else []))

    def get_settings(self):
        """
        only what is different from before is set
        """
        settings = dict(self.file.settings)
        for key, box, default in (('enabled', self.active, True), ('dry_run', self.simulate, False)):
            if box.isChecked() != (settings.get(key, default) in (True, 1)):
                settings[key] = box.isChecked()
        if self.folders.text() != self.get_folders():
            folders = [part.strip() for part in self.folders.text().split(';') if part.strip()]
            if folders:
                settings['allowed_paths'] = folders
            else:
                settings.pop('allowed_paths', None)
        return settings

    # --- rules

    @staticmethod
    def get_args(rule):
        args = rule.get('args') or []
        return '\n'.join(map(str, args if isinstance(args, list) else [args]))

    @staticmethod
    def get_text(rule, key):
        return '' if rule.get(key) is None else str(rule[key])

    def add(self):
        self.store()
        # it has to be wanted that a new one really does something
        self.rules.append((None, {'name': '', 'dry_run': True}))
        self.listing.addItem('New rule')
        self.listing.setCurrentRow(len(self.rules) - 1)
        self.fields['name'].setFocus()

    def remove(self):
        row, self.row = self.listing.currentRow(), -1
        if row >= 0:
            del self.rules[row]
            self.listing.blockSignals(True)
            self.listing.takeItem(row)
            self.listing.blockSignals(False)
            self.choose(self.listing.currentRow())

    @Slot(int)
    def choose(self, row):
        self.store()
        self.row = -1
        rule = self.rules[row][1] if 0 <= row < len(self.rules) else {}
        self.form.setEnabled(bool(0 <= row < len(self.rules)))
        self.show_preview.setEnabled(self.form.isEnabled())
        for key, field in self.fields.items():
            field.setText(self.get_text(rule, key))
            field.setCursorPosition(0)
        self.args.setPlainText(self.get_args(rule))
        self.trigger.setCurrentIndex(max(0, self.trigger.findData(str(rule.get('trigger', TRIGGERS[0])).lower())))
        for key, _, default in FLAGS:
            self.flags[key].setChecked(rule.get(key, default) in (True, 1))
        others = [f'{key}: {value}' for key, value in rule.items() if key not in EDITED]
        self.kept.setText('Only in the file: ' + ', '.join(others) if others else '')
        self.result.clear()
        self.row = row

    @Slot()
    def store(self):
        """
        take the form over, a field nobody touched is not changed
        """
        if not 0 <= self.row < len(self.rules):
            return
        rule = self.rules[self.row][1]
        numbers = {key for key, *_ in NUMBERS}
        for key, field in self.fields.items():
            text = field.text().strip()
            if text == self.get_text(rule, key).strip():
                continue
            if not text:
                rule.pop(key, None)
            elif key in numbers:
                try:
                    rule[key] = int(text)
                except ValueError:
                    # told when it is checked
                    rule[key] = text
            else:
                rule[key] = text
        if self.args.toPlainText() != self.get_args(rule):
            args = [line for line in self.args.toPlainText().split('\n') if line.strip()]
            if args:
                rule['args'] = args
            else:
                rule.pop('args', None)
        if self.trigger.currentData() != str(rule.get('trigger', TRIGGERS[0])).lower():
            rule['trigger'] = self.trigger.currentData()
        for key, _, default in FLAGS:
            if self.flags[key].isChecked() != (rule.get(key, default) in (True, 1)):
                rule[key] = self.flags[key].isChecked()
        self.listing.item(self.row).setText(self.get_text(rule, 'name') or 'New rule')

    def preview(self):
        self.store()
        try:
            found = preview(self.rules[self.row][1], self.get_settings(), servers)
        except RulesError as error:
            self.result.setPlainText(str(error))
            return
        lines = [f'{len(found)} open alert{"s" if len(found) != 1 else ""} would fit. Nothing was started.']
        for monitor, host, service, status, command in found[:MAX_SHOWN]:
            lines += [f'{status} {host} {service} ({monitor})'.replace('  ', ' '), f'    {command}']
        if len(found) > MAX_SHOWN:
            lines.append(f'and {len(found) - MAX_SHOWN} more')
        self.result.setPlainText('\n'.join(lines))

    @Slot()
    def ok(self):
        self.store()
        try:
            self.file.save(self.rules, self.get_settings())
        except RulesError as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return
        super().ok()
