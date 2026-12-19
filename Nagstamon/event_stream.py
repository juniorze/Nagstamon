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
What changed, as numbered events for local programs - instead of asking the API in a loop

- a new stream gets a snapshot first, with the number of the last event in it
- a stream which comes back gets what it missed, or a new snapshot when that is gone: never a silent gap
- only changes count: time going on is no event
- a limited number of streams; a slow reader is dropped by its own thread, the collection never waits

No GUI imports here.
"""

import json
import threading

KEEP = 1000
MAX_STREAMS = 8
HEARTBEAT_SECONDS = 15
# what makes a problem different - duration and last check go on by themselves
WATCHED = ('status', 'status_information', 'acknowledged', 'scheduled_downtime', 'escalated', 'flapping')


def get_key(problem):
    return problem['server'], problem['host'], problem['service']


class EventLog:
    def __init__(self, keep=KEEP):
        self.keep = keep
        self.lock = threading.Lock()
        self.events = []
        self.last = 0
        self.problems = {}
        self.sources = {}

    def add(self, kind, data):
        self.last += 1
        self.events.append({'id': self.last, 'type': kind, 'data': data})
        del self.events[:-self.keep]

    def observe(self, status):
        """
        status as snapshot() of agent_api gives it
        """
        with self.lock:
            now = {get_key(problem): problem for problem in status['problems']}
            for key, problem in now.items():
                before = self.problems.get(key)
                if before is None:
                    self.add('problem.new', problem)
                elif any(before.get(field) != problem.get(field) for field in WATCHED):
                    self.add('problem.changed', problem)
            for key in self.problems.keys() - now.keys():
                self.add('problem.gone', dict(zip(('server', 'host', 'service'), key)))
            self.problems = now
            sources = {server['name']: server.get('state') for server in status['servers']}
            for name, state in sources.items():
                if name in self.sources and self.sources[name] != state:
                    self.add('source.changed', {'server': name, 'state': state})
            self.sources = sources

    def since(self, last_id):
        """
        events after last_id, or None when they can not all be given - then a snapshot is due
        """
        with self.lock:
            if last_id is None or last_id > self.last:
                return None
            if last_id == self.last:
                return []
            if not self.events or last_id < self.events[0]['id'] - 1:
                return None
            return [event for event in self.events if event['id'] > last_id]

    def make_snapshot(self, status):
        with self.lock:
            return {'id': self.last, 'type': 'snapshot', 'data': status}


def format_event(event):
    """
    one Server-Sent Event, None is a heartbeat
    """
    if event is None:
        return ': heartbeat\n\n'
    return f'id: {event["id"]}\nevent: {event["type"]}\ndata: {json.dumps(event["data"], default=str)}\n\n'


class Streams:
    def __init__(self, limit=MAX_STREAMS):
        self.limit = limit
        self.lock = threading.Lock()
        self.open = 0

    def enter(self):
        with self.lock:
            if self.open >= self.limit:
                return False
            self.open += 1
            return True

    def leave(self):
        with self.lock:
            self.open = max(0, self.open - 1)
