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
Numbers of the dashboard: the alerts of this moment and a summary of the local history

Whatever is taken from the history is made by the functions of the reports, so both tell the same.

No GUI imports here: this module must stay importable without Qt.
"""

from collections import Counter, namedtuple
from datetime import datetime, timezone
from functools import lru_cache
import math

from Nagstamon.alert_cases import is_exact
from Nagstamon.helpers import STATES
from Nagstamon.priority import decide, load_rules
from Nagstamon.reports import describe_coverage, find_acknowledged, recurrence, response, summarize
from Nagstamon.sla import get_settings

HOUR, DAY = 3600, 86400
ZONES = {'local': None, 'utc': timezone.utc}

# handled is acknowledged or in downtime, stage is how far the team is, customer is empty if not mapped
Alert = namedtuple('Alert', ('monitor', 'host', 'service', 'status', 'priority', 'handled', 'stage', 'customer',
                                     'seconds'),
                   defaults=('new', '', None))
STAGE_ORDER = ('new', 'seen', 'working', 'waiting', 'validating', 'done')


# --- active alerts

@lru_cache(20000)
def get_priority(rules, monitor, host, service, status):
    """
    rules as they are configured - most alerts stay the same from one collection to the next
    """
    return decide(load_rules(rules), monitor, host, service, status)[0]


def count_alerts(alerts):
    return {**{kind: Counter(getattr(alert, kind) for alert in alerts)
               for kind in ('status', 'priority', 'monitor', 'stage', 'customer')},
            'unhandled': Counter(alert.monitor for alert in alerts if not alert.handled),
            'stage_monitor': Counter((alert.stage, alert.monitor) for alert in alerts),
            # nobody took it yet: still new and neither acknowledged nor in downtime
            'unattended': Counter(alert.priority for alert in alerts if alert.stage == 'new' and not alert.handled),
            'oldest_unattended': max((alert.seconds for alert in alerts if alert.stage == 'new' and not alert.handled
                                      and alert.seconds is not None), default=None)}


def format_age(seconds):
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    return ' '.join(part for part in (f'{days}d' if days else '', f'{hours}h' if hours else '',
                                      f'{rest // 60}m') if part)


def describe_team(counts, names):
    """
    how far the team is and for which customers - names are the texts of the stages
    """
    by_monitor = counts.get('stage_monitor', Counter())
    several = len({monitor for _, monitor in by_monitor}) > 1

    def split(stage):
        # the biggest first, then by name
        parts = sorted(((monitor, number) for (key, monitor), number in by_monitor.items() if key == stage and number),
                       key=lambda item: (-item[1], item[0].lower()))
        return f' ({", ".join(f"{monitor} {number}" for monitor, number in parts)})' if several and parts else ''

    stages = ', '.join(f'{names[stage]} {counts["stage"][stage]}{split(stage)}' for stage in STAGE_ORDER
                       if counts['stage'][stage])
    text = f'Stages: {stages}.' if stages else ''
    customers = counts['customer']
    if set(customers) - {''}:
        parts = [f'{name} {number}' for name, number in sorted(customers.items(), key=lambda item: item[0].lower())
                 if name]
        if customers['']:
            parts.append(f'not mapped {customers[""]}')
        text += f' Customers: {", ".join(parts)}.'
    unattended = counts.get('unattended')
    if unattended:
        text += ' Not attended: ' + ', '.join(f'P{priority} {number}' for priority, number in sorted(unattended.items()))
        oldest = counts.get('oldest_unattended')
        text += f', the oldest for {format_age(oldest)}.' if oldest is not None else '.'
    return text.strip()


def get_severity(status):
    return STATES.index(status) if status in STATES else len(STATES)


def pick(alerts, group):
    """
    alerts of a group like ('status', 'CRITICAL') or all of them, the most important ones first
    """
    return sorted((alert for alert in alerts if group is None or getattr(alert, group[0]) == group[1]),
                  key=lambda alert: (alert.priority, alert.handled, -get_severity(alert.status), alert[:3]))


# --- heatmap

def get_cell(moment, zone):
    time = datetime.fromtimestamp(moment, zone)
    return time.weekday(), time.hour


def split_hours(begin, end, zone):
    """
    weekday and hour with the seconds of every hour between two times - steps are made in real time, so an hour may be
    missing or come twice when the clock changes
    """
    while begin < end:
        time = datetime.fromtimestamp(begin, zone)
        stop = min(end, begin + HOUR - time.minute * 60 - time.second - time.microsecond / 1e6)
        if stop <= begin:
            # too close to the next hour to be represented
            stop = min(end, math.floor(begin) + 1)
        yield (time.weekday(), time.hour), stop - begin
        begin = stop


def make_heatmap(moments, unknown, coverage, since, until, zone):
    """
    number and observed part of every hour of the week, None if it does not belong to the period - unknown is the
    number of those which nobody knows the hour of
    """
    numbers = Counter(get_cell(moment, zone) for moment in moments)
    possible, observed = Counter(), Counter()
    for cell, seconds in split_hours(since, until, zone):
        possible[cell] += seconds * max(len(coverage), 1)
    for spans in coverage.values():
        for begin, end in spans:
            for cell, seconds in split_hours(begin, end, zone):
                observed[cell] += seconds
    cells = [[{'number': numbers[day, hour],
               'observed': round(observed[day, hour] / possible[day, hour], 4) if possible[day, hour] else None}
              for hour in range(24)] for day in range(7)]
    return {'cells': cells, 'unknown': unknown}


# --- trend

def get_begin(moment, zone, is_daily):
    return datetime.fromtimestamp(moment, zone).strftime('%Y-%m-%d' if is_daily else '%Y-%m-%d %H:00')


def make_trend(moments, coverage, since, until, zone):
    """
    number and observed part of every day of the period, or of every hour if it is one day - the oldest first, days in
    which nothing happened or was observed too
    """
    is_daily = until - since > DAY

    def add(begin, end, seconds, factor=1):
        for _, part in split_hours(begin, end, zone):
            # the middle is for sure within the hour, its begin may be rounded
            seconds[get_begin(begin + part / 2, zone, is_daily)] += part * factor
            begin += part
    possible, observed = Counter(), Counter()
    add(since, until, possible, max(len(coverage), 1))
    for spans in coverage.values():
        for begin, end in spans:
            add(begin, end, observed)
    numbers = Counter(get_begin(moment, zone, is_daily) for moment in moments)
    return [{'begin': begin, 'number': numbers[begin], 'observed': round(observed[begin] / possible[begin], 4)}
            for begin in possible]


# --- history

def make_overview(history, since, until, monitor, conf):
    """
    conf has the rules for the priority and the targets
    """
    coverage = history.coverage(since, until, monitor)
    cases = history.cases(since, until, monitor)
    arguments = cases, coverage, since, until, load_rules(conf.priority_rules), get_settings(conf), ()
    new = [case for case in cases if case['observed'] >= since and case['new']]
    acknowledged = find_acknowledged(cases, since)
    moments = {'new': [case['observed'] for case in new if case['seen_begin']],
               'acknowledged': [case['acknowledged'][1] for case in acknowledged if is_exact(case['acknowledged'])]}
    numbers = {'new': len(new), 'acknowledged': len(acknowledged)}
    return {'coverage': describe_coverage(coverage, since, until),
            'numbers': dict(summarize(cases, since)),
            'response': response(*arguments)[2][0],
            'ranking': recurrence(*arguments)[2][0],
            'heatmaps': {(metric, name): make_heatmap(found, numbers[metric] - len(found), coverage, since, until, zone)
                         for metric, found in moments.items() for name, zone in ZONES.items()},
            'trends': {(metric, name): make_trend(found, coverage, since, until, zone)
                       for metric, found in moments.items() for name, zone in ZONES.items()}}
