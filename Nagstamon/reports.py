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
Reports out of the local history: recurrence, response times, availability and a summary of a shift

A report is a plain dictionary with a few facts and tables, so it can be shown and stored in any format. Every
report tells how much of the time was observed. Messages and comments never get into a report.

No GUI imports here: this module must stay importable without Qt.
"""

from collections import Counter
from datetime import datetime
import math
from statistics import mean, median
import time

from Nagstamon.alert_cases import intersect, is_exact, merge, total
from Nagstamon.alert_marks import is_worse
from Nagstamon.history import ACTIONS
from Nagstamon.priority import decide, load_rules, PRIORITIES
from Nagstamon.sla import evaluate, get_settings, KINDS

# states in which a host or service does not do its work
UNAVAILABLE = ('DOWN', 'UNREACHABLE', 'DISASTER', 'CRITICAL', 'HIGH')
NOTHING = '-'


# --- texts

def format_minute(seconds):
    return datetime.fromtimestamp(seconds).strftime('%Y-%m-%d %H:%M')


def format_seconds(seconds):
    """
    spreadsheets are able to calculate with it
    """
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02}:{seconds:02}'


def percent(part, whole):
    """
    never rounded up - 100 % are really all
    """
    return f'{math.floor(part / whole * 10000 + 1e-6) / 100:.2f} %' if whole else NOTHING


def format_zone(seconds):
    offset = datetime.fromtimestamp(seconds).astimezone().strftime('%z')
    return f'UTC{offset[:3]}:{offset[3:5]}'


# --- parts

def make_table(title, headers, rows, alerts=None):
    """
    alerts are monitor, host and service of every row to find its events
    """
    return {'title': title, 'headers': list(headers), 'rows': [list(row) for row in rows], 'alerts': alerts}


def get_alert(case):
    return case['monitor'], case['host'], case['service']


def get_worst(case):
    worst = case['states'][0][1]
    for _, status in case['states']:
        if status != 'UNKNOWN' and is_worse(status, worst):
            worst = status
    return worst


def get_priority(case, rules):
    return case['priority'] or decide(rules, *get_alert(case), get_worst(case))[0]


def get_end(case, until):
    return case['ended'][1] if case['ended'] else until


def describe_coverage(coverage, since, until):
    """
    observed part of the period
    """
    observed = sum(total(spans) for spans in coverage.values())
    return percent(observed, (until - since) * len(coverage)) if coverage else 'nothing observed'


def observed_table(coverage, since, until):
    rows = []
    for monitor, spans in coverage.items():
        gaps = [after[0] - before[1] for before, after in zip([(since, since)] + spans, spans + [(until, until)])]
        gaps = [gap for gap in gaps if gap > 0]
        rows.append((monitor, percent(total(spans), until - since), len(gaps),
                     format_seconds(max(gaps)) if gaps else NOTHING))
    return make_table('Observed time', ('Monitor', 'Observed', 'Gaps', 'Longest gap'), rows)


# --- reports

def rank(keys):
    """
    the most frequent ones first
    """
    return sorted(Counter(keys).items(), key=lambda item: (-item[1], item[0]))


def recurrence(cases, coverage, since, until, rules, settings, actions):
    came = [case for case in cases if case['observed'] >= since]
    cases = [case for case in came if case['new']]
    old = len(came) - len(cases)
    last = {}
    for case in cases:
        last[get_alert(case)] = max(case['observed'], last.get(get_alert(case), 0))
    ranking = rank(map(get_alert, cases))
    tables = [make_table('Alerts', ('Occurrences', 'Monitor', 'Host', 'Service', 'Last time'),
                         [(number, *alert, format_minute(last[alert])) for alert, number in ranking],
                         [alert for alert, _ in ranking])]
    for title, headers, keys in (
            ('Hosts', ('Monitor', 'Host'), [get_alert(case)[:2] for case in cases]),
            ('Services on all hosts', ('Service',), [(case['service'],) for case in cases if case['service']]),
            ('Monitors', ('Monitor',), [(case['monitor'],) for case in cases])):
        tables.append(make_table(title, ('Occurrences', *headers), [(number, *key) for key, number in rank(keys)]))
    notes = [f'Occurrences in total: {len(cases)}. An alert counts every time it comes again. Collections, other states '
             'and changed messages of the same problem do not count.']
    if old:
        notes.append(f'{old} alert{"s were" if old > 1 else " was"} already there when the observation began and '
                     'therefore not counted.')
    return 'Recurrence', notes, tables


def measure(spans):
    """
    mean and median of exactly known times
    """
    return (format_seconds(mean(spans)), format_seconds(median(spans))) if spans else (NOTHING, NOTHING)


def response_row(name, cases):
    def is_measurable(case, key):
        return case['start_known'] and is_exact(case[key])

    columns = []
    for key in ('acknowledged', 'ended'):
        found = [case for case in cases if case[key]]
        columns += [len(found), *measure([case[key][0] - case['start'] for case in found if is_measurable(case, key)])]
    inexact = sum(any(case[key] and not is_measurable(case, key) for key in ('acknowledged', 'ended')) for case in cases)
    return (name, len(cases), *columns, sum(not case['ended'] for case in cases), inexact)


def response(cases, coverage, since, until, rules, settings, actions):
    cases = [case for case in cases if case['observed'] >= since]
    groups = {priority: [] for priority in PRIORITIES}
    for case in cases:
        groups[get_priority(case, rules)].append(case)
    tables = [make_table('Response times', (
        'Priority', 'Alerts', 'Acknowledged', 'Mean time to acknowledge', 'Median time to acknowledge', 'Recovered',
        'Mean time to recover', 'Median time to recover', 'Still open', 'Not measurable'),
        [response_row(f'P{priority}', found) for priority, found in groups.items() if found] +
        [response_row('All', cases)])]
    rows = []
    for priority, found in groups.items():
        target = settings.targets.get(priority)
        if not found or not target:
            continue
        for kind, (_, name) in KINDS.items():
            if target[kind]:
                states = Counter(state['state'] for case in found for state in evaluate(case, priority, settings, until)
                                 if state['kind'] == kind)
                rows.append((f'P{priority}', f'{name} within {format_seconds(target[kind])}', states['met'],
                             states['missed'] + states['overdue'], states['running'], states['not needed'],
                             states['unknown']))
    if rows:
        tables.append(make_table('SLA', ('Priority', 'Target', 'Met', 'Missed', 'Still running', 'Not needed',
                                         'Unknown'), rows))
    return 'Response times', [
        'Alerts which were first seen within the period. Times count around the clock, from the beginning the monitor '
        'tells to the first acknowledgement seen in the monitor and until the alert was gone.',
        'An alert which is gone has recovered or is not reported anymore, the monitor does not tell which. Times without '
        'an observation shortly before are not measurable and left out of mean and median.',
        'The priority follows the current rules and the worst status.'], tables


def get_state_spans(case, until, states):
    times = [moment for moment, _ in case['states'][1:]] + [get_end(case, until)]
    return [(begin, stop) for (begin, status), stop in zip(case['states'], times) if status in states and begin < stop]


def availability(cases, coverage, since, until, rules, settings, actions):
    found = {}
    for case in cases:
        bad, ignored, problems = found.setdefault(get_alert(case), ([], [], []))
        spans = get_state_spans(case, until, UNAVAILABLE)
        bad.extend(spans)
        problems.extend(spans[:1])
        ignored.extend(get_state_spans(case, until, ('UNKNOWN',)))
        ignored.extend((begin, get_end(case, until) if stop is None else stop) for begin, stop in case['downtimes'])
    rows = []
    for alert, (bad, ignored, problems) in found.items():
        observed = coverage.get(alert[0], [])
        ignored = intersect(merge(ignored), observed)
        bad = intersect(merge(bad), observed)
        bad_seconds = total(bad) - total(intersect(bad, ignored))
        counted = total(observed) - total(ignored)
        # the worst ones first, those without a number at the end
        rows.append((1 - bad_seconds / counted if counted else 2, alert,
                     (*alert, percent(counted - bad_seconds, counted), percent(total(observed), until - since),
                      format_seconds(bad_seconds), format_seconds(total(ignored)), len(problems))))
    rows.sort(key=lambda row: row[:2])
    return 'Availability', [
        'Availability = 1 - unavailable time / (observed time - time not counted).',
        f'Unavailable is the time as {", ".join(UNAVAILABLE)}. Not counted are downtimes and UNKNOWN. Times without '
        'observation are in neither of them.',
        'Only hosts and services which had an alert within the period are listed. This is what this computer has seen '
        'and no official SLA.'], [
        make_table('Availability', ('Monitor', 'Host', 'Service', 'Availability', 'Observed', 'Unavailable',
                                    'Not counted', 'Problems'), [row for _, _, row in rows],
                   [alert for _, alert, _ in rows])]


def find_acknowledged(cases, since):
    """
    acknowledged within the period and not already when they were first seen
    """
    return [case for case in cases if case['acknowledged'] and
            case['acknowledged'][1] >= since and case['acknowledged'][1] > case['observed']]


def summarize(cases, since):
    came = [case for case in cases if case['observed'] >= since]
    ended = sum(case['ended'] is not None for case in cases)
    return (('Open at the beginning', len(cases) - len(came)),
            ('New', sum(case['new'] for case in came)),
            ('First seen, may be older', sum(not case['new'] for case in came)),
            ('Acknowledged', len(find_acknowledged(cases, since))),
            ('Status changes', sum(moment >= since for case in cases for moment, _ in case['states'][1:])),
            ('Changed messages', sum(moment >= since for case in cases for moment in case['revisions'])),
            ('Recovered or not reported anymore', ended),
            ('Open at the end', len(cases) - ended))


def shift(cases, coverage, since, until, rules, settings, actions):
    ended = [case for case in cases if case['ended']]
    still_open = [case for case in cases if not case['ended']]

    def list_cases(title, found, *others):
        found = sorted(found, key=lambda case: (get_priority(case, rules), case['start'], get_alert(case)))
        return make_table(title, ('Priority', 'Monitor', 'Host', 'Service', 'Status', 'Since',
                                  *(name for name, _ in others)),
                          [(f'P{get_priority(case, rules)}', *get_alert(case), case['states'][-1][1],
                            ('' if case['start_known'] else 'before ') + format_minute(case['start']),
                            *(tell(case) for _, tell in others)) for case in found],
                          [get_alert(case) for case in found])

    return 'Shift report', [
        'Open at the beginning + new + first seen - recovered = open at the end.',
        'The priority follows the current rules and the worst status.'], [
        make_table('Summary', ('What', 'Number'), summarize(cases, since)),
        list_cases('Open at the end', still_open,
                   ('Acknowledged', lambda case: 'yes' if case['acknowledged'] else 'no'),
                   ('Downtime', lambda case: 'yes' if case['downtimes'] and case['downtimes'][-1][1] is None else 'no')),
        list_cases('Recovered or not reported anymore', ended,
                   ('Until', lambda case: format_minute(case['ended'][1]))),
        make_table('Actions', ('Action', 'By', 'Outcome', 'Number'),
                   [(ACTIONS.get(action, action), author, outcome, number)
                    for action, author, outcome, number in actions])]


REPORTS = {'recurrence': recurrence, 'response': response, 'availability': availability, 'shift': shift}


def make_report(history, kind, since, until, monitor, conf):
    """
    conf has the rules for the priority and the targets
    """
    coverage = history.coverage(since, until, monitor)
    title, notes, tables = REPORTS[kind](history.cases(since, until, monitor), coverage, since, until,
                                         load_rules(conf.priority_rules), get_settings(conf),
                                         history.actions(since, until, monitor) if kind == 'shift' else ())
    return {'title': title,
            'period': f'{format_minute(since)} to {format_minute(until)}',
            'time_zone': format_zone(until),
            'generated': format_minute(time.time()),
            'monitor': monitor or 'All monitors',
            'coverage': describe_coverage(coverage, since, until),
            'notes': notes,
            'tables': tables + [observed_table(coverage, since, until)]}
