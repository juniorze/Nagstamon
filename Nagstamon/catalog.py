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
Catalog of the systems the user takes care of: which alerts of which monitors belong to them, how important they are,
what they depend on and whom to call

It is stored in <configdir>/catalog.json and only known to this Nagstamon. An alert which fits to several systems
belongs to none of them, because a wrong one would be worse. Environments never get mixed.

Customers are optional: a system may belong to one, and a customer may claim whole monitors. Their id stays when the
name changes. An alert whose customer is not clear belongs to no customer - it is "not mapped", never a wrong one.
Customers only sort and count, they do not keep anybody from seeing anything.

No GUI imports here: this module must stay importable without Qt.
"""

from datetime import date, datetime
import json
from pathlib import Path
import re
import threading

from Nagstamon.health import write_file

CATALOG_FILE = 'catalog.json'
SCHEMA = 1
CRITICALITIES = ('high', 'medium', 'low')
PATTERNS = ('monitor', 'host', 'service')
MAX_SYSTEMS, MAX_CHANGES, MAX_TEXT = 1000, 500, 300
MAX_CUSTOMERS = 1000
TIME_FORMAT = '%Y-%m-%d %H:%M'
# a system with one of these does not work
DOWN_STATES = ('DOWN', 'UNREACHABLE', 'DISASTER', 'CRITICAL', 'HIGH')


class CatalogError(Exception):
    """
    the text is meant for the user
    """


# --- checking

def get_text(entry, key, where, needed=False):
    value = entry.get(key, '')
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise CatalogError(f'{where}: "{key}" has to be a text of up to {MAX_TEXT} characters.')
    value = ' '.join(value.split())
    if needed and not value:
        raise CatalogError(f'{where}: "{key}" is missing.')
    return value


def get_list(entry, key, where, kind=str):
    value = entry.get(key, [])
    if not isinstance(value, list) or not all(isinstance(part, kind) for part in value):
        raise CatalogError(f'{where}: "{key}" has to be a list.')
    return value


def get_names(entry, key, where):
    return list(dict.fromkeys(' '.join(part.split()) for part in get_list(entry, key, where) if part.strip()))


def check_system(entry):
    if not isinstance(entry, dict):
        raise CatalogError('Every system has to be an object.')
    name = get_text(entry, 'name', 'A system', True)
    where = f'System "{name}"'
    system = {'id': get_text(entry, 'id', where, True), 'name': name,
              'environment': get_text(entry, 'environment', where) or 'production',
              'criticality': entry.get('criticality', 'medium'),
              'aliases': get_names(entry, 'aliases', where), 'owners': get_names(entry, 'owners', where),
              'process': get_text(entry, 'process', where), 'customer': get_text(entry, 'customer', where)}
    if system['criticality'] not in CRITICALITIES:
        raise CatalogError(f'{where}: the criticality has to be one of {", ".join(CRITICALITIES)}.')
    tags = {}
    for tag in get_names(entry, 'tags', where):
        tags.setdefault(tag.lower(), tag)
    system['tags'] = list(tags.values())
    system['match'] = []
    for rule in get_list(entry, 'match', where, dict):
        rule = {key: rule.get(key, '') for key in PATTERNS}
        if not all(isinstance(value, str) for value in rule.values()):
            raise CatalogError(f'{where}: an expression has to be a text.')
        if not any(rule.values()):
            raise CatalogError(f'{where}: an empty rule would fit to everything.')
        for key, value in rule.items():
            try:
                re.compile(value)
            except re.error as error:
                raise CatalogError(f'{where}: the expression for the {key} can not be used: {error}.') from error
        system['match'].append(rule)
    system['depends_on'] = []
    for relation in get_list(entry, 'depends_on', where, dict):
        target = get_text(relation, 'system', where, True)
        if target != system['id']:
            system['depends_on'].append({'system': target, 'verified': relation.get('verified') is True})
    system['contacts'] = []
    for contact in get_list(entry, 'contacts', where, dict):
        contact = {'name': get_text(contact, 'name', where, True), 'channel': get_text(contact, 'channel', where, True),
                   'until': get_text(contact, 'until', where)}
        try:
            contact['until'] = contact['until'] and date.fromisoformat(contact['until']).isoformat()
        except ValueError as error:
            raise CatalogError(f'{where}: "until" of {contact["name"]} has to look like 2026-12-31.') from error
        system['contacts'].append(contact)
    return system


def check_change(entry):
    if not isinstance(entry, dict):
        raise CatalogError('Every change has to be an object.')
    number = get_text(entry, 'number', 'A change', True)
    where = f'Change "{number}"'
    change = {'number': number, 'note': get_text(entry, 'note', where), 'systems': get_names(entry, 'systems', where)}
    if not change['systems']:
        raise CatalogError(f'{where}: tell at least one system.')
    for key in ('start', 'end'):
        try:
            change[key] = datetime.strptime(get_text(entry, key, where), TIME_FORMAT).strftime(TIME_FORMAT)
        except ValueError as error:
            raise CatalogError(f'{where}: "{key}" has to look like 2026-12-31 08:00.') from error
    if change['end'] <= change['start']:
        raise CatalogError(f'{where}: it has to end after it begins.')
    return change


def check_checklist(entry):
    if not isinstance(entry, dict):
        raise CatalogError('Every checklist has to be an object.')
    name = get_text(entry, 'name', 'A checklist', True)
    where = f'Checklist "{name}"'
    version = entry.get('version', 1)
    if type(version) is not int or version < 1:
        raise CatalogError(f'{where}: the version has to be a number.')
    steps = [{'text': get_text(step, 'text', where, True), 'required': step.get('required') is True}
             for step in get_list(entry, 'steps', where, dict)]
    if not steps:
        raise CatalogError(f'{where}: there are no steps.')
    return {'name': name, 'version': version, 'systems': get_names(entry, 'systems', where),
            'tags': get_names(entry, 'tags', where), 'steps': steps}


def check_customer(entry):
    if not isinstance(entry, dict):
        raise CatalogError('Every customer has to be an object.')
    name = get_text(entry, 'name', 'A customer', True)
    where = f'Customer "{name}"'
    return {'id': get_text(entry, 'id', where, True), 'name': name, 'aliases': get_names(entry, 'aliases', where),
            'monitors': get_names(entry, 'monitors', where)}


def check_customers(entries):
    """
    nothing which could put an alert to the wrong customer
    """
    if not isinstance(entries, list) or len(entries) > MAX_CUSTOMERS:
        raise CatalogError(f'Only {MAX_CUSTOMERS} customers are possible.')
    customers, identifiers, names = [check_customer(entry) for entry in entries], set(), set()
    for customer in customers:
        if customer['id'] in identifiers:
            raise CatalogError(f'The customer id "{customer["id"]}" is used twice.')
        identifiers.add(customer['id'])
        for name in {name.lower() for name in (customer['name'], *customer['aliases'])}:
            if name in names:
                raise CatalogError(f'"{name}" is the name of two customers.')
            names.add(name)
    return customers


def check(data):
    """
    the same data in its complete form - nothing is taken over if a part of it is wrong
    """
    if not isinstance(data, dict) or not isinstance(data.get('systems'), list):
        raise CatalogError('This is no catalog of systems.')
    if data.get('schema') != SCHEMA:
        raise CatalogError('The catalog was made by a newer version.' if type(data.get('schema')) is int and
                           data['schema'] > SCHEMA else 'This is no catalog of systems.')
    changes = data.get('changes', [])
    if not isinstance(changes, list) or len(changes) > MAX_CHANGES or len(data['systems']) > MAX_SYSTEMS:
        raise CatalogError(f'Only {MAX_SYSTEMS} systems and {MAX_CHANGES} changes are possible.')
    checklists = data.get('checklists', [])
    if not isinstance(checklists, list) or len(checklists) > MAX_CHANGES:
        raise CatalogError(f'Only {MAX_CHANGES} checklists are possible.')
    customers = check_customers(data.get('customers', []))
    known = {customer['id'] for customer in customers}
    systems, identifiers, names = [check_system(entry) for entry in data['systems']], set(), {}
    for system in systems:
        if system['id'] in identifiers:
            raise CatalogError(f'The id "{system["id"]}" is used twice.')
        identifiers.add(system['id'])
        if system['customer'] and system['customer'] not in known:
            raise CatalogError(f'System "{system["name"]}": the customer "{system["customer"]}" is not known.')
        for name in {name.lower(): name for name in (system['name'], *system['aliases'])}.values():
            # the same name may be used by different customers
            key = system['customer'], system['environment'].lower(), name.lower()
            if key in names:
                raise CatalogError(f'"{name}" is the name of two systems in {system["environment"]}.')
            names[key] = system['id']
    return {'schema': SCHEMA, 'systems': systems, 'changes': [check_change(entry) for entry in changes],
            'checklists': [check_checklist(entry) for entry in checklists], 'customers': customers}


# --- using

def describe(system):
    return f'{system["name"]} ({system["environment"]})'


def make_tags(system, groups, native=()):
    """
    the prefix tells where a tag comes from, so the same names of different origins stay apart
    """
    tags = {f'group:{name.strip()}' for name in str(groups or '').split(',') if name.strip()}
    return tuple(sorted(tags | set(native) | {f'local:{tag}' for tag in (system['tags'] if system else ())}))


class Catalog:

    def __init__(self, data=None, problem=''):
        data = data or {'systems': [], 'changes': [], 'checklists': []}
        self.systems, self.changes, self.problem = tuple(data['systems']), tuple(data['changes']), problem
        self.checklists = tuple(data['checklists'])
        self.customers = tuple(data.get('customers', ()))
        self.customer_by_id = {customer['id']: customer for customer in self.customers}
        self.by_monitor = {}
        for customer in self.customers:
            for monitor in customer['monitors']:
                self.by_monitor.setdefault(monitor.lower(), []).append(customer)
        self.by_id = {system['id']: system for system in self.systems}
        self.rules = [(system, [[re.compile(rule[key]) if rule[key] else None for key in PATTERNS]
                                for rule in system['match']]) for system in self.systems]
        self.found = {}

    def find(self, monitor, host, service):
        """
        (system, problem) - no system if none or more than one fits
        """
        alert = monitor, host, service
        if alert not in self.found:
            fitting = [system for system, rules in self.rules
                       if any(all(pattern is None or pattern.search(value) for pattern, value in zip(rule, alert))
                              for rule in rules)]
            if len(self.found) > 20000:
                self.found = {}
            self.found[alert] = (
                (fitting[0], '') if len(fitting) == 1 else
                (None, 'Fits to several systems: ' + ', '.join(map(describe, fitting)) if fitting else ''))
        return self.found[alert]

    def customer(self, monitor, host, service):
        """
        (customer, problem) - no customer if none or it is not clear, problem tells why it is not clear
        """
        system, problem = self.find(monitor, host, service)
        if problem:
            return None, problem
        by_monitor = self.by_monitor.get(monitor.lower(), [])
        if len(by_monitor) > 1:
            return None, 'The monitor belongs to several customers: ' + ', '.join(
                customer['name'] for customer in by_monitor)
        by_system = self.customer_by_id.get(system['customer']) if system and system['customer'] else None
        if by_system and by_monitor and by_monitor[0] is not by_system:
            return None, f'The system belongs to {by_system["name"]}, the monitor to {by_monitor[0]["name"]}.'
        return by_system or (by_monitor[0] if by_monitor else None), ''

    def follow(self, identifier, neighbours):
        """
        {system: way to it}, the shortest way counts
        """
        ways, waiting = {identifier: (identifier,)}, [identifier]
        while waiting:
            current = waiting.pop(0)
            for other in neighbours(current):
                if other in self.by_id and other not in ways:
                    ways[other] = (*ways[current], other)
                    waiting.append(other)
        del ways[identifier]
        return ways

    def causes(self, identifier, verified=True):
        """
        everything the system depends on
        """
        return self.follow(identifier, lambda current: [
            relation['system'] for relation in self.by_id.get(current, {}).get('depends_on', ())
            if relation['verified'] or not verified])

    def affected(self, identifier, verified=True):
        """
        everything which depends on the system
        """
        ways = self.follow(identifier, lambda current: [
            system['id'] for system in self.systems for relation in system['depends_on']
            if relation['system'] == current and (relation['verified'] or not verified)])
        return {other: tuple(reversed(way)) for other, way in ways.items()}

    def missing(self):
        """
        dependencies on systems which are not in the catalog
        """
        return [(system['name'], relation['system']) for system in self.systems for relation in system['depends_on']
                if relation['system'] not in self.by_id]

    def processes(self, alerts, healthy, monitors):
        """
        estimate what the alerts mean for the processes - alerts are (monitor, host, service, status)

        impacted: an own system does not work, degraded: an own one has another problem or one it depends on does not
        work, unknown: nothing is wrong, but not all monitors can be asked
        """
        direct = {}
        for monitor, host, service, status in alerts:
            system, _ = self.find(monitor, host, service)
            if system:
                direct.setdefault(system['id'], []).append((status, monitor, host, service))
        found = {}
        for system in self.systems:
            if not system['process']:
                continue
            entry = found.setdefault(system['process'], {'process': system['process'], 'criticality': 'low',
                                                         'state': 'no known problem', 'evidence': []})
            entry['criticality'] = min(entry['criticality'], system['criticality'], key=CRITICALITIES.index)
            states = []
            for status, monitor, host, service in direct.get(system['id'], ()):
                down = status in DOWN_STATES
                states.append('impacted' if down else 'degraded')
                entry['evidence'].append(f'{describe(system)}: {status} {host} {service}'.rstrip() + f' ({monitor})')
            for cause, way in self.causes(system['id']).items():
                if any(status in DOWN_STATES for status, *_ in direct.get(cause, ())):
                    states.append('degraded')
                    entry['evidence'].append(f'{describe(system)} depends on {describe(self.by_id[cause])}, '
                                             'which does not work')
            for state in ('impacted', 'degraded'):
                if state in states and entry['state'] != 'impacted':
                    entry['state'] = state
                    break
        for entry in found.values():
            if entry['state'] == 'no known problem' and not set(monitors) <= set(healthy):
                entry['state'] = 'unknown'
                entry['evidence'].append('Not all monitors could be asked.')
        return sorted(found.values(), key=lambda entry: (
            ('impacted', 'degraded', 'unknown', 'no known problem').index(entry['state']),
            CRITICALITIES.index(entry['criticality']), entry['process']))

    def contacts(self, identifier, today):
        contacts = self.by_id[identifier]['contacts']
        return [f'{contact["name"]}: ' + (f'expired at {contact["until"]}'
                                          if contact['until'] and contact['until'] < today.isoformat()
                                          else contact['channel']) for contact in contacts] or ['No contact is known.']

    def data(self):
        return {'schema': SCHEMA, 'systems': list(self.systems), 'changes': list(self.changes),
                'checklists': list(self.checklists), 'customers': list(self.customers)}

    def export(self):
        """
        for others, so without people
        """
        return {**self.data(), 'systems': [{**system, 'contacts': [], 'owners': []} for system in self.systems]}


# --- file

_catalogs, _lock = {}, threading.Lock()


def read(path):
    """
    catalog out of a file, for imports too
    """
    try:
        if Path(path).stat().st_size > 10 * 1024 * 1024:
            raise CatalogError('The file is too large.')
        return Catalog(check(json.loads(Path(path).read_text(encoding='utf-8-sig'))))
    except ValueError as error:
        raise CatalogError(f'The file can not be read: {error}') from error
    except OSError as error:
        raise CatalogError(f'The file can not be opened: {error}') from error


def load(config_dir):
    """
    the same catalog for all until it gets saved, an empty one which tells its problem if the file is broken
    """
    path = Path(config_dir) / CATALOG_FILE
    try:
        state = path.stat()
        stamp = state.st_mtime_ns, state.st_size
    except OSError:
        stamp = None
    with _lock:
        known = _catalogs.get(path)
        if known is None or known[0] != stamp:
            try:
                catalog = read(path) if stamp else Catalog()
            except CatalogError as error:
                catalog = Catalog(problem=str(error))
            known = _catalogs[path] = stamp, catalog
        return known[1]


def save(config_dir, data):
    data = check(data)
    if load(config_dir).problem:
        raise CatalogError(f'{CATALOG_FILE} in the configuration folder is broken. Repair or remove it first.')
    path = Path(config_dir) / CATALOG_FILE
    try:
        write_file(path, data)
    except OSError as error:
        raise CatalogError(f'The catalog could not be stored: {error}') from error
    # the file might look the same: two changes within one tick of the clock may have the same size
    with _lock:
        _catalogs.pop(path, None)
