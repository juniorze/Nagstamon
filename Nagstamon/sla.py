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
Time left to acknowledge and to solve an alert

- every priority has its own targets, counted all the time or only in the service hours
- service hours are local time, so days with a changed clock are as long as they really are
- a downtime only stops the clock if the user wants that
- what is not known is told as unknown and never as met

Stored as JSON text in nagstamon.conf. No GUI imports here.
"""

from collections import namedtuple
from datetime import date, datetime, timedelta
from functools import lru_cache
import json

from Nagstamon.alert_cases import merge, total
from Nagstamon.priority import PRIORITIES

KINDS = {'acknowledge': ('Ack', 'Acknowledge'), 'resolve': ('Solve', 'Resolve')}
MAX_MINUTES = 60 * 24 * 365
# part of the target which is left when it gets urgent
NEAR = 0.25

# zone is only another one than the local one in tests
Calendar = namedtuple('Calendar', ('days', 'start', 'end', 'holidays', 'zone'),
                      defaults=(frozenset(range(5)), '08:00', '18:00', frozenset(), None))
Settings = namedtuple('Settings', ('targets', 'calendar', 'pause_downtime'))


# --- settings

def load(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def is_seconds(value):
    return type(value) is int and 0 <= value <= MAX_MINUTES * 60


@lru_cache(8)
def load_targets(text):
    """
    {priority: {'acknowledge': seconds, 'resolve': seconds, 'service_hours': bool}}, 0 seconds are no target
    """
    return {int(key): {'acknowledge': entry['acknowledge'], 'resolve': entry['resolve'],
                       'service_hours': entry.get('service_hours') is True}
            for key, entry in load(text).items()
            if key in map(str, PRIORITIES) and isinstance(entry, dict) and
            is_seconds(entry.get('acknowledge')) and is_seconds(entry.get('resolve'))}


def save_targets(targets):
    return json.dumps(targets) if any(target['acknowledge'] or target['resolve'] for target in targets.values()) else ''


def parse_time(text):
    return datetime.strptime(text, '%H:%M').time()


def parse_holidays(text):
    return frozenset(date.fromisoformat(part.strip()) for part in text.split(',') if part.strip())


def find_calendar_problem(text):
    for part in text.split(','):
        try:
            parse_holidays(part)
        except ValueError:
            return f'"{part.strip()}" is no date like 2026-12-25.'
    return ''


@lru_cache(8)
def load_calendar(text):
    data = load(text)
    try:
        days = frozenset(data['days'])
        if not days <= frozenset(range(7)):
            return Calendar()
        return Calendar(days, parse_time(data['start']).strftime('%H:%M'), parse_time(data['end']).strftime('%H:%M'),
                        parse_holidays(','.join(data['holidays'])))
    except (KeyError, TypeError, ValueError):
        return Calendar()


def save_calendar(calendar):
    return json.dumps({'days': sorted(calendar.days), 'start': calendar.start, 'end': calendar.end,
                       'holidays': sorted(day.isoformat() for day in calendar.holidays)})


def get_settings(conf):
    return Settings(load_targets(conf.sla_targets), load_calendar(conf.sla_calendar), conf.sla_pause_downtime is True)


# --- time

@lru_cache(4000)
def service_day(day, calendar):
    """
    service hours of one day, None if there are none - a shift over midnight belongs to the day it starts at
    """
    if day.weekday() not in calendar.days or day in calendar.holidays:
        return None
    opens, closes = parse_time(calendar.start), parse_time(calendar.end)
    until = day if closes > opens else day + timedelta(days=1)
    return tuple(datetime.combine(begin, moment, calendar.zone).timestamp()
                 for begin, moment in ((day, opens), (until, closes)))


def service_spans(begin, end, calendar):
    spans = []
    day = datetime.fromtimestamp(begin, calendar.zone).date() - timedelta(days=1)
    last = datetime.fromtimestamp(end, calendar.zone).date()
    while day <= last:
        hours = service_day(day, calendar)
        if hours and max(begin, hours[0]) < min(end, hours[1]):
            spans.append((max(begin, hours[0]), min(end, hours[1])))
        day += timedelta(days=1)
    return spans


def worked(begin, end, calendar=None, pauses=()):
    """
    seconds which count between two times, calendar is None if all of them do
    """
    if end <= begin:
        return 0
    spans = service_spans(begin, end, calendar) if calendar else [(begin, end)]
    closed = merge((max(begin, start), end if stop is None else min(end, stop)) for start, stop in pauses
                   if start < end and (stop is None or stop > begin))
    seconds = total(spans)
    for start, stop in closed:
        seconds -= total((max(start, first), min(stop, last)) for first, last in spans
                         if max(start, first) < min(stop, last))
    return seconds


# --- state

def evaluate(case, priority, settings, now):
    """
    state of both targets: running, overdue, met, missed, unknown or not needed
    """
    states = []
    target = settings.targets.get(priority)
    if not case or not target:
        return states
    calendar = settings.calendar if target['service_hours'] else None
    pauses = case['downtimes'] if settings.pause_downtime else ()

    def elapsed(until):
        return worked(case['start'], until, calendar, pauses)

    for kind in KINDS:
        seconds = target[kind]
        if not seconds:
            continue
        done = case['acknowledged'] if kind == 'acknowledge' else case['ended']
        state = {'kind': kind, 'target': seconds, 'start_known': case['start_known'], 'remaining': None, 'near': False,
                 'paused': False}
        if done is None and kind == 'acknowledge' and case['ended'] is not None:
            # nobody had to do it anymore, but it may have been too late already
            state['state'] = 'missed' if elapsed(case['ended'][0]) > seconds else 'not needed'
        elif done is not None:
            earliest, latest = elapsed(done[0]), elapsed(done[1])
            # it may have begun earlier than known
            state['state'] = 'missed' if earliest > seconds else \
                'met' if latest <= seconds and case['start_known'] else 'unknown'
        else:
            state['remaining'] = seconds - elapsed(now)
            state['state'] = 'running' if state['remaining'] >= 0 else 'overdue'
            state['near'] = state['remaining'] <= seconds * NEAR
            # the next second does not count
            state['paused'] = worked(now, now + 1, calendar, pauses) == 0
        states.append(state)
    return states


def short_duration(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f'{minutes}m'
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f'{hours}h {minutes}m' if minutes else f'{hours}h'
    days, hours = divmod(hours, 24)
    return f'{days}d {hours}h' if hours else f'{days}d'


def most_urgent(states):
    """
    the target with the least time left and its text, None if nothing has to be done
    """
    waiting = [state for state in states if state['remaining'] is not None]
    if not waiting:
        return None
    state = min(waiting, key=lambda state: state['remaining'])
    remaining = state['remaining']
    state['text'] = ('~' if not state['start_known'] else '') + ('⚠ ' if state['near'] else '') + \
        KINDS[state['kind']][0] + (f' in {short_duration(remaining)}' if remaining >= 0 else
                                   f' overdue {short_duration(-remaining)}') + (' (paused)' if state['paused'] else '')
    return state


def explain(state):
    text = f'{KINDS[state["kind"]][1]} within {short_duration(state["target"])}'
    if not state['start_known']:
        text += ', counted from when it was first seen, it may be older'
    if state['paused']:
        text += ', not counted at the moment'
    return text
