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

from getpass import getuser

from Nagstamon.alert_evidence import EvidenceError, rule_out
from Nagstamon.config import conf
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.snooze import list_names
from Nagstamon.qui.qt import (QMessageBox,
                              Signal,
                              Slot)


class DialogRuledOut(Dialog):
    """
    tell which hypothesis about alerts is wrong, so nobody has to try it again
    """
    # there is something new in the history
    changed = Signal()

    server = None
    alerts = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_ruled_out')

    def initialize(self, server, alerts):
        """
        alerts are (host, service)
        """
        self.server, self.alerts = server, alerts
        self.window.label_alerts.setText(list_names(alerts))
        self.window.lineedit_hypothesis.clear()
        self.window.lineedit_reason.clear()
        self.window.lineedit_hypothesis.setFocus()

    @Slot()
    def ok(self):
        try:
            rule_out(conf, [(self.server.name, *alert) for alert in self.alerts], self.window.lineedit_hypothesis.text(),
                     self.window.lineedit_reason.text(), getuser())
        except EvidenceError as error:
            QMessageBox.warning(self.window, 'Ruled out', str(error))
            return
        self.changed.emit()
        super().ok()
