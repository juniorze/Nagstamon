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
from pathlib import Path
import re

from Nagstamon.catalog import Catalog, CatalogError, check, CRITICALITIES, describe, load, read, save, SCHEMA
from Nagstamon.config import conf
from Nagstamon.health import write_file
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QComboBox,
                              QFileDialog,
                              QFormLayout,
                              QHBoxLayout,
                              QLabel,
                              QLineEdit,
                              QListWidget,
                              QMessageBox,
                              QPlainTextEdit,
                              QPushButton,
                              QScrollArea,
                              QTabWidget,
                              QVBoxLayout,
                              QWidget,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.edit_table import EditTable
from Nagstamon.servers import servers

MAX_SHOWN = 200
NEW = {'id': '', 'name': '', 'environment': 'production', 'criticality': 'medium', 'aliases': [], 'owners': [],
       'process': '', 'tags': [], 'match': [], 'depends_on': [], 'contacts': []}
LISTS = ('aliases', 'owners', 'tags')


def split(text):
    return [part.strip() for part in text.split(',') if part.strip()]


def get_open_alerts():
    """
    what the monitors told last, filters do not matter here
    """
    alerts = []
    for server in list(servers.values()):
        for host in list(server.hosts.values()):
            if host.status != 'UP':
                alerts.append((server.name, host.name, '', host.status))
            alerts.extend((server.name, host.name, service.get_service_name(), service.status)
                          for service in list(host.services.values()) if service.status != 'OK')
    return alerts


class DialogSystems(Dialog):
    """
    catalog of systems with their checklists and changes
    """
    # the catalog has been stored
    changed = Signal()

    def __init__(self):
        Dialog.__init__(self, 'dialog_systems')
        # what is edited, and the row of the system in the form
        self.data, self.row = None, -1
        self.checklist = -1
        self.tabs = QTabWidget()
        self.window.layout().insertWidget(0, self.tabs, 1)
        self.tabs.addTab(self.create_systems(), 'Systems')
        self.tabs.addTab(self.create_changes(), 'Changes')
        self.tabs.addTab(self.create_checklists(), 'Checklists')
        self.check_text = QPlainTextEdit()
        self.check_text.setReadOnly(True)
        self.check_text.setAccessibleName('What does not fit')
        self.tabs.addTab(self.check_text, 'Check')
        self.tabs.currentChanged.connect(self.show_check)
        files = QHBoxLayout()
        for text, method, tip in (
                ('Import...', self.import_file, 'Replace everything here by a JSON file, nothing is stored before OK'),
                ('Export...', self.export_file, 'Write everything to a JSON file, but without owners and contacts')):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setAutoDefault(False)
            button.clicked.connect(method)
            files.addWidget(button)
        files.addStretch(1)
        self.window.layout().insertLayout(1, files)

    # --- building

    @staticmethod
    def create_list(name, add, remove, choose):
        box = QVBoxLayout()
        listing = QListWidget()
        listing.setAccessibleName(name)
        listing.currentRowChanged.connect(choose)
        box.addWidget(listing)
        buttons = QHBoxLayout()
        for text, method in (('New', add), ('Delete', remove)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, run=method: run())
            buttons.addWidget(button)
        box.addLayout(buttons)
        return box, listing

    def create_systems(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        box, self.systems = self.create_list('Systems', self.add_system, self.remove_system, self.choose_system)
        layout.addLayout(box, 1)
        self.form = QWidget()
        form = QFormLayout(self.form)
        self.name, self.environment, self.process = QLineEdit(), QLineEdit(), QLineEdit()
        self.lists = {key: QLineEdit() for key in LISTS}
        self.criticality = QComboBox()
        self.criticality.addItems(CRITICALITIES)
        self.name.editingFinished.connect(self.store_system)
        self.environment.editingFinished.connect(self.store_system)
        form.addRow('Name:', self.name)
        form.addRow('Environment:', self.environment)
        form.addRow('Criticality:', self.criticality)
        for key, text in (('aliases', 'Other names:'), ('owners', 'Owners:'), ('tags', 'Tags:')):
            self.lists[key].setPlaceholderText('separated by commas')
            form.addRow(text, self.lists[key])
        self.process.setPlaceholderText('business process which needs it')
        form.addRow('Process:', self.process)
        self.match = EditTable('Alerts', (('monitor', 'Monitor'), ('host', 'Host'), ('service', 'Service')))
        self.match.setToolTip('Regular expressions. An alert belongs to the system if one line fits, empty fields fit '
                              'to everything.')
        form.addRow('Alerts:', self.match)
        self.depends = EditTable('Depends on', (('system', 'System'), ('verified', 'Verified')), ('verified',))
        self.depends.setToolTip('Name or id of systems it needs. Only verified ones are used for notifications and '
                                'processes.')
        form.addRow('Depends on:', self.depends)
        self.contacts = EditTable('Contacts', (('name', 'Name'), ('channel', 'Phone or channel'), ('until', 'Valid until')))
        self.contacts.setToolTip('Keep it short: these are personal data. They are never exported.')
        form.addRow('Contacts:', self.contacts)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        layout.addWidget(scroll, 3)
        return tab

    def create_changes(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        note = QLabel('Changes are shown in incidents which began during them or up to 2 hours later. They never cause '
                      'a downtime. Times look like 2026-12-31 08:00, systems are separated by commas.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.changes = EditTable('Changes', (('number', 'Number'), ('start', 'Begin'), ('end', 'End'),
                                             ('systems', 'Systems'), ('note', 'Note')))
        layout.addWidget(self.changes)
        return tab

    def create_checklists(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        box, self.checklists = self.create_list('Checklists', self.add_checklist, self.remove_checklist,
                                                self.choose_checklist)
        layout.addLayout(box, 1)
        self.checklist_form = QWidget()
        form = QFormLayout(self.checklist_form)
        self.checklist_name, self.checklist_systems, self.checklist_tags = QLineEdit(), QLineEdit(), QLineEdit()
        self.checklist_name.editingFinished.connect(self.store_checklist)
        for field in (self.checklist_systems, self.checklist_tags):
            field.setPlaceholderText('separated by commas, both empty: for every incident')
        self.steps = EditTable('Steps', (('text', 'Step'), ('required', 'Required')), ('required',))
        form.addRow('Name:', self.checklist_name)
        form.addRow('For systems:', self.checklist_systems)
        form.addRow('For tags:', self.checklist_tags)
        form.addRow('Steps:', self.steps)
        layout.addWidget(self.checklist_form, 3)
        return tab

    # --- names instead of ids

    def to_id(self, name, environment=''):
        found = [system['id'] for system in self.data['systems'] if name == system['id']] or \
                [system['id'] for system in self.data['systems'] if name.lower() in
                 (system['name'].lower(), *map(str.lower, system['aliases'])) and
                 (not environment or environment == system['environment'])]
        return found[0] if len(found) == 1 else name

    def to_name(self, identifier):
        """
        the id if the name would not be clear
        """
        system = next((system for system in self.data['systems'] if system['id'] == identifier), None)
        return system['name'] if system and self.to_id(system['name']) == identifier else identifier

    # --- systems

    def add_system(self):
        self.store_system()
        self.data['systems'].append(deepcopy(NEW))
        self.systems.addItem('New system')
        self.systems.setCurrentRow(self.systems.count() - 1)
        self.name.setFocus()

    def remove_system(self):
        row, self.row = self.systems.currentRow(), -1
        if row >= 0:
            del self.data['systems'][row]
            self.systems.takeItem(row)
            self.choose_system(self.systems.currentRow())

    @Slot(int)
    def choose_system(self, row):
        self.store_system()
        self.row = -1
        self.form.setEnabled(row >= 0)
        system = self.data['systems'][row] if 0 <= row < len(self.data['systems']) else NEW
        self.name.setText(system['name'])
        self.environment.setText(system['environment'])
        self.criticality.setCurrentText(system['criticality'])
        self.process.setText(system['process'])
        for key, field in self.lists.items():
            field.setText(', '.join(system[key]))
        self.match.load(system['match'])
        self.depends.load({**entry, 'system': self.to_name(entry['system'])} for entry in system['depends_on'])
        self.contacts.load(system['contacts'])
        self.row = row

    @Slot()
    def store_system(self):
        """
        take the form over into the data
        """
        if not 0 <= self.row < len(self.data['systems']):
            return
        system = self.data['systems'][self.row]
        system.update(name=self.name.text().strip(), environment=self.environment.text().strip() or 'production',
                      criticality=self.criticality.currentText(), process=self.process.text().strip(),
                      match=self.match.get(), contacts=self.contacts.get(),
                      **{key: split(field.text()) for key, field in self.lists.items()})
        system['depends_on'] = [{**entry, 'system': self.to_id(entry['system'], system['environment'])}
                                for entry in self.depends.get()]
        if not system['id'] and system['name']:
            # it stays the same if the name changes
            base = re.sub(r'\W+', '-', f'{system["name"]} {system["environment"]}'.lower()).strip('-')
            used, number, identifier = {other['id'] for other in self.data['systems']}, 1, base
            while identifier in used:
                number += 1
                identifier = f'{base}-{number}'
            system['id'] = identifier
        self.systems.item(self.row).setText(describe(system) if system['name'] else 'New system')

    # --- checklists

    def add_checklist(self):
        self.store_checklist()
        self.data['checklists'].append({'name': '', 'version': 1, 'systems': [], 'tags': [], 'steps': []})
        self.checklists.addItem('New checklist')
        self.checklists.setCurrentRow(self.checklists.count() - 1)
        self.checklist_name.setFocus()

    def remove_checklist(self):
        row, self.checklist = self.checklists.currentRow(), -1
        if row >= 0:
            del self.data['checklists'][row]
            self.checklists.takeItem(row)
            self.choose_checklist(self.checklists.currentRow())

    @Slot(int)
    def choose_checklist(self, row):
        self.store_checklist()
        self.checklist = -1
        self.checklist_form.setEnabled(row >= 0)
        entry = self.data['checklists'][row] if 0 <= row < len(self.data['checklists']) else \
            {'name': '', 'systems': [], 'tags': [], 'steps': []}
        self.checklist_name.setText(entry['name'])
        self.checklist_systems.setText(', '.join(map(self.to_name, entry['systems'])))
        self.checklist_tags.setText(', '.join(entry['tags']))
        self.steps.load(entry['steps'])
        self.checklist = row

    @Slot()
    def store_checklist(self):
        if not 0 <= self.checklist < len(self.data['checklists']):
            return
        entry = self.data['checklists'][self.checklist]
        entry.update(name=self.checklist_name.text().strip(), tags=split(self.checklist_tags.text()),
                     systems=[self.to_id(name) for name in split(self.checklist_systems.text())], steps=self.steps.get())
        self.checklists.item(self.checklist).setText(entry['name'] or 'New checklist')

    # --- everything

    def show_data(self, data):
        self.row = self.checklist = -1
        self.data = deepcopy(data)
        for listing, entries, choose in (
                (self.systems, map(describe, self.data['systems']), self.choose_system),
                (self.checklists, (entry['name'] for entry in self.data['checklists']), self.choose_checklist)):
            listing.blockSignals(True)
            listing.clear()
            listing.addItems(list(entries))
            listing.setCurrentRow(0)
            listing.blockSignals(False)
            choose(listing.currentRow())
        self.changes.load({**entry, 'systems': ', '.join(map(self.to_name, entry['systems']))}
                          for entry in self.data['changes'])
        self.show_check()

    @Slot()
    def show_all(self):
        catalog = load(conf.configdir)
        self.tabs.setCurrentIndex(0)
        self.show_data(catalog.data())
        self.show()
        if catalog.problem:
            QMessageBox.warning(self.window, 'Systems', f'The catalog can not be used: {catalog.problem}')

    def collect(self):
        """
        the complete data, raises an error if something is wrong
        """
        self.store_system()
        self.store_checklist()
        self.data['changes'] = [{**entry, 'systems': [self.to_id(name) for name in split(entry['systems'])]}
                                for entry in self.changes.get()]
        before = {entry['name']: entry for entry in load(conf.configdir).checklists}
        for entry in self.data['checklists']:
            old = before.get(entry['name'])
            if old:
                entry['version'] = old['version'] + (
                    {**old, 'version': 0} != {**check({'schema': SCHEMA, 'systems': [], 'checklists': [entry]})
                                              ['checklists'][0], 'version': 0})
        return check({**self.data, 'schema': SCHEMA})

    @Slot()
    def show_check(self):
        """
        alerts which belong to no or to several systems, missing systems and how the processes are
        """
        if self.tabs.currentWidget() is not self.check_text or self.data is None:
            return
        try:
            catalog = Catalog(self.collect())
        except CatalogError as error:
            self.check_text.setPlainText(str(error))
            return
        unknown, conflicts = [], []
        alerts = get_open_alerts()
        for monitor, host, service, _ in alerts:
            system, problem = catalog.find(monitor, host, service)
            if system is None:
                name = f'{monitor}: {host} {service}'.rstrip()
                (conflicts if problem else unknown).append(f'{name} - {problem}' if problem else name)
        lines = []
        for title, entries in (
                (f'Open alerts of several systems, so they belong to none ({len(conflicts)})', conflicts),
                ('Dependencies on systems which do not exist', [f'{name}: {other}' for name, other in catalog.missing()]),
                (f'Open alerts without a system ({len(unknown)} of {len(alerts)})', unknown)):
            lines += [title] + [f'    {entry}' for entry in entries[:MAX_SHOWN] or ['none']] + \
                     ([f'    and {len(entries) - MAX_SHOWN} more'] if len(entries) > MAX_SHOWN else []) + ['']
        lines.append('Processes, estimated out of the open alerts')
        healthy = {server.name for server in servers.values() if server.source_state == 'OK'}
        enabled = {server.name for server in servers.values() if server.enabled}
        for entry in catalog.processes(alerts, healthy, enabled):
            lines.append(f'    {entry["process"]} ({entry["criticality"]}): {entry["state"]}')
            lines.extend(f'        {text}' for text in entry['evidence'][:10])
        self.check_text.setPlainText('\n'.join(lines))

    @Slot()
    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self.window, 'Import systems', '', 'JSON (*.json)')
        if path:
            try:
                self.show_data(read(path).data())
            except CatalogError as error:
                QMessageBox.warning(self.window, 'Systems', f'Nothing was imported. {error}')

    @Slot()
    def export_file(self):
        try:
            data = Catalog(self.collect()).export()
        except CatalogError as error:
            QMessageBox.warning(self.window, 'Systems', str(error))
            return
        path, _ = QFileDialog.getSaveFileName(self.window, 'Export systems', 'systems.json', 'JSON (*.json)')
        if path:
            try:
                write_file(Path(path), data)
            except OSError as error:
                QMessageBox.warning(self.window, 'Systems', f'The file could not be written: {error}')

    @Slot()
    def ok(self):
        try:
            save(conf.configdir, self.collect())
        except CatalogError as error:
            QMessageBox.warning(self.window, 'Systems', str(error))
            return
        self.changed.emit()
        super().ok()
