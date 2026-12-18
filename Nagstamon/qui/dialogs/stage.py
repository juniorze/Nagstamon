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

from getpass import getuser

from Nagstamon.alert_marks import get_marks, NEW, STAGE_NAMES, STAGES
from Nagstamon.config import conf
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.snooze import list_names
from Nagstamon.qui.qt import (QMessageBox,
                              Signal,
                              Slot)


class DialogStage(Dialog):
    """
    how far the team is with alerts, only known in this Nagstamon
    """
    # stages have changed
    changed = Signal()

    server = None
    alerts = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_stage')
        for stage in STAGES:
            self.window.combobox_stage.addItem(STAGE_NAMES[stage], stage)

    def initialize(self, server, alerts):
        """
        alerts are (host, service)
        """
        self.server, self.alerts = server, alerts
        marks = get_marks(conf.configdir)
        now = sorted({STAGE_NAMES[marks.get_stage(server.name, *alert)] for alert in alerts})
        self.window.label_alerts.setText(list_names(alerts))
        self.window.label_now.setText(f'Now: {", ".join(now)}')
        current = {marks.get_stage(server.name, *alert) for alert in alerts}
        # the next step is what is wanted most of the time
        following = STAGES[min(STAGES.index(max(current, key=STAGES.index)) + 1, len(STAGES) - 1)]
        self.window.combobox_stage.setCurrentIndex(self.window.combobox_stage.findData(following))
        self.window.lineedit_reason.clear()
        self.window.combobox_stage.setFocus()

    @Slot()
    def ok(self):
        stage = self.window.combobox_stage.currentData()
        reason = self.window.lineedit_reason.text()
        try:
            get_marks(conf.configdir).set_stage([(self.server.name, *alert) for alert in self.alerts], stage,
                                                getuser(), reason)
        except ValueError as error:
            QMessageBox.warning(self.window, 'Stage', str(error))
            if stage == NEW:
                self.window.lineedit_reason.setFocus()
            return
        except OSError as error:
            QMessageBox.warning(self.window, 'Stage', f'The stage could not be stored: {error}')
            return
        self.changed.emit()
        super().ok()
