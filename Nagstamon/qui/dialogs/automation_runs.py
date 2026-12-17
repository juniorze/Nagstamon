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

from Nagstamon.automation import get_engine
from Nagstamon.automation_runs import describe_result, describe_run
from Nagstamon.history import format_time
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QHeaderView,
                              QTableWidgetItem,
                              QTimer,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.history_reader import HistoryReader

MAX_SHOWN = 500
# milliseconds between two looks while the window is open
INTERVAL = 5000


class DialogAutomationRuns(Dialog):
    """
    what became of the scripts started by the automation, and which rules are paused after failures
    """
    # monitor, host and service whose events should be shown
    alert_wanted = Signal(str, str, str)

    def __init__(self):
        Dialog.__init__(self, 'dialog_automation_runs')
        self.runs, self.paused = [], []
        # number of the answer which is wanted
        self.number = 0
        for table in (self.window.table_runs, self.window.table_paused):
            header = table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            header.setStretchLastSection(True)
        self.window.table_runs.itemSelectionChanged.connect(self.show_details)
        self.window.table_paused.itemSelectionChanged.connect(self.show_choice)
        self.window.button_refresh.clicked.connect(self.refresh)
        self.window.button_alert.clicked.connect(self.show_alert)
        self.window.button_resume.clicked.connect(self.resume)
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL)
        self.timer.timeout.connect(self.refresh)
        self.window.finished.connect(self.stop)
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.show_answer)

    @Slot()
    def show_all(self):
        self.runs, self.paused = [], []
        self.fill(self.window.table_runs, [])
        self.fill(self.window.table_paused, [])
        self.window.group_paused.hide()
        self.window.label_state.setText('Reading...')
        self.show_details()
        self.show_choice()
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
        runs = get_engine().runs
        self.reader.ask(self.number, lambda history: (runs.latest(MAX_SHOWN), runs.paused()))

    @Slot(object, object)
    def show_answer(self, number, answer):
        if number != self.number:
            return
        if isinstance(answer, Exception):
            self.window.label_state.setText(f'The history of scripts is not available: {answer}')
            return
        selected, self.runs = self.get_selected(self.window.table_runs, self.runs), answer[0]
        self.fill(self.window.table_runs, [
            (format_time(run['queued']), run['rule'], run['monitor'], run['host'], run['service'], run['state'],
             describe_result(run) or run['error']) for run in self.runs],
            next((row for row, run in enumerate(self.runs) if selected and run['id'] == selected['id']), None))
        self.show_details()

        selected, self.paused = self.get_selected(self.window.table_paused, self.paused), answer[1]

        def get_target(entry):
            return [entry[key] for key in ('rule', 'monitor', 'host', 'service')]
        self.fill(self.window.table_paused, [
            (*get_target(entry), str(entry['failures']), format_time(entry['until'])) for entry in self.paused],
            next((row for row, entry in enumerate(self.paused)
                  if selected and get_target(entry) == get_target(selected)), None))
        self.window.group_paused.setVisible(bool(self.paused))
        self.show_choice()

        engine = get_engine()
        waiting = sum(run['state'] == 'waiting' for run in self.runs)
        text = f'The latest {MAX_SHOWN} runs.' if len(self.runs) == MAX_SHOWN else \
            f'{len(self.runs)} run{"s" if len(self.runs) != 1 else ""}.' if self.runs else 'No script was started yet.'
        if waiting:
            text += f' {waiting} waiting.'
        if not engine.enabled:
            text += ' There are no active rules.'
        if engine.runs.problem:
            text += f' {engine.runs.problem}'
        self.window.label_state.setText(text)

    @staticmethod
    def get_selected(table, entries):
        row = table.currentRow()
        return entries[row] if table.selectedItems() and 0 <= row < len(entries) else None

    @staticmethod
    def fill(table, rows, selected=None):
        """
        nothing jumps while somebody reads
        """
        position = table.verticalScrollBar().value()
        table.blockSignals(True)
        table.clearSelection()
        table.setRowCount(len(rows))
        for number, row in enumerate(rows):
            for column, text in enumerate(row):
                table.setItem(number, column, QTableWidgetItem(' '.join(text.split())))
        if selected is not None:
            table.selectRow(selected)
        table.blockSignals(False)
        table.verticalScrollBar().setValue(position)

    @Slot()
    def show_details(self):
        run = self.get_selected(self.window.table_runs, self.runs)
        text = describe_run(run) if run else ''
        if text != self.window.text_details.toPlainText():
            self.window.text_details.setPlainText(text)
        self.window.button_alert.setEnabled(run is not None)

    @Slot()
    def show_choice(self):
        self.window.button_resume.setEnabled(self.get_selected(self.window.table_paused, self.paused) is not None)

    @Slot()
    def show_alert(self):
        run = self.get_selected(self.window.table_runs, self.runs)
        if run:
            self.alert_wanted.emit(run['monitor'], run['host'], run['service'])

    @Slot()
    def resume(self):
        entry = self.get_selected(self.window.table_paused, self.paused)
        if entry:
            get_engine().resume(entry, getuser())
            self.refresh()
