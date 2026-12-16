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
Cases: one problem from its beginning to its end, made out of the events of the local history

An incident of the history becomes several cases if the monitor reported a new problem of the same name meanwhile.
Times which nobody observed are not invented: every end of a step has a range from the last time it was not yet
there to the first time it was seen.

No GUI imports here: this module must stay importable without Qt.
"""

import re

PRIORITY = re.compile(r'P([1-5])\b')

# what has to be read to build cases
CASE_KINDS = ('opened', 'replaced', 'status', 'revision', 'acknowledged', 'unacknowledged', 'downtime', 'downtime_end',
              'resolved')


# --- spans of time are sorted lists of (begin, end) without overlap

def merge(spans):
    merged = []
    for begin, end in sorted(spans):
        if merged and begin <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((begin, end))
    return merged


def intersect(first, second):
    found, one, two = [], 0, 0
    while one < len(first) and two < len(second):
        begin, end = max(first[one][0], second[two][0]), min(first[one][1], second[two][1])
        if begin < end:
            found.append((begin, end))
        if first[one][1] < second[two][1]:
            one += 1
        else:
            two += 1
    return found


def total(spans):
    return sum(end - begin for begin, end in spans)


# --- cases

def open_case(incident, event, gap):
    observed, before, source_time = event['observed'], event['not_before'], event['source_time']
    seen_begin = before is not None and observed - before <= gap
    return {'monitor': incident['monitor'], 'site': incident['site'], 'host': incident['host'],
            'service': incident['service'], 'incident': incident['id'], 'observed': observed,
            # it did not exist at the observation before
            'new': before is not None,
            # somebody looked shortly before, so the time is known
            'seen_begin': seen_begin,
            'start': observed if source_time is None else min(source_time, observed),
            'start_known': source_time is not None or seen_begin,
            'states': [(observed, event['status'])], 'revisions': [], 'downtimes': [], 'priority': None,
            # ranges of time, None if it did not happen
            'acknowledged': None, 'ended': None}


def get_range(event, case, gap):
    """
    when something happened - exactly enough if somebody looked shortly before
    """
    observed, before = event['observed'], event['not_before']
    if before is not None and observed - before <= gap and observed > case['observed']:
        return observed, observed
    return case['start'] if before is None else max(case['start'], before), observed


def is_exact(span):
    return span is not None and span[0] == span[1]


def build_cases(incident, events, gap, until=None):
    """
    cases of one incident as they were known at the time until
    """
    cases, case, acknowledged = [], None, False
    for event in events:
        kind, observed = event['kind'], event['observed']
        if until is not None and observed > until:
            break
        if case is None or kind == 'replaced':
            downtimes, priority = [], None
            if case is not None:
                case['ended'] = get_range(event, case, gap)
                priority = case['priority']
                if case['downtimes'] and case['downtimes'][-1][1] is None:
                    case['downtimes'][-1] = case['downtimes'][-1][0], observed
                    downtimes = [(observed, None)]
            case = open_case(incident, event, gap)
            case.update(downtimes=downtimes, priority=priority)
            # nobody knows when, only if
            case['acknowledged'] = (case['start'], observed) if acknowledged else None
            cases.append(case)
            if kind in ('opened', 'replaced'):
                continue
        if kind == 'status':
            case['states'].append((observed, event['status']))
        elif kind == 'revision':
            case['revisions'].append(observed)
        elif kind == 'acknowledged':
            acknowledged = True
            if case['acknowledged'] is None:
                # the first one counts
                case['acknowledged'] = get_range(event, case, gap)
        elif kind == 'unacknowledged':
            acknowledged = False
            if observed == case['observed']:
                # belonged to the problem before
                case['acknowledged'] = None
        elif kind == 'downtime':
            case['downtimes'].append((observed, None))
        elif kind == 'downtime_end':
            if case['downtimes'] and case['downtimes'][-1][1] is None:
                case['downtimes'][-1] = case['downtimes'][-1][0], observed
        elif kind == 'resolved':
            case['ended'] = get_range(event, case, gap)
        elif kind == 'action' and event['previous'] == 'priority':
            found = PRIORITY.match(event['text'])
            case['priority'] = int(found.group(1)) if found else None
    return cases
