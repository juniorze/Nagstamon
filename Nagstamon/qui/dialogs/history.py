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

from time import time

from Nagstamon.config import conf
from Nagstamon.history import describe, format_time, get_history
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QHeaderView,
                              QTableWidgetItem,
                              QTimer,
                              Slot)
from Nagstamon.qui.widgets.history_reader import HistoryReader

PAGE = 100
DAY = 86400
PERIODS = (('Last 24 hours', DAY), ('Last 7 days', 7 * DAY), ('Last 30 days', 30 * DAY), ('Everything', None))
DEFAULT_PERIOD = 1
# the complete text is told in the timeline
MAX_MESSAGE = 200
# milliseconds to wait while typing
TYPING = 300


class DialogHistory(Dialog):
    """
    search in the local history of alerts
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_history')
        for text, seconds in PERIODS:
            self.window.combobox_period.addItem(text, seconds)
        self.incidents = []
        # text of the search field which stands for exactly this host and service
        self.alert_text, self.alert = '', None
        # number of the search whose answer is wanted
        self.number = 0

        header = self.window.table_history.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)

        self.search_reader = HistoryReader(self)
        self.search_reader.answered.connect(self.show_incidents)
        self.event_reader = HistoryReader(self)
        self.event_reader.answered.connect(self.show_events)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.search)
        self.window.lineedit_search.textChanged.connect(lambda: self.timer.start(TYPING))
        self.window.combobox_monitor.currentIndexChanged.connect(self.search)
        self.window.combobox_period.currentIndexChanged.connect(self.search)
        self.window.button_more.clicked.connect(self.load_more)
        self.window.table_history.itemSelectionChanged.connect(self.ask_events)

    @Slot()
    def initialize(self, monitor='', host='', service=''):
        """
        everything or only one alert
        """
        widgets = self.window.lineedit_search, self.window.combobox_monitor, self.window.combobox_period
        for widget in widgets:
            widget.blockSignals(True)
        self.alert_text, self.alert = f'{host} {service}'.strip(), (host, service) if host else None
        self.window.lineedit_search.setText(self.alert_text)
        self.window.combobox_monitor.clear()
        self.window.combobox_monitor.addItem('All monitors', '')
        for name in conf.servers:
            self.window.combobox_monitor.addItem(name, name)
        self.window.combobox_monitor.setCurrentIndex(max(0, self.window.combobox_monitor.findData(monitor)))
        self.window.combobox_period.setCurrentIndex(len(PERIODS) - 1 if host else DEFAULT_PERIOD)
        for widget in widgets:
            widget.blockSignals(False)
        self.window.lineedit_search.setFocus()
        self.search()

    @Slot()
    def show_all(self):
        self.initialize()
        self.show()

    @Slot()
    def search(self):
        self.timer.stop()
        self.number += 1
        self.incidents = []
        self.window.table_history.setRowCount(0)
        self.window.button_more.setEnabled(False)
        self.window.text_timeline.clear()
        self.set_state('Searching...')
        self.ask()

    @Slot()
    def load_more(self):
        self.window.button_more.setEnabled(False)
        self.ask()

    def ask(self):
        text = self.window.lineedit_search.text()
        monitor = self.window.combobox_monitor.currentData() or ''
        period = self.window.combobox_period.currentData()
        since = None if period is None else time() - period
        before = self.incidents[-1] if self.incidents else None
        alert = self.alert if text == self.alert_text else None
        self.search_reader.ask(self.number, lambda history: history.search('' if alert else text, monitor, since, PAGE,
                                                                           before, alert))

    @Slot(object, object)
    def show_incidents(self, number, answer):
        if number != self.number:
            return
        if isinstance(answer, Exception):
            self.set_state(f'The history is not available: {answer}')
            return
        found, more = answer
        table = self.window.table_history
        first = len(self.incidents)
        self.incidents.extend(found)
        table.setRowCount(len(self.incidents))
        for row, incident in enumerate(found, first):
            message = ' '.join(incident['message'].split())[:MAX_MESSAGE]
            for column, text in enumerate((format_time(incident['started']), self.get_end(incident),
                                           incident['monitor'], incident['host'], incident['service'],
                                           incident['worst'], message)):
                table.setItem(row, column, QTableWidgetItem(text))
        self.window.button_more.setEnabled(more)
        count = len(self.incidents)
        self.set_state(f'{count} alerts shown, there are older ones.' if more else
                       f'{count} alerts found.' if count != 1 else '1 alert found.')
        if count and not first:
            table.selectRow(0)

    @staticmethod
    def get_end(incident):
        if incident['ended'] is not None:
            return format_time(incident['ended'])
        server = conf.servers.get(incident['monitor'])
        # nobody knows what became of it if the monitor is not asked anymore
        return 'still there' if server and server.enabled and conf.history_enabled is True else 'unknown'

    def set_state(self, text):
        history = get_history(conf.configdir)
        if conf.history_enabled is not True:
            text += ' The history is switched off in the settings, nothing new is added.'
        elif history.problem:
            text += f' {history.problem}'
        self.window.label_state.setText(text)

    @Slot()
    def ask_events(self):
        row = self.window.table_history.currentRow()
        if self.window.table_history.selectedItems() and 0 <= row < len(self.incidents):
            identifier = self.incidents[row]['id']
            self.event_reader.ask(identifier, lambda history: history.events(identifier))
        else:
            self.window.text_timeline.clear()

    @Slot(object, object)
    def show_events(self, identifier, answer):
        row = self.window.table_history.currentRow()
        if not 0 <= row < len(self.incidents) or self.incidents[row]['id'] != identifier:
            return
        self.window.text_timeline.setPlainText(f'The history is not available: {answer}' if isinstance(answer, Exception)
                                               else '\n'.join(describe(event) for event in answer))
