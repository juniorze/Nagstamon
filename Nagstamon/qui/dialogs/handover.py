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

from Nagstamon.alert_marks import get_marks
from Nagstamon.config import conf
from Nagstamon.handover import find_problem, finish, HandoverError, prepare
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.reports import export_report
from Nagstamon.qui.qt import (QDialogButtonBox,
                              QHeaderView,
                              QMessageBox,
                              Qt,
                              QTableWidgetItem,
                              Slot)
from Nagstamon.qui.widgets.history_reader import HistoryReader
from Nagstamon.reports import format_minute

COLUMNS = ('priority', 'monitor', 'host', 'service', 'status', 'responsible', 'last_action', 'origin', 'ruled_out',
           'next_step', 'due')
EDITABLE = ('next_step', 'due')


class DialogHandover(Dialog):
    """
    the open alerts for the next shift, everything else comes from the history
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_handover')
        self.found = None
        self.number = 0
        header = self.window.table_alerts.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COLUMNS.index('next_step'), QHeaderView.ResizeMode.Stretch)
        self.button_save = self.window.button_box.button(QDialogButtonBox.StandardButton.Save)
        self.button_save.setText('Save and export...')
        # Enter belongs to the cells
        for button in self.window.button_box.buttons():
            button.setAutoDefault(False)
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.show_alerts)

    def initialize(self, since, monitor):
        """
        since is the beginning of the shift
        """
        self.found = None
        self.number += 1
        self.button_save.setEnabled(False)
        self.window.table_alerts.setRowCount(0)
        self.window.lineedit_from.setText(self.window.lineedit_from.text() or getuser())
        self.window.lineedit_to.clear()
        self.window.lineedit_remark.clear()
        self.window.lineedit_to.setFocus()
        self.window.label_state.setText('Reading the history...')
        self.reader.ask(self.number, lambda history: prepare(history, since, history.clock(), monitor, conf,
                                                             get_marks(conf.configdir), conf.configdir))

    @Slot(object, object)
    def show_alerts(self, number, answer):
        if number != self.number:
            return
        if isinstance(answer, Exception):
            self.window.label_state.setText(f'The history is not available: {answer}')
            return
        self.found = answer
        table = self.window.table_alerts
        table.setRowCount(len(answer['items']))
        for row, item in enumerate(answer['items']):
            for column, key in enumerate(COLUMNS):
                cell = QTableWidgetItem(item[key])
                if key not in EDITABLE:
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(row, column, cell)
        count = len(answer['items'])
        self.window.label_state.setText(
            f'{count} open alert{"s" if count != 1 else ""} at {format_minute(answer["until"])}, '
            f'{answer["monitor"] or "all monitors"}, observed: {answer["coverage"]}. Double click to tell the next step '
            'and when it is due. It stays on this computer, give the exported file to the next shift.')
        self.button_save.setEnabled(True)

    @Slot()
    def ok(self):
        table = self.window.table_alerts
        # a cell which is still edited
        table.setCurrentItem(None)
        for row, item in enumerate(self.found['items']):
            for key in EDITABLE:
                item[key] = table.item(row, COLUMNS.index(key)).text().strip()
        giver, taker = self.window.lineedit_from.text(), self.window.lineedit_to.text()
        problem = find_problem(giver, taker, self.found['items'])
        if problem:
            QMessageBox.warning(self.window, 'Shift handover', problem)
            return
        try:
            report = finish(self.found, giver, taker, self.window.lineedit_remark.text(), conf.configdir)
        except HandoverError as error:
            QMessageBox.warning(self.window, 'Shift handover', str(error))
            return
        if export_report(self.window, report):
            super().ok()
        else:
            self.window.label_state.setText('Saved on this computer, but not exported yet.')
