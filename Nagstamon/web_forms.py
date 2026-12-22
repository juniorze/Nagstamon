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
Forms of DashManage for what is kept in the files of the fork: triage rules, systems, people on call, runbooks and
incidents

A form is a list of fields. Whatever comes back is checked by the same functions the windows use before anything is
stored, so a wrong value changes nothing. No GUI imports here.
"""

from copy import deepcopy
from datetime import date
from getpass import getuser
import re

from Nagstamon import triage
from Nagstamon.catalog import CatalogError, check, CRITICALITIES, describe, load as load_catalog, save as save_catalog, \
    SCHEMA
from Nagstamon.diagnostics import CHECKS
from Nagstamon.deliveries import get_deliveries
from Nagstamon.handover import COLUMNS, find_problem, finish, HandoverError, prepare
from Nagstamon.history import get_history
from Nagstamon.incident_context import find_causes
from Nagstamon.incident_documents import add_message, attach_checklist, AUDIENCES, choose_checklists, draft_message, \
    find_message_problem, mark_step, save_review
from Nagstamon.incidents import get_incidents, IncidentError
from Nagstamon.alert_marks import get_marks
from Nagstamon.oncall import get_oncall, MODES
from Nagstamon.priority import PRIORITIES
from Nagstamon.report_files import to_csv
from Nagstamon.runbooks import get_library, KINDS, ON_FAILURE, TYPES, WHEN
from Nagstamon.telegram_bot import get_telegram_targets

MAX_TEXT, MAX_ROWS = 20000, 500
MODE_NAMES = {'off': 'Off', 'simulate': 'Only simulate, see Told', 'notify': 'Tell by Telegram'}
NEW_SYSTEM = {'id': '', 'name': '', 'environment': 'production', 'criticality': 'medium', 'aliases': [], 'owners': [],
              'process': '', 'tags': [], 'match': [], 'depends_on': [], 'contacts': [], 'customer': ''}
NEW_SCHEDULE = {'name': '', 'zone': '', 'start': '', 'days': 7, 'people': [], 'reserve': '', 'systems': [], 'windows': [],
                'instead': []}
NEW_RUNBOOK = {'id': '', 'name': '', 'text': '', 'match': [], 'systems': [], 'tags': [], 'parameters': [],
               'permissions': [], 'diagnostics': ['alert', 'host'], 'steps': []}


class FormError(ValueError):
    """
    the user is told why
    """


class Question(Exception):
    """
    has to be confirmed first, with exactly this text
    """


def split(text):
    return [part.strip() for part in text.split(',') if part.strip()]


def join(names):
    return ', '.join(names)


def field(name, kind, label, value, **others):
    return {'name': name, 'kind': kind, 'label': label, 'value': value, **others}


def rows(name, label, value, columns, **others):
    """
    columns are (name, label) or (name, label, kind) or (name, label, 'choice', choices)
    """
    described = []
    for column in columns:
        key, title, kind, choices = (*column, *('text', None)[len(column) - 2:]) if len(column) < 4 else column
        described.append({'name': key, 'label': title, 'kind': kind,
                          **({'choices': [[choice, choice] for choice in choices]} if choices else {})})
    empty = {'check': False, 'number': 0}
    return field(name, 'rows', label, [{column['name']: entry.get(
        column['name'], column['choices'][0][0] if column['kind'] == 'choice' else empty.get(column['kind'], ''))
                                        for column in described} for entry in value],
                 columns=described, limit=MAX_ROWS, **others)


def choice(name, label, value, choices):
    return field(name, 'choice', label, value, choices=[list(entry) if isinstance(entry, tuple) else [entry, entry]
                                                        for entry in choices])


def names(name, label, value, hint='separated by commas'):
    return field(name, 'text', label, join(value), hint=hint)


def check_values(fields, values):
    """
    only what the form has and of its kind - what is missing keeps its value
    """
    if not isinstance(values, dict):
        raise FormError('nothing was changed')
    known = {entry['name']: entry for entry in fields if entry['name']}
    result = {name: entry['value'] for name, entry in known.items()}
    for name, value in values.items():
        if name not in known:
            raise FormError('unknown field')
        if not is_fine(known[name], value):
            raise FormError(f'{known[name]["label"]}: this can not be used')
        result[name] = value
    return result


def is_fine(entry, value):
    kind = entry['kind']
    if kind == 'check':
        return isinstance(value, bool)
    if kind == 'number':
        return type(value) is int and entry.get('min', 0) <= value <= entry.get('max', 10 ** 9)
    if kind == 'choice':
        return value in [key for key, _ in entry['choices']]
    if kind == 'rows':
        columns = {column['name']: column for column in entry['columns']}
        # what is only shown comes back as it was
        fixed = [key for key, column in columns.items() if column.get('fixed')]
        if entry.get('closed') and (not isinstance(value, list) or len(value) != len(entry['value']) or any(
                not isinstance(row, dict) or any(row.get(key) != before[key] for key in fixed)
                for row, before in zip(value, entry['value']))):
            raise FormError('This has changed in the meantime, open it again.')
        return isinstance(value, list) and len(value) <= MAX_ROWS and all(
            isinstance(row, dict) and set(row) == set(columns) and
            all(is_fine(columns[key], cell) for key, cell in row.items()) for row in value)
    return kind in ('text', 'lines') and isinstance(value, str) and len(value) <= MAX_TEXT and \
        (kind == 'lines' or value.isprintable())


def make_id(text, used):
    """
    it stays the same if the name changes
    """
    base = re.sub(r'\W+', '-', text.lower()).strip('-') or 'entry'
    number, identifier = 1, base
    while identifier in used:
        number += 1
        identifier = f'{base}-{number}'
    return identifier


def find_entry(entries, identifier, key='id'):
    found = next((number for number, entry in enumerate(entries) if entry[key] == identifier), None)
    if found is None:
        raise FormError('This entry does not exist anymore.')
    return found


def put(entries, number, entry):
    if number is None:
        entries.append(entry)
    else:
        entries[number] = entry


# --- triage rules

def read_triage(conf, identifier):
    rules = triage.load(conf.configdir)
    if rules.problem:
        raise FormError(rules.problem)
    rule = rules.rules[find_entry(rules.rules, identifier, 'name')] if identifier else {
        'name': '', 'effect': triage.EFFECTS[0], 'action': triage.ACTIONS[0], 'enabled': False, 'statuses': [],
        'priorities': [], 'min_minutes': 0, 'until': '', 'reason': '', 'author': getuser(),
        **dict.fromkeys((*triage.PATTERNS, *triage.NAMES), '')}
    row = triage.to_row(rule)
    return {'title': identifier or 'New triage rule', 'note': triage.NOTE, 'fields': [
        field('name', 'text', 'Name', row['name']), choice('effect', 'Effect', row['effect'],
                                                           tuple(triage.EFFECT_NAMES.items())),
        choice('action', 'Action', row['action'], triage.ACTIONS), field('enabled', 'check', 'On', row['enabled']),
        *(field(key, 'text', key.capitalize(), row[key]) for key in ('customer', 'environment')),
        *(field(key, 'text', key.capitalize(), row[key], hint='regular expression') for key in triage.PATTERNS),
        field('statuses', 'text', 'Statuses', row['statuses'], hint='CRITICAL, DOWN'),
        field('priorities', 'text', 'Priorities', row['priorities'], hint='P1, P2'),
        field('min_minutes', 'text', 'Lasting at least, minutes', row['min_minutes']),
        field('until', 'text', 'Until', row['until'], hint='2026-12-31 18:00'),
        field('reason', 'text', 'Reason', row['reason']), field('author', 'text', 'Author', row['author'])]}


def change_triage(conf, method):
    rules = triage.load(conf.configdir)
    if rules.problem:
        raise FormError(rules.problem)
    entries = [dict(rule) for rule in rules.rules]
    method(entries)
    triage.save(conf.configdir, {'schema': triage.SCHEMA, 'rules': entries})


def save_triage(conf, identifier, values):
    def store(entries):
        number = find_entry(entries, identifier, 'name') if identifier else None
        rule = triage.to_rule({**values, 'created': entries[number]['created'] if identifier else ''})
        if any(entry['name'] == rule['name'].strip() for index, entry in enumerate(entries) if index != number):
            raise FormError(f'There is already a rule "{rule["name"]}".')
        put(entries, number, rule)
    change_triage(conf, store)


def delete_triage(conf, identifier):
    change_triage(conf, lambda entries: entries.pop(find_entry(entries, identifier, 'name')))


def move_triage(conf, identifier, step):
    def move(entries):
        number = find_entry(entries, identifier, 'name')
        if 0 <= number + step < len(entries):
            entries.insert(number + step, entries.pop(number))
    change_triage(conf, move)


# --- systems, customers, changes and checklists

class Names:
    """
    names of the catalog are easier to read, an id is kept if the name is not clear
    """
    def __init__(self, data):
        self.systems, self.customers = data['systems'], data['customers']

    def to_id(self, name, environment=''):
        found = [system['id'] for system in self.systems if name == system['id']] or \
                [system['id'] for system in self.systems if name.lower() in
                 (system['name'].lower(), *map(str.lower, system['aliases'])) and
                 (not environment or environment == system['environment'])]
        return found[0] if len(found) == 1 else name

    def to_name(self, identifier):
        system = next((system for system in self.systems if system['id'] == identifier), None)
        return system['name'] if system and self.to_id(system['name']) == identifier else identifier

    def customer_id(self, text):
        found = [customer['id'] for customer in self.customers if text == customer['id']] or \
                [customer['id'] for customer in self.customers if text.lower() in
                 (customer['name'].lower(), *map(str.lower, customer['aliases']))]
        return found[0] if len(found) == 1 else text

    def customer_name(self, identifier):
        return next((customer['name'] for customer in self.customers if customer['id'] == identifier), identifier)


def get_catalog(conf):
    catalog = load_catalog(conf.configdir)
    if catalog.problem:
        raise FormError(catalog.problem)
    data = deepcopy(catalog.data())
    return data, Names(data)


def read_system(conf, identifier):
    data, known = get_catalog(conf)
    system = data['systems'][find_entry(data['systems'], identifier)] if identifier else NEW_SYSTEM
    return {'title': describe(system) if identifier else 'New system', 'note': '', 'fields': [
        field('name', 'text', 'Name', system['name']), field('environment', 'text', 'Environment', system['environment']),
        choice('customer', 'Customer', system['customer'], (('', 'none'), *((customer['id'], customer['name'])
                                                                           for customer in data['customers']))),
        choice('criticality', 'Criticality', system['criticality'], CRITICALITIES),
        names('aliases', 'Other names', system['aliases']), names('owners', 'Owners', system['owners']),
        names('tags', 'Tags', system['tags']),
        field('process', 'text', 'Process', system['process'], hint='business process which needs it'),
        rows('match', 'Alerts which belong to it, as regular expressions - empty fields fit to everything',
             system['match'], (('monitor', 'Monitor'), ('host', 'Host'), ('service', 'Service'))),
        rows('depends_on', 'Systems it needs - only verified ones are used for notifications and processes',
             [{**entry, 'system': known.to_name(entry['system'])} for entry in system['depends_on']],
             (('system', 'System'), ('verified', 'Verified', 'check'))),
        rows('contacts', 'Contacts - personal data, so keep it short; never exported', system['contacts'],
             (('name', 'Name'), ('channel', 'Phone or channel'), ('until', 'Valid until (2026-12-31)')))]}


def save_system(conf, identifier, values):
    data, known = get_catalog(conf)
    number = find_entry(data['systems'], identifier) if identifier else None
    before = data['systems'][number] if identifier else NEW_SYSTEM
    environment = values['environment'].strip() or 'production'
    system = {**before, **values, 'name': values['name'].strip(), 'environment': environment,
              **{key: split(values[key]) for key in ('aliases', 'owners', 'tags')},
              'depends_on': [{**entry, 'system': known.to_id(entry['system'].strip(), environment)}
                             for entry in values['depends_on'] if entry['system'].strip()]}
    system['id'] = before['id'] or make_id(f'{system["name"]} {environment}', {other['id'] for other in data['systems']})
    put(data['systems'], number, system)
    save_catalog(conf.configdir, data)


def delete_system(conf, identifier):
    data, _ = get_catalog(conf)
    data['systems'].pop(find_entry(data['systems'], identifier))
    save_catalog(conf.configdir, data)


def read_customer(conf, identifier):
    data, _ = get_catalog(conf)
    customer = data['customers'][find_entry(data['customers'], identifier)] if identifier else \
        {'name': '', 'aliases': [], 'monitors': []}
    return {'title': customer['name'] or 'New customer', 'note': 'Customers only sort and count, they hide nothing. A '
            'customer may take whole monitors.', 'fields': [
                field('name', 'text', 'Name', customer['name']), names('aliases', 'Other names', customer['aliases']),
                names('monitors', 'Monitors', customer['monitors'])]}


def save_customer(conf, identifier, values):
    data, _ = get_catalog(conf)
    number = find_entry(data['customers'], identifier) if identifier else None
    put(data['customers'], number, {
        'id': identifier or make_id(values['name'], {other['id'] for other in data['customers']}),
        'name': values['name'].strip(), 'aliases': split(values['aliases']), 'monitors': split(values['monitors'])})
    save_catalog(conf.configdir, data)


def delete_customer(conf, identifier):
    data, _ = get_catalog(conf)
    data['customers'].pop(find_entry(data['customers'], identifier))
    save_catalog(conf.configdir, data)


def read_changes(conf, identifier):
    data, known = get_catalog(conf)
    return {'title': 'Changes', 'note': 'Changes are shown in incidents which began during them or up to 2 hours later. They '
            'never cause a downtime. Times look like 2026-12-31 08:00, systems are separated by commas.', 'fields': [
                rows('changes', 'Changes', [{**entry, 'systems': join(map(known.to_name, entry['systems']))}
                                            for entry in data['changes']],
                     (('number', 'Number'), ('start', 'Begin'), ('end', 'End'), ('systems', 'Systems'), ('note', 'Note')))]}


def save_changes(conf, identifier, values):
    data, known = get_catalog(conf)
    data['changes'] = [{**entry, 'systems': [known.to_id(name) for name in split(entry['systems'])]}
                       for entry in values['changes']]
    save_catalog(conf.configdir, data)


def read_checklist(conf, identifier):
    data, known = get_catalog(conf)
    entry = data['checklists'][find_entry(data['checklists'], identifier, 'name')] if identifier else \
        {'name': '', 'systems': [], 'tags': [], 'steps': []}
    return {'title': identifier or 'New checklist', 'note': 'Without systems and tags it is for every incident.', 'fields': [
        field('name', 'text', 'Name', entry['name']),
        names('systems', 'For systems', map(known.to_name, entry['systems'])), names('tags', 'For tags', entry['tags']),
        rows('steps', 'Steps', entry['steps'], (('text', 'Step'), ('required', 'Required', 'check')), ordered=True)]}


def save_checklist(conf, identifier, values):
    data, known = get_catalog(conf)
    number = find_entry(data['checklists'], identifier, 'name') if identifier else None
    entry = {'name': values['name'].strip(), 'version': 1, 'tags': split(values['tags']), 'steps': values['steps'],
             'systems': [known.to_id(name) for name in split(values['systems'])]}
    if any(other['name'] == entry['name'] for index, other in enumerate(data['checklists']) if index != number):
        raise FormError(f'There is already a checklist "{entry["name"]}".')
    if number is not None:
        # other content is another version
        before = data['checklists'][number]
        new = check({'schema': SCHEMA, 'systems': [], 'checklists': [entry]})['checklists'][0]
        entry['version'] = before['version'] + ({**before, 'version': 0} != {**new, 'version': 0})
    put(data['checklists'], number, entry)
    save_catalog(conf.configdir, data)


def delete_checklist(conf, identifier):
    data, _ = get_catalog(conf)
    data['checklists'].pop(find_entry(data['checklists'], identifier, 'name'))
    save_catalog(conf.configdir, data)


# --- people on call

def get_plan(conf):
    oncall = get_oncall(conf.configdir)
    data = deepcopy(oncall.load())
    if oncall.problem:
        raise FormError(oncall.problem)
    return oncall, data, get_catalog(conf)[1]


def read_people(conf, identifier):
    _, data, _ = get_plan(conf)
    return {'title': 'People', 'note': 'The Telegram chat is a number. Telegram only lets the bot write to people who have '
            'written to it before. These are personal data, so keep it short. Times look like 2026-12-31 08:00.', 'fields': [
                rows('people', 'People', data['people'], (('name', 'Name'), ('chat', 'Telegram chat'))),
                rows('absent', 'Absences', [{'person': person['name'], **period} for person in data['people']
                                            for period in person['absent']],
                     (('person', 'Person'), ('start', 'Begin'), ('end', 'End')))]}


def save_people(conf, identifier, values):
    oncall, data, _ = get_plan(conf)
    people = [{**person, 'name': person['name'].strip()} for person in values['people'] if person['name'].strip()]
    unknown = {entry['person'] for entry in values['absent']} - {person['name'] for person in people}
    if unknown:
        raise FormError(f'Absences: "{sorted(unknown)[0]}" is not one of the people.')
    data['people'] = [{**person, 'absent': [{key: entry[key] for key in ('start', 'end')} for entry in values['absent']
                                            if entry['person'] == person['name']]} for person in people]
    oncall.save(data)


def read_schedule(conf, identifier):
    _, data, known = get_plan(conf)
    schedule = data['schedules'][find_entry(data['schedules'], identifier, 'name')] if identifier else \
        {**NEW_SCHEDULE, 'start': f'{date.today()} 08:00'}
    return {'title': identifier or 'New schedule', 'note': 'The holidays are those of Settings, Priority and SLA.', 'fields': [
        field('name', 'text', 'Name', schedule['name']),
        field('zone', 'text', 'Time zone', schedule['zone'], hint='this computer, or one like America/Sao_Paulo'),
        field('start', 'text', 'First turn begins', schedule['start'], hint='2026-12-31 08:00'),
        field('days', 'number', 'Days of every turn', schedule['days'], min=1, max=366),
        names('people', 'People, in the order of their turns', schedule['people']),
        field('reserve', 'text', 'Reserve', schedule['reserve'],
              hint='who is told if the one on call is absent or has no chat'),
        names('systems', 'Systems', map(known.to_name, schedule['systems'])),
        rows('windows', 'Only at - without any line somebody is on call all the time. Days look like mon-fri, sat or '
             'holiday', schedule['windows'], (('days', 'Days'), ('from', 'From (08:00)'), ('to', 'To'))),
        rows('instead', 'Stand-ins', schedule['instead'], (('person', 'Person'), ('start', 'Begin'), ('end', 'End')))]}


def save_schedule(conf, identifier, values):
    oncall, data, known = get_plan(conf)
    number = find_entry(data['schedules'], identifier, 'name') if identifier else None
    schedule = {**values, 'name': values['name'].strip(), 'people': split(values['people']),
                'reserve': values['reserve'].strip(), 'systems': [known.to_id(name) for name in split(values['systems'])]}
    put(data['schedules'], number, schedule)
    if identifier:
        # whoever is told by its name is still told
        for policy in data['policies']:
            for level in policy['levels']:
                level['to'] = schedule['name'] if level['to'] == identifier else level['to']
    oncall.save(data)


def delete_schedule(conf, identifier):
    oncall, data, _ = get_plan(conf)
    data['schedules'].pop(find_entry(data['schedules'], identifier, 'name'))
    oncall.save(data)


def read_policy(conf, identifier):
    _, data, known = get_plan(conf)
    policy = data['policies'][find_entry(data['policies'], identifier, 'name')] if identifier else \
        {'name': '', 'priorities': [1, 2], 'systems': [], 'levels': []}
    return {'title': identifier or 'New escalation', 'note': 'It ends if somebody acknowledges the alert, takes care of it or '
            'a downtime begins. It only works while this Nagstamon runs.', 'fields': [
                field('name', 'text', 'Name', policy['name']),
                *(field(f'p{priority}', 'check', f'P{priority}', priority in policy['priorities'])
                  for priority in PRIORITIES),
                names('systems', 'Systems', map(known.to_name, policy['systems']), 'separated by commas, empty: all alerts'),
                rows('levels', 'Levels', policy['levels'], (('minutes', 'After minutes', 'number'),
                                                            ('to', 'Tell schedule or person')))]}


def save_policy(conf, identifier, values):
    oncall, data, known = get_plan(conf)
    number = find_entry(data['policies'], identifier, 'name') if identifier else None
    put(data['policies'], number, {
        'name': values['name'].strip(), 'priorities': [priority for priority in PRIORITIES if values[f'p{priority}']],
        'systems': [known.to_id(name) for name in split(values['systems'])], 'levels': values['levels']})
    oncall.save(data)


def delete_policy(conf, identifier):
    oncall, data, _ = get_plan(conf)
    data['policies'].pop(find_entry(data['policies'], identifier, 'name'))
    oncall.save(data)


def read_mode(conf, identifier):
    _, data, _ = get_plan(conf)
    return {'title': 'Escalation', 'note': 'Several Nagstamons tell it several times. Nobody can be told while Telegram or its '
            'alerts are switched off in the settings.', 'fields': [
                choice('mode', 'Escalation', data['mode'], tuple((mode, MODE_NAMES[mode]) for mode in MODES))]}


def save_mode(conf, identifier, values):
    from Nagstamon.notifier import apply_webhook
    oncall, data, _ = get_plan(conf)
    before, data['mode'] = data['mode'], values['mode']
    oncall.save(data)
    if before != data['mode']:
        # forget what was watched if nobody needs it anymore
        apply_webhook()


# --- runbooks

def read_runbook(conf, identifier):
    runbook = get_library(conf.configdir).get(identifier) if identifier else NEW_RUNBOOK
    steps = [{**step, 'needs': join(map(str, step['needs']))} if 'needs' in step else step for step in runbook['steps']]
    texts = ('hours', 'minutes', 'wait', 'undoes')
    steps = [{**step, **{key: str(step[key]) for key in texts if key in step}} for step in steps]
    return {'title': runbook['name'] or 'New runbook', 'note': 'Another content is a new version, which has to be released '
            'before its steps can be approved. Nothing is executed here.', 'fields': [
                field('name', 'text', 'Name', runbook['name']), field('text', 'lines', 'Description', runbook['text']),
                rows('match', 'Alerts it is offered for, as regular expressions', runbook['match'],
                     (('monitor', 'Monitor'), ('host', 'Host'), ('service', 'Service'), ('status', 'Status'))),
                names('systems', 'Ids of systems', runbook['systems']), names('tags', 'Tags of systems', runbook['tags']),
                rows('parameters', 'Parameters, used as $PARAM-name$', runbook['parameters'],
                     (('name', 'Name'), ('type', 'Type', 'choice', tuple(TYPES)), ('default', 'Default'),
                      ('pattern', 'Allowed'))),
                *(field(f'permission_{kind}', 'check', f'Allowed action: {kind}', kind in runbook['permissions'])
                  for kind in KINDS[1:]),
                *(field(f'diagnosis_{name}', 'check', f'Diagnosis: {entry[0]}', name in runbook['diagnostics'])
                  for name, entry in CHECKS.items()),
                rows('steps', 'Steps - without "Needs" a step follows the one before', steps, (
                    ('kind', 'Action', 'choice', KINDS), ('text', 'What to do'), ('comment', 'Comment'), ('hours', 'Hours'),
                    ('minutes', 'Minutes'), ('rule', 'Automation rule'), ('job', 'Job'), ('needs', 'Needs steps'),
                    ('when', 'After', 'choice', WHEN), ('wait', 'Wait, seconds'), ('on_failure', 'On failure', 'choice',
                                                                                  ON_FAILURE),
                    ('undoes', 'Undoes step')), ordered=True)]}


def save_runbook(conf, identifier, values):
    library = get_library(conf.configdir)
    before = library.get(identifier) if identifier else {}
    library.save({**{key: before[key] for key in ('id', 'version') if before.get(key)},
                  **{key: values[key] for key in ('text', 'match', 'parameters')}, 'name': values['name'].strip(),
                  'systems': split(values['systems']), 'tags': split(values['tags']),
                  'permissions': [kind for kind in KINDS[1:] if values[f'permission_{kind}']],
                  'diagnostics': [name for name in CHECKS if values[f'diagnosis_{name}']],
                  'steps': [{key: value for key, value in step.items() if value or key == 'kind'}
                            for step in values['steps']]})


def delete_runbook(conf, identifier):
    library = get_library(conf.configdir)
    library.get(identifier)
    library.delete(identifier)


# --- incidents

def get_known_incidents(conf):
    if conf.incidents_enabled is not True:
        raise FormError('Incidents are switched off.')
    return get_incidents(conf.configdir)


def read_review(conf, identifier):
    incident = get_known_incidents(conf).get(identifier)
    review = incident.get('review') or {}
    return {'title': f'Review: {incident["name"]}', 'note': f'Version {review["version"]} by {review["author"]}' if review else
            'Not written yet.', 'fields': [
                field('cause', 'lines', 'Cause', review.get('cause', '')),
                field('confirmed', 'check', 'The cause is confirmed, otherwise it is reported as a hypothesis',
                      review.get('confirmed') is True),
                field('impact', 'lines', 'Impact', review.get('impact', '')),
                field('solution', 'lines', 'Solution', review.get('solution', '')),
                rows('actions', 'Actions', review.get('actions', ()),
                     (('text', 'Action'), ('owner', 'Owner'), ('due', 'Due (2026-12-31)')))]}


def store_review(conf, identifier, values):
    save_review(get_known_incidents(conf), identifier, values, getuser())


def read_steps(conf, identifier):
    incident = get_known_incidents(conf).get(identifier)
    used, fitting = incident.get('checklist'), choose_checklists(incident, load_catalog(conf.configdir))
    if used:
        return {'title': f'Checklist: {incident["name"]}', 'fields': [entry for number, step in enumerate(used['steps'])
                for entry in (field(f'done_{number}', 'check', step['text'] + (' (required)' if step['required'] else ''),
                                    step['done']),
                              field(f'evidence_{number}', 'text', 'Evidence', step['evidence']))],
                'note': f'Used: {used["name"]}, version {used["version"]}. Checking a step executes nothing.'}
    if not fitting:
        raise FormError('No checklist fits. The page Systems has them.')
    return {'title': f'Checklist: {incident["name"]}', 'note': 'No checklist is used.', 'fields': [
        choice('checklist', 'Use checklist', fitting[0]['name'], [entry['name'] for entry in fitting])]}


def save_steps(conf, identifier, values):
    incidents = get_known_incidents(conf)
    used = incidents.get(identifier).get('checklist')
    if used:
        for number, step in enumerate(used['steps']):
            done, evidence = values[f'done_{number}'], values[f'evidence_{number}']
            if done != step['done'] or evidence.strip() != step['evidence']:
                mark_step(incidents, identifier, number, done, evidence, getuser())
        return
    attach_checklist(incidents, identifier, next(
        entry for entry in load_catalog(conf.configdir).checklists if entry['name'] == values['checklist']))


def is_open(member):
    return member['ended'] is None


def describe_member(member):
    return ' '.join(filter(None, (member['status'], member['host'], member['service'], f'({member["monitor"]})')))


def read_merge(conf, identifier):
    incidents = get_known_incidents(conf)
    incident = incidents.get(identifier)
    others = [entry for entry in incidents.all() if entry['id'] != identifier and entry['state'] != 'closed' and
              entry['environment'] == incident['environment']]
    if not others:
        raise FormError('There is no other open incident of the same environment.')
    return {'title': f'Merge: {incident["name"]}', 'note': 'All of them get one incident, the oldest one.', 'fields': [
        field(entry['id'], 'check', f'{entry["name"]}, {entry["state"]}, {len(entry["members"])} alerts', False)
        for entry in others[:MAX_ROWS]]}


def save_merge(conf, identifier, values):
    get_known_incidents(conf).merge([identifier, *(other for other, chosen in values.items() if chosen)])


def read_split(conf, identifier):
    incident = get_known_incidents(conf).get(identifier)
    return {'title': f'Split: {incident["name"]}', 'note': 'The chosen alerts get an own incident.', 'fields': [
        field(member['id'], 'check', describe_member(member), False) for member in incident['members']]}


def save_split(conf, identifier, values):
    get_known_incidents(conf).split(identifier, [member for member, chosen in values.items() if chosen])


def read_overrule(conf, identifier):
    incidents = get_known_incidents(conf)
    incident = incidents.get(identifier)
    held = [(member, incidents.why_inhibited(member['monitor'], member['host'], member['service']))
            for member in incident['members'] if is_open(member)]
    held = [(member, reason) for member, reason in held if reason]
    if not held:
        raise FormError('No notification of this incident is held back.')
    return {'title': f'Tell it anyway: {incident["name"]}', 'note': 'Notifications of the chosen alerts are sent although '
            'their cause is known.', 'fields': [
                field(member['id'], 'check', f'{describe_member(member)} - {reason}', False) for member, reason in held]}


def save_overrule(conf, identifier, values):
    incidents = get_known_incidents(conf)
    for member in incidents.get(identifier)['members']:
        if values.get(member['id']):
            incidents.overrule(member['monitor'], member['host'], member['service'])


def read_cause(conf, identifier):
    incidents = get_known_incidents(conf)
    incident = incidents.get(identifier)
    causes = find_causes(incidents, incident, conf, load_catalog(conf.configdir))
    if not causes:
        raise FormError('There is no possible cause to judge.')
    return {'title': f'Possible cause: {incident["name"]}', 'note': 'The context of the incident tells why it is possible.',
            'fields': [choice('cause', 'Possible cause', causes[0], causes),
                       choice('verdict', 'It is', 'right', ('right', 'wrong')), field('note', 'text', 'Why (optional)', '')]}


def save_cause(conf, identifier, values):
    get_known_incidents(conf).judge_hypothesis(identifier, values['cause'], values['verdict'] == 'right', getuser(),
                                               values['note'])


def read_message(conf, identifier):
    incident = get_known_incidents(conf).get(identifier)
    channels = ('copied', 'Telegram') if get_telegram_targets(conf) else ('copied',)
    return {'title': f'Message: {incident["name"]}', 'note': 'The whole message is shown before it is approved.', 'fields': [
        choice('audience', 'For', next(iter(AUDIENCES)), AUDIENCES),
        field('service', 'text', 'Service', '', hint='as the readers know it'), field('impact', 'text', 'Impact', ''),
        field('next_update', 'text', 'Next update', ''),
        field('text', 'lines', 'Own text instead of the prepared one', ''),
        choice('channel', 'Then it is', 'copied', [(channel, 'copied' if channel == 'copied' else 'sent by Telegram')
                                                   for channel in channels])]}


def save_message(conf, identifier, values, confirmed=()):
    """
    nothing leaves which was not read before in exactly this form
    """
    incidents = get_known_incidents(conf)
    incident = incidents.get(identifier)
    text = values['text'].strip() or draft_message(incident, values['audience'], **{
        key: values[key] for key in ('service', 'impact', 'next_update')})
    problem = find_message_problem(incident, text)
    if problem:
        raise FormError(problem)
    chats = get_telegram_targets(conf) if values['channel'] == 'Telegram' else []
    question = f'Send this message to {len(chats)} Telegram chat{"s" if len(chats) != 1 else ""}?\n\n{text}' if chats else \
        f'Approve and copy this message?\n\n{text}'
    if question not in confirmed:
        raise Question(question)
    add_message(incidents, identifier, values['audience'], text, values['channel'], getuser())
    number = len(incident.get('messages') or ())
    for chat in chats:
        get_deliveries(conf.configdir).add('telegram', chat, [{
            'id': f'{identifier}-{number}', 'summary': f'message: {incident["name"]}', 'urgent': True,
            'payload': {'text': text}}])
    return {'note': 'The message is on its way, see "Sent notifications".'} if chats else {'copy': text}


# --- handover of a shift

def find_open_alerts(conf, identifier):
    """
    identifier is [seconds of the shift, monitor]
    """
    if not isinstance(identifier, list) or len(identifier) != 2 or type(identifier[0]) is not int or \
            not 0 < identifier[0] <= 31 * 86400 or not isinstance(identifier[1], str) or \
            identifier[1] and identifier[1] not in conf.servers:
        raise FormError('This is no shift.')
    history = get_history(conf.configdir)
    # what was collected right before belongs to it
    history.flush(1)
    until = history.clock()
    return prepare(history, until - identifier[0], until, identifier[1], conf, get_marks(conf.configdir), conf.configdir)


def read_handover(conf, identifier):
    found = find_open_alerts(conf, identifier)
    shown = ('priority', 'monitor', 'host', 'service', 'status', 'responsible', 'last_action', 'origin', 'ruled_out',
             'next_step', 'due')
    entry = rows('items', 'Open alerts', found['items'], [(key, title) for key, title in COLUMNS if key in shown], closed=True)
    for column in entry['columns']:
        column['fixed'] = column['name'] not in ('next_step', 'due')
    return {'title': 'Shift handover', 'note': f'Observed: {found["coverage"]}. It stays on this computer, give the exported '
            'file to the next shift. Due looks like 2026-12-31 18:00.', 'fields': [
                field('from', 'text', 'From', getuser()), field('to', 'text', 'To', ''),
                field('remark', 'text', 'Remark', ''), entry]}


def save_handover(conf, identifier, values):
    found = find_open_alerts(conf, identifier)
    keys = ('monitor', 'host', 'service')
    written = {tuple(row[key] for key in keys): row for row in values['items']}
    for item in found['items']:
        row = written.get(tuple(item[key] for key in keys), {})
        item.update({key: row.get(key, item[key]).strip() for key in ('next_step', 'due')})
    problem = find_problem(values['from'], values['to'], found['items'])
    if problem:
        raise FormError(problem)
    report = finish(found, values['from'], values['to'], values['remark'], conf.configdir)
    return {'note': 'The handover is stored.', 'file': {
        'name': f'nagstamon-shift-handover-{report["generated"][:10]}.csv', 'text': to_csv(report).decode('utf-8-sig')}}


# kind -> (read, save, delete or None)
FORMS = {'triage': (read_triage, save_triage, delete_triage), 'system': (read_system, save_system, delete_system),
         'customer': (read_customer, save_customer, delete_customer), 'changes': (read_changes, save_changes, None),
         'checklist': (read_checklist, save_checklist, delete_checklist), 'people': (read_people, save_people, None),
         'schedule': (read_schedule, save_schedule, delete_schedule), 'policy': (read_policy, save_policy, delete_policy),
         'mode': (read_mode, save_mode, None), 'runbook': (read_runbook, save_runbook, delete_runbook),
         'review': (read_review, store_review, None), 'steps': (read_steps, save_steps, None),
         'merge': (read_merge, save_merge, None), 'split': (read_split, save_split, None),
         'overrule': (read_overrule, save_overrule, None), 'cause': (read_cause, save_cause, None),
         'message': (read_message, save_message, None), 'handover': (read_handover, save_handover, None)}


def run(method, *arguments):
    try:
        return method(*arguments)
    except (CatalogError, HandoverError, IncidentError, triage.TriageError) as error:
        raise FormError(str(error)) from error
    except OSError as error:
        raise FormError('This could not be stored.') from error


def read(conf, kind, identifier):
    return run(FORMS[kind][0], conf, identifier)


def save(conf, kind, identifier, values, confirmed=()):
    """
    what the page does next: tell a note, copy a text or keep a file
    """
    values = check_values(read(conf, kind, identifier)['fields'], values)
    return run(FORMS[kind][1], conf, identifier, values, *([confirmed] if kind == 'message' else [])) or {}


def delete(conf, kind, identifier):
    if FORMS[kind][2] is None or not identifier:
        raise FormError('This can not be deleted.')
    run(FORMS[kind][2], conf, identifier)
