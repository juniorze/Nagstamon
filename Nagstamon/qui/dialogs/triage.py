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

from Nagstamon import triage
from Nagstamon.agent_api import snapshot
from Nagstamon.config import conf
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QHBoxLayout,
                              QLabel,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QVBoxLayout,
                              QWidget,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.edit_table import EditTable
from Nagstamon.servers import servers

COLUMNS = (('name', 'Name'), ('effect', 'Effect'), ('action', 'Action'), ('enabled', 'On'),
           ('customer', 'Customer'), ('environment', 'Environment'), ('monitor', 'Monitor'), ('group', 'Group'),
           ('host', 'Host'), ('service', 'Service'), ('statuses', 'Statuses'), ('priorities', 'Priorities'),
           ('min_minutes', 'Min. minutes'), ('until', 'Until'), ('reason', 'Reason'), ('author', 'Author'))


class DialogTriage(Dialog):
    """
    one list of rules for display, notices, tickets and scripts, with a preview which changes nothing
    """
    changed = Signal()

    def __init__(self):
        Dialog.__init__(self, 'dialog_triage')
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(triage.NOTE)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.rules = EditTable('Triage rules', COLUMNS, ('enabled',),
                               choices={'effect': triage.EFFECTS, 'action': triage.ACTIONS})
        layout.addWidget(self.rules, 3)
        buttons = QHBoxLayout()
        self.button_preview = QPushButton('Preview with the current alerts')
        self.button_preview.setAutoDefault(False)
        self.button_preview.clicked.connect(self.preview)
        buttons.addWidget(self.button_preview)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName('Preview')
        layout.addWidget(self.result, 2)
        self.window.layout().insertWidget(0, page, 1)
        # rules as they were loaded, to keep the creation time
        self.created = {}

    @Slot()
    def show_all(self):
        rules = triage.load(conf.configdir)
        self.created = {rule['name']: rule['created'] for rule in rules.rules}
        self.rules.load(triage.to_row(rule) for rule in rules.rules)
        self.result.setPlainText(rules.problem or triage.describe_ended(rules))
        self.show()
        if rules.problem:
            QMessageBox.warning(self.window, 'Triage rules', f'The rules are not used: {rules.problem}')

    def collect(self):
        rules = []
        for entry in self.rules.get():
            rule = triage.to_rule(entry)
            rule['created'] = self.created.get(rule['name'], rule['created'])
            rules.append(rule)
        return triage.check({'schema': triage.SCHEMA, 'rules': rules})

    @Slot()
    def preview(self):
        """
        what the rules in the table would do now - nothing is stored or changed
        """
        try:
            rules = triage.Rules(self.collect())
        except triage.TriageError as error:
            self.result.setPlainText(str(error))
            return
        self.result.setPlainText('\n'.join(triage.describe_preview(conf, snapshot(servers)['problems'], rules)))

    @Slot()
    def ok(self):
        try:
            triage.save(conf.configdir, self.collect())
        except triage.TriageError as error:
            QMessageBox.warning(self.window, 'Triage rules', f'Nothing was stored. {error}')
            return
        self.changed.emit()
        super().ok()
