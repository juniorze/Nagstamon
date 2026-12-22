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

"""
The shift panel: the open alerts as a queue for the team, by stage, incident, priority and responsible

Shows the same alerts as the tables, so filters, snoozes and triage rules count here too. Stage and responsible are only
known in this Nagstamon, nothing here is sent to a monitor. Tickets open their own window, which asks before it writes.
"""

from getpass import getuser

from Nagstamon.alert_marks import get_marks, NEW, SEEN, STAGE_NAMES, STAGES, WORKING
from Nagstamon.alert_ranking import NOT_RANKED, Ranking
from Nagstamon.config import conf
from Nagstamon.dashboard import format_age, get_priority
from Nagstamon.incidents import get_incidents
from Nagstamon.itsm import TicketRef
from Nagstamon.numeric_filters import duration_seconds
from Nagstamon.qui.constants import HEADERS_KEYS_COLUMNS
from Nagstamon.qui.dialogs.dashboard import DialogDashboard
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.ticket_window import TicketWindow
from Nagstamon.qui.qt import (QAbstractItemView,
                              QHBoxLayout,
                              QLabel,
                              QMessageBox,
                              QPushButton,
                              Qt,
                              QTimer,
                              QTreeWidget,
                              QTreeWidgetItem,
                              Signal,
                              Slot)
from Nagstamon.shift_panel import count, Entry, fits, make_queue, summarize
from Nagstamon.ticket_links import get_links
from Nagstamon.tickets import SYSTEMS

# milliseconds: ages and the time left for the SLA go on without news, and several monitors may have news at once
REFRESH, NEWS_INTERVAL = 30000, 200
COLUMNS = ('Priority', 'Alert', 'Status', 'For', 'SLA', 'Responsible', 'Stage', 'Tickets', 'Monitor')
FILTER_NAMES = {'mine': 'Mine', 'nobody': 'Nobody', 'risk': 'SLA at risk', 'ticket': 'With ticket'}
FILTER_TIPS = {'mine': 'Alerts you are responsible for', 'nobody': 'Alerts nobody is responsible for',
               'risk': 'The target is missed or ends within 15 minutes - needs targets in the settings',
               'ticket': 'Alerts with a linked ticket which is not closed'}
KEYS = Qt.ItemDataRole.UserRole


class DialogShiftPanel(Dialog):
    # stages or responsibles have changed
    changed = Signal()
    # the same alerts are different now, also told while the window is closed
    news = Signal()
    # monitor, host and service whose events should be shown
    alert_wanted = Signal(str, str, str)

    def __init__(self):
        Dialog.__init__(self, 'dialog_shift')
        self.window.setWindowModality(Qt.WindowModality.NonModal)
        self.window.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint |
                                   Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowCloseButtonHint)
        # set by the status window
        self.get_tables = list
        self.entries = []
        # incidents which were folded by the user
        self.folded = set()
        self.ticket_windows = []

        layout = self.window.layout()
        self.buttons = {}
        for number, names in enumerate((STAGES, FILTER_NAMES)):
            row = QHBoxLayout()
            for name in names:
                button = self.buttons[name] = QPushButton()
                button.setCheckable(True)
                button.setAutoDefault(False)
                button.setToolTip(FILTER_TIPS.get(name, ''))
                button.clicked.connect(self.show_queue)
                row.addWidget(button)
            layout.insertLayout(number, row)
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setWordWrap(True)
        layout.insertWidget(2, self.state)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName('Queue of the shift')
        self.tree.setHeaderLabels(COLUMNS)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemSelectionChanged.connect(self.show_actions)
        self.tree.itemDoubleClicked.connect(self.show_alert)
        self.tree.itemCollapsed.connect(lambda item: self.folded.add(item.data(1, KEYS)))
        self.tree.itemExpanded.connect(lambda item: self.folded.discard(item.data(1, KEYS)))
        layout.insertWidget(3, self.tree, 1)

        row = QHBoxLayout()
        self.button_take = QPushButton('Take')
        self.button_take.setToolTip('You become responsible and the stage becomes "Working on it"')
        self.button_responsible = QPushButton('Responsible...')
        self.button_stage = QPushButton('Stage...')
        self.button_tickets = QPushButton('Tickets...')
        self.button_history = QPushButton('History...')
        for button, method in ((self.button_take, self.take), (self.button_responsible, self.ask_responsible),
                               (self.button_stage, self.ask_stage), (self.button_tickets, self.show_tickets),
                               (self.button_history, self.show_alert)):
            button.setAutoDefault(False)
            button.clicked.connect(method)
            row.addWidget(button)
        row.addStretch()
        layout.insertLayout(4, row)

        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH)
        self.timer.timeout.connect(self.refresh)
        self.timer_news = QTimer(self)
        self.timer_news.setSingleShot(True)
        self.timer_news.setInterval(NEWS_INTERVAL)
        self.timer_news.timeout.connect(self.refresh)
        self.window.finished.connect(self.stop)

    def stay_above_blocked_window(self):
        """
        blocks nothing, so it does not have to stay above anything
        """

    @Slot()
    def show_all(self):
        if self.window.isMinimized():
            self.window.showNormal()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.timer.start()
        self.refresh()

    @Slot()
    def stop(self):
        self.timer.stop()
        self.timer_news.stop()

    @Slot()
    def expect_news(self):
        """
        a monitor has new data or something was changed in another window
        """
        self.news.emit()
        if self.window.isVisible() and not self.timer_news.isActive():
            self.timer_news.start()

    # --- what is shown

    @staticmethod
    def get_incidents():
        """
        {(monitor, host, service): ID of the open incident}
        """
        if conf.incidents_enabled is not True:
            return {}
        return {(member['monitor'], member['host'], member['service']): incident['id']
                for incident in get_incidents(conf.configdir).all() if not incident['closed']
                for member in incident['members'] if member['ended'] is None}

    @staticmethod
    def rank(ranking, server, host, service):
        """
        the SLA like in the table, which only knows it while its column is shown
        """
        item = server.hosts.get(host)
        if item is not None and service:
            item = item.services.get(service)
        return ranking.rank(server.name, item) if item is not None else NOT_RANKED

    def read(self):
        column, marks, incidents = HEADERS_KEYS_COLUMNS, get_marks(conf.configdir), self.get_incidents()
        links, ranking = get_links(conf.configdir), Ranking(conf)
        entries = []
        for table in self.get_tables():
            name = table.server.name
            for row in table.model().all_rows:
                host, service, status = (row[column[key]] for key in ('host', 'service', 'status'))
                alert = name, host, service
                adjusted = marks.get_priority(*alert)
                # flags of the host count for its services too
                handled = any(flag in row[column['host'] + 1] + row[column['service'] + 1] for flag in 'AD')
                ranked = self.rank(ranking, table.server, host, service) if ranking.settings.targets else NOT_RANKED
                entries.append(Entry(*alert, status, adjusted['priority'] if adjusted else
                                     get_priority(conf.priority_rules, *alert, status),
                                     duration_seconds(row[column['duration']]), ranked.sla, ranked.remaining,
                                     marks.get_responsible(*alert), marks.get_stage(*alert), handled,
                                     tuple(map(describe_ticket, filter(is_open, links.get(alert)))),
                                     incidents.get(alert)))
        return entries

    @Slot()
    def refresh(self):
        if self.window.isVisible():
            self.entries = self.read()
            self.show_queue()

    @Slot()
    def show_queue(self):
        counts = count(self.entries, getuser())
        for name, button in self.buttons.items():
            button.setText(f'{STAGE_NAMES.get(name) or FILTER_NAMES[name]}  {counts[name]}')
        chosen = {name for name, button in self.buttons.items() if button.isChecked()}
        shown = [entry for entry in self.entries if fits(entry, chosen, getuser())]
        queue = make_queue(shown)
        selected, position = {entry[:3] for entry in self.get_chosen()}, self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        self.tree.clear()
        for group in queue:
            items = [self.make_item(entry) for entry in group.entries]
            if group.incident is None:
                self.tree.addTopLevelItem(items[0])
            else:
                parent = self.make_group(group)
                parent.addChildren(items)
                self.tree.addTopLevelItem(parent)
                parent.setExpanded(group.incident not in self.folded)
            for item in items:
                item.setSelected(item.data(0, KEYS)[0][:3] in selected)
        self.tree.blockSignals(False)
        for column in range(len(COLUMNS)):
            self.tree.resizeColumnToContents(column)
        # a long name must not push everything else out of the window
        self.tree.setColumnWidth(1, min(self.tree.columnWidth(1), 420))
        self.tree.verticalScrollBar().setValue(position)
        text = f'{len(shown)} of {len(self.entries)} alerts' if chosen else f'{len(self.entries)} alerts'
        if not shown:
            text = 'No alert fits to the chosen buttons.' if self.entries else 'No alert is open.'
        text = text if text.endswith('.') else f'{text}.'
        self.state.setText(f'{text} {self.describe_sources()}'.strip())
        self.show_actions()

    def describe_sources(self):
        """
        an empty queue must not look fine if a monitor does not answer
        """
        servers = [table.server for table in self.get_tables()]
        unknown = [server.name for server in servers if server.last_success is None]
        old = [server.name for server in servers if server.last_success is not None and
               server.source_state not in ('OK', 'UNKNOWN')]
        return ' '.join(f'{text}: {", ".join(names)}.' for text, names in (
            ('Nothing is known yet from', unknown), ('Not up to date', old)) if names)

    @staticmethod
    def make_item(entry):
        item = QTreeWidgetItem([
            f'P{entry.priority}', ' '.join(filter(None, (entry.host, entry.service))), entry.status,
            '' if entry.seconds is None else format_age(entry.seconds), entry.sla, entry.responsible or '-',
            STAGE_NAMES[entry.stage], ', '.join(entry.tickets), entry.monitor])
        item.setIcon(2, DialogDashboard.get_icon(entry.status))
        item.setToolTip(1, item.text(1))
        item.setData(0, KEYS, (entry,))
        return item

    @staticmethod
    def make_group(group):
        found = summarize(group)
        responsibles = list(found['responsibles']) + ([f'nobody for {found["nobody"]}'] if found['nobody'] else [])
        item = QTreeWidgetItem([
            f'P{found["priority"]}', f'Incident of {len(group.entries)} alerts', found['status'],
            format_age(found['seconds']), found['sla'], ', '.join(responsibles),
            ', '.join(STAGE_NAMES[stage] for stage in found['stages']), ', '.join(found['tickets']),
            ', '.join(sorted({entry.monitor for entry in group.entries}, key=str.lower))])
        item.setIcon(2, DialogDashboard.get_icon(found['status']))
        font = item.font(1)
        font.setBold(True)
        item.setFont(1, font)
        item.setData(0, KEYS, group.entries)
        item.setData(1, KEYS, group.incident)
        return item

    def get_chosen(self):
        """
        the chosen alerts, all of its alerts for an incident
        """
        return list(dict.fromkeys(entry for item in self.tree.selectedItems() for entry in item.data(0, KEYS)))

    @Slot()
    def show_actions(self):
        chosen = self.get_chosen()
        self.button_take.setEnabled(bool(chosen))
        # their windows are about alerts of one monitor
        for button in (self.button_responsible, self.button_stage):
            button.setEnabled(len({entry.monitor for entry in chosen}) == 1)
        for button in (self.button_tickets, self.button_history):
            button.setEnabled(len(chosen) == 1)

    # --- what can be done

    def ask(self, text):
        return QMessageBox.question(self.window, 'Shift panel', text) == QMessageBox.StandardButton.Yes

    @Slot()
    def take(self):
        chosen, me = self.get_chosen(), getuser()
        others = sorted({entry.responsible for entry in chosen} - {'', me}, key=str.lower)
        if not chosen:
            return
        if others and not self.ask(f'Some of these alerts belong to {", ".join(others)}. Take them over?'):
            return
        marks = get_marks(conf.configdir)
        try:
            marks.set_responsible([entry[:3] for entry in chosen], me)
            # who takes over something which is waiting or validated does not start again
            marks.set_stage([entry[:3] for entry in chosen if entry.stage in (NEW, SEEN)], WORKING, me)
        except OSError as error:
            QMessageBox.warning(self.window, 'Shift panel', f'This could not be stored: {error}')
        self.changed.emit()
        self.refresh()

    def open_dialog(self, dialog):
        chosen = self.get_chosen()
        table = self.find_table(chosen)
        if table:
            dialog.opener = self.window
            dialog.initialize(table.server, [entry[1:3] for entry in chosen])
            dialog.show()
            dialog.opener = None

    def find_table(self, chosen):
        names = {entry.monitor for entry in chosen}
        return next((table for table in self.get_tables() if names == {table.server.name}), None)

    @Slot()
    def ask_responsible(self):
        self.open_dialog(self.responsible)

    @Slot()
    def ask_stage(self):
        self.open_dialog(self.stage)

    @Slot()
    def show_tickets(self):
        chosen = self.get_chosen()
        table = self.find_table(chosen)
        if table and len(chosen) == 1:
            _, host, service = chosen[0][:3]
            item = table.server.hosts.get(host)
            if item is not None and service:
                item = item.services.get(service)
            window = TicketWindow(table.server, host, service, item, parent=self.window)
            self.ticket_windows.append(window)
            window.window.destroyed.connect(lambda *_: (self.ticket_windows.remove(window), self.expect_news()))
            window.show()

    @Slot()
    def show_alert(self, *_):
        chosen = self.get_chosen()
        # a double click on an incident only folds it
        if len(chosen) == 1:
            self.alert_wanted.emit(*chosen[0][:3])


def is_open(link):
    return link.get('state') != 'closed'


def describe_ticket(link):
    ref = TicketRef.from_key(link['ticket'])
    name = SYSTEMS[ref.platform][0] if ref.platform in SYSTEMS else ref.platform
    return f'{name} {ref.id}' + (f' ({link["state"]})' if link.get('state') else '')
