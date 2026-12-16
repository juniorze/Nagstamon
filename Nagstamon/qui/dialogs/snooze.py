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

from datetime import datetime

from Nagstamon.alert_marks import get_marks
from Nagstamon.config import conf
from Nagstamon.numeric_filters import UNITS
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QHeaderView,
                              QMessageBox,
                              QTableWidgetItem,
                              Signal,
                              Slot)
from Nagstamon.qui.theme import is_critical
from Nagstamon.servers import servers

# more would not fit into the dialog
MAX_NAMES = 8
MAX_NAME_LENGTH = 100


def get_name(host, service):
    return f'{host}: {service}' if service else host


def list_names(alerts):
    names = [get_name(host, service)[:MAX_NAME_LENGTH] for host, service, *_ in alerts]
    if len(names) > MAX_NAMES:
        names[MAX_NAMES - 1:] = [f'... and {len(names) - MAX_NAMES + 1} more']
    return '\n'.join(names)


class DialogSnooze(Dialog):
    """
    hide alerts for a while, only in this Nagstamon
    """
    # snoozes have changed
    changed = Signal()

    server = None
    alerts = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_snooze')
        for unit in UNITS:
            self.window.combobox_unit.addItem(unit, unit)
        self.window.spinbox_value.setValue(1)
        self.window.combobox_unit.setCurrentIndex(self.window.combobox_unit.findData('hours'))

    def initialize(self, server, alerts):
        """
        alerts are (host, service, status)
        """
        self.server, self.alerts = server, alerts
        self.window.label_alerts.setText(list_names(alerts))
        critical = sum(is_critical(status) for _, _, status in alerts)
        self.window.label_warning.setText(f'Attention: {critical} of {len(alerts)} alerts are critical. '
                                          'You will not be notified about them while they are snoozed.')
        self.window.label_warning.setVisible(critical > 0)
        self.window.lineedit_reason.clear()
        self.window.spinbox_value.setFocus()

    @Slot()
    def ok(self):
        seconds = self.window.spinbox_value.value() * UNITS[self.window.combobox_unit.currentData()]
        try:
            get_marks(conf.configdir).snooze([(self.server.name, *alert) for alert in self.alerts], seconds,
                                             self.window.lineedit_reason.text().strip())
        except OSError as error:
            QMessageBox.warning(self.window, 'Snooze', f'The snooze could not be stored: {error}')
            return
        self.server.request_poll()
        self.changed.emit()
        super().ok()


class DialogSnoozed(Dialog):
    """
    all snoozed alerts
    """
    changed = Signal()

    entries = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_snoozed')
        header = self.window.table_snoozed.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.window.table_snoozed.itemSelectionChanged.connect(self.enable_button)
        self.window.button_wake.clicked.connect(self.wake)

    @Slot()
    def show(self):
        self.fill()
        super().show()

    def fill(self):
        self.entries = get_marks(conf.configdir).snoozed()
        table = self.window.table_snoozed
        table.setRowCount(len(self.entries))
        for row, entry in enumerate(self.entries):
            until = datetime.fromtimestamp(entry['until']).strftime('%x %X')
            for column, text in enumerate((entry['server'], get_name(entry['host'], entry['service']),
                                           entry['status'], until, entry['reason'])):
                table.setItem(row, column, QTableWidgetItem(text))
        table.clearSelection()
        self.enable_button()

    @Slot()
    def enable_button(self):
        self.window.button_wake.setEnabled(bool(self.window.table_snoozed.selectedItems()))

    @Slot()
    def wake(self):
        chosen = [self.entries[row] for row in {item.row() for item in self.window.table_snoozed.selectedItems()}]
        try:
            get_marks(conf.configdir).wake([(entry['server'], entry['host'], entry['service']) for entry in chosen])
        except OSError as error:
            QMessageBox.warning(self.window, 'Snoozed alerts', f'The change could not be stored: {error}')
            return
        for name in {entry['server'] for entry in chosen}:
            if name in servers:
                servers[name].request_poll()
        self.fill()
        self.changed.emit()
