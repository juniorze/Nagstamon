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
files for other programs on this computer, which need neither the network nor a connection to Nagstamon

- status.json has the state after the last collection of every monitor and is replaced at once
- events.jsonl gets a line for every change, the numbers in cursor have no holes as long as nothing got lost
- a failed collection is told as such, its alerts are those of the last valid one

Comparing happens in memory while collecting, a thread of its own writes. What can not be written is tried again and
never disturbs the collection.

No GUI imports here: this module must stay importable without Qt.
"""

from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
import uuid

from Nagstamon.history import clean, collect_alerts, compare, fingerprint
from Nagstamon.log_sanitizer import print_exc

# changes whenever a program which knows the old one could misunderstand the files
SCHEMA = 1
STATUS_FILE, EVENTS_FILE = 'status.json', 'events.jsonl'
# one file of events and how many there are at most
MAX_BYTES, KEEP = 10 * 1024 * 1024, 5
# events which could not be written yet
MAX_WAITING = 10000
RETRY_SECONDS = 5


def iso(timestamp):
    return None if timestamp is None else \
        datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec='milliseconds')


def from_iso(text):
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def append(path, lines):
    """
    all or nothing - half a line which an earlier crash left stays alone
    """
    with open(path, 'ab') as file:
        size = file.seek(0, os.SEEK_END)
        try:
            if size:
                with open(path, 'rb') as reader:
                    reader.seek(size - 1)
                    if reader.read(1) != b'\n':
                        file.write(b'\n')
            for line in lines:
                file.write(line.encode('utf-8', 'replace'))
            file.flush()
        except Exception:
            # what is still buffered would be written while closing
            try:
                file.flush()
            finally:
                file.truncate(size)
            raise


def read_last_cursor(path):
    """
    the number of the last event, 0 if there is none
    """
    try:
        with open(path, 'rb') as file:
            file.seek(max(0, file.seek(0, os.SEEK_END) - 65536))
            lines = file.read().splitlines()
    except OSError:
        return 0
    for line in reversed(lines):
        try:
            cursor = json.loads(line)['cursor']
        except (ValueError, KeyError, TypeError):
            continue
        if isinstance(cursor, int):
            return cursor
    return 0


class StatusFiles:
    """
    used by all collecting threads
    """

    def __init__(self, config_dir, max_bytes=MAX_BYTES, keep=KEEP, clock=time.time):
        self.status_path = Path(config_dir) / STATUS_FILE
        self.events_path = Path(config_dir) / EVENTS_FILE
        self.max_bytes, self.keep, self.clock = max_bytes, keep, clock
        # what the user should know, empty if all is fine
        self.problem = ''
        # {name: what is known about the monitor}
        self.monitors = {}
        self.cursor = self.written_cursor = 0
        self.waiting = deque()
        self.running = self.loaded = self.stopped = False
        self.changed, self.written = 0, 0
        self.condition = threading.Condition()
        self.thread = None

    # --- collecting

    def observe(self, name, kind, hosts):
        """
        a collection has succeeded
        """
        now, items = self.clock(), collect_alerts(hosts)
        with self.condition:
            monitor = self.get_monitor(name, kind)
            known, changed, events, revised = compare(name, monitor['incidents'] or {}, items, now,
                                                      monitor['last_success'])
            if monitor['failed']:
                self.add_event(name, 'collection_ok', now)
            incidents = {incident['id']: incident for incident in changed}
            for event in events:
                self.add_event(name, event['kind'], now, incidents[event['incident']], event)
            monitor.update(incidents=known, state='OK', error='', failed='', last_success=now, last_attempt=now,
                           alerts=[self.describe_alert(known[key], items[key]) for key in items])
            self.mark_changed()

    def fail(self, name, kind, state, error):
        """
        a collection has failed, so nobody knows what has changed
        """
        now = self.clock()
        with self.condition:
            monitor = self.get_monitor(name, kind)
            if monitor['failed'] != state:
                self.add_event(name, 'collection_failed', now, event={'status': state, 'text': error})
            monitor.update(state=state, error=error, failed=state, last_attempt=now)
            self.mark_changed()

    def keep_only(self, names):
        """
        nothing is told about monitors which do not exist any more or are switched off
        """
        with self.condition:
            for name in set(self.monitors) - set(names):
                del self.monitors[name]
                self.changed += 1
            self.condition.notify_all()

    def pause(self):
        """
        switched off, which the last state has to tell
        """
        with self.condition:
            if self.running:
                self.running = False
                self.changed += 1
                self.condition.notify_all()

    def get_monitor(self, name, kind):
        if not self.loaded:
            self.load()
            self.loaded = True
        monitor = self.monitors.setdefault(name, {
            'state': 'UNKNOWN', 'error': '', 'failed': '', 'last_success': None, 'last_attempt': None,
            'incidents': None, 'alerts': None})
        monitor['type'] = kind
        return monitor

    def mark_changed(self):
        self.running = True
        self.changed += 1
        if self.thread is None and not self.stopped:
            self.thread = threading.Thread(target=self.work, name='status files', daemon=True)
            self.thread.start()
        self.condition.notify_all()

    def add_event(self, monitor, kind, now, incident=None, event=None):
        incident, event = incident or {}, event or {}
        self.cursor += 1
        self.waiting.append({
            'schema': SCHEMA, 'cursor': self.cursor, 'id': uuid.uuid4().hex, 'time': iso(now), 'event': kind,
            'not_before': iso(event.get('not_before')), 'monitor': monitor, 'alert': incident.get('id'),
            'site': incident.get('site', ''), 'host': incident.get('host', ''), 'service': incident.get('service', ''),
            'native': incident.get('native', ''), 'status': event.get('status', ''),
            'previous': event.get('previous', ''), 'text': event.get('text', '')})
        while len(self.waiting) > MAX_WAITING:
            self.waiting.popleft()

    @staticmethod
    def describe_alert(incident, item):
        return {'id': incident['id'], 'site': incident['site'], 'host': incident['host'],
                'service': incident['service'], 'native': incident['native'], 'status': incident['status'],
                'text': item.status_information, 'acknowledged': bool(item.acknowledged),
                'downtime': bool(item.scheduled_downtime),
                # the filters of the user do not want to show it
                'hidden': not item.visible, 'first_seen': iso(incident['started'])}

    # --- files

    def load(self):
        """
        go on where the last run ended, broken files just mean that everything is new
        """
        content = {}
        try:
            content = json.loads(self.status_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        usable = isinstance(content, dict) and content.get('schema') == SCHEMA
        cursor = content.get('cursor') if usable else 0
        self.cursor = self.written_cursor = max(cursor if isinstance(cursor, int) else 0,
                                                read_last_cursor(self.events_path))
        for monitor in (content.get('monitors') if usable else None) or ():
            try:
                self.monitors[monitor['name']] = self.read_monitor(monitor)
            except (TypeError, KeyError, AttributeError):
                continue

    @staticmethod
    def read_monitor(monitor):
        incidents = None
        if monitor['alerts'] is not None:
            incidents = {}
            for alert in monitor['alerts']:
                incidents[alert['site'], alert['host'], alert['service']] = {
                    'id': alert['id'], 'monitor': str(monitor['name']), 'site': alert['site'], 'host': alert['host'],
                    'service': alert['service'], 'native': alert['native'], 'status': alert['status'],
                    'worst': alert['status'], 'message': alert['text'], 'remembered': [fingerprint(alert['text'])],
                    'revisions': 0, 'updated': None, 'acknowledged': alert['acknowledged'],
                    'downtime': alert['downtime'], 'started': from_iso(alert['first_seen']) or time.time(),
                    'ended': None}
        failed = monitor['state'] if monitor['state'] not in ('OK', 'UNKNOWN') else ''
        # nothing is known until the first collection of this run
        return {'type': monitor['type'], 'state': 'UNKNOWN', 'error': '', 'failed': failed,
                'last_success': from_iso(monitor['last_success']), 'last_attempt': from_iso(monitor['last_attempt']),
                'incidents': incidents, 'alerts': monitor['alerts']}

    def work(self):
        while True:
            with self.condition:
                while self.written == self.changed and not self.stopped:
                    self.condition.wait()
                if self.written == self.changed:
                    return
            try:
                self.write()
                self.problem = ''
            except Exception as error:
                if not self.problem:
                    print_exc()
                self.problem = f'The files can not be written: {error}'
                with self.condition:
                    if self.stopped:
                        return
                    self.condition.wait(RETRY_SECONDS)

    def write(self):
        with self.condition:
            changed, waiting = self.changed, list(self.waiting)
            content = {'schema': SCHEMA, 'written': iso(self.clock()), 'running': self.running, 'cursor': self.cursor,
                       'monitors': [{'name': name, 'type': monitor['type'], 'state': monitor['state'],
                                     'error': monitor['error'], 'last_success': iso(monitor['last_success']),
                                     'last_attempt': iso(monitor['last_attempt']), 'alerts': monitor['alerts']}
                                    for name, monitor in self.monitors.items()]}
        # first the events, so the state never knows more than them
        self.write_events(waiting)
        for monitor in content['monitors']:
            monitor['error'] = clean(monitor['error'])
            monitor['alerts'] = monitor['alerts'] and [{**alert, 'text': clean(alert['text'])}
                                                       for alert in monitor['alerts']]
        temporary = self.status_path.with_name(STATUS_FILE + '.tmp')
        try:
            with open(temporary, 'w', encoding='utf-8', errors='replace', newline='\n') as file:
                file.write(json.dumps(content, ensure_ascii=False, indent=1))
            # a reader never sees half a file, but might have it open just now
            os.replace(temporary, self.status_path)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise
        with self.condition:
            self.written = changed
            self.condition.notify_all()

    def write_events(self, events):
        part, size, cursor = [], 0, 0
        for event in events:
            line = json.dumps({**event, 'text': clean(event['text'])}, ensure_ascii=False) + '\n'
            length = len(line.encode('utf-8', 'replace'))
            if part and size + length > self.max_bytes:
                self.write_part(part, size, cursor)
                part, size = [], 0
            part.append(line)
            size, cursor = size + length, event['cursor']
        if part:
            self.write_part(part, size, cursor)

    def write_part(self, lines, size, cursor):
        # one more for the end of a broken line
        if self.events_path.exists() and self.events_path.stat().st_size + size + 1 > self.max_bytes:
            self.rotate()
        append(self.events_path, lines)
        with self.condition:
            self.written_cursor = cursor
            while self.waiting and self.waiting[0]['cursor'] <= cursor:
                self.waiting.popleft()

    def rotate(self):
        """
        events.1.jsonl is the youngest of the old ones
        """
        names = [self.events_path] + [self.events_path.with_name(f'events.{number}.jsonl')
                                      for number in range(1, self.keep)]
        for source, target in reversed(list(zip(names, names[1:]))):
            if source.exists():
                os.replace(source, target)

    def flush(self, timeout):
        """
        wait until everything is written
        """
        deadline = time.monotonic() + timeout
        with self.condition:
            self.condition.notify_all()
            while self.written < self.changed:
                if not self.condition.wait(max(0.0, deadline - time.monotonic())) and time.monotonic() >= deadline:
                    return False
        return True

    def stop(self, deadline):
        with self.condition:
            if self.running:
                self.running = False
                self.changed += 1
            self.stopped = True
            self.condition.notify_all()
        if self.thread:
            self.thread.join(max(0.0, deadline - time.monotonic()))


_files = {}
_files_lock = threading.Lock()


def get_status_files(config_dir, create=True):
    """
    the same files for all threads, None if nobody needed them yet
    """
    with _files_lock:
        key = str(config_dir)
        if key not in _files and create:
            _files[key] = StatusFiles(config_dir)
        return _files.get(key)


def update_status_files(server, conf):
    """
    tell what the collection of this monitor brought, new_hosts is only asked if it was successful
    """
    if conf.status_files_enabled is not True:
        files = get_status_files(conf.configdir, create=False)
        if files:
            files.pause()
        return
    files = get_status_files(conf.configdir)
    files.keep_only({name for name, entry in list(conf.servers.items()) if entry.enabled} | {server.name})
    if server.last_failed:
        files.fail(server.name, server.type, server.source_state, server.status_description)
    else:
        files.observe(server.name, server.type, server.new_hosts)


def stop_status_files(deadline):
    with _files_lock:
        files = list(_files.values())
        _files.clear()
    for entry in files:
        entry.stop(deadline)
