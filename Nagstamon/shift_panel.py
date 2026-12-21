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
Queue of the shift: which open alerts wait for whom, by stage, incident, priority and responsible

The most important first: priority, then not yet handled ones, then the least time left for the SLA, then the worst
state, then the oldest. Alerts of the same incident stay together at the place of their most important one.

No GUI imports here.
"""

from collections import Counter, namedtuple

from Nagstamon.alert_marks import STAGES
from Nagstamon.dashboard import get_severity

# seconds is how long the alert exists, None if unknown - sla the text and remaining the seconds left, infinite without
# a target - tickets are texts - incident is its ID or None
Entry = namedtuple('Entry', ('monitor', 'host', 'service', 'status', 'priority', 'seconds', 'sla', 'remaining',
                             'responsible', 'stage', 'handled', 'tickets', 'incident'))
Group = namedtuple('Group', ('incident', 'entries'))

# less time than this for the target
RISK_SECONDS = 15 * 60
FILTERS = {'mine': lambda entry, me: entry.responsible.lower() == me.lower(),
           'nobody': lambda entry, me: not entry.responsible,
           'risk': lambda entry, me: entry.remaining <= RISK_SECONDS,
           'ticket': lambda entry, me: bool(entry.tickets)}


def fits(entry, chosen, me):
    """
    one of the chosen stages, if any, and all of the other chosen filters
    """
    stages = chosen & set(STAGES)
    return (not stages or entry.stage in stages) and all(FILTERS[name](entry, me) for name in chosen - stages)


def count(entries, me):
    found = Counter(entry.stage for entry in entries)
    found.update({name: sum(test(entry, me) for entry in entries) for name, test in FILTERS.items()})
    return found


def get_rank(entry):
    return (entry.priority, entry.handled, entry.remaining, -get_severity(entry.status), -(entry.seconds or 0),
            entry[:3])


def make_queue(entries):
    groups = {}
    for entry in sorted(entries, key=get_rank):
        # without an incident every alert is on its own
        groups.setdefault(entry.incident or entry[:3], []).append(entry)
    return [Group(found[0].incident if len(found) > 1 else None, tuple(found)) for found in groups.values()]


def summarize(group):
    """
    what the line of an incident tells about its alerts
    """
    entries = group.entries
    stages = {entry.stage for entry in entries}
    return {'priority': min(entry.priority for entry in entries),
            'status': max((entry.status for entry in entries), key=get_severity),
            'seconds': max((entry.seconds or 0 for entry in entries)),
            # the one with the least time left
            'sla': min(entries, key=lambda entry: entry.remaining).sla,
            'stages': tuple(stage for stage in STAGES if stage in stages),
            'responsibles': tuple(sorted({entry.responsible for entry in entries} - {''}, key=str.lower)),
            'nobody': sum(not entry.responsible for entry in entries),
            'tickets': tuple(dict.fromkeys(ticket for entry in entries for ticket in entry.tickets))}
