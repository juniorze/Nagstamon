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

from Nagstamon.alert_marks import get_marks
from Nagstamon.config import conf
from Nagstamon.priority import PRIORITIES
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.snooze import list_names
from Nagstamon.qui.qt import (QDialogButtonBox,
                              QMessageBox,
                              Signal,
                              Slot)

AUTOMATIC = 0


class DialogPriority(Dialog):
    """
    adjust the priority of alerts, only in this Nagstamon
    """
    # priorities have changed
    changed = Signal()

    server = None
    alerts = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_priority')
        self.window.combobox_priority.addItem('By the rules', AUTOMATIC)
        for priority in PRIORITIES:
            self.window.combobox_priority.addItem(f'P{priority}', priority)
        self.window.combobox_priority.currentIndexChanged.connect(self.check)
        self.window.lineedit_reason.textChanged.connect(self.check)

    def initialize(self, server, alerts, reason):
        """
        alerts are (host, service), reason belongs to the first one
        """
        self.server, self.alerts = server, alerts
        self.window.label_alerts.setText(list_names(alerts))
        self.window.label_now.setText(f'Now: {reason}')
        self.window.label_now.setVisible(len(alerts) == 1)
        adjusted = get_marks(conf.configdir).get_priority(server.name, *alerts[0]) or {}
        self.window.combobox_priority.setCurrentIndex(
            self.window.combobox_priority.findData(adjusted.get('priority', AUTOMATIC)))
        self.window.lineedit_reason.setText(adjusted.get('reason', ''))
        self.window.combobox_priority.setFocus()
        self.check()

    @Slot()
    def check(self):
        adjusted = self.window.combobox_priority.currentData() != AUTOMATIC
        self.window.lineedit_reason.setEnabled(adjusted)
        self.window.button_box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            not adjusted or bool(self.window.lineedit_reason.text().strip()))

    @Slot()
    def ok(self):
        priority = self.window.combobox_priority.currentData() or None
        try:
            get_marks(conf.configdir).set_priority([(self.server.name, *alert) for alert in self.alerts], priority,
                                                   self.window.lineedit_reason.text())
        except OSError as error:
            QMessageBox.warning(self.window, 'Priority', f'The priority could not be stored: {error}')
            return
        self.changed.emit()
        super().ok()
