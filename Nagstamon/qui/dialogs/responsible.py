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

from Nagstamon.alert_marks import get_marks, MAX_NAME
from Nagstamon.config import conf
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.snooze import list_names
from Nagstamon.qui.qt import (QMessageBox,
                              Signal,
                              Slot)


class DialogResponsible(Dialog):
    """
    take alerts over or hand them to somebody else, only known in this Nagstamon
    """
    # responsibles have changed
    changed = Signal()

    server = None
    alerts = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_responsible')
        self.window.combobox_responsible.lineEdit().setMaxLength(MAX_NAME)
        self.window.combobox_responsible.lineEdit().setPlaceholderText('nobody')

    def initialize(self, server, alerts):
        """
        alerts are (host, service)
        """
        self.server, self.alerts = server, alerts
        marks = get_marks(conf.configdir)
        now = {marks.get_responsible(server.name, *alert) for alert in alerts} - {''}
        self.window.label_alerts.setText(list_names(alerts))
        self.window.label_now.setText(f'Now: {", ".join(sorted(now))}')
        self.window.label_now.setVisible(bool(now))
        combobox = self.window.combobox_responsible
        combobox.clear()
        combobox.addItems(list(dict.fromkeys([getuser(), *marks.responsibles()])))
        # taking over is what is wanted most of the time
        combobox.setCurrentIndex(0)
        combobox.setFocus()
        combobox.lineEdit().selectAll()

    @Slot()
    def ok(self):
        try:
            get_marks(conf.configdir).set_responsible([(self.server.name, *alert) for alert in self.alerts],
                                                      self.window.combobox_responsible.currentText())
        except OSError as error:
            QMessageBox.warning(self.window, 'Responsible', f'The responsible could not be stored: {error}')
            return
        self.changed.emit()
        super().ok()
