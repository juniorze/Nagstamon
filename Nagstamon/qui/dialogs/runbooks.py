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
from getpass import getuser
import time

from Nagstamon.approvals import Denied
from Nagstamon.catalog import CatalogError, load
from Nagstamon.chains import Chain, get_active
from Nagstamon.config import conf
from Nagstamon.diagnostics import CHECKS, describe_results, diagnose
from Nagstamon.history import format_time
from Nagstamon.incidents import get_incidents, IncidentError
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.incidents import make_table
from Nagstamon.qui.dialogs.systems import split
from Nagstamon.qui.qt import (QCheckBox,
                              QFileDialog,
                              QFormLayout,
                              QGridLayout,
                              QHBoxLayout,
                              QLabel,
                              QLineEdit,
                              QListWidget,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QScrollArea,
                              Qt,
                              QTableWidgetItem,
                              QTabWidget,
                              QTimer,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.qui.widgets.background import Background
from Nagstamon.qui.widgets.edit_table import EditTable
from Nagstamon.runbooks import describe_plan, export, find_fitting, get_library, get_runner, is_released, KINDS, \
    ON_FAILURE, read, search, TYPES, WHEN
from Nagstamon.servers import servers

INTERVAL = 3000
NEW = {'id': '', 'name': '', 'text': '', 'match': [], 'systems': [], 'tags': [], 'parameters': [], 'permissions': [],
       'diagnostics': ['alert', 'host'], 'steps': []}
TITLE = 'Runbooks'


class DialogRunbooks(Dialog):
    """
    procedures for alerts: look for them, read evidence, approve single steps and edit them
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_runbooks')
        # alert the steps are for, (monitor, host, service), and what is shown
        self.alert, self.shown, self.runbook = None, [], None
        self.results, self.evidence, self.chain = [], '', None
        self.background = Background(self)
        self.background.answered.connect(self.show_answer)
        layout = self.window.layout()
        self.target = QLabel()
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        layout.insertWidget(0, self.target)
        content = QHBoxLayout()
        layout.insertLayout(1, content, 1)
        content.addLayout(self.create_library(), 1)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.create_use(), 'Use')
        self.tabs.addTab(self.create_form(), 'Edit')
        content.addWidget(self.tabs, 3)
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL)
        self.timer.timeout.connect(self.show_result)
        self.window.finished.connect(self.timer.stop)

    # --- building

    @staticmethod
    def create_button(text, method, layout, tip=''):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setToolTip(tip)
        button.clicked.connect(lambda checked=False: method())
        layout.addWidget(button)
        return button

    def create_library(self):
        box = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search')
        self.search.setAccessibleName('Search runbooks')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda text: self.refresh())
        box.addWidget(self.search)
        self.only_fitting = QCheckBox('Only for this alert')
        self.only_fitting.toggled.connect(lambda checked: self.refresh())
        box.addWidget(self.only_fitting)
        self.listing = QListWidget()
        self.listing.setAccessibleName(TITLE)
        self.listing.currentRowChanged.connect(self.choose)
        box.addWidget(self.listing)
        buttons = QGridLayout()
        for number, (text, method, tip) in enumerate((
                ('New', self.add, ''), ('Delete', self.delete, ''),
                ('Import...', self.import_file, 'Nothing is executed, and every imported runbook has to be released here'),
                ('Export...', self.export_file, 'All runbooks, without who released them'))):
            row = QHBoxLayout()
            self.create_button(text, method, row, tip)
            buttons.addLayout(row, number // 2, number % 2)
        box.addLayout(buttons)
        return box

    def create_use(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.description = QLabel()
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.parameters = make_table('Parameters', ('Parameter', 'Value'), 1)
        self.parameters.setEditTriggers(self.parameters.EditTrigger.AllEditTriggers)
        self.parameters.setMaximumHeight(110)
        layout.addWidget(self.parameters)
        self.steps = make_table('Steps', ('Step', 'Action', 'What to do'), 2)
        self.steps.itemSelectionChanged.connect(self.show_choice)
        layout.addWidget(self.steps, 2)
        buttons = QHBoxLayout()
        self.diagnose = self.create_button('Diagnose', self.start_diagnosis, buttons,
                                           'Collects what the runbook declares, this only reads')
        buttons.addStretch(1)
        self.execute = self.create_button('Approve step...', self.approve_step, buttons,
                                          'Shows exactly what would be done and asks')
        self.execute_chain = self.create_button('Approve from here on...', self.approve_chain, buttons,
                                                'Shows this step and the next ones until something has to be done by '
                                                'hand, and executes them one after the other')
        self.stop = self.create_button('Stop', self.stop_chain, buttons, 'Nothing else is started')
        layout.addLayout(buttons)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName('Result')
        layout.addWidget(self.result, 2)
        return tab

    def create_form(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.form = QWidget()
        form = QFormLayout(self.form)
        self.name, self.systems, self.tags = QLineEdit(), QLineEdit(), QLineEdit()
        self.text = QPlainTextEdit()
        self.text.setMaximumHeight(90)
        self.text.setTabChangesFocus(True)
        self.systems.setPlaceholderText('ids of systems, separated by commas')
        self.tags.setPlaceholderText('tags of systems, separated by commas')
        self.match = EditTable('Alerts', (('monitor', 'Monitor'), ('host', 'Host'), ('service', 'Service'),
                                          ('status', 'Status')))
        self.match.setToolTip('Regular expressions. The runbook is offered if one line fits, it never starts by itself.')
        self.values = EditTable('Parameters', (('name', 'Name'), ('type', 'Type'), ('default', 'Default'),
                                               ('pattern', 'Allowed')), choices={'type': tuple(TYPES)})
        self.values.setToolTip('Used as $PARAM-name$ in comments and arguments of scripts. "Allowed" is a regular '
                               'expression for the whole value.')
        self.step_table = EditTable('Steps', (
            ('kind', 'Action'), ('text', 'What to do'), ('comment', 'Comment'), ('hours', 'Hours'), ('minutes', 'Minutes'),
            ('rule', 'Automation rule'), ('job', 'Job'), ('needs', 'Needs steps'), ('when', 'After'), ('wait', 'Wait, seconds'),
            ('on_failure', 'On failure'), ('undoes', 'Undoes step')),
            choices={'kind': KINDS, 'when': WHEN, 'on_failure': ON_FAILURE})
        header = self.step_table.table.horizontalHeader()
        header.setSectionResizeMode(header.ResizeMode.Interactive)
        for column, width in enumerate((115, 170, 130, 55, 60, 120, 120, 90, 90, 100, 100, 90)):
            self.step_table.table.setColumnWidth(column, width)
        self.step_table.setToolTip('A script is the one of an automation rule, a job is rundeck:<id> or awx:<id> '
                                   'and has to be allowed in the settings. Steps without "Needs" follow the one '
                                   'before. After a failure nothing is undone, unless a step tells which other one '
                                   'it undoes.')
        self.step_table.table.setMinimumHeight(150)
        self.permissions = self.create_checks(KINDS[1:], {kind: kind for kind in KINDS})
        self.checks = self.create_checks(CHECKS, {name: check[0] for name, check in CHECKS.items()})
        for title, field in (('Name:', self.name), ('Description:', self.text), ('Alerts:', self.match),
                             ('Systems:', self.systems), ('Tags:', self.tags), ('Parameters:', self.values),
                             ('Allowed actions:', self.permissions[0]), ('Diagnosis:', self.checks[0]),
                             ('Steps:', self.step_table)):
            form.addRow(title, field)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        layout.addWidget(scroll)
        buttons = QHBoxLayout()
        self.version = QLabel()
        self.version.setTextFormat(Qt.TextFormat.PlainText)
        buttons.addWidget(self.version, 1)
        self.store = self.create_button('Save', self.save, buttons, 'Another content is a new version')
        self.release = self.create_button('Release...', self.release_version, buttons,
                                          'Steps can only be approved if somebody has read this version')
        layout.addLayout(buttons)
        return tab

    @staticmethod
    def create_checks(keys, titles):
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        boxes = {key: QCheckBox(titles[key]) for key in keys}
        for number, check in enumerate(boxes.values()):
            grid.addWidget(check, number // 3, number % 3)
        return box, boxes

    # --- library

    @property
    def library(self):
        return get_library(conf.configdir)

    @Slot()
    def show_all(self):
        self.open(None)

    def show_alert(self, monitor, host, service):
        self.open((monitor, host, service))

    def open(self, alert):
        self.alert = alert
        self.results, self.evidence = [], ''
        # it goes on if the window is closed
        self.chain = get_active(alert) if alert else None
        self.target.setText(f'Alert: {" ".join(filter(None, alert[1:]))} on {alert[0]}' if alert else
                            'Without an alert runbooks can only be read and edited. "Runbook..." in the menu of an '
                            'alert opens them for it.')
        self.only_fitting.blockSignals(True)
        self.only_fitting.setVisible(alert is not None)
        self.only_fitting.setChecked(alert is not None and bool(self.find_for_alert(self.library.load())))
        self.only_fitting.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.tabs.setCurrentIndex(0)
        self.runbook = None
        self.refresh()
        self.timer.start()
        self.show()
        if self.library.problem:
            QMessageBox.warning(self.window, TITLE, f'The runbooks can not be used: {self.library.problem}')

    def get_status(self):
        server = servers.get(self.alert[0])
        host = server.hosts.get(self.alert[1]) if server else None
        if host is None:
            return ''
        if not self.alert[2]:
            return host.status
        return next((service.status for service in list(host.services.values())
                     if service.get_service_name() == self.alert[2]), '')

    def find_for_alert(self, runbooks):
        return find_fitting(runbooks, (*self.alert, self.get_status()), load(conf.configdir)) if self.alert else runbooks

    def refresh(self, identifier=None):
        """
        keep the chosen one if it is still there
        """
        identifier = identifier or (self.runbook or {}).get('id')
        runbooks = search(self.library.load(), self.search.text())
        self.shown = self.find_for_alert(runbooks) if self.only_fitting.isChecked() else runbooks
        self.listing.blockSignals(True)
        self.listing.clear()
        self.listing.addItems([runbook['name'] + ('' if is_released(runbook) else ' (not released)')
                               for runbook in self.shown])
        row = next((number for number, runbook in enumerate(self.shown) if runbook['id'] == identifier),
                   0 if self.shown else -1)
        self.listing.setCurrentRow(row)
        self.listing.blockSignals(False)
        self.choose(row)

    @Slot(int)
    def choose(self, row):
        runbook = deepcopy(self.shown[row]) if 0 <= row < len(self.shown) else None
        if (runbook or {}).get('id') != (self.runbook or {}).get('id'):
            self.results, self.evidence = [], ''
        self.show_runbook(runbook)

    def show_runbook(self, runbook):
        self.runbook = runbook
        content = runbook or NEW
        self.form.setEnabled(runbook is not None)
        self.store.setEnabled(runbook is not None)
        released = runbook is not None and is_released(runbook)
        self.release.setEnabled(bool(runbook and runbook['id']) and not released)
        self.version.setText('' if runbook is None else 'Not stored yet' if not runbook['id'] else
                             f'Version {runbook["version"]}, ' + (
                                 f'released by {runbook["released"]["by"]}, {format_time(runbook["released"]["time"])}'
                                 if released else 'not released') +
                             (f', {len(runbook["earlier"])} earlier' if runbook.get('earlier') else ''))
        self.description.setText(content['text'] or ('' if runbook else 'No runbook.'))
        self.parameters.setRowCount(len(content['parameters']))
        self.parameters.setVisible(bool(content['parameters']))
        for row, parameter in enumerate(content['parameters']):
            name = QTableWidgetItem(parameter['name'])
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.parameters.setItem(row, 0, name)
            self.parameters.setItem(row, 1, QTableWidgetItem(parameter['default']))
        self.steps.setRowCount(len(content['steps']))
        for row, step in enumerate(content['steps']):
            text = ' - '.join(filter(None, (step['text'], step.get('rule'), step.get('job'), step.get('comment'))))
            if step['kind'] == 'downtime':
                text += f' ({step["hours"]} h {step["minutes"]} min)'
            for column, value in enumerate((str(row + 1), step['kind'], text)):
                self.steps.setItem(row, column, QTableWidgetItem(value))
        if content['steps']:
            self.steps.selectRow(0)
        self.name.setText(content['name'])
        self.text.setPlainText(content['text'])
        self.systems.setText(', '.join(content['systems']))
        self.tags.setText(', '.join(content['tags']))
        for table, key in ((self.match, 'match'), (self.values, 'parameters'), (self.step_table, 'steps')):
            table.load([{**entry, 'needs': ', '.join(map(str, entry['needs']))} if 'needs' in entry else entry
                        for entry in content[key]])
        for (_, boxes), key in ((self.permissions, 'permissions'), (self.checks, 'diagnostics')):
            for name, box in boxes.items():
                box.setChecked(name in content[key])
        self.show_choice()
        self.show_result()

    def get_form(self):
        steps = [{key: value for key, value in step.items() if value or key == 'kind'} for step in self.step_table.get()]
        return {**{key: self.runbook[key] for key in ('id', 'version') if self.runbook.get(key)},
                'name': self.name.text().strip(), 'text': self.text.toPlainText(), 'match': self.match.get(),
                'systems': split(self.systems.text()), 'tags': split(self.tags.text()), 'parameters': self.values.get(),
                'permissions': [name for name, box in self.permissions[1].items() if box.isChecked()],
                'diagnostics': [name for name, box in self.checks[1].items() if box.isChecked()], 'steps': steps}

    def attempt(self, method):
        """
        returns None after telling what did not work
        """
        try:
            return method()
        except CatalogError as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return None

    def add(self):
        self.listing.blockSignals(True)
        self.listing.setCurrentRow(-1)
        self.listing.blockSignals(False)
        self.show_runbook(deepcopy(NEW))
        self.tabs.setCurrentIndex(1)
        self.name.setFocus()

    def save(self):
        stored = self.attempt(lambda: self.library.save(self.get_form()))
        if stored:
            if self.only_fitting.isChecked() and not self.find_for_alert([stored]):
                self.only_fitting.blockSignals(True)
                self.only_fitting.setChecked(False)
                self.only_fitting.blockSignals(False)
            self.refresh(stored['id'])

    def delete(self):
        if self.runbook and self.runbook['id'] and QMessageBox.question(
                self.window, TITLE, f'Delete "{self.runbook["name"]}" with all of its versions? This can not be undone.') \
                == QMessageBox.StandardButton.Yes:
            self.attempt(lambda: self.library.delete(self.runbook['id']))
            self.refresh()

    def release_version(self):
        stored = self.attempt(lambda: self.library.get(self.runbook['id']))
        if stored is None:
            return
        if self.attempt(lambda: self.library.save(self.get_form())) is None:
            return
        self.refresh()
        acting = [step['kind'] for step in self.runbook['steps'] if step['kind'] != 'manual']
        if QMessageBox.question(
                self.window, TITLE, f'Release version {self.runbook["version"]} of "{self.runbook["name"]}"?\n\n'
                f'Steps which act: {", ".join(acting) or "none"}. Nothing is executed now, every step still has to be '
                'approved for its alert.') == QMessageBox.StandardButton.Yes:
            self.attempt(lambda: self.library.release(self.runbook['id'], getuser()))
            self.refresh()

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self.window, 'Import runbooks', '', 'JSON (*.json)')
        if path:
            number = self.attempt(lambda: self.library.add(read(path)))
            self.refresh()
            if number is not None:
                QMessageBox.information(self.window, TITLE, f'{number} imported. They have to be released before steps '
                                                            'can be approved.')

    def export_file(self):
        path, _ = QFileDialog.getSaveFileName(self.window, 'Export runbooks', 'runbooks.json', 'JSON (*.json)')
        if path:
            try:
                export(path, self.library.load())
            except OSError as error:
                QMessageBox.warning(self.window, TITLE, f'The file could not be written: {error}')

    # --- use

    @Slot()
    def show_choice(self):
        row = self.steps.currentRow()
        steps = self.runbook['steps'] if self.runbook else ()
        acting = self.steps.selectedItems() and 0 <= row < len(steps) and steps[row]['kind'] != 'manual'
        running = self.chain is not None and not self.chain.outcome
        self.execute.setEnabled(bool(acting and self.alert and not running))
        self.execute_chain.setEnabled(self.execute.isEnabled() and not steps[row].get('undoes'))
        self.stop.setVisible(running)
        self.diagnose.setEnabled(bool(self.alert and self.runbook and self.runbook['diagnostics']))

    def get_values(self):
        self.parameters.setCurrentItem(None)
        return {self.parameters.item(row, 0).text(): self.parameters.item(row, 1).text()
                for row in range(self.parameters.rowCount())}

    def start_diagnosis(self):
        names, alert = list(self.runbook['diagnostics']), self.alert
        self.diagnose.setEnabled(False)
        self.evidence = 'Reading...'
        self.show_result()
        self.background.run(('diagnosis', alert, self.runbook['id'], self.runbook['name']),
                            lambda: diagnose(names, names, servers, conf, alert))

    def approve_step(self):
        """
        what is approved is made by the same code which executes it and checks it again
        """
        runner, identifier, number = get_runner(), self.runbook['id'], self.steps.currentRow()
        alert, values, author = self.alert, self.get_values(), getuser()
        plan = self.attempt(lambda: runner.prepare(identifier, number, alert, values))
        if plan is None:
            return
        if not runner.permitted:
            QMessageBox.information(self.window, TITLE, f'{describe_plan(plan)}\n\nThis is only shown. Settings, '
                                                        'Automation lets steps be executed.')
            return
        if QMessageBox.question(self.window, 'Approve step', f'{describe_plan(plan)}\n\nExecute exactly this now?') \
                != QMessageBox.StandardButton.Yes:
            return
        approval = runner.approve(plan, author)
        self.execute.setEnabled(False)
        self.background.run(('step', alert, identifier, f'Step {number + 1}, {plan["kind"]}'),
                            lambda: runner.execute(approval, identifier, number, alert, values, author))

    def approve_chain(self):
        """
        all of it is told before, and every step is checked again when its time has come
        """
        runner = get_runner()
        chain = self.attempt(lambda: Chain(runner, self.runbook['id'], self.steps.currentRow(), self.alert,
                                           self.get_values(), getuser()))
        if chain is None:
            return
        box = QMessageBox(self.window)
        box.setWindowTitle('Approve steps')
        box.setText(f'{len(chain.numbers)} steps for {" ".join(filter(None, self.alert[1:]))} on {self.alert[0]}.')
        box.setInformativeText('Exactly what is told in the details is executed, one after the other.' if runner.permitted
                               else 'This is only shown. Settings, Automation lets steps be executed.')
        box.setDetailedText(chain.describe())
        for button in box.buttons():
            # what is approved has to be seen without asking for it
            if box.buttonRole(button) == box.ButtonRole.ActionRole:
                button.click()
        if not runner.permitted:
            box.setStandardButtons(box.StandardButton.Close)
            box.exec()
            return
        box.setStandardButtons(box.StandardButton.Yes | box.StandardButton.No)
        box.setDefaultButton(box.StandardButton.No)
        if box.exec() != box.StandardButton.Yes:
            return
        try:
            chain.approve()
        except Denied as error:
            QMessageBox.warning(self.window, TITLE, str(error))
            return
        self.chain = chain
        self.background.run(('chain', self.alert, self.runbook['id'], chain), chain.run)
        self.show_choice()
        self.show_result()

    def stop_chain(self):
        if self.chain:
            self.chain.stop()
            self.stop.setEnabled(False)

    @Slot(object, object)
    def show_answer(self, question, answer):
        kind, alert, identifier, name = question
        here = alert == self.alert and self.runbook is not None and self.runbook['id'] == identifier
        if kind == 'diagnosis':
            text = f'The diagnosis failed: {answer}' if isinstance(answer, Exception) else describe_results(answer)
            if not isinstance(answer, Exception):
                self.keep_diagnosis(alert, name, answer)
            if here:
                self.evidence = text
        elif kind == 'chain':
            if isinstance(answer, Exception):
                name.outcome = str(answer)
            self.stop.setEnabled(True)
            here = self.chain is name
        elif here:
            self.results.append((time.time(), name, answer))
        if here:
            self.show_choice()
            self.show_result()

    @staticmethod
    def keep_diagnosis(alert, name, results):
        """
        the incident remembers the latest one
        """
        if conf.incidents_enabled is not True:
            return
        incidents = get_incidents(conf.configdir)
        for incident in incidents.all():
            if any(member['ended'] is None and (member['monitor'], member['host'], member['service']) == alert
                   for member in incident['members']):
                try:
                    incidents.change(incident['id'], diagnosis={
                        'runbook': name, 'by': getuser(), 'alert': list(alert), 'results': results})
                except IncidentError:
                    pass
                return

    @Slot()
    def show_result(self):
        lines = []
        for moment, name, answer in reversed(self.results):
            lines.append(f'{format_time(moment)} {name}: ' + (
                f'not done. {answer}' if isinstance(answer, Exception) else
                f'{answer["text"]} Result: {get_runner().validate(answer).replace("_", " ")}'))
        if self.chain:
            lines += ([''] if lines else []) + [f'Steps of {self.chain.describe_name()}: '
                                                f'{self.chain.outcome or "running"}']
            lines += [f'    Step {number + 1}, {self.chain.steps[number]["kind"]}: {state}'
                      for number, state in sorted(self.chain.states.items())]
            lines += [f'    {text}' for text in self.chain.messages]
        if self.chain and self.chain.outcome and self.stop.isVisible():
            self.show_choice()
        if self.evidence:
            lines += ([''] if lines else []) + ['Diagnosis', self.evidence]
        text = '\n'.join(lines)
        if text != self.result.toPlainText():
            self.result.setPlainText(text)
