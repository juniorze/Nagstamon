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

from datetime import date
from getpass import getuser
import time

from Nagstamon.catalog import describe, load
from Nagstamon.config import conf
from Nagstamon.deliveries import get_deliveries
from Nagstamon.diagnostics import describe_results
from Nagstamon.history import format_time
from Nagstamon.incident_documents import add_message, attach_checklist, AUDIENCES, choose_checklists, draft_message, \
    find_message_problem, make_review, mark_step, save_review
from Nagstamon.incidents import get_incidents, IncidentError
from Nagstamon.oncall import describe_system, get_holidays, get_oncall
from Nagstamon.qui.dialogs.automation_runs import DialogAutomationRuns
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.reports import export_report
from Nagstamon.alert_marks import STAGE_NAMES, STAGES
from Nagstamon.monitor_relations import get_relations
from Nagstamon.qui.qt import (QCheckBox,
                              QDialog,
                              QComboBox,
                              QFormLayout,
                              QHBoxLayout,
                              QInputDialog,
                              QHeaderView,
                              QLabel,
                              QLineEdit,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              Qt,
                              QTableWidget,
                              QTableWidgetItem,
                              QTabWidget,
                              QTimer,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.qui.widgets.app import app
from Nagstamon.qui.widgets.edit_table import EditTable
from Nagstamon.qui.widgets.history_reader import HistoryReader
from Nagstamon.telegram_bot import get_telegram_targets

# milliseconds between two looks while the window is open
INTERVAL = 5000
COPIED, TELEGRAM = 'copied', 'Telegram'
OFF = 'Incidents are switched off. Settings > Notifications > Systems and incidents switches them on, and the menu ' \
      'Systems... tells which alerts belong together.'


def make_table(name, titles, stretch):
    table = QTableWidget(0, len(titles))
    table.setAccessibleName(name)
    table.setHorizontalHeaderLabels(titles)
    table.setEditTriggers(table.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(table.SelectionBehavior.SelectRows)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    return table


class DialogIncidents(Dialog):
    """
    alerts which belong together, why, and what the user writes about them
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_incidents')
        self.rows, self.identifier, self.incident = [], None, None
        layout = self.window.layout()
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        layout.insertWidget(0, self.state)
        self.table = make_table('Incidents', ('State', 'Stage', 'System', 'Began', 'Alerts', 'Worst now'), 2)
        self.table.itemSelectionChanged.connect(self.choose)
        layout.insertWidget(1, self.table, 2)
        buttons = QHBoxLayout()
        self.only_open = QCheckBox('Only open ones')
        self.only_open.setChecked(True)
        self.only_open.toggled.connect(self.refresh)
        buttons.addWidget(self.only_open)
        buttons.addStretch(1)
        self.stage = QComboBox()
        self.stage.setAccessibleName('Stage of the incident')
        for stage in STAGES:
            self.stage.addItem(STAGE_NAMES[stage], stage)
        self.stage.activated.connect(self.store_stage)
        buttons.addWidget(self.stage)
        self.working = self.create_button('In treatment', self.toggle_working, buttons)
        self.merge = self.create_button('Merge', self.merge_chosen, buttons)
        self.merge.setToolTip('Make one incident out of the selected ones of the same environment')
        self.close_button = self.create_button('Close incident', self.toggle_closed, buttons)
        self.relations_button = self.create_button('Relations...', self.show_relations, buttons)
        self.relations_button.setToolTip('Parents and dependencies read from the monitors, to accept or refuse')
        layout.insertLayout(2, buttons)
        self.tabs = QTabWidget()
        layout.insertWidget(3, self.tabs, 3)
        for title, tab in (('Alerts', self.create_alerts()), ('Context', self.create_context()),
                           ('Checklist', self.create_checklist()), ('Review', self.create_review()),
                           ('Message', self.create_message())):
            self.tabs.addTab(tab, title)
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.export)
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL)
        self.timer.timeout.connect(self.refresh)
        self.window.finished.connect(self.timer.stop)

    # --- building

    @staticmethod
    def create_button(text, method, layout):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda checked=False: method())
        layout.addWidget(button)
        return button

    def create_alerts(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.members = make_table('Alerts of the incident', (
            'Status', 'Monitor', 'Host', 'Service', 'Began', 'Ended', 'Seen', 'Why it belongs to it'), 7)
        layout.addWidget(self.members)
        buttons = QHBoxLayout()
        self.split = self.create_button('Split', self.split_chosen, buttons)
        self.split.setToolTip('Make an own incident out of the selected alerts')
        self.tell = self.create_button('Tell it anyway', self.tell_anyway, buttons)
        self.tell.setToolTip('Send notifications of the selected alerts although their cause is known')
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return tab

    def create_context(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.context = QPlainTextEdit()
        self.context.setReadOnly(True)
        self.context.setAccessibleName('Context')
        layout.addWidget(self.context)
        row = QHBoxLayout()
        row.addWidget(QLabel('Possible cause:'))
        self.hypothesis = QComboBox()
        self.hypothesis.setAccessibleName('Possible cause')
        row.addWidget(self.hypothesis, 1)
        self.create_button('Right', lambda: self.judge(True), row)
        self.create_button('Wrong', lambda: self.judge(False), row)
        layout.addLayout(row)
        return tab

    def judge(self, right):
        cause = self.hypothesis.currentData()
        if not cause or not self.identifier:
            return
        note, done = QInputDialog.getText(self.window, 'Possible cause', 'Why (optional):')
        if done:
            self.run(self.incidents.judge_hypothesis, self.identifier, cause, right, getuser(), note)

    def create_checklist(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        choice = QHBoxLayout()
        self.checklist = QComboBox()
        self.checklist.setAccessibleName('Checklist')
        choice.addWidget(self.checklist, 1)
        self.use = self.create_button('Use checklist', self.use_checklist, choice)
        layout.addLayout(choice)
        self.checklist_note = QLabel()
        self.checklist_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.checklist_note)
        self.steps = make_table('Steps', ('Done', 'Step', 'Required', 'Evidence', 'By'), 3)
        self.steps.setEditTriggers(self.steps.EditTrigger.DoubleClicked | self.steps.EditTrigger.EditKeyPressed)
        self.steps.itemChanged.connect(self.store_step)
        layout.addWidget(self.steps)
        return tab

    def create_review(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form = QFormLayout()
        self.texts = {}
        for key, title in (('cause', 'Cause:'), ('impact', 'Impact:'), ('solution', 'Solution:')):
            self.texts[key] = QPlainTextEdit()
            self.texts[key].setMaximumHeight(60)
            self.texts[key].setTabChangesFocus(True)
            form.addRow(title, self.texts[key])
            if key == 'cause':
                self.confirmed = QCheckBox('The cause is confirmed, otherwise it is reported as a hypothesis')
                form.addRow(self.confirmed)
        self.actions = EditTable('Actions', (('text', 'Action'), ('owner', 'Owner'), ('due', 'Due (2026-12-31)')))
        form.addRow('Actions:', self.actions)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        self.review_note = QLabel()
        buttons.addWidget(self.review_note, 1)
        self.save_button = self.create_button('Save review', self.store_review, buttons)
        self.export_button = self.create_button('Export...', self.ask_export, buttons)
        layout.addLayout(buttons)
        return tab

    def create_message(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form = QFormLayout()
        self.audience = QComboBox()
        self.audience.addItems(list(AUDIENCES))
        self.fields = {'service': QLineEdit(), 'impact': QLineEdit(), 'next_update': QLineEdit()}
        form.addRow('For:', self.audience)
        for key, title in (('service', 'Service:'), ('impact', 'Impact:'), ('next_update', 'Next update:')):
            form.addRow(title, self.fields[key])
        self.fields['service'].setPlaceholderText('as the readers know it')
        layout.addLayout(form)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName('Message')
        layout.addWidget(self.text, 1)
        self.message_note = QLabel()
        self.message_note.setWordWrap(True)
        self.message_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message_note)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.copy = self.create_button('Approve and copy', lambda: self.approve(COPIED), buttons)
        self.send = self.create_button('Approve and send by Telegram', lambda: self.approve(TELEGRAM), buttons)
        layout.addLayout(buttons)
        self.audience.currentIndexChanged.connect(self.draft)
        for field in self.fields.values():
            field.textEdited.connect(self.draft)
        self.text.textChanged.connect(self.check_message)
        return tab

    # --- showing

    @property
    def incidents(self):
        return get_incidents(conf.configdir)

    @Slot()
    def show_all(self):
        self.refresh()
        self.timer.start()
        self.show()

    def show_alert(self, monitor, host, service):
        """
        the incident an alert belongs to
        """
        found = [] if conf.incidents_enabled is not True else self.incidents.all()
        incident = next((entry for entry in found for member in entry['members'] if member['ended'] is None and
                         (member['monitor'], member['host'], member['service']) == (monitor, host, service)), None)
        if incident and incident['state'] in ('resolved', 'closed'):
            self.only_open.setChecked(False)
        self.refresh()
        if incident and incident['id'] in self.rows:
            self.table.selectRow(self.rows.index(incident['id']))
        self.show_all()
        if incident is None:
            self.state.setText(f'{host} {service}'.rstrip() + ' belongs to no incident, because it belongs to no system '
                               'of the catalog or the monitor was not asked yet.')

    @Slot()
    def refresh(self):
        incidents, storms = [], []
        if conf.incidents_enabled is True:
            incidents, storms = self.incidents.all(), self.incidents.storms()
        if self.only_open.isChecked():
            incidents = [entry for entry in incidents if entry['state'] not in ('resolved', 'closed')]
        chosen = set(self.get_chosen())
        rows = []
        for entry in incidents:
            active = [member for member in entry['members'] if member['ended'] is None]
            rows.append((entry['state'], STAGE_NAMES.get(entry['stage'], entry['stage']), entry['name'], format_time(entry['created']),
                         f'{len(active)} of {len(entry["members"])}',
                         next((state for state in ('DISASTER', 'CRITICAL', 'DOWN', 'UNREACHABLE', 'HIGH', 'AVERAGE',
                                                   'WARNING', 'UNKNOWN', 'INFORMATION')
                               if any(member['status'] == state for member in active)), '-')))
        self.rows = [entry['id'] for entry in incidents]
        DialogAutomationRuns.fill(self.table, rows)
        mode = self.table.selectionMode()
        self.table.blockSignals(True)
        self.table.setSelectionMode(self.table.SelectionMode.MultiSelection)
        for number, identifier in enumerate(self.rows):
            if identifier in chosen:
                self.table.selectRow(number)
        self.table.setSelectionMode(mode)
        self.table.blockSignals(False)
        self.state.setText(OFF if conf.incidents_enabled is not True else ' '.join(
            f'Storm of alerts: {storm["scope"]}, up to {storm["alerts"]} new alerts within 5 minutes since '
            f'{format_time(storm["since"])}.' for storm in storms) or
            f'{len(rows)} incident{"s" if len(rows) != 1 else ""}')
        self.choose()

    def get_chosen(self):
        return [self.rows[row] for row in sorted({index.row() for index in self.table.selectedIndexes()})
                if row < len(self.rows)]

    @Slot()
    def choose(self):
        chosen = self.get_chosen()
        before, self.identifier = self.identifier, chosen[0] if len(chosen) == 1 else None
        try:
            if self.identifier and self.window.isVisible():
                self.incidents.look_at(self.identifier)
            self.incident = self.incidents.get(self.identifier) if self.identifier else None
        except IncidentError:
            self.identifier = self.incident = None
        self.merge.setEnabled(len(chosen) > 1)
        if self.incident:
            self.stage.setCurrentIndex(max(0, self.stage.findData(self.incident['stage'])))
        for widget in (self.tabs, self.stage, self.working, self.close_button):
            widget.setEnabled(self.incident is not None)
        closed = self.incident is not None and self.incident['state'] == 'closed'
        self.close_button.setText('Open again' if closed else 'Close incident')
        self.working.setText('Not in treatment' if self.incident and self.incident.get('working') else 'In treatment')
        self.show_members()
        self.show_context()
        self.show_steps()
        # what is being written stays
        if self.identifier != before:
            self.show_review()
            for field in self.fields.values():
                field.clear()
            self.draft()

    def show_members(self):
        members = self.incident['members'] if self.incident else []
        chosen = {index.row() for index in self.members.selectedIndexes()}
        DialogAutomationRuns.fill(self.members, [
            (member['status'], member['monitor'], member['host'], member['service'], format_time(member['started']),
             format_time(member['ended']) if member['ended'] else '', f'{member["count"]}x',
             '. '.join(filter(None, (member['reason'], self.incidents.why_inhibited(
                 member['monitor'], member['host'], member['service']) if member['ended'] is None else ''))))
            for member in members])
        for row in chosen:
            if len(chosen) == 1 and row < len(members):
                self.members.selectRow(row)
        self.tell.setVisible(conf.inhibit_enabled is True)

    def show_context(self):
        lines = []
        if self.incident:
            catalog = load(conf.configdir)
            system = catalog.by_id.get(self.incident['system'])
            if system:
                lines += [describe(system), f'    Criticality: {system["criticality"]}',
                          f'    Owners: {", ".join(system["owners"]) or "not told"}', 'Contacts']
                lines += [f'    {text}' for text in catalog.contacts(system['id'], date.today())]
                oncall = describe_system(get_oncall(conf.configdir).load(), system['id'], time.time(),
                                         get_holidays(conf))
                if oncall:
                    lines += ['On call now'] + [f'    {text}' for text in oncall]
                for title, found in (('Depends on', catalog.causes(system['id'])),
                                     ('May be affected', catalog.affected(system['id']))):
                    lines += [title] + ([f'    {" > ".join(describe(catalog.by_id[step]) for step in way)}'
                                         for way in found.values()] or ['    nothing which is verified'])
                suggested = set(catalog.causes(system['id'], verified=False)) - set(catalog.causes(system['id']))
                if suggested:
                    lines.append('    only suggested: ' + ', '.join(describe(catalog.by_id[name]) for name in suggested))
                processes = {name['process'] for name in catalog.systems
                             if name['process'] and name['id'] in {system['id'], *catalog.affected(system['id'])}}
                lines.append('Processes, estimated out of the open alerts')
                lines += [f'    {entry["process"]}: {entry["state"]}' + ''.join(
                              f'\n        {text}' for text in entry['evidence'][:5])
                          for entry in catalog.processes(self.incidents.alerts(), self.incidents.healthy(),
                                                         set(self.incidents.monitors))
                          if entry['process'] in processes] or ['    none']
            else:
                lines.append('The system is not in the catalog anymore.')
            diagnosis = self.incident.get('diagnosis')
            if diagnosis:
                lines.append(f'Diagnosis of {" ".join(filter(None, diagnosis["alert"][1:]))} with the runbook '
                             f'"{diagnosis["runbook"]}" by {diagnosis["by"]}')
                lines += [f'    {text}' for text in describe_results(diagnosis['results']).split('\n')]
            hypotheses = self.incidents.hypotheses(self.identifier, conf, catalog)
            lines.append('Possible causes, by fixed rules - never certain, nothing is done by them')
            for entry in hypotheses:
                verdict = entry['verdict']
                judged = f' - judged {"right" if verdict["right"] else "wrong"} by {verdict["by"]}' + (
                    f': {verdict["note"]}' if verdict['note'] else '') if verdict else ''
                lines.append(f'    {entry["strength"]}: {entry["cause"]}{judged}')
                lines += [f'        + {text}' for text in entry['signals']]
                lines += [f'        - {text}' for text in entry['against']]
            chosen = self.hypothesis.currentData()
            causes = [entry['cause'] for entry in hypotheses if entry['strength'] != 'no evidence']
            if causes != [self.hypothesis.itemData(number) for number in range(self.hypothesis.count())]:
                self.hypothesis.clear()
                for cause in causes:
                    self.hypothesis.addItem(cause, cause)
                if chosen in causes:
                    self.hypothesis.setCurrentIndex(causes.index(chosen))
            lines.append('Changes')
            lines += [f'    {text}' for text in self.incidents.find_changes(self.identifier, conf, catalog)] or \
                     ['    none at this time']
            lines.append('Similar incidents before, which need not have the same cause')
            similar = self.incidents.find_similar(self.identifier, catalog)
            if not similar:
                lines.append('    none')
            for entry in similar:
                cause = entry['cause'] and f'{"cause" if entry["confirmed"] else "presumed cause"}: {entry["cause"]}'
                lines.append(f'    {format_time(entry["created"])} {entry["name"]}, {entry["relevance"]}%: {entry["why"]}')
                lines += [f'        {text}' for text in (cause, entry['solution'] and f'solution: {entry["solution"]}')
                          if text]
        text = '\n'.join(lines)
        if text != self.context.toPlainText():
            self.context.setPlainText(text)

    def show_steps(self):
        used = self.incident.get('checklist') if self.incident else None
        fitting = choose_checklists(self.incident, load(conf.configdir)) if self.incident else []
        names = [f'{entry["name"]} (version {entry["version"]})' for entry in fitting]
        if names != [self.checklist.itemText(number) for number in range(self.checklist.count())]:
            self.checklist.clear()
            for name, entry in zip(names, fitting):
                self.checklist.addItem(name, entry)
        self.use.setEnabled(bool(fitting))
        self.checklist_note.setText(f'Used: {used["name"]}, version {used["version"]}. Checking a step executes nothing.'
                                    if used else 'No checklist is used.' if fitting else
                                    'No checklist fits. Systems... in the menu has them.')
        if self.steps.state() == self.steps.State.EditingState:
            return
        steps = used['steps'] if used else []
        self.steps.blockSignals(True)
        self.steps.setRowCount(len(steps))
        for row, step in enumerate(steps):
            for column, text in enumerate(('', step['text'], 'yes' if step['required'] else 'no', step['evidence'],
                                           step['by'])):
                item = QTableWidgetItem(text)
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                if column == 0:
                    flags |= Qt.ItemFlag.ItemIsUserCheckable
                    item.setCheckState(Qt.CheckState.Checked if step['done'] else Qt.CheckState.Unchecked)
                elif column == 3:
                    flags |= Qt.ItemFlag.ItemIsEditable
                item.setFlags(flags)
                self.steps.setItem(row, column, item)
        self.steps.blockSignals(False)

    def show_review(self):
        review = (self.incident or {}).get('review') or {}
        for key, field in self.texts.items():
            field.setPlainText(review.get(key, ''))
        self.confirmed.setChecked(review.get('confirmed') is True)
        self.actions.load(review.get('actions', ()))
        self.review_note.setText(f'Version {review["version"]} by {review["author"]}' if review else 'Not written yet.')

    # --- doing

    def run(self, method, *arguments):
        """
        tell what is not possible, returns True if it worked
        """
        try:
            method(*arguments)
        except IncidentError as error:
            QMessageBox.warning(self.window, 'Incidents', str(error))
            return False
        finally:
            self.refresh()
        return True

    def toggle_working(self):
        self.run(lambda: self.incidents.change(self.identifier, working=not self.incident.get('working')))

    def store_stage(self):
        self.run(self.incidents.set_stage, self.identifier, self.stage.currentData())

    def show_relations(self):
        """
        what the monitors say about their hosts - only accepted relations hold a notice back
        """
        relations = get_relations(conf.configdir)
        dialog = QDialog(self.window)
        dialog.setWindowTitle('Relations from the monitors')
        dialog.resize(900, 500)
        layout = QVBoxLayout(dialog)
        state = QLabel()
        state.setWordWrap(True)
        state.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(state)
        table = make_table('Relations', ('Accepted', 'Monitor', 'Parent', 'Child', 'Source', 'Read'), 3)
        table.setSelectionMode(table.SelectionMode.ExtendedSelection)
        layout.addWidget(table)
        buttons = QHBoxLayout()
        shown = []

        def fill():
            shown[:] = relations.all()
            DialogAutomationRuns.fill(table, [(
                'circle - not used' if entry['circle'] else 'yes' if entry['accepted'] else 'no', entry['monitor'],
                entry['parent'], entry['child'], entry['source'], format_time(entry['read']) if entry['read'] else '')
                for entry in shown])
            lines = [relations.problem] if relations.problem else []
            for monitor, reading in sorted(relations.readings().items()):
                lines.append(f'{monitor}: ' + (f'read {format_time(reading["read"])}' if reading['read'] else
                                               'never read') + (f', last try failed: {reading["error"]}'
                                                                if reading['error'] else ''))
            state.setText('\n'.join(lines) or (
                'Nothing read yet. Switch on "Read parents and dependencies from the monitors" in the settings.'
                if conf.monitor_relations_enabled is not True else 'Nothing read yet, the monitors are asked once an hour.'))

        def mark(accepted):
            for row in sorted({index.row() for index in table.selectedIndexes()}):
                entry = shown[row]
                if not entry['circle']:
                    relations.accept(entry['monitor'], entry['parent'], entry['child'], accepted)
            fill()

        self.create_button('Accept', lambda: mark(True), buttons)
        self.create_button('Refuse', lambda: mark(False), buttons)
        buttons.addStretch(1)
        self.create_button('Close', dialog.accept, buttons)
        layout.addLayout(buttons)
        fill()
        dialog.exec()

    def toggle_closed(self):
        closed = self.incident['state'] == 'closed'
        active = any(member['ended'] is None for member in self.incident['members'])
        if not closed and active and QMessageBox.question(
                self.window, 'Incidents', 'Some alerts are still open in the monitor, which is not told about this. '
                                          'Close the incident nevertheless?') != QMessageBox.StandardButton.Yes:
            return
        self.run(self.incidents.close, self.identifier, not closed)

    def merge_chosen(self):
        self.run(self.incidents.merge, self.get_chosen())

    def get_members(self):
        return [self.incident['members'][row]
                for row in sorted({index.row() for index in self.members.selectedIndexes()})]

    def split_chosen(self):
        self.run(self.incidents.split, self.identifier, [member['id'] for member in self.get_members()])

    def tell_anyway(self):
        for member in self.get_members():
            self.incidents.overrule(member['monitor'], member['host'], member['service'])
        self.refresh()

    def use_checklist(self):
        self.run(attach_checklist, self.incidents, self.identifier, self.checklist.currentData())

    @Slot(QTableWidgetItem)
    def store_step(self, item):
        row = item.row()
        self.run(mark_step, self.incidents, self.identifier, row,
                 self.steps.item(row, 0).checkState() == Qt.CheckState.Checked, self.steps.item(row, 3).text(),
                 getuser())

    def store_review(self):
        review = {**{key: field.toPlainText() for key, field in self.texts.items()},
                  'confirmed': self.confirmed.isChecked(), 'actions': self.actions.get()}
        if self.run(save_review, self.incidents, self.identifier, review, getuser()):
            self.show_review()

    def ask_export(self):
        incident = self.incident
        self.reader.ask(incident['id'], lambda history: make_review(
            incident, history if conf.history_enabled is True else None))

    @Slot(object, object)
    def export(self, identifier, report):
        if isinstance(report, Exception):
            QMessageBox.warning(self.window, 'Incidents', f'The history is not available: {report}')
        elif identifier == self.identifier:
            export_report(self.window, report)

    @Slot()
    def draft(self):
        self.text.setPlainText(draft_message(self.incident, self.audience.currentText(), **{
            key: field.text() for key, field in self.fields.items()}) if self.incident else '')

    @Slot()
    def check_message(self):
        problem = find_message_problem(self.incident, self.text.toPlainText()) if self.incident else ' '
        self.message_note.setText(problem or 'Read it again before you approve it.')
        self.copy.setEnabled(not problem)
        self.send.setEnabled(not problem)
        self.send.setVisible(bool(get_telegram_targets(conf)))

    def approve(self, channel):
        text, chats = self.text.toPlainText(), get_telegram_targets(conf)
        if channel == TELEGRAM and QMessageBox.question(
                self.window, 'Incidents', f'Send this message to {len(chats)} Telegram chat'
                                          f'{"s" if len(chats) != 1 else ""}?\n\n{text}') != \
                QMessageBox.StandardButton.Yes:
            return
        if not self.run(add_message, self.incidents, self.identifier, self.audience.currentText(), text, channel,
                        getuser()):
            return
        if channel == COPIED:
            app.clipboard().setText(text)
            self.message_note.setText('Copied.')
            return
        for chat in chats:
            number = len(self.incident['messages'])
            get_deliveries(conf.configdir).add('telegram', chat, [{
                'id': f'{self.identifier}-{number}', 'summary': f'message: {self.incident["name"]}', 'urgent': True,
                'payload': {'text': text}}])
        self.message_note.setText('The message is on its way, see "Sent notifications...".')
