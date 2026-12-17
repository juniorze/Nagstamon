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

from copy import deepcopy
from datetime import date, datetime, timedelta
import time

from Nagstamon.catalog import CatalogError, load
from Nagstamon.config import conf
from Nagstamon.notifier import apply_webhook
from Nagstamon.oncall import check, describe_log, export, find_person, get_holidays, get_oncall, plan, read, SCHEMA
from Nagstamon.priority import PRIORITIES
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.incidents import make_table
from Nagstamon.qui.dialogs.systems import DialogSystems, split
from Nagstamon.qui.qt import (QCheckBox,
                              QComboBox,
                              QFileDialog,
                              QFormLayout,
                              QHBoxLayout,
                              QLabel,
                              QLineEdit,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QScrollArea,
                              QSpinBox,
                              Qt,
                              QTableWidgetItem,
                              QTabWidget,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.qui.widgets.edit_table import EditTable
from Nagstamon.telegram_bot import get_telegram_targets

TITLE = 'On call'
DAYS = 14
MODES = (('off', 'Off'), ('simulate', 'Only simulate, see Told'), ('notify', 'Tell by Telegram'))
NEW_SCHEDULE = {'name': '', 'zone': '', 'start': '', 'days': 7, 'people': [], 'reserve': '', 'systems': [],
                'windows': [], 'instead': []}
NEW_POLICY = {'name': '', 'priorities': [1, 2], 'systems': [], 'levels': []}


class DialogOncall(Dialog):
    """
    who is on call and whom to tell if nobody cares for an alert
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_oncall')
        self.data, self.row, self.policy = None, -1, -1
        self.first = date.today()
        self.tabs = QTabWidget()
        self.window.layout().insertWidget(0, self.tabs, 1)
        self.tabs.addTab(self.create_calendar(), 'Calendar')
        self.tabs.addTab(self.create_schedules(), 'Schedules')
        self.tabs.addTab(self.create_people(), 'People')
        self.tabs.addTab(self.create_policies(), 'Escalation')
        self.told = QPlainTextEdit()
        self.told.setReadOnly(True)
        self.told.setAccessibleName('Told')
        self.tabs.addTab(self.told, 'Told')
        self.tabs.currentChanged.connect(lambda index: self.show_tab())
        files = QHBoxLayout()
        self.create_button('Import...', self.import_file, files,
                           'Replace everything here by a JSON file, nothing is stored before OK')
        self.create_button('Export...', self.export_file, files,
                           'Write everything to a JSON file, but without chats and absences')
        files.addStretch(1)
        self.window.layout().insertLayout(1, files)

    # --- building

    @staticmethod
    def create_button(text, method, layout, tip=''):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setToolTip(tip)
        button.clicked.connect(lambda checked=False: method())
        layout.addWidget(button)
        return button

    @staticmethod
    def create_note(text, layout):
        note = QLabel(text)
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)
        return note

    def create_calendar(self):
        self.calendar_tab = QWidget()
        layout = QVBoxLayout(self.calendar_tab)
        self.now = self.create_note('', layout)
        self.calendar = make_table('Calendar', ('Day',), 0)
        layout.addWidget(self.calendar, 1)
        buttons = QHBoxLayout()
        self.create_button('Earlier', lambda: self.move(-DAYS), buttons)
        self.create_button('Today', lambda: self.move(0), buttons)
        self.create_button('Later', lambda: self.move(DAYS), buttons)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return self.calendar_tab

    def create_form(self, name, add, remove, choose):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        box, listing = DialogSystems.create_list(name, add, remove, choose)
        layout.addLayout(box, 1)
        widget = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        layout.addWidget(scroll, 3)
        return tab, listing, widget, QFormLayout(widget)

    def create_schedules(self):
        tab, self.schedules, self.form, form = self.create_form('Schedules', self.add_schedule, self.remove_schedule,
                                                                self.choose_schedule)
        self.name, self.zone, self.start, self.people, self.reserve, self.systems = (QLineEdit() for _ in range(6))
        self.name.editingFinished.connect(self.store_schedule)
        self.days = QSpinBox()
        self.days.setRange(1, 366)
        self.days.setSuffix(' days')
        self.zone.setPlaceholderText('this computer, or one like America/Sao_Paulo')
        self.start.setPlaceholderText('2026-12-31 08:00')
        self.people.setPlaceholderText('in the order of their turns, separated by commas')
        self.reserve.setPlaceholderText('who is told if the one on call is absent or has no chat')
        self.systems.setPlaceholderText('names of systems, separated by commas, shown in their incidents')
        for title, field in (('Name:', self.name), ('Time zone:', self.zone), ('First turn begins:', self.start),
                             ('Every turn has:', self.days), ('People:', self.people), ('Reserve:', self.reserve),
                             ('Systems:', self.systems)):
            form.addRow(title, field)
        self.windows = EditTable('Hours', (('days', 'Days'), ('from', 'From'), ('to', 'To')))
        self.windows.setToolTip('Days look like mon-fri, sat or holiday. The holidays are those of Settings, Priority '
                                'and SLA. Without any line somebody is on call all the time.')
        self.instead = EditTable('Stand-ins', (('person', 'Person'), ('start', 'Begin'), ('end', 'End')))
        self.instead.setToolTip('Who takes over for a time like 2026-12-31 08:00')
        form.addRow('Only at:', self.windows)
        form.addRow('Stand-ins:', self.instead)
        return tab

    def create_people(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.create_note('The Telegram chat is a number. Telegram only lets the bot write to people who have written to '
                         'it before. These are personal data, so keep it short; chats are never exported.', layout)
        self.person_table = EditTable('People', (('name', 'Name'), ('chat', 'Telegram chat')))
        layout.addWidget(self.person_table, 2)
        self.create_note('Absences, with times like 2026-12-31 08:00', layout)
        self.absent = EditTable('Absences', (('person', 'Person'), ('start', 'Begin'), ('end', 'End')))
        layout.addWidget(self.absent, 1)
        return tab

    def create_policies(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        mode = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.setAccessibleName('Escalation')
        for key, text in MODES:
            self.mode.addItem(text, key)
        mode.addWidget(QLabel('Escalation:'))
        mode.addWidget(self.mode, 1)
        layout.addLayout(mode)
        self.create_note('It ends if somebody acknowledges the alert, takes care of it or a downtime begins. It only '
                         'works while this Nagstamon runs, and several Nagstamons tell it several times.', layout)
        box, self.policies, self.policy_form, form = self.create_form(
            'Policies', self.add_policy, self.remove_policy, self.choose_policy)
        layout.addWidget(box, 1)
        self.policy_name, self.policy_systems = QLineEdit(), QLineEdit()
        self.policy_name.editingFinished.connect(self.store_policy)
        self.policy_systems.setPlaceholderText('names separated by commas, empty: for all alerts')
        self.priorities = {priority: QCheckBox(f'P{priority}') for priority in PRIORITIES}
        priorities = QHBoxLayout()
        for check_box in self.priorities.values():
            priorities.addWidget(check_box)
        priorities.addStretch(1)
        self.levels = EditTable('Levels', (('minutes', 'After minutes'), ('to', 'Tell schedule or person')))
        form.addRow('Name:', self.policy_name)
        form.addRow('Priorities:', priorities)
        form.addRow('Systems:', self.policy_systems)
        form.addRow('Levels:', self.levels)
        return tab

    # --- schedules

    @staticmethod
    def to_id(name):
        """
        names of the catalog are easier to read, an id is kept if the name is not clear
        """
        found = [system['id'] for system in load(conf.configdir).systems if
                 name.lower() in (system['name'].lower(), system['id'].lower())]
        return found[0] if len(found) == 1 else name

    @staticmethod
    def to_name(identifier):
        system = load(conf.configdir).by_id.get(identifier)
        return system['name'] if system and DialogOncall.to_id(system['name']) == identifier else identifier

    def add_schedule(self):
        self.store_schedule()
        self.data['schedules'].append({**deepcopy(NEW_SCHEDULE), 'start': f'{date.today()} 08:00'})
        self.schedules.addItem('New schedule')
        self.schedules.setCurrentRow(self.schedules.count() - 1)
        self.name.setFocus()

    def remove_schedule(self):
        row, self.row = self.schedules.currentRow(), -1
        if row >= 0:
            del self.data['schedules'][row]
            self.schedules.takeItem(row)
            self.choose_schedule(self.schedules.currentRow())

    @Slot(int)
    def choose_schedule(self, row):
        self.store_schedule()
        self.row = -1
        known = 0 <= row < len(self.data['schedules'])
        self.form.setEnabled(known)
        schedule = self.data['schedules'][row] if known else NEW_SCHEDULE
        for key, field in (('name', self.name), ('zone', self.zone), ('start', self.start), ('reserve', self.reserve)):
            field.setText(schedule[key])
        self.days.setValue(schedule['days'])
        self.people.setText(', '.join(schedule['people']))
        self.systems.setText(', '.join(map(self.to_name, schedule['systems'])))
        self.windows.load(schedule['windows'])
        self.instead.load(schedule['instead'])
        self.row = row

    @Slot()
    def store_schedule(self):
        if self.data is None or not 0 <= self.row < len(self.data['schedules']):
            return
        self.data['schedules'][self.row].update(
            name=self.name.text().strip(), zone=self.zone.text().strip(), start=self.start.text().strip(),
            reserve=self.reserve.text().strip(), days=self.days.value(), people=split(self.people.text()),
            systems=list(map(self.to_id, split(self.systems.text()))), windows=self.windows.get(),
            instead=self.instead.get())
        self.schedules.item(self.row).setText(self.name.text().strip() or 'New schedule')

    # --- policies

    def add_policy(self):
        self.store_policy()
        self.data['policies'].append(deepcopy(NEW_POLICY))
        self.policies.addItem('New policy')
        self.policies.setCurrentRow(self.policies.count() - 1)
        self.policy_name.setFocus()

    def remove_policy(self):
        row, self.policy = self.policies.currentRow(), -1
        if row >= 0:
            del self.data['policies'][row]
            self.policies.takeItem(row)
            self.choose_policy(self.policies.currentRow())

    @Slot(int)
    def choose_policy(self, row):
        self.store_policy()
        self.policy = -1
        known = 0 <= row < len(self.data['policies'])
        self.policy_form.setEnabled(known)
        policy = self.data['policies'][row] if known else NEW_POLICY
        self.policy_name.setText(policy['name'])
        self.policy_systems.setText(', '.join(map(self.to_name, policy['systems'])))
        for priority, box in self.priorities.items():
            box.setChecked(priority in policy['priorities'])
        self.levels.load(policy['levels'])
        self.policy = row

    @Slot()
    def store_policy(self):
        if self.data is None or not 0 <= self.policy < len(self.data['policies']):
            return
        self.data['policies'][self.policy].update(
            name=self.policy_name.text().strip(), levels=self.levels.get(),
            systems=list(map(self.to_id, split(self.policy_systems.text()))),
            priorities=[priority for priority, box in self.priorities.items() if box.isChecked()])
        self.policies.item(self.policy).setText(self.policy_name.text().strip() or 'New policy')

    # --- everything

    def show_data(self, data):
        self.row = self.policy = -1
        self.data = deepcopy(data)
        self.person_table.load(self.data['people'])
        self.absent.load({'person': person['name'], **period} for person in self.data['people']
                         for period in person['absent'])
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.data['mode'])))
        for listing, entries, choose in ((self.schedules, self.data['schedules'], self.choose_schedule),
                                         (self.policies, self.data['policies'], self.choose_policy)):
            listing.blockSignals(True)
            listing.clear()
            listing.addItems([entry['name'] for entry in entries])
            listing.setCurrentRow(0 if entries else -1)
            listing.blockSignals(False)
            choose(listing.currentRow())
        self.show_tab()

    @Slot()
    def show_all(self):
        oncall = get_oncall(conf.configdir)
        self.first = date.today()
        self.tabs.setCurrentIndex(0)
        self.show_data(oncall.load())
        self.show()
        if oncall.problem:
            QMessageBox.warning(self.window, TITLE, f'The file can not be used: {oncall.problem}')

    def collect(self):
        """
        the complete data, raises an error if something is wrong
        """
        self.store_schedule()
        self.store_policy()
        people, absences = self.person_table.get(), self.absent.get()
        for person in people:
            person['absent'] = [{key: entry[key] for key in ('start', 'end')} for entry in absences
                                if entry['person'] == person['name']]
        unknown = {entry['person'] for entry in absences} - {person['name'] for person in people}
        if unknown:
            raise CatalogError(f'Absences: "{sorted(unknown)[0]}" is not one of the people.')
        return check({**self.data, 'schema': SCHEMA, 'mode': self.mode.currentData(), 'people': people})

    def show_tab(self):
        if self.data is None:
            return
        if self.tabs.currentWidget() is self.told:
            entries = get_oncall(conf.configdir).log()
            self.told.setPlainText('\n'.join(map(describe_log, reversed(entries))) or 'Nothing yet.')
        elif self.tabs.currentWidget() is self.calendar_tab:
            self.show_calendar()

    def move(self, days):
        self.first = self.first + timedelta(days=days) if days else date.today()
        self.show_calendar()

    def show_calendar(self):
        """
        what is in the forms now, even if it is not stored yet - in the time of this computer
        """
        try:
            data = self.collect()
        except CatalogError as error:
            self.now.setText(str(error))
            self.calendar.setRowCount(0)
            return
        schedules, holidays = data['schedules'], get_holidays(conf)
        self.now.setText('Now: ' + '; '.join('{}: {} ({})'.format(schedule['name'], name or 'nobody', reason)
                                             for schedule in schedules
                                             for name, reason in [find_person(data, schedule, time.time(), holidays)])
                         if schedules else 'Nobody is planned. Add people first, and then a schedule.')
        self.calendar.setColumnCount(len(schedules) + 1)
        self.calendar.setHorizontalHeaderLabels(['Day'] + [schedule['name'] for schedule in schedules])
        mode = self.calendar.horizontalHeader().ResizeMode
        self.calendar.horizontalHeader().setSectionResizeMode(mode.Stretch)
        self.calendar.horizontalHeader().setSectionResizeMode(0, mode.ResizeToContents)
        days = [self.first + timedelta(days=number) for number in range(DAYS + 1)]
        marks = [datetime.combine(day, datetime.min.time()).timestamp() for day in days]
        self.calendar.setRowCount(DAYS if schedules else 0)
        for column, schedule in enumerate(schedules, 1):
            parts = plan(data, schedule, marks[0], DAYS + 1, holidays)
            for row in range(DAYS):
                found = [(max(begin, marks[row]), name, reason) for begin, end, name, reason in parts
                         if begin < marks[row + 1] and end > marks[row]]
                item = QTableWidgetItem('\n'.join(
                    f'{datetime.fromtimestamp(begin):%H:%M} {name or "nobody"}' for begin, name, _ in found))
                item.setToolTip('\n'.join(dict.fromkeys(f'{name or "nobody"}: {reason}' for _, name, reason in found)))
                if not all(name for _, name, _ in found):
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.calendar.setItem(row, column, item)
        for row in range(self.calendar.rowCount()):
            self.calendar.setItem(row, 0, QTableWidgetItem(f'{days[row]:%a %Y-%m-%d}' + (
                '\nholiday' if days[row] in holidays else '')))
        self.calendar.resizeRowsToContents()

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self.window, 'Import people on call', '', 'JSON (*.json)')
        if path:
            try:
                # a file never switches something on
                self.show_data({**read(path), 'mode': self.mode.currentData()})
            except CatalogError as error:
                QMessageBox.warning(self.window, TITLE, f'Nothing was imported. {error}')

    def export_file(self):
        try:
            data = self.collect()
        except CatalogError as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return
        path, _ = QFileDialog.getSaveFileName(self.window, 'Export people on call', 'oncall.json', 'JSON (*.json)')
        if path:
            try:
                export(path, data)
            except OSError as error:
                QMessageBox.warning(self.window, TITLE, f'The file could not be written: {error}')

    @Slot()
    def ok(self):
        oncall = get_oncall(conf.configdir)
        before = oncall.load()['mode']
        try:
            data = self.collect()
            oncall.save(data)
        except CatalogError as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return
        if data['mode'] != before:
            # forget what was watched if nobody needs it anymore
            apply_webhook()
        if data['mode'] == 'notify' and not get_telegram_targets(conf):
            QMessageBox.information(self.window, TITLE, 'Nobody can be told yet, because Telegram or its alerts are '
                                                        'switched off in Settings, Integrations.')
        super().ok()
