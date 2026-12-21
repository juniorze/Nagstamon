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
Settings tab for the rules of the priority and the targets of the SLA
"""

from Nagstamon.config import conf
from Nagstamon.priority import DEFAULT_IMPACT, find_problem, IMPACTS, load_rules, MAX_RULES, PATTERNS, PRIORITIES, \
    save_rules
from Nagstamon.qui.qt import (QCheckBox,
                              QComboBox,
                              QFormLayout,
                              QGridLayout,
                              QGroupBox,
                              QHBoxLayout,
                              QHeaderView,
                              QLabel,
                              QLineEdit,
                              QPushButton,
                              QSpinBox,
                              QTableWidget,
                              QTableWidgetItem,
                              QTime,
                              QTimeEdit,
                              QVBoxLayout,
                              QWidget)
from Nagstamon.sla import (Calendar,
                           find_calendar_problem,
                           load_calendar,
                           load_targets,
                           MAX_MINUTES,
                           parse_holidays,
                           save_calendar,
                           save_targets)

DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
IMPACT_COLUMN = len(PATTERNS)


class PrioritySettings(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)

        rules = QGroupBox('Priority:')
        rules_layout = QVBoxLayout(rules)
        note = QLabel('Impact and urgency give P1 to P5. The urgency comes from the status. The impact comes from the '
                      'first rule which fits, without one it is medium. The fields are regular expressions, empty ones '
                      'fit to everything. The column "Priority" has to be switched on in the tab Columns.')
        note.setWordWrap(True)
        rules_layout.addWidget(note)
        self.rules = QTableWidget(0, IMPACT_COLUMN + 1)
        self.rules.setHorizontalHeaderLabels([name.capitalize() for name in PATTERNS] + ['Impact'])
        self.rules.setAccessibleName('Rules for the impact')
        self.rules.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rules.setMinimumHeight(120)
        rules_layout.addWidget(self.rules)
        buttons = QHBoxLayout()
        self.add, self.remove, self.up, self.down = map(QPushButton, ('Add rule', 'Remove rule', 'Up', 'Down'))
        for button, method in ((self.add, self.add_rule), (self.remove, self.remove_rule),
                               (self.up, lambda: self.move_rule(-1)), (self.down, lambda: self.move_rule(1))):
            button.clicked.connect(lambda checked=False, run=method: run())
            buttons.addWidget(button)
        buttons.addStretch(1)
        rules_layout.addLayout(buttons)
        layout.addWidget(rules)

        sla = QGroupBox('SLA:')
        sla_layout = QVBoxLayout(sla)
        note = QLabel('Minutes to acknowledge and to resolve, 0 means no target. The column "SLA" shows the time left. '
                      'It needs the history.')
        note.setWordWrap(True)
        sla_layout.addWidget(note)
        grid = QGridLayout()
        for column, text in enumerate(('Priority', 'Acknowledge', 'Resolve', 'Counted')):
            grid.addWidget(QLabel(text), 0, column)
        self.targets = {}
        for priority in PRIORITIES:
            grid.addWidget(QLabel(f'P{priority}'), priority, 0)
            acknowledge, resolve, counted = QSpinBox(), QSpinBox(), QComboBox()
            for field, name in ((acknowledge, 'acknowledge'), (resolve, 'resolve')):
                field.setRange(0, MAX_MINUTES)
                field.setSuffix(' min')
                field.setAccessibleName(f'Minutes to {name} P{priority}')
            counted.addItem('always', False)
            counted.addItem('in service hours', True)
            counted.setAccessibleName(f'When P{priority} is counted')
            for column, field in enumerate((acknowledge, resolve, counted), 1):
                grid.addWidget(field, priority, column)
            self.targets[priority] = acknowledge, resolve, counted
        sla_layout.addLayout(grid)

        form = QFormLayout()
        days = QHBoxLayout()
        self.days = [QCheckBox(name) for name in DAYS]
        for box in self.days:
            days.addWidget(box)
        days.addStretch(1)
        form.addRow('Service days:', days)
        hours = QHBoxLayout()
        self.start, self.end = QTimeEdit(), QTimeEdit()
        for field, name in ((self.start, 'Begin of service hours'), (self.end, 'End of service hours')):
            field.setDisplayFormat('HH:mm')
            field.setAccessibleName(name)
        hours.addWidget(self.start)
        hours.addWidget(QLabel('to'))
        hours.addWidget(self.end)
        hours.addWidget(QLabel('(local time, the same time twice means the whole day)'))
        hours.addStretch(1)
        form.addRow('Service hours:', hours)
        self.holidays = QLineEdit()
        self.holidays.setPlaceholderText('2026-12-25, 2027-01-01')
        self.holidays.setAccessibleName('Days without service')
        form.addRow('Days without service:', self.holidays)
        sla_layout.addLayout(form)
        self.pause = QCheckBox('Do not count downtimes')
        sla_layout.addWidget(self.pause)
        layout.addWidget(sla)
        layout.addStretch(1)

    # --- rules

    def add_rule(self, rule=None, row=None):
        row = self.rules.rowCount() if row is None else row
        if self.rules.rowCount() >= MAX_RULES:
            return
        rule = rule or {**dict.fromkeys(PATTERNS, ''), 'impact': DEFAULT_IMPACT}
        self.rules.insertRow(row)
        for column, key in enumerate(PATTERNS):
            self.rules.setItem(row, column, QTableWidgetItem(rule[key]))
        impact = QComboBox()
        for name in IMPACTS:
            impact.addItem(name, name)
        impact.setCurrentIndex(impact.findData(rule['impact']))
        self.rules.setCellWidget(row, IMPACT_COLUMN, impact)
        self.rules.setCurrentCell(row, 0)

    def get_rule(self, row):
        return {**{key: self.rules.item(row, column).text() for column, key in enumerate(PATTERNS)},
                'impact': self.rules.cellWidget(row, IMPACT_COLUMN).currentData()}

    def remove_rule(self):
        if self.rules.currentRow() >= 0:
            self.rules.removeRow(self.rules.currentRow())

    def move_rule(self, step):
        row = self.rules.currentRow()
        if row >= 0 and 0 <= row + step < self.rules.rowCount():
            rule = self.get_rule(row)
            self.rules.removeRow(row)
            self.add_rule(rule, row + step)

    def get_rules(self):
        return [self.get_rule(row) for row in range(self.rules.rowCount())]

    # --- settings

    def load(self):
        self.rules.setRowCount(0)
        for rule in load_rules(conf.priority_rules):
            self.add_rule(rule)
        targets = load_targets(conf.sla_targets)
        for priority, (acknowledge, resolve, counted) in self.targets.items():
            target = targets.get(priority, {'acknowledge': 0, 'resolve': 0, 'service_hours': False})
            acknowledge.setValue(target['acknowledge'] // 60)
            resolve.setValue(target['resolve'] // 60)
            counted.setCurrentIndex(counted.findData(target['service_hours']))
        calendar = load_calendar(conf.sla_calendar)
        for number, box in enumerate(self.days):
            box.setChecked(number in calendar.days)
        self.start.setTime(QTime.fromString(calendar.start, 'HH:mm'))
        self.end.setTime(QTime.fromString(calendar.end, 'HH:mm'))
        self.holidays.setText(', '.join(sorted(day.isoformat() for day in calendar.holidays)))
        self.pause.setChecked(conf.sla_pause_downtime is True)

    def get_targets(self):
        return {priority: {'acknowledge': acknowledge.value() * 60, 'resolve': resolve.value() * 60,
                           'service_hours': counted.currentData()}
                for priority, (acknowledge, resolve, counted) in self.targets.items()}

    def find_problem(self):
        problem = find_problem(self.get_rules()) or find_calendar_problem(self.holidays.text())
        if not problem and not any(box.isChecked() for box in self.days) and \
                any(target['service_hours'] for target in self.get_targets().values()):
            problem = 'Choose at least one service day.'
        return problem

    def get_fields(self):
        fields = {'priority_rules': self.rules, 'sla_start': self.start, 'sla_end': self.end,
                  'sla_holidays': self.holidays, 'sla_pause_downtime': self.pause}
        fields.update({f'sla_day_{number}': box for number, box in enumerate(self.days)})
        for priority, widgets in self.targets.items():
            fields.update(zip((f'sla_acknowledge_{priority}', f'sla_resolve_{priority}', f'sla_counted_{priority}'), widgets))
        return fields

    def save(self):
        conf.priority_rules = save_rules(self.get_rules())
        conf.sla_targets = save_targets(self.get_targets())
        conf.sla_calendar = save_calendar(Calendar(
            frozenset(number for number, box in enumerate(self.days) if box.isChecked()),
            self.start.time().toString('HH:mm'), self.end.time().toString('HH:mm'),
            parse_holidays(self.holidays.text())))
        conf.sla_pause_downtime = self.pause.isChecked()
