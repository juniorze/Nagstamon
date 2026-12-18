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
Alerts snoozed, pinned, taken over or given another priority by the user - only known to this Nagstamon, the monitors are never told

An alert is identified by monitor, host and service. Marks are stored in <configdir>/alert_marks.json,
every start and end of a snooze, every priority, every responsible and every stage is written to
<configdir>/agent_actions.log.

The stage tells how far the team is with an alert: new, seen, working, waiting, validating or done. It is independent of
the monitor and of tickets: changing it never acknowledges, assigns or tells the monitor anything, "done" does not end
a problem, and it is never changed because time went by. When the problem is over, the stage is forgotten, so the next
occurrence is new again.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import sys
import threading
import time
from pathlib import Path

from Nagstamon.agent_api import append_action_log
from Nagstamon.health import write_file
from Nagstamon.helpers import STATES
from Nagstamon.log_sanitizer import print_exc
from Nagstamon.priority import PRIORITIES

MARKS_FILE = 'alert_marks.json'
SOURCE = 'window'
MAX_SNOOZE_SECONDS = 7 * 86400
# how long a pin waits for its alert to come back
PIN_DAYS = 30
# the clock may be corrected a little
CLOCK_TOLERANCE = 60
MAX_NAME = 60
MAX_REASON = 200
NEW, SEEN, WORKING, WAITING, VALIDATING, DONE = 'new', 'seen', 'working', 'waiting', 'validating', 'done'
STAGES = (NEW, SEEN, WORKING, WAITING, VALIDATING, DONE)
STAGE_NAMES = {NEW: 'New', SEEN: 'Seen', WORKING: 'Working on it', WAITING: 'Waiting', VALIDATING: 'Validating',
               DONE: 'Done'}


def is_worse(status, snoozed_status):
    """
    everything which is not clearly the same or better needs attention again
    """
    if status == snoozed_status:
        return False
    if status == 'UNKNOWN' or status not in STATES or snoozed_status not in STATES:
        return True
    return STATES.index(status) > STATES.index(snoozed_status)


class AlertMarks:
    """
    used by the window and by all collecting threads
    """

    def __init__(self, config_dir, clock=time.time):
        self.config_dir = Path(config_dir)
        self.clock = clock
        self.lock = threading.Lock()
        self.snoozes, self.pins, self.priorities, self.owners = {}, {}, {}, {}
        self.stages = {}
        self.load()

    def load(self):
        """
        a broken file or entry never hides an alert
        """
        try:
            data = json.loads((self.config_dir / MARKS_FILE).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for name, marks, texts, numbers in (
                ('snoozes', self.snoozes, ('server', 'host', 'service', 'status', 'reason'), ('created', 'until')),
                ('pins', self.pins, ('server', 'host', 'service'), ('seen',)),
                ('priorities', self.priorities, ('server', 'host', 'service', 'reason'), ('created', 'priority')),
                ('responsibles', self.owners, ('server', 'host', 'service', 'name'), ('created',)),
                ('stages', self.stages, ('server', 'host', 'service', 'stage', 'operator', 'reason'), ('created',))):
            entries = data.get(name)
            for entry in entries if isinstance(entries, list) else ():
                if isinstance(entry, dict) and all(isinstance(entry.get(key), str) for key in texts) and \
                        all(type(entry.get(key)) in (int, float) for key in numbers) and \
                        entry.get('priority', 1) in PRIORITIES and entry.get('stage', NEW) in STAGES:
                    marks[entry['server'], entry['host'], entry['service']] = entry

    def save(self, snoozes, pins, priorities=None, owners=None, stages=None):
        """
        nothing changes if it can not be stored
        """
        priorities = self.priorities if priorities is None else priorities
        owners = self.owners if owners is None else owners
        stages = self.stages if stages is None else stages
        write_file(self.config_dir / MARKS_FILE, {'snoozes': list(snoozes.values()), 'pins': list(pins.values()),
                                                  'priorities': list(priorities.values()),
                                                  'responsibles': list(owners.values()),
                                                  'stages': list(stages.values())})
        self.snoozes, self.pins, self.priorities, self.owners = snoozes, pins, priorities, owners
        self.stages = stages

    def log(self, action, entry, outcome):
        request = {'action': action, 'server': entry['server'], 'host': entry['host'], 'service': entry['service'],
                   'comment': entry['reason']}
        if 'until' in entry:
            request['minutes'] = int((entry['until'] - entry['created']) // 60)
        try:
            append_action_log(self.config_dir, request, source=SOURCE, outcome=outcome)
        except OSError:
            print_exc(file=sys.stdout)

    def snooze(self, alerts, seconds, reason):
        """
        alerts are (server, host, service, status)
        """
        now = self.clock()
        until = now + min(seconds, MAX_SNOOZE_SECONDS)
        entries = {(server, host, service): {'server': server, 'host': host, 'service': service, 'status': status,
                                             'reason': reason, 'created': now, 'until': until}
                   for server, host, service, status in alerts}
        with self.lock:
            self.save({**self.snoozes, **entries}, self.pins)
        for entry in entries.values():
            self.log('snooze', entry, 'confirmed')

    def wake(self, keys):
        with self.lock:
            ended = [self.snoozes[key] for key in keys if key in self.snoozes]
            if ended:
                self.save({key: entry for key, entry in self.snoozes.items() if entry not in ended}, self.pins)
        for entry in ended:
            self.log('snooze_end', entry, 'cancelled')

    def snoozed(self):
        """
        all of them, including expired ones whose monitor was not asked again yet
        """
        return sorted(self.snoozes.values(), key=lambda entry: entry['until'])

    def is_active(self, entry):
        return entry['created'] - CLOCK_TOLERANCE <= self.clock() < entry['until']

    def is_snoozed(self, server, host, service, status):
        entry = self.snoozes.get((server, host, service))
        return entry is not None and self.is_active(entry) and not is_worse(status, entry['status'])

    def update(self, server, alerts):
        """
        a monitor told all of its alerts as {(host, service): status} - end what is over
        """
        ended = []
        now = self.clock()
        with self.lock:
            snoozes, pins = dict(self.snoozes), {}
            for key, entry in self.snoozes.items():
                if key[0] != server:
                    continue
                status = alerts.get(key[1:])
                outcome = ('recovered' if status is None else 'expired' if not self.is_active(entry) else
                           'worse' if is_worse(status, entry['status']) else None)
                if outcome:
                    ended.append((snoozes.pop(key), outcome))
            refresh = False
            for key, entry in self.pins.items():
                if key[0] == server and key[1:] in alerts and now - entry['seen'] > 86400:
                    # once a day is enough
                    entry, refresh = {**entry, 'seen': now}, True
                if now - entry['seen'] > PIN_DAYS * 86400:
                    refresh = True
                else:
                    pins[key] = entry
            # an adjusted priority, the responsible and the stage belong to the problem they were made for
            priorities, owners, stages = ({key: entry for key, entry in entries.items()
                                           if key[0] != server or key[1:] in alerts}
                                          for entries in (self.priorities, self.owners, self.stages))
            if ended or refresh or len(priorities) < len(self.priorities) or len(owners) < len(self.owners) or \
                    len(stages) < len(self.stages):
                try:
                    self.save(snoozes, pins, priorities, owners, stages)
                except OSError:
                    print_exc(file=sys.stdout)
                    self.snoozes, self.pins, self.priorities, self.owners = snoozes, pins, priorities, owners
                    self.stages = stages
        for entry, outcome in ended:
            self.log('snooze_end', entry, outcome)

    def pin(self, keys, pinned):
        with self.lock:
            pins = {key: entry for key, entry in self.pins.items() if key not in keys}
            if pinned:
                now = self.clock()
                pins.update({key: {'server': key[0], 'host': key[1], 'service': key[2], 'seen': now} for key in keys})
            self.save(self.snoozes, pins)

    def set_priority(self, keys, priority, reason):
        """
        adjust the priority of alerts, None lets the rules decide again
        """
        reason = reason.strip()
        if priority is not None and (priority not in PRIORITIES or not reason):
            raise ValueError('An adjusted priority needs a reason.')
        now = self.clock()
        with self.lock:
            keys = [key for key in keys if priority is not None or key in self.priorities]
            priorities = {key: entry for key, entry in self.priorities.items() if key not in keys}
            if priority is not None:
                priorities.update({key: {'server': key[0], 'host': key[1], 'service': key[2], 'priority': priority,
                                         'reason': reason, 'created': now} for key in keys})
            if keys:
                self.save(self.snoozes, self.pins, priorities)
        for server, host, service in keys:
            # reports read the priority out of this text
            self.log('priority', {'server': server, 'host': host, 'service': service,
                                  'reason': 'automatic' if priority is None else f'P{priority}: {reason}'}, 'confirmed')

    def set_responsible(self, keys, name):
        """
        somebody takes alerts over, without a name nobody is responsible anymore
        """
        name = ' '.join(name.split())[:MAX_NAME]
        now = self.clock()
        with self.lock:
            keys = [key for key in keys if name != self.owners.get(key, {}).get('name', '')]
            owners = {key: entry for key, entry in self.owners.items() if key not in keys}
            if name:
                owners.update({key: {'server': key[0], 'host': key[1], 'service': key[2], 'name': name, 'created': now}
                               for key in keys})
            if keys:
                self.save(self.snoozes, self.pins, owners=owners)
        for server, host, service in keys:
            self.log('responsible', {'server': server, 'host': host, 'service': service, 'reason': name or 'nobody'},
                     'confirmed')

    def set_stage(self, keys, stage, operator, reason=''):
        """
        move alerts to a stage - back to new needs a reason, like abandoned or handed over
        """
        if stage not in STAGES:
            raise ValueError(f'Unknown stage: {stage}')
        reason = ' '.join(str(reason).split())[:MAX_REASON]
        operator = ' '.join(str(operator).split())[:MAX_NAME]
        now = self.clock()
        with self.lock:
            keys = [key for key in keys if self.get_stage(*key) != stage]
            if stage == NEW and not reason and any(key in self.stages for key in keys):
                raise ValueError('Going back to new needs a reason.')
            stages = {key: entry for key, entry in self.stages.items() if key not in keys}
            for key in keys:
                before = self.stages.get(key, {})
                entry = {'server': key[0], 'host': key[1], 'service': key[2], 'stage': stage, 'operator': operator,
                         'reason': reason, 'created': now,
                         # who saw it first stays known while it is worked on
                         'seen_by': before.get('seen_by', ''), 'seen_at': before.get('seen_at', 0)}
                if stage != NEW and not entry['seen_by']:
                    entry.update(seen_by=operator, seen_at=now)
                if stage == NEW:
                    entry.update(seen_by='', seen_at=0)
                stages[key] = entry
            if keys:
                self.save(self.snoozes, self.pins, stages=stages)
        for server, host, service in keys:
            self.log('stage', {'server': server, 'host': host, 'service': service,
                               'reason': f'{STAGE_NAMES[stage]} by {operator or "?"}' + (f': {reason}' if reason else '')},
                     'confirmed')
        return len(keys)

    def get_stage(self, server, host, service):
        """
        new if nobody did anything with it yet
        """
        return self.stages.get((server, host, service), {}).get('stage', NEW)

    def get_stage_entry(self, server, host, service):
        return self.stages.get((server, host, service))

    def get_responsible(self, server, host, service):
        return self.owners.get((server, host, service), {}).get('name', '')

    def responsibles(self):
        """
        everybody who is responsible for something
        """
        return sorted({entry['name'] for entry in list(self.owners.values())}, key=str.lower)

    def get_priority(self, server, host, service):
        return self.priorities.get((server, host, service))

    def is_pinned(self, server, host, service):
        return (server, host, service) in self.pins


_marks = {}
_marks_lock = threading.Lock()


def get_marks(config_dir):
    """
    the same marks for the window and all threads
    """
    with _marks_lock:
        if config_dir not in _marks:
            _marks[config_dir] = AlertMarks(config_dir)
        return _marks[config_dir]
