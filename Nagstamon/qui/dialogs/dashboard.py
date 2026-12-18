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

import sqlite3

from Nagstamon.alert_marks import get_marks, STAGE_NAMES
from Nagstamon.automation import get_engine
from Nagstamon.automation_runs import describe_summary
from Nagstamon.config import conf
from Nagstamon.catalog import load as load_catalog
from Nagstamon.numeric_filters import duration_seconds
from Nagstamon.dashboard import Alert, count_alerts, describe_team, get_priority, make_overview, pick
from Nagstamon.history import get_history, HistoryError
from Nagstamon.integration_health import tracker as integrations
from Nagstamon.priority import PRIORITIES
from Nagstamon.qui import theme
from Nagstamon.qui.constants import COLORS, HEADERS_KEYS_COLUMNS
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QBrush,
                              QColor,
                              QHeaderView,
                              QIcon,
                              QLabel,
                              QPixmap,
                              QPushButton,
                              Qt,
                              QTableWidgetItem,
                              QTimer,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.details import describe_source
from Nagstamon.qui.widgets.history_reader import HistoryReader

DAY = 86400
# whole weeks, so that every weekday is there equally often
PERIODS = (('Last 24 hours', DAY), ('Last 7 days', 7 * DAY), ('Last 4 weeks', 28 * DAY), ('Last 12 weeks', 84 * DAY))
DEFAULT_PERIOD = 1
METRICS = (('New alerts', 'new'), ('Acknowledgements', 'acknowledged'))
ZONES = (('Local time', 'local'), ('UTC', 'utc'))
WEEKDAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
# milliseconds between two looks at the history, and to wait for other monitors which have news too
HISTORY_INTERVAL, NEWS_INTERVAL = 300000, 200
TOOLTIPS = {'Acknowledged': 'Acknowledgements which were seen to happen within the period. The response times also '
                            'count alerts which were already acknowledged when they were first seen.'}
# rows of the tables
MAX_ALERTS, MAX_RANKING = 500, 20
# less than this part of an hour was observed
OBSERVED = 0.95
BUTTONS_IN_ROW = 5
NOTHING = '-'


class DialogDashboard(Dialog):
    """
    active alerts and a summary of the history - stays open beside the other windows and does nothing while closed
    """
    # monitor, host and service whose events should be shown
    alert_wanted = Signal(str, str, str)
    runs_wanted = Signal()

    def __init__(self):
        Dialog.__init__(self, 'dialog_dashboard')
        self.window.setWindowModality(Qt.WindowModality.NonModal)
        self.window.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint |
                                   Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowCloseButtonHint)
        # tells the shown monitors, set by the status window
        self.get_tables = list
        self.alerts = []
        # shown ones and their group like ('status', 'CRITICAL')
        self.listed, self.group = [], None
        self.overview = None
        # number of the overview which is wanted
        self.number = 0

        self.buttons = {}
        groups = [('status', status, status) for status in COLORS] + \
            [('priority', priority, f'P{priority}') for priority in PRIORITIES]
        for number, (kind, value, _) in enumerate(groups):
            button = self.buttons[kind, value] = QPushButton()
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked, group=(kind, value): self.choose(group if checked else None))
        for column, priority in enumerate(PRIORITIES):
            self.window.layout_groups.addWidget(self.buttons['priority', priority], 0, column)

        self.numbers = {}
        self.window.table_heatmap.setRowCount(len(WEEKDAYS))
        self.window.table_heatmap.setVerticalHeaderLabels(WEEKDAYS)
        for header in (self.window.table_heatmap.horizontalHeader(), self.window.table_heatmap.verticalHeader()):
            header.setMinimumSectionSize(1)
            header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in range(24):
            self.window.table_heatmap.horizontalHeaderItem(column).setToolTip(f'{column:02}:00 to {column:02}:59')
        height = self.window.table_heatmap.fontMetrics().height() + 6
        self.window.table_heatmap.setFixedHeight(height * (len(WEEKDAYS) + 1) + 6)

        for table in (self.window.table_monitors, self.window.table_alerts, self.window.table_response,
                      self.window.table_ranking):
            table.verticalHeader().setDefaultSectionSize(height)

        for widget, items in ((self.window.combobox_period, PERIODS), (self.window.combobox_metric, METRICS),
                              (self.window.combobox_zone, ZONES)):
            for text, value in items:
                widget.addItem(text, value)
        self.window.combobox_period.setCurrentIndex(DEFAULT_PERIOD)
        self.window.combobox_period.currentIndexChanged.connect(self.load_history)
        self.window.combobox_metric.currentIndexChanged.connect(self.show_heatmap)
        self.window.combobox_zone.currentIndexChanged.connect(self.show_heatmap)
        self.window.combobox_monitor.currentIndexChanged.connect(self.refresh)
        self.window.button_refresh.clicked.connect(self.refresh)
        self.window.button_runs.clicked.connect(lambda: self.runs_wanted.emit())
        for signal in (self.window.table_alerts.cellClicked, self.window.table_alerts.cellActivated):
            signal.connect(self.show_alert)
        for signal in (self.window.table_ranking.cellClicked, self.window.table_ranking.cellActivated):
            signal.connect(self.show_ranked)

        self.timer_news = QTimer(self)
        self.timer_news.setSingleShot(True)
        self.timer_news.setInterval(NEWS_INTERVAL)
        self.timer_news.timeout.connect(self.show_active)
        self.timer_history = QTimer(self)
        self.timer_history.setInterval(HISTORY_INTERVAL)
        self.timer_history.timeout.connect(self.load_history)
        self.window.finished.connect(self.stop)
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.show_overview)

    def stay_above_blocked_window(self):
        """
        blocks nothing, so it does not have to stay above anything
        """

    # --- window

    @Slot()
    def show_all(self):
        combobox = self.window.combobox_monitor
        selected = combobox.currentData()
        combobox.blockSignals(True)
        combobox.clear()
        combobox.addItem('All monitors', '')
        for name in sorted((name for name, server in conf.servers.items() if server.enabled), key=str.lower):
            combobox.addItem(name, name)
        combobox.setCurrentIndex(max(0, combobox.findData(selected)))
        combobox.blockSignals(False)
        if self.window.isMinimized():
            self.window.showNormal()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.timer_history.start()
        self.refresh()

    @Slot()
    def stop(self):
        self.timer_news.stop()
        self.timer_history.stop()
        # an answer on its way is not needed anymore
        self.number += 1

    @Slot()
    def refresh(self):
        if self.window.isVisible():
            self.show_active()
            self.load_history()

    @Slot()
    def expect_news(self):
        """
        a monitor has new data
        """
        if self.window.isVisible() and not self.timer_news.isActive():
            self.timer_news.start()

    def get_monitor(self):
        return self.window.combobox_monitor.currentData() or ''

    # --- active alerts

    def get_alerts(self, table):
        """
        the same alerts the table has, whatever is searched there
        """
        column, marks, name = HEADERS_KEYS_COLUMNS, get_marks(conf.configdir), table.server.name
        catalog = load_catalog(conf.configdir)
        alerts = []
        for row in table.model().all_rows:
            host, service, status = (row[column[key]] for key in ('host', 'service', 'status'))
            adjusted = marks.get_priority(name, host, service)
            # flags of the host count for its services too
            handled = any(flag in row[column['host'] + 1] + row[column['service'] + 1] for flag in 'AD')
            customer = catalog.customer(name, host, service)[0]
            alerts.append(Alert(name, host, service, status, adjusted['priority'] if adjusted else
                                get_priority(conf.priority_rules, name, host, service, status), handled,
                                marks.get_stage(name, host, service), customer['name'] if customer else '',
                                duration_seconds(row[column['duration']])))
        return alerts

    @Slot()
    def show_active(self):
        if not self.window.isVisible():
            return
        monitor = self.get_monitor()
        tables = [table for table in self.get_tables() if monitor in ('', table.server.name)]
        self.alerts = [alert for table in tables for alert in self.get_alerts(table)]
        counts = count_alerts(self.alerts)
        shown = 0
        for (kind, value), button in self.buttons.items():
            number, name = counts[kind][value], value if kind == 'status' else f'P{value}'
            button.setText(f'{name}  {number}')
            button.setChecked(self.group == (kind, value))
            if kind == 'status':
                button.setIcon(self.get_icon(value))
                self.window.layout_groups.removeWidget(button)
                button.setVisible(number > 0 or self.group == (kind, value))
                if number > 0 or self.group == (kind, value):
                    self.window.layout_groups.addWidget(button, 1 + shown // BUTTONS_IN_ROW, shown % BUTTONS_IN_ROW)
                    shown += 1

        unknown = [table.server.name for table in tables if table.server.last_success is None]
        old = [table.server.name for table in tables if table.server.source_state not in ('OK', 'UNKNOWN') and
               table.server.last_success is not None]
        text = f'{len(self.alerts)} alerts. Snoozed ones and those hidden by filters are not counted.'
        if unknown:
            text += f' Nothing is known yet from: {", ".join(unknown)}.'
        if old:
            text += f' Not up to date: {", ".join(old)}.'
        hidden = sum(getattr(table.server, 'triage_hidden', 0) for table in tables)
        if hidden:
            text += f' Hidden by triage rules: {hidden}.'
        team = describe_team(counts, STAGE_NAMES)
        if team:
            text += f' {team}'
        failing, watched = integrations.summary()
        if failing:
            text += f' Integrations failing: {failing} of {watched}, see Settings > Integrations.'
        self.window.label_now.setText(text)
        self.fill(self.window.table_monitors, [
            (table.server.name, *(('?', '?') if table.server.last_success is None else
                                  (counts['monitor'][table.server.name], counts['unhandled'][table.server.name])),
             describe_source(table.server)) for table in tables])
        self.show_list()

    @staticmethod
    def get_icon(status):
        pixmap = QPixmap(10, 10)
        pixmap.fill(QColor(theme.accent(status) if theme.enabled() else
                           conf.__dict__[COLORS[status] + 'background']))
        return QIcon(pixmap)

    def choose(self, group):
        self.group = group
        self.show_active()

    def show_list(self):
        found = pick(self.alerts, self.group)
        listed = found[:MAX_ALERTS]
        if len(found) > MAX_ALERTS:
            self.window.label_now.setText(f'{self.window.label_now.text()} The list shows the first {MAX_ALERTS}.')
        if listed != self.listed or self.window.table_alerts.rowCount() != len(listed):
            self.listed = listed
            self.fill(self.window.table_alerts, [
                (f'P{alert.priority}', alert.monitor, alert.host, alert.service, alert.status,
                 'yes' if alert.handled else 'no') for alert in listed])

    @Slot(int, int)
    def show_alert(self, row, column):
        if row < len(self.listed):
            self.alert_wanted.emit(*self.listed[row][:3])

    # --- history

    @Slot()
    def load_history(self):
        if not self.window.isVisible():
            return
        self.number += 1
        self.overview = None
        period, monitor = self.window.combobox_period.currentData(), self.get_monitor()
        if not self.numbers:
            self.window.label_history.setText('Reading the history...')

        def ask(history):
            # what was collected meanwhile belongs to it
            until = history.clock()
            return dict(make_overview(history, until - period, until, monitor, conf),
                        automation=self.get_automation(until - period, until, monitor))

        self.reader.ask(self.number, ask)

    @staticmethod
    def get_automation(since, until, monitor):
        """
        kept in a file of its own, which may be broken while the history is not
        """
        try:
            return f'Automation: {describe_summary(get_engine().runs.summarize(since, until, monitor))}'
        except (sqlite3.Error, HistoryError, OSError) as error:
            return f'Automation: not available, {error}'

    @Slot(object, object)
    def show_overview(self, number, answer):
        if number != self.number:
            return
        failed = isinstance(answer, Exception)
        self.overview = None if failed else answer
        history = get_history(conf.configdir)
        text = f'The history is not available: {answer}' if failed else \
            f'Observed: {answer["coverage"]} of the period. Updated every 5 minutes.'
        if conf.history_enabled is not True:
            text += ' The history is switched off in the settings, nothing new is added.'
        elif history.problem:
            text += f' {history.problem}'
        self.window.label_history.setText(text)
        self.window.label_automation.setText('' if failed else answer['automation'])
        if failed:
            for label in self.numbers.values():
                label.setText(NOTHING)
            for table in (self.window.table_response, self.window.table_ranking):
                table.setRowCount(0)
        else:
            self.show_numbers(answer['numbers'])
            for table, data in ((self.window.table_response, answer['response']),
                                (self.window.table_ranking, answer['ranking'])):
                table.setColumnCount(len(data['headers']))
                table.setHorizontalHeaderLabels(data['headers'])
                self.fill(table, data['rows'][:MAX_RANKING])
        self.show_heatmap()

    def show_numbers(self, numbers):
        for number, (name, value) in enumerate(numbers.items()):
            if name not in self.numbers:
                self.numbers[name] = QLabel()
                self.numbers[name].setToolTip(TOOLTIPS.get(name, ''))
                row, column = number // 2, number % 2 * 2
                self.window.layout_numbers.addWidget(QLabel(f'{name}:'), row, column)
                self.window.layout_numbers.addWidget(self.numbers[name], row, column + 1)
            self.numbers[name].setText(str(value))

    @Slot(int, int)
    def show_ranked(self, row, column):
        if self.overview and row < len(self.overview['ranking']['alerts']):
            self.alert_wanted.emit(*self.overview['ranking']['alerts'][row])

    @Slot()
    def show_heatmap(self):
        metric, zone = self.window.combobox_metric.currentData(), self.window.combobox_zone.currentData()
        heatmap = self.overview['heatmaps'][metric, zone] if self.overview else None
        highest = max((cell['number'] for row in heatmap['cells'] for cell in row), default=0) if heatmap else 0
        for day, weekday in enumerate(WEEKDAYS):
            for hour in range(24):
                item = QTableWidgetItem()
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if heatmap:
                    self.paint_cell(item, f'{weekday} {hour:02}:00', highest, **heatmap['cells'][day][hour])
                self.window.table_heatmap.setItem(day, hour, item)
        note = '- means not observed, * observed only in part.' if heatmap else ''
        if heatmap and heatmap['unknown']:
            note += f' {heatmap["unknown"]} more happened while nobody observed, their hour is not known.'
        self.window.label_heatmap_note.setText(note)

    def paint_cell(self, item, name, highest, number, observed):
        palette = self.window.palette()
        if observed is None:
            item.setToolTip(f'{name}: not part of the period')
            return
        if not observed and not number:
            item.setText(NOTHING)
            item.setToolTip(f'{name}: not observed')
            item.setBackground(QBrush(palette.mid().color(), Qt.BrushStyle.BDiagPattern))
            return
        complete = observed >= OBSERVED
        item.setText(f'{number}{"" if complete else "*"}')
        item.setToolTip(f'{name}: {number}, observed {int(observed * 100)} % of the time')
        if number:
            # from the background to one color, the most in the strongest one
            weak, strong = palette.base().color(), QColor(theme.FOCUS if theme.enabled() else '#1F5FBF')
            part = 0.2 + 0.8 * number / highest
            color = QColor(*(round(one + (two - one) * part) for one, two in
                             zip(weak.getRgb()[:3], strong.getRgb()[:3])))
            item.setBackground(color)
            luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
            item.setForeground(QColor('black' if luminance > 140 else 'white'))

    # --- tables

    @staticmethod
    def fill(table, rows):
        """
        keeps the position, so nothing jumps while somebody reads
        """
        position = table.verticalScrollBar().value()
        table.setRowCount(len(rows))
        for number, row in enumerate(rows):
            for column, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                if isinstance(value, int):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(number, column, item)
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalScrollBar().setValue(position)
