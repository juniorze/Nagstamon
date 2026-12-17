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

from Nagstamon.config import conf
from Nagstamon.deliveries import get_deliveries, STATES
from Nagstamon.history import format_time
from Nagstamon.qui.dialogs.automation_runs import DialogAutomationRuns
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QHeaderView,
                              QTimer,
                              Slot)
from Nagstamon.qui.widgets.history_reader import HistoryReader

MAX_SHOWN = 500
# milliseconds between two looks while the window is open
INTERVAL = 3000
NOT_SENT = ('failed', 'expired')


class DialogDeliveries(Dialog):
    """
    what the Telegram bot and the webhook have sent, and what they could not
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_deliveries')
        # everything which is known, and what of it is shown
        self.answer, self.rows = [], []
        # number of the answer which is wanted
        self.number = 0
        header = self.window.table_deliveries.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.window.table_deliveries.itemSelectionChanged.connect(self.show_choice)
        self.window.checkbox_problems.toggled.connect(self.fill)
        self.window.button_refresh.clicked.connect(self.refresh)
        self.window.button_retry.clicked.connect(self.retry)
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL)
        self.timer.timeout.connect(self.refresh)
        self.window.finished.connect(self.stop)
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.show_answer)

    @Slot()
    def show_all(self):
        self.answer = []
        self.fill()
        self.window.label_state.setText('Reading...')
        self.refresh()
        self.timer.start()
        self.show()

    @Slot()
    def stop(self):
        self.timer.stop()
        # an answer on its way is not needed anymore
        self.number += 1

    @Slot()
    def refresh(self):
        self.number += 1
        self.reader.ask(self.number, lambda history: get_deliveries(conf.configdir).latest(MAX_SHOWN))

    @Slot(object, object)
    def show_answer(self, number, answer):
        if number != self.number:
            return
        if isinstance(answer, Exception):
            self.window.label_state.setText(f'The notifications are not available: {answer}')
            return
        self.answer = answer
        self.fill()
        found = [row['state'] for row in answer]
        text = ', '.join(f'{found.count(state)} {state}' for state in STATES if state in found) or 'Nothing was sent yet'
        problem = get_deliveries(conf.configdir).problem
        self.window.label_state.setText(f'{text}. Kept for 7 days. {problem}'.strip())

    def get_selected(self):
        return [self.rows[row] for row in sorted({index.row() for index in
                                                  self.window.table_deliveries.selectedIndexes()})]

    @Slot()
    def fill(self):
        selected = {row['number'] for row in self.get_selected()}
        only_problems = self.window.checkbox_problems.isChecked()
        self.rows = [row for row in self.answer if not only_problems or row['state'] in NOT_SENT or
                     row['state'] == 'waiting' and row['attempts']]
        table = self.window.table_deliveries
        DialogAutomationRuns.fill(table, [
            (format_time(row['created']), row['channel'], row['target'], row['summary'], row['state'],
             str(row['attempts']), row['error']) for row in self.rows])
        # several may be selected, which a new content must not change
        mode = table.selectionMode()
        table.blockSignals(True)
        table.setSelectionMode(table.SelectionMode.MultiSelection)
        for number, row in enumerate(self.rows):
            if row['number'] in selected:
                table.selectRow(number)
        table.setSelectionMode(mode)
        table.blockSignals(False)
        self.show_choice()

    def get_repeatable(self):
        return [row['number'] for row in self.get_selected() if row['state'] in NOT_SENT]

    @Slot()
    def show_choice(self):
        self.window.button_retry.setEnabled(bool(self.get_repeatable()))

    @Slot()
    def retry(self):
        get_deliveries(conf.configdir).retry(self.get_repeatable())
        self.refresh()
