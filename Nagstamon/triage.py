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
Global triage rules: one place which tells what happens with which alerts, and which rule did it

- every rule has exactly one effect: display (hidden in the table), notify (no webhook, Telegram, reminder or
  escalation), ticket (no automatic ticket) or command (no automatic script)
- one effect never implies another: hiding does not silence a notice and nothing here ever tells the monitor anything
- rules are read from top to bottom, the first one which fits decides for its effect. An "allow" rule above makes
  an exception for what a "suppress" rule below would take
- a rule may end at a given time; an ended rule does nothing and says so
- every rule needs a reason and keeps its author
- a broken file never hides anything: it is reported and no rule applies

Stored in <configdir>/triage_rules.json. Customer and environment come from the catalog, the priority from the
priority rules or the user.

No GUI imports here: this module must stay importable without Qt.
"""

from datetime import datetime
from getpass import getuser
import json
from pathlib import Path
import re
import threading

from Nagstamon.health import write_file
from Nagstamon.numeric_filters import duration_seconds

RULES_FILE = 'triage_rules.json'
SCHEMA = 1
EFFECTS = ('display', 'notify', 'ticket', 'command')
EFFECT_NAMES = {'display': 'Hide in the table', 'notify': 'No notices', 'ticket': 'No automatic ticket',
                'command': 'No automatic script'}
ACTIONS = ('suppress', 'allow')
PATTERNS = ('monitor', 'host', 'service', 'group')
NAMES = ('customer', 'environment')
MAX_RULES, MAX_TEXT = 200, 300
NOTE = ('Read from top to bottom: the first rule which fits decides for its effect, an "allow" rule above makes an '
        'exception. One effect never brings another: hiding does not silence notices, and nothing here tells the '
        'monitor anything. Monitor, group, host and service are regular expressions; statuses and priorities are '
        'separated by commas; "until" looks like 2026-12-31 18:00. Every rule needs a reason. "No automatic ticket" '
        'is kept for when tickets are opened automatically. A new rule is off until "On" is ticked, and works from the '
        'next collection on.')
TIME_FORMAT = '%Y-%m-%d %H:%M'


class TriageError(Exception):
    """
    the text is meant for the user
    """


def get_text(entry, key, where, needed=False):
    value = entry.get(key, '')
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise TriageError(f'{where}: "{key}" has to be a text of up to {MAX_TEXT} characters.')
    value = ' '.join(value.split())
    if needed and not value:
        raise TriageError(f'{where}: "{key}" is missing.')
    return value


def check_rule(entry, number):
    if not isinstance(entry, dict):
        raise TriageError(f'Rule {number} has to be an object.')
    where = f'Rule {number}'
    rule = {'name': get_text(entry, 'name', where, True)}
    where = f'Rule "{rule["name"]}"'
    rule.update(effect=entry.get('effect'), action=entry.get('action', 'suppress'),
                enabled=entry.get('enabled', True) is not False,
                reason=get_text(entry, 'reason', where, True), author=get_text(entry, 'author', where),
                created=get_text(entry, 'created', where), until=get_text(entry, 'until', where))
    if rule['effect'] not in EFFECTS:
        raise TriageError(f'{where}: the effect has to be one of {", ".join(EFFECTS)}.')
    if rule['action'] not in ACTIONS:
        raise TriageError(f'{where}: the action has to be suppress or allow.')
    for key in ('created', 'until'):
        if rule[key]:
            try:
                datetime.strptime(rule[key], TIME_FORMAT)
            except ValueError as error:
                raise TriageError(f'{where}: "{key}" has to look like 2026-12-31 18:00.') from error
    for key in PATTERNS:
        rule[key] = get_text(entry, key, where)
        try:
            re.compile(rule[key])
        except re.error as error:
            raise TriageError(f'{where}: the expression for the {key} can not be used: {error}.') from error
    for key in NAMES:
        rule[key] = get_text(entry, key, where)
    statuses = entry.get('statuses', [])
    priorities = entry.get('priorities', [])
    if not isinstance(statuses, list) or not all(isinstance(status, str) for status in statuses):
        raise TriageError(f'{where}: "statuses" has to be a list of texts.')
    if not isinstance(priorities, list) or not all(type(value) is int and 1 <= value <= 5 for value in priorities):
        raise TriageError(f'{where}: "priorities" has to be a list of numbers from 1 to 5.')
    rule['statuses'] = [status.strip().upper() for status in statuses if status.strip()]
    rule['priorities'] = sorted(set(priorities))
    minutes = entry.get('min_minutes', 0)
    if type(minutes) is not int or not 0 <= minutes <= 525600:
        raise TriageError(f'{where}: "min_minutes" has to be a whole number of minutes.')
    rule['min_minutes'] = minutes
    if not any(rule[key] for key in (*PATTERNS, *NAMES, 'statuses', 'priorities')) and not minutes:
        raise TriageError(f'{where}: a rule without any condition would take every alert.')
    return rule


def check(data):
    """
    the same data in its complete form - nothing is taken over if a part of it is wrong
    """
    if not isinstance(data, dict) or not isinstance(data.get('rules'), list):
        raise TriageError('This is no file of triage rules.')
    if data.get('schema') != SCHEMA:
        raise TriageError('The rules were made by a newer version.' if type(data.get('schema')) is int and
                          data['schema'] > SCHEMA else 'This is no file of triage rules.')
    if len(data['rules']) > MAX_RULES:
        raise TriageError(f'Only {MAX_RULES} rules are possible.')
    return {'schema': SCHEMA, 'rules': [check_rule(entry, number) for number, entry in enumerate(data['rules'], 1)]}


class Rules:
    def __init__(self, data=None, problem=''):
        self.rules = tuple((data or {'rules': []})['rules'])
        self.problem = problem
        self.compiled = [{key: re.compile(rule[key], re.IGNORECASE) for key in PATTERNS if rule[key]}
                         for rule in self.rules]

    def is_active(self, rule, now):
        return rule['enabled'] and not (rule['until'] and now.strftime(TIME_FORMAT) >= rule['until'])

    def fits(self, number, facts):
        """
        facts: monitor, host, service, status, group, customer, environment, priority, duration (seconds or None)
        a condition on something which is not known does not fit
        """
        rule = self.rules[number]
        for key, pattern in self.compiled[number].items():
            if not pattern.search(str(facts.get(key) or '')):
                return False
        for key in NAMES:
            if rule[key] and rule[key].lower() != str(facts.get(key) or '').lower():
                return False
        if rule['statuses'] and str(facts.get('status', '')).upper() not in rule['statuses']:
            return False
        if rule['priorities'] and facts.get('priority') not in rule['priorities']:
            return False
        if rule['min_minutes']:
            seconds = facts.get('duration')
            if seconds is None or seconds < rule['min_minutes'] * 60:
                return False
        return True

    def decide(self, effect, facts, now=None):
        """
        the rule which decides for this effect, None if none - suppressed only if its action is suppress
        """
        now = now or datetime.now()
        for number, rule in enumerate(self.rules):
            if rule['effect'] == effect and self.is_active(rule, now) and self.fits(number, facts):
                return rule
        return None

    def suppresses(self, effect, facts, now=None):
        rule = self.decide(effect, facts, now)
        return rule if rule and rule['action'] == 'suppress' else None

    def explain(self, facts, now=None):
        """
        one line for every effect which is decided by a rule
        """
        lines = []
        for effect in EFFECTS:
            rule = self.decide(effect, facts, now)
            if rule:
                verb = EFFECT_NAMES[effect] if rule['action'] == 'suppress' else f'Allowed: {EFFECT_NAMES[effect]}'
                lines.append(f'{verb} - "{rule["name"]}": {rule["reason"]}')
        return lines

    def simulate(self, alerts, now=None):
        """
        what the rules would do to these facts, changes nothing - list of (facts, effect, rule)
        """
        found = []
        for facts in alerts:
            for effect in EFFECTS:
                rule = self.decide(effect, facts, now)
                if rule:
                    found.append((facts, effect, rule))
        return found

    def ended(self, now=None):
        now = now or datetime.now()
        return [rule for rule in self.rules if rule['enabled'] and not self.is_active(rule, now)]


def make_facts(conf, monitor, host, service, status, groups='', duration='', marks=None):
    """
    everything a rule may look at, out of the catalog, the priority and the alert
    """
    from Nagstamon.catalog import load
    from Nagstamon.incidents import get_priority
    catalog = load(conf.configdir)
    system = catalog.find(monitor, host, service)[0]
    customer = catalog.customer(monitor, host, service)[0]
    return {'monitor': monitor, 'host': host, 'service': service, 'status': status, 'group': groups or '',
            'customer': customer['name'] if customer else '', 'environment': system['environment'] if system else '',
            'priority': get_priority(conf, monitor, host, service, status, marks),
            'duration': duration_seconds(duration)}


# --- file

_cache, _lock = {}, threading.Lock()
# {monitor: number hidden by the rules in its last collection}
hidden = {}


def read(path):
    try:
        return Rules(check(json.loads(Path(path).read_text(encoding='utf-8-sig'))))
    except ValueError as error:
        raise TriageError(f'The file can not be read: {error}') from error
    except OSError as error:
        raise TriageError(f'The file can not be opened: {error}') from error


def load(config_dir):
    """
    the same rules for everybody until they are saved, none which tell their problem if the file is broken
    """
    path = Path(config_dir) / RULES_FILE
    try:
        state = path.stat()
        stamp = state.st_mtime_ns, state.st_size
    except OSError:
        stamp = None
    with _lock:
        known = _cache.get(path)
        if known is None or known[0] != stamp:
            try:
                rules = read(path) if stamp else Rules()
            except TriageError as error:
                rules = Rules(problem=str(error))
            known = _cache[path] = stamp, rules
        return known[1]


def save(config_dir, data):
    data = check(data)
    path = Path(config_dir) / RULES_FILE
    try:
        write_file(path, data)
    except OSError as error:
        raise TriageError(f'The rules could not be stored: {error}') from error
    # the file might look the same: two changes within one tick of the clock may have the same size
    with _lock:
        _cache.pop(path, None)
    return data


def suppresses(conf, effect, monitor, host, service, status, groups='', duration=''):
    """
    the rule which takes this effect away from the alert, None if none - quick if there are no rules
    """
    rules = load(conf.configdir)
    if not any(rule['effect'] == effect for rule in rules.rules):
        return None
    return rules.suppresses(effect, make_facts(conf, monitor, host, service, status, groups, duration))


# --- rules as the user writes them

def to_rule(entry):
    """
    a row of the table as a rule, texts which are no numbers are left for the check to refuse
    """
    rule = dict(entry)
    rule['statuses'] = [part.strip() for part in entry['statuses'].split(',') if part.strip()]
    priorities = []
    for part in entry['priorities'].replace('P', '').replace('p', '').split(','):
        part = part.strip()
        if part:
            priorities.append(int(part) if part.isdigit() else part)
    rule['priorities'] = priorities
    minutes = entry['min_minutes'].strip()
    rule['min_minutes'] = int(minutes) if minutes.isdigit() else (minutes or 0)
    if not rule['author']:
        rule['author'] = getuser()
    if not rule.get('created'):
        rule['created'] = datetime.now().strftime(TIME_FORMAT)
    return rule


def to_row(rule):
    return {**rule, 'statuses': ', '.join(rule['statuses']),
            'priorities': ', '.join(f'P{value}' for value in rule['priorities']),
            'min_minutes': str(rule['min_minutes'] or '')}


def describe_ended(rules):
    ended = rules.ended()
    return 'Ended, they do nothing anymore: ' + ', '.join(rule['name'] for rule in ended) if ended else ''


def describe_preview(conf, problems, rules):
    """
    lines about what the rules would do now - nothing is stored or changed
    """
    facts = [make_facts(conf, problem['server'], problem['host'], problem['service'], problem['status'],
                        duration=problem['duration']) for problem in problems]
    counts, lines = {}, []
    for alert, effect, rule in rules.simulate(facts):
        counts[effect, rule['action']] = counts.get((effect, rule['action']), 0) + 1
        target = alert['host'] + (f' / {alert["service"]}' if alert['service'] else '')
        lines.append(f'{rule["action"]:8} {EFFECT_NAMES[effect]:22} {target} ({alert["monitor"]}) - "{rule["name"]}"')
    summary = ', '.join(f'{EFFECT_NAMES[effect]}: {number}' + (' allowed' if action == 'allow' else '')
                        for (effect, action), number in sorted(counts.items()))
    return list(filter(None, (f'{len(problems)} current alerts. {summary or "No rule fits to any of them."}',
                              describe_ended(rules), *lines)))
