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
Who is on call, and whom to tell if nobody cares for an alert

- a schedule is a rotation in its own time zone: people take turns after some days, optionally only at some hours
- somebody can stand in for a time, and whoever is absent is replaced by the reserve. If nobody is left, that is
  shown as a gap and never hidden.
- a policy tells a person or the one on call of a schedule after some minutes, then the next level, until somebody
  acknowledges the alert, takes care of it or a downtime begins
- times are those of the clock on the wall, so a turn still begins at 08:00 after the clock was changed

It is only known to this Nagstamon and only works while it runs. Stored in <configdir>/oncall.json, switched off by
default. No GUI imports here: this module must stay importable without Qt.
"""

from datetime import datetime, timedelta
import json
from pathlib import Path
import threading
import uuid
from zoneinfo import ZoneInfo

from Nagstamon.catalog import CatalogError, get_list, get_names, get_text, load as load_catalog, TIME_FORMAT
from Nagstamon.health import write_file
from Nagstamon.history import format_time
from Nagstamon.priority import PRIORITIES
from Nagstamon.sla import load_calendar, parse_time

ONCALL_FILE, LOG_FILE = 'oncall.json', 'escalations.json'
SCHEMA = 1
MODES = ('off', 'simulate', 'notify')
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
HOLIDAY = 'holiday'
MAX_ENTRIES, MAX_LEVELS, MAX_MINUTES, MAX_LOG = 200, 5, 7 * 24 * 60, 500
# nobody was told anything while Nagstamon did not look, so this time does not count
WATCH_SECONDS = 900
EMPTY = {'mode': 'off', 'people': [], 'schedules': [], 'policies': []}


class OncallError(CatalogError):
    """
    the text is meant for the user
    """


# --- checking

def get_number(entry, key, where, lowest, highest, default=None):
    value = entry.get(key, default)
    if isinstance(value, str) and value.strip().isdecimal():
        value = int(value)
    if type(value) is not int or not lowest <= value <= highest:
        raise OncallError(f'{where}: "{key}" has to be a whole number from {lowest} to {highest}.')
    return value


def get_moment(entry, key, where):
    try:
        return datetime.strptime(get_text(entry, key, where), TIME_FORMAT).strftime(TIME_FORMAT)
    except ValueError as error:
        raise OncallError(f'{where}: "{key}" has to look like 2026-12-31 08:00.') from error


def get_period(entry, where):
    period = {key: get_moment(entry, key, where) for key in ('start', 'end')}
    if period['end'] <= period['start']:
        raise OncallError(f'{where}: it has to end after it begins.')
    return period


def get_zone(name):
    """
    None is the one of this computer
    """
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (OSError, ValueError, LookupError) as error:
        raise OncallError(f'The time zone "{name}" is not known, use one like America/Sao_Paulo.') from error


def check_window(entry, where):
    days = get_text(entry, 'days', where, True).lower().replace(' ', '')
    chosen = []
    for part in days.split(','):
        first, _, last = part.partition('-')
        if first == HOLIDAY and not last:
            chosen.append(first)
        elif first in DAYS and (not last or last in DAYS):
            begin, end = DAYS.index(first), DAYS.index(last or first)
            chosen += [DAYS[number % 7] for number in range(begin, end + 1 + (7 if end < begin else 0))]
        else:
            raise OncallError(f'{where}: days look like mon-fri, sat or {HOLIDAY}.')
    window = {'days': days}
    for key in ('from', 'to'):
        try:
            window[key] = parse_time(get_text(entry, key, where)).strftime('%H:%M')
        except ValueError as error:
            raise OncallError(f'{where}: "{key}" has to look like 08:00.') from error
    return window, frozenset(chosen)


def check(data):
    """
    the same data in its complete form - nothing is taken over if a part of it is wrong
    """
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        raise OncallError(f'This is no file about people on call of the version {SCHEMA}.')
    result = {'mode': data.get('mode', 'off'), 'people': [], 'schedules': [], 'policies': []}
    if result['mode'] not in MODES:
        raise OncallError(f'The mode has to be one of {", ".join(MODES)}.')
    names = set()

    def add_name(name, where):
        if name.lower() in names:
            raise OncallError(f'{where}: this name is used twice.')
        names.add(name.lower())

    for key in ('people', 'schedules', 'policies'):
        if len(get_list(data, key, 'File', dict)) > MAX_ENTRIES:
            raise OncallError(f'Only {MAX_ENTRIES} of each kind are possible.')
    for entry in data.get('people', []):
        name = get_text(entry, 'name', 'A person', True)
        where = f'Person "{name}"'
        add_name(name, where)
        chat = get_text(entry, 'chat', where)
        if chat and not chat.lstrip('-').isdecimal():
            raise OncallError(f'{where}: the Telegram chat has to be a number.')
        result['people'].append({'name': name, 'chat': chat, 'absent': [
            get_period(period, f'{where}, absence') for period in get_list(entry, 'absent', where, dict)]})
    people = {person['name'] for person in result['people']}

    def check_people(wanted, where):
        unknown = sorted(set(wanted) - people)
        if unknown:
            raise OncallError(f'{where}: {", ".join(unknown)} is not one of the people.')

    for entry in data.get('schedules', []):
        name = get_text(entry, 'name', 'A schedule', True)
        where = f'Schedule "{name}"'
        add_name(name, where)
        schedule = {'name': name, 'zone': get_text(entry, 'zone', where), 'start': get_moment(entry, 'start', where),
                    'days': get_number(entry, 'days', where, 1, 366, 7), 'people': get_names(entry, 'people', where),
                    'reserve': get_text(entry, 'reserve', where), 'systems': get_names(entry, 'systems', where),
                    'windows': [check_window(window, where)[0] for window in get_list(entry, 'windows', where, dict)],
                    'instead': [{'person': get_text(part, 'person', where, True), **get_period(part, where)}
                                for part in get_list(entry, 'instead', where, dict)]}
        get_zone(schedule['zone'])
        if not schedule['people']:
            raise OncallError(f'{where}: nobody takes part.')
        check_people([*schedule['people'], *filter(None, [schedule['reserve']]),
                      *(part['person'] for part in schedule['instead'])], where)
        result['schedules'].append(schedule)
    targets = people | {schedule['name'] for schedule in result['schedules']}
    policies = set()
    for entry in data.get('policies', []):
        name = get_text(entry, 'name', 'A policy', True)
        where = f'Policy "{name}"'
        if name.lower() in policies:
            raise OncallError(f'{where}: this name is used twice.')
        policies.add(name.lower())
        policy = {'name': name, 'priorities': get_list(entry, 'priorities', where, int),
                  'systems': get_names(entry, 'systems', where), 'levels': [
                      {'minutes': get_number(level, 'minutes', where, 0, MAX_MINUTES),
                       'to': get_text(level, 'to', where, True)} for level in get_list(entry, 'levels', where, dict)]}
        if not policy['priorities'] or not set(policy['priorities']) <= set(PRIORITIES):
            raise OncallError(f'{where}: choose at least one priority.')
        if not 0 < len(policy['levels']) <= MAX_LEVELS:
            raise OncallError(f'{where}: it needs 1 to {MAX_LEVELS} levels.')
        minutes = [level['minutes'] for level in policy['levels']]
        if minutes != sorted(set(minutes)):
            raise OncallError(f'{where}: every level has to come later than the one before.')
        unknown = sorted({level['to'] for level in policy['levels']} - targets)
        if unknown:
            raise OncallError(f'{where}: {", ".join(unknown)} is neither a person nor a schedule.')
        result['policies'].append(policy)
    return {'schema': SCHEMA, **result}


# --- who is on call

def get_holidays(conf):
    """
    the same ones as for the SLA
    """
    return load_calendar(conf.sla_calendar).holidays


def to_wall(moment, zone):
    return datetime.fromtimestamp(moment, zone).replace(tzinfo=None)


def is_absent(data, name, wall):
    person = next((person for person in data['people'] if person['name'] == name), None)
    text = wall.strftime(TIME_FORMAT)
    return person is None or any(period['start'] <= text < period['end'] for period in person['absent'])


def is_open(schedule, wall, holidays):
    if not schedule['windows']:
        return True
    time = wall.strftime('%H:%M')
    for window in schedule['windows']:
        days = check_window(window, '')[1]
        # hours over midnight belong to the day they begin at
        for day, fits in ((wall.date(), window['from'] <= time and (time < window['to'] or
                                                                     window['to'] <= window['from'])),
                          (wall.date() - timedelta(days=1), window['to'] <= window['from'] and time < window['to'])):
            if fits and (HOLIDAY if day in holidays else DAYS[day.weekday()]) in days:
                return True
    return False


def find_person(data, schedule, moment, holidays=frozenset()):
    """
    (name, reason), the name is empty if there is nobody
    """
    wall = to_wall(moment, get_zone(schedule['zone']))
    text = wall.strftime(TIME_FORMAT)
    instead = [part['person'] for part in schedule['instead'] if part['start'] <= text < part['end']]
    if instead:
        name, reason = instead[-1], 'stands in'
    elif not is_open(schedule, wall, holidays):
        return '', 'nobody is planned at this time'
    else:
        start = datetime.strptime(schedule['start'], TIME_FORMAT)
        if wall < start:
            return '', 'the schedule has not begun yet'
        name, reason = schedule['people'][(wall - start) // timedelta(days=schedule['days']) %
                                          len(schedule['people'])], 'has the turn'
    if not is_absent(data, name, wall):
        return name, reason
    if schedule['reserve'] and schedule['reserve'] != name and not is_absent(data, schedule['reserve'], wall):
        return schedule['reserve'], f'reserve, because {name} is absent'
    return '', f'{name} is absent and there is no reserve'


def plan(data, schedule, begin, days, holidays=frozenset()):
    """
    [(begin, end, name, reason)] without holes, a gap has no name
    """
    zone, end = get_zone(schedule['zone']), begin + days * 24 * 3600
    # every hour too, because the clock may be changed at any of them
    marks = {begin} | {begin - begin % 3600 + number * 3600 for number in range(1, days * 24 + 1)}
    first = to_wall(begin, zone).replace(hour=0, minute=0)
    times = {'00:00', schedule['start'][11:], *(window[key] for window in schedule['windows'] for key in ('from', 'to'))}
    walls = {datetime.strptime(f'{first + timedelta(days=day):%Y-%m-%d} {time}', TIME_FORMAT)
             for day in range(days + 2) for time in times}
    absent = [period for person in data['people'] for period in person['absent']]
    walls |= {datetime.strptime(period[key], TIME_FORMAT) for period in schedule['instead'] + absent
              for key in ('start', 'end')}
    for wall in walls:
        if not first <= wall <= first + timedelta(days=days + 2):
            continue
        # an hour which comes twice
        marks |= {wall.replace(tzinfo=zone, fold=fold).timestamp() for fold in (0, 1)}
    marks = sorted(mark for mark in marks if begin <= mark < end)
    parts = []
    for mark, until in zip(marks, marks[1:] + [end]):
        found = find_person(data, schedule, mark, holidays)
        if parts and parts[-1][2:] == found:
            parts[-1] = (parts[-1][0], until, *found)
        else:
            parts.append((mark, until, *found))
    return parts


def describe_system(data, system, moment, holidays=frozenset()):
    """
    who is on call for a system, one line for every schedule
    """
    lines = []
    for schedule in data['schedules']:
        if system in schedule['systems']:
            name, reason = find_person(data, schedule, moment, holidays)
            lines.append(f'{schedule["name"]}: {name or "nobody"} ({reason})')
    return lines


# --- escalation

def find_policy(data, priority, system):
    """
    the first one which fits
    """
    return next((policy for policy in data['policies'] if priority in policy['priorities'] and
                 (not policy['systems'] or system in policy['systems'])), None)


def find_recipient(data, target, moment, holidays=frozenset()):
    """
    (person, reason), no person if nobody can be reached
    """
    people = {person['name']: person for person in data['people']}
    schedule = next((schedule for schedule in data['schedules'] if schedule['name'] == target), None)
    if schedule is None:
        if is_absent(data, target, to_wall(moment, None)):
            return None, f'{target} is absent'
        name, reason = target, 'told by the policy'
    else:
        name, reason = find_person(data, schedule, moment, holidays)
        if name and not people[name]['chat'] and schedule['reserve'] not in ('', name) and \
                not is_absent(data, schedule['reserve'], to_wall(moment, get_zone(schedule['zone']))):
            name, reason = schedule['reserve'], f'reserve, because {name} has no Telegram chat'
    if not name:
        return None, reason
    if not people[name]['chat']:
        return None, f'{name} has no Telegram chat'
    return people[name], reason


def escalate(data, policy, level, waited, moment, holidays=frozenset()):
    """
    [{'level', 'to', 'person', 'reason'}] of the levels which are due now - level is the number of those already told

    A level which reaches nobody does not wait for the next one.
    """
    due = []
    for number, entry in enumerate(policy['levels'][level:], level + 1):
        if waited < entry['minutes'] * 60 and not (due and due[-1]['person'] is None):
            break
        person, reason = find_recipient(data, entry['to'], moment, holidays)
        due.append({'level': number, 'to': entry['to'], 'person': person, 'reason': reason})
    return due


# --- files

class Oncall:
    def __init__(self, config_dir):
        self.path, self.log_path = Path(config_dir) / ONCALL_FILE, Path(config_dir) / LOG_FILE
        self.lock = threading.RLock()
        self.stamp, self.data, self.problem = None, EMPTY, ''

    def load(self):
        """
        nobody is told anything if the file is broken, the window shows why
        """
        with self.lock:
            try:
                state = self.path.stat()
                stamp = state.st_mtime_ns, state.st_size
            except OSError:
                stamp = None
            if stamp != self.stamp:
                self.stamp, self.data, self.problem = stamp, EMPTY, ''
                if stamp:
                    try:
                        self.data = read(self.path)
                    except CatalogError as error:
                        self.problem = str(error)
            return self.data

    def save(self, data):
        with self.lock:
            self.load()
            if self.problem:
                raise OncallError(f'{ONCALL_FILE} can not be used, so it is not changed: {self.problem}')
            data = check({**data, 'schema': SCHEMA})
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                write_file(self.path, data)
            except OSError as error:
                raise OncallError(f'The people on call could not be stored: {error}') from error
            self.stamp = None

    def log(self):
        """
        what was told to whom, the latest last
        """
        with self.lock:
            try:
                entries = json.loads(self.log_path.read_text(encoding='utf-8'))['entries']
                return entries if isinstance(entries, list) else []
            except (OSError, ValueError, KeyError, TypeError):
                return []

    def write_log(self, entries):
        with self.lock:
            write_file(self.log_path, {'schema': SCHEMA, 'entries': (self.log() + entries)[-MAX_LOG:]})

    def get_chats(self):
        data = self.load()
        return {person['chat'] for person in data['people'] if person['chat']} if data['mode'] == 'notify' else set()


def read(path):
    try:
        return check(json.loads(Path(path).read_text(encoding='utf-8-sig')))
    except (OSError, ValueError) as error:
        raise OncallError(f'The file can not be read: {error}') from error


def export(path, data):
    """
    for others, so without the chats of the people
    """
    write_file(Path(path), {**data, 'schema': SCHEMA, 'mode': 'off',
                            'people': [{**person, 'chat': '', 'absent': []} for person in data['people']]})


_oncalls, _lock = {}, threading.Lock()


def get_oncall(config_dir):
    with _lock:
        key = str(config_dir)
        if key not in _oncalls:
            _oncalls[key] = Oncall(config_dir)
        return _oncalls[key]


class Escalation:
    """
    one collection of a monitor, used by notifier.py
    """

    def __init__(self, conf, now):
        self.oncall, self.now = get_oncall(conf.configdir), now
        self.data = self.oncall.load()
        self.active = self.data['mode'] != 'off' and bool(self.data['policies'])
        self.holidays = get_holidays(conf) if self.active else frozenset()
        self.catalog = load_catalog(conf.configdir) if self.active else None
        self.told = []

    def look_at(self, monitor, incident, priority, text):
        """
        nobody cares for the alert since incident['waiting']
        """
        if not self.active:
            return
        system, _ = self.catalog.find(monitor, incident['host'], incident['service'])
        policy = find_policy(self.data, priority, system['id'] if system else None)
        if policy is None:
            return
        waited = self.now - incident['waiting']
        for step in escalate(self.data, policy, incident['level'], waited, self.now, self.holidays):
            incident['level'] = step['level']
            name = ' / '.join(filter(None, (incident['host'], incident['service'])))
            self.told.append({
                'id': uuid.uuid4().hex, 'time': self.now, 'mode': self.data['mode'], 'policy': policy['name'],
                'level': step['level'], 'levels': len(policy['levels']), 'to': step['to'],
                'person': step['person']['name'] if step['person'] else '', 'reason': step['reason'],
                'chat': step['person']['chat'] if step['person'] else '', 'monitor': monitor,
                'alert': name, 'status': incident['status'], 'priority': priority,
                'text': f'Escalation {step["level"]} of {len(policy["levels"])}: P{priority} {incident["status"]} '
                        f'{name} ({monitor}), nobody cares for it since {int(waited // 60)} min\n  {text}'})

    def get_messages(self, chats, works):
        """
        {chat: entries for the queue}, chats are the usual ones - everything is logged, also what is not sent
        """
        messages = {}
        for entry in self.told:
            if entry['mode'] != 'notify':
                entry['result'] = 'only simulated'
            elif not works:
                entry['result'] = 'not sent, Telegram is switched off'
            else:
                # the last level reached nobody, so everybody should know it
                wanted = [entry['chat']] if entry['chat'] else \
                    chats if entry['level'] == entry['levels'] else []
                entry['result'] = ('sent to the Telegram queue' if entry['chat'] else
                                   'nobody was reached, told to the usual chats' if wanted else
                                   'nobody was reached')
                for chat in wanted:
                    messages.setdefault(chat, []).append({
                        'id': f'{entry["id"]}-{chat}', 'urgent': True,
                        'summary': f'escalation {entry["level"]}: {entry["status"]} {entry["alert"]}',
                        'payload': {'text': entry['text'] if entry['chat'] else
                                    f'{entry["text"]}\n  Nobody on call was reached: {entry["reason"]}'}})
        if self.told:
            self.oncall.write_log([{key: value for key, value in entry.items() if key not in ('text', 'chat')}
                                   for entry in self.told])
        return messages


def describe_log(entry):
    return (f'{format_time(entry["time"])}  {entry["policy"]}, level {entry["level"]} of {entry["levels"]}: '
            f'P{entry["priority"]} {entry["status"]} {entry["alert"]} ({entry["monitor"]})\n    '
            f'{entry["to"]}: {entry["person"] or "nobody"} ({entry["reason"]}), {entry["result"]}')
