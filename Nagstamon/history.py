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
Local history of alerts: what was observed, when, and what is not known

- an incident is one alert (monitor, site, host and service) from its first observation until it is gone
- only successful collections are compared, so a monitor which does not answer never resolves anything
- every event knows when it was observed and how long before nobody looked, nothing is guessed
- comparing happens in memory while collecting, a thread of its own writes to <configdir>/alert_history.sqlite3

No GUI imports here: this module must stay importable without Qt.
"""

from contextlib import closing
from datetime import datetime
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import sqlite3
import sys
import threading
import time
import uuid

from Nagstamon.alert_cases import build_cases, CASE_KINDS
from Nagstamon.alert_marks import is_worse
from Nagstamon.alert_occurrences import NON_ALERT_STATES
from Nagstamon.alert_search import simplify, split_words
from Nagstamon.log_sanitizer import print_exc, sanitize
from Nagstamon.numeric_filters import duration_seconds

DATABASE = 'alert_history.sqlite3'
DEFAULT_DAYS, MAX_DAYS = 90, 3650
DEFAULT_MEGABYTES, MIN_MEGABYTES, MAX_MEGABYTES = 200, 10, 10000

MAX_TEXT = 4000
# messages which change all the time are not worth an event each
MAX_REVISIONS = 50
REMEMBERED_MESSAGES = 5
# seconds a changed message is marked in the table
UPDATED_SECONDS = 3600
# seconds without observation which are worth to be mentioned
GAP_SECONDS = 600
# the clock may be corrected a little
CLOCK_TOLERANCE = 5
PRUNE_SECONDS = 3600
# collections waiting to be written
QUEUE_SIZE = 200
BUSY_SECONDS = 5
TOO_SLOW = 'The history can not be written fast enough.'

INCIDENT = ('id', 'monitor', 'site', 'host', 'service', 'native', 'status', 'worst', 'message', 'remembered',
            'revisions', 'updated', 'acknowledged', 'downtime', 'started', 'ended')
EVENT = ('incident', 'kind', 'observed', 'not_before', 'source_time', 'status', 'previous', 'text', 'author', 'outcome')
# both tables have a status
EVENT_COLUMNS = ', '.join(f'events.{name}' for name in EVENT)
# of the first version
TABLES = ('events', 'incidents', 'monitors')

# every step leads to the version of its position
MIGRATIONS = ("""
CREATE TABLE monitors (
    name TEXT PRIMARY KEY,
    observed REAL NOT NULL
);
CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    monitor TEXT NOT NULL,
    site TEXT NOT NULL,
    host TEXT NOT NULL,
    service TEXT NOT NULL,
    native TEXT NOT NULL,
    status TEXT NOT NULL,
    worst TEXT NOT NULL,
    message TEXT NOT NULL,
    remembered TEXT NOT NULL,
    revisions INTEGER NOT NULL,
    updated REAL,
    acknowledged INTEGER NOT NULL,
    downtime INTEGER NOT NULL,
    started REAL NOT NULL,
    ended REAL
);
CREATE INDEX incidents_by_alert ON incidents(monitor, host, service, started);
CREATE INDEX incidents_by_start ON incidents(started, id);
CREATE INDEX incidents_by_end ON incidents(ended);
CREATE TABLE events (
    number INTEGER PRIMARY KEY,
    incident TEXT NOT NULL,
    kind TEXT NOT NULL,
    observed REAL NOT NULL,
    not_before REAL,
    source_time REAL,
    status TEXT NOT NULL,
    previous TEXT NOT NULL,
    text TEXT NOT NULL,
    author TEXT NOT NULL,
    outcome TEXT NOT NULL
);
CREATE INDEX events_by_incident ON events(incident, number)
""", """
CREATE TABLE coverage (
    monitor TEXT NOT NULL,
    started REAL NOT NULL,
    ended REAL NOT NULL
);
CREATE INDEX coverage_by_monitor ON coverage(monitor, started)
""")
# what belongs to a case, changes of its priority are actions
CASE_EVENTS = f"(kind IN {CASE_KINDS} OR kind = 'action' AND previous = 'priority')"

ACTIONS = {'acknowledge': 'Acknowledge', 'downtime': 'Downtime', 'recheck': 'Recheck', 'snooze': 'Snooze',
           'snooze_end': 'End of snooze', 'priority': 'Priority', 'responsible': 'Responsible', 'stage': 'Stage',
           'submit': 'Submit check result', 'ticket': 'Ticket', 'ticket_state': 'Ticket changed',
           'ruled_out': 'Ruled out'}
# told by the ticket system, nothing the team did about the alert
DONE = "kind = 'action' AND previous != 'ticket_state'"
# what helps when the alert comes back
EVIDENCE = "(kind = 'change' OR kind = 'action' AND previous = 'ruled_out')"
MAX_EVIDENCE = 20


class HistoryError(Exception):
    """
    the history can not be used, the text is meant for the user
    """


def bounded(value, default, minimum, maximum):
    try:
        return min(maximum, max(minimum, int(value)))
    except (TypeError, ValueError):
        return default


def fingerprint(message):
    """
    the same for messages which only differ in numbers and spaces
    """
    text = re.sub(r'\d+(?:[.,:]\d+)*', '#', ' '.join(str(message).lower().split()))
    return hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()[:16]


def shorten(text):
    return str(text or '')[:MAX_TEXT]


# an alert and its event have the same text
@lru_cache(1000)
def clean(text):
    """
    without credentials - takes too long for many alerts to be done while collecting
    """
    return shorten(sanitize(text))


def is_on_network(folder):
    if str(folder).startswith(('\\\\', '//')):
        return True
    if os.name == 'nt':
        import ctypes
        drive = Path(folder).absolute().drive
        # 4 is DRIVE_REMOTE
        return bool(drive) and ctypes.windll.kernel32.GetDriveTypeW(f'{drive}\\') == 4
    return False


def collect_alerts(hosts):
    """
    {(site, host, service): object} - the worst one if several have the same name
    """
    items = {}
    for host in hosts.values():
        for item in [host] + list(host.services.values()):
            if item.status not in NON_ALERT_STATES:
                key = str(item.site), item.get_host_name(), '' if item.is_host() else item.get_service_name()
                if key not in items or is_worse(item.status, items[key].status):
                    items[key] = item
    return items


def make_event(incident, kind, observed, not_before=None, **others):
    return {**dict.fromkeys(EVENT), 'incident': incident['id'], 'kind': kind, 'observed': observed,
            'not_before': not_before, 'status': incident['status'], 'previous': '', 'text': '', 'author': '',
            'outcome': '', **others}


def open_incident(monitor, key, item, native, mark, now):
    site, host, service = key
    return {'id': uuid.uuid4().hex, 'monitor': monitor, 'site': site, 'host': host, 'service': service,
            'native': native, 'status': item.status, 'worst': item.status,
            'message': shorten(item.status_information), 'remembered': [mark], 'revisions': 0, 'updated': None,
            'acknowledged': False, 'downtime': False, 'started': now, 'ended': None}


def compare(monitor, known, items, now, last):
    """
    what happened between the last and this observation: still open incidents, changed ones, events and
    keys of alerts with a changed message
    """
    still_open, changed, events, revised = {}, [], [], []

    for key, item in items.items():
        native = str(getattr(item, 'eventid', '') or '')
        mark = fingerprint(item.status_information)
        duration = duration_seconds(item.duration)
        source_time = None if duration is None else now - duration

        found = []
        if key not in known:
            incident = open_incident(monitor, key, item, native, mark, now)
            found.append(make_event(incident, 'opened', now, last, source_time=source_time, text=incident['message']))
        else:
            # the writing thread may still use the known one
            incident = dict(known[key])

        if native != incident['native']:
            # the monitor has a new problem of the same name, the old one may have been over meanwhile
            if native and incident['native'] and incident['revisions'] < MAX_REVISIONS:
                incident['revisions'] += 1
                found.append(make_event(incident, 'replaced', now, last, source_time=source_time))
            incident['native'] = native

        if item.status != incident['status']:
            previous, incident['status'] = incident['status'], item.status
            if item.status != 'UNKNOWN' and is_worse(item.status, incident['worst']):
                incident['worst'] = item.status
            incident['message'], incident['remembered'] = shorten(item.status_information), [mark]
            found.append(make_event(incident, 'status', now, last, source_time=source_time, previous=previous,
                                    text=incident['message']))
        elif mark not in incident['remembered']:
            incident['remembered'] = (incident['remembered'] + [mark])[-REMEMBERED_MESSAGES:]
            if incident['revisions'] < MAX_REVISIONS:
                incident['revisions'] += 1
                incident['message'], incident['updated'] = shorten(item.status_information), now
                revised.append(key)
                found.append(make_event(incident, 'revision', now, last, text=incident['message']))

        for name, value, started, ended in (
                ('acknowledged', bool(item.acknowledged), 'acknowledged', 'unacknowledged'),
                ('downtime', bool(item.scheduled_downtime), 'downtime', 'downtime_end')):
            if value != bool(incident[name]):
                incident[name] = value
                found.append(make_event(incident, started if value else ended, now, last))

        if found or incident != known.get(key):
            changed.append(incident)
            events.extend(found)
        still_open[key] = incident

    for key, incident in known.items():
        if key not in items:
            incident = {**incident, 'ended': now}
            changed.append(incident)
            events.append(make_event(incident, 'resolved', now, last))
    return still_open, changed, events, revised


def to_row(entry, keys):
    return tuple(json.dumps(entry[key]) if key == 'remembered' else
                 clean(entry[key]) if key in ('message', 'text', 'author') else entry[key] for key in keys)


def read_incident(row):
    incident = dict(zip(INCIDENT, row))
    incident['remembered'] = json.loads(incident['remembered'])
    return incident


class History:
    """
    used by all collecting threads and the window
    """

    def __init__(self, config_dir, clock=time.time):
        self.config_dir = Path(config_dir)
        self.path = self.config_dir / DATABASE
        self.clock = clock
        # what the user should know, empty if all is fine
        self.problem = self.broken = ''
        # monitor: (time of last observation, open incidents)
        self.states = {}
        # events of open incidents which are needed for their cases, {incident: [event]}
        self.trails = {}
        # seconds between two observations after which nobody knows what happened meanwhile
        self.gap = GAP_SECONDS
        self.lock = threading.RLock()
        # never take the other lock while holding this one
        self.open_lock = threading.Lock()
        self.jobs = queue.Queue(QUEUE_SIZE)
        self.thread = None
        self.stopped = self.slow = self.reload = False
        self.days, self.megabytes = DEFAULT_DAYS, DEFAULT_MEGABYTES
        self.pruned_at = None

    # --- database

    def connect(self):
        """
        a connection to the database of the current version
        """
        if is_on_network(self.config_dir):
            raise HistoryError('The history needs a local disk, but the configuration is in a network folder.')
        with self.open_lock:
            try:
                return self.open()
            except sqlite3.OperationalError:
                # locked, full or not writable - says nothing about the content
                raise
            except sqlite3.DatabaseError:
                self.put_aside()
                return self.open()

    def open(self):
        db = sqlite3.connect(self.path, timeout=BUSY_SECONDS)
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > len(MIGRATIONS):
                raise HistoryError('The history was written by a newer version of Nagstamon and stays as it is.')
            if version < len(MIGRATIONS):
                if version:
                    with closing(sqlite3.connect(self.path.with_suffix(f'.before-{version + 1}.sqlite3'))) as copy:
                        db.backup(copy)
                else:
                    # space of removed entries can only be given back if this is told first
                    db.execute('PRAGMA auto_vacuum = INCREMENTAL')
                    db.execute('PRAGMA journal_mode = WAL')
                for number, step in enumerate(MIGRATIONS[version:], version + 1):
                    db.executescript(f'BEGIN IMMEDIATE; {step}; PRAGMA user_version = {number}; COMMIT;')
            else:
                # tells early if the content is broken
                db.execute('SELECT COUNT(*) FROM monitors').fetchone()
            return db
        except BaseException:
            db.close()
            raise

    def put_aside(self):
        """
        keep the broken file for those who want to repair it and start again
        """
        aside = self.path.with_suffix('.broken.sqlite3')
        os.replace(self.path, aside)
        for ending in ('-wal', '-shm'):
            Path(f'{self.path}{ending}').unlink(missing_ok=True)
        self.reload = True
        self.broken = f'The history was broken and has been started again, the old file is {aside.name}.'
        self.problem = self.broken

    # --- collecting

    def observe(self, monitor, hosts, observed=None, explain=None):
        """
        compare a successful collection with the one before, returns the keys of alerts with a changed message
        explain gets (monitor, host, service), begin and observation of a new alert and tells where it may come from
        """
        items = collect_alerts(hosts)
        with self.lock:
            if self.stopped:
                return []
            if self.reload:
                self.reload = False
                self.forget_states()
            try:
                last, known = self.get_state(monitor)
            except (HistoryError, sqlite3.Error, OSError) as error:
                self.problem = str(error)
                return []
            now = self.clock() if observed is None else observed
            if last is not None and now <= last:
                if last <= self.clock() + CLOCK_TOLERANCE:
                    # known already
                    self.mark(items, known, now)
                    return []
                # the clock was wrong before
                last = None
            still_open, changed, events, revised = compare(monitor, known, items, now, last)
            if explain:
                events = self.explain(events, still_open, explain)
            self.states[monitor] = now, still_open
            self.follow(events)
            self.mark(items, still_open, now)
            self.put({'monitor': (monitor, now), 'incidents': changed, 'events': events})
            return revised

    @staticmethod
    def explain(events, still_open, explain):
        """
        what was going on when an alert began belongs right after its begin
        """
        incidents, result = {incident['id']: incident for incident in still_open.values()}, []
        for event in events:
            result.append(event)
            if event['kind'] in ('opened', 'replaced'):
                incident, now = incidents[event['incident']], event['observed']
                started = now if event['source_time'] is None else event['source_time']
                try:
                    texts = explain((incident['monitor'], incident['host'], incident['service']), started, now)
                except Exception:
                    # the history itself is more important
                    print_exc(file=sys.stdout)
                    texts = ()
                result.extend(make_event(incident, 'change', now, text=shorten(text)) for text in texts)
        return result

    def forget_states(self):
        """
        the next observation compares with what is stored
        """
        self.states.clear()
        self.trails.clear()

    def follow(self, events):
        for event in events:
            if event['kind'] == 'resolved':
                self.trails.pop(event['incident'], None)
            elif event['kind'] in CASE_KINDS or event['previous'] == 'priority':
                self.trails.setdefault(event['incident'], []).append(event)

    def live_case(self, monitor, site, host, service):
        """
        what is known about an alert which exists at the moment, None if nothing is
        """
        with self.lock:
            incident = self.states.get(monitor, (None, {}))[1].get((site, host, service))
            events = incident and self.trails.get(incident['id'])
            return build_cases(incident, events, self.gap)[-1] if events else None

    def find_incident(self, monitor, host, service):
        """
        id of the incident of an alert which exists at the moment
        """
        with self.lock:
            return next((incident['id'] for (_, *name), incident in self.states.get(monitor, (None, {}))[1].items()
                         if name == [host, service]), '')

    @staticmethod
    def mark(items, incidents, now):
        for key, item in items.items():
            incident = incidents.get(key)
            if incident and incident['updated'] and now - incident['updated'] < UPDATED_SECONDS:
                item.updated_at = incident['updated']

    def get_state(self, monitor):
        if monitor not in self.states:
            # what is still waiting belongs to it too - but a stuck disk must not be waited for again and again
            if not self.flush(0 if self.slow else 1):
                self.slow = True
                raise HistoryError(TOO_SLOW)
            with closing(self.connect()) as db:
                found = db.execute('SELECT observed FROM monitors WHERE name = ?', (monitor,)).fetchone()
                rows = db.execute(f'SELECT {", ".join(INCIDENT)} FROM incidents WHERE monitor = ? AND ended IS NULL',
                                  (monitor,)).fetchall()
                events = db.execute(f'SELECT {", ".join(EVENT)} FROM events WHERE {CASE_EVENTS} AND incident IN '
                                    '(SELECT id FROM incidents WHERE monitor = ? AND ended IS NULL) ORDER BY number',
                                    (monitor,)).fetchall()
            incidents = [read_incident(row) for row in rows]
            for incident in incidents:
                self.trails.pop(incident['id'], None)
            self.follow(dict(zip(EVENT, row)) for row in events)
            self.states[monitor] = (found[0] if found else None,
                                    {(item['site'], item['host'], item['service']): item for item in incidents})
        return self.states[monitor]

    def record_action(self, monitor, host, service, action, author='', comment='', outcome='sent'):
        """
        something was done about an alert - by whom and how it went
        """
        # requests of agents may contain anything
        monitor, host, service = str(monitor), str(host), str(service)
        with self.lock:
            # without observation there is nothing it could belong to
            if self.stopped or monitor not in self.states:
                return
            events = [make_event(incident, 'action', self.clock(), previous=str(action), text=shorten(comment),
                                 author=shorten(author), outcome=str(outcome or ''))
                      for (_, *name), incident in self.states[monitor][1].items() if name == [host, service]]
            if events:
                self.follow(events)
                self.put({'events': events})

    # --- writing

    def put(self, job):
        try:
            self.jobs.put_nowait(job)
        except queue.Full:
            self.slow = True
            self.forget(TOO_SLOW)
            return
        if self.thread is None:
            self.thread = threading.Thread(target=self.work, name='history', daemon=True)
            self.thread.start()

    def forget(self, problem):
        """
        what could not be stored is dropped and the next observation compares with what is stored
        """
        self.problem = problem
        self.forget_states()
        while True:
            try:
                self.jobs.get_nowait()
            except queue.Empty:
                return
            self.jobs.task_done()

    def work(self):
        while True:
            job = self.jobs.get()
            try:
                if job is None:
                    return
                self.write(job)
                self.slow = False
                self.problem = self.broken
                if self.pruned_at is None or time.monotonic() - self.pruned_at > PRUNE_SECONDS:
                    self.pruned_at = time.monotonic()
                    self.prune(self.days, self.megabytes)
            except Exception as error:
                if not isinstance(error, (sqlite3.Error, HistoryError, OSError)):
                    print_exc(file=sys.stdout)
                with self.lock:
                    self.forget(f'The history could not be written: {error}')
            finally:
                self.jobs.task_done()

    def write(self, job):
        with closing(self.connect()) as db, db:
            if 'monitor' in job:
                name, now = job['monitor']
                db.execute('INSERT OR REPLACE INTO monitors VALUES (?, ?)', (name, now))
                # the same span as long as nobody looked away for too long
                if not db.execute('UPDATE coverage SET ended = ? WHERE rowid = (SELECT rowid FROM coverage WHERE '
                                  'monitor = ? ORDER BY started DESC LIMIT 1) AND ended BETWEEN ? AND ?',
                                  (now, name, now - self.gap, now)).rowcount:
                    db.execute('INSERT INTO coverage VALUES (?, ?, ?)', (name, now, now))
            db.executemany(f'INSERT OR REPLACE INTO incidents ({", ".join(INCIDENT)}) '
                           f'VALUES ({", ".join("?" * len(INCIDENT))})',
                           [to_row(incident, INCIDENT) for incident in job.get('incidents', ())])
            db.executemany(f'INSERT INTO events ({", ".join(EVENT)}) VALUES ({", ".join("?" * len(EVENT))})',
                           [to_row(event, EVENT) for event in job['events']])

    def flush(self, seconds):
        """
        wait until everything is written, returns if it is
        """
        deadline = time.monotonic() + seconds
        while self.jobs.unfinished_tasks:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)
        return True

    def stop(self, deadline):
        with self.lock:
            self.stopped = True
        if self.thread:
            try:
                self.jobs.put(None, timeout=max(0.001, deadline - time.monotonic()))
            except queue.Full:
                return
            self.thread.join(max(0.0, deadline - time.monotonic()))

    def pause(self):
        """
        switched off - when it gets switched on again the stored state counts
        """
        with self.lock:
            self.forget_states()

    # --- limits

    def prune(self, days, megabytes):
        """
        forget what is too old or too much, but never an alert which still exists
        """
        oldest = self.clock() - bounded(days, DEFAULT_DAYS, 1, MAX_DAYS) * 86400
        maximum = bounded(megabytes, DEFAULT_MEGABYTES, 1, MAX_MEGABYTES) * 1024 * 1024
        with closing(self.connect()) as db:
            with db:
                # monitors which do not exist anymore have nothing open
                db.execute('DELETE FROM incidents WHERE ended < ? OR (ended IS NULL AND monitor IN '
                           '(SELECT name FROM monitors WHERE observed < ?))', (oldest, oldest))
                db.execute('DELETE FROM monitors WHERE observed < ?', (oldest,))
                db.execute("DELETE FROM events WHERE observed < ? AND kind != 'opened'", (oldest,))
                self.remove_orphans(db)
                self.forget_coverage(db, oldest)
            page = db.execute('PRAGMA page_size').fetchone()[0]
            while (db.execute('PRAGMA page_count').fetchone()[0] -
                   db.execute('PRAGMA freelist_count').fetchone()[0]) * page > maximum * 0.9:
                with db:
                    removed = db.execute('DELETE FROM incidents WHERE id IN (SELECT id FROM incidents '
                                         'WHERE ended IS NOT NULL ORDER BY ended LIMIT '
                                         '(SELECT COUNT(*) / 10 + 1 FROM incidents)) RETURNING ended').fetchall()
                    self.remove_orphans(db)
                    if removed:
                        self.forget_coverage(db, max(ended for (ended,) in removed))
                if not removed:
                    break
            db.execute('PRAGMA incremental_vacuum').fetchall()
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()

    @staticmethod
    def remove_orphans(db):
        db.execute('DELETE FROM events WHERE NOT EXISTS (SELECT 1 FROM incidents WHERE id = incident)')

    @staticmethod
    def forget_coverage(db, until):
        """
        times whose alerts were removed must not look like times without alerts
        """
        db.execute('DELETE FROM coverage WHERE ended < ?', (until,))
        db.execute('UPDATE coverage SET started = ? WHERE started < ?', (until, until))

    def size(self):
        """
        bytes on the disk
        """
        return sum(path.stat().st_size for path in (self.path, Path(f'{self.path}-wal')) if path.exists())

    # --- reading

    def read(self, question, values=()):
        with closing(self.connect()) as db:
            return db.execute(question, values).fetchall()

    def timeline(self, monitor, host, service):
        """
        latest incident of an alert and its events, oldest first
        """
        rows = self.read(f'SELECT {", ".join(INCIDENT)} FROM incidents WHERE monitor = ? AND host = ? AND service = ? '
                         'ORDER BY ended IS NULL DESC, started DESC LIMIT 1', (monitor, host, service))
        if not rows:
            return None, []
        incident = read_incident(rows[0])
        return incident, self.events(incident['id'])

    def events_around(self, monitor, host, service, started, tolerance=GAP_SECONDS):
        """
        events of the incident of an alert which began at about this time
        """
        rows = self.read('SELECT id FROM incidents WHERE monitor = ? AND host = ? AND service = ? AND '
                         'abs(started - ?) <= ? ORDER BY abs(started - ?) LIMIT 1',
                         (monitor, host, service, started, tolerance, started))
        return self.events(rows[0][0]) if rows else []

    def events(self, identifier):
        return [dict(zip(EVENT, row)) for row in
                self.read(f'SELECT {", ".join(EVENT)} FROM events WHERE incident = ? ORDER BY number', (identifier,))]

    def evidence(self, monitor, host, service):
        """
        where an alert may come from and what was ruled out, now and the times before, the newest first:
        [(event, whether it belongs to the open incident)]
        """
        return [(dict(zip(EVENT, row)), row[-1] is None) for row in self.read(
            f'SELECT {EVENT_COLUMNS}, ended FROM events JOIN incidents ON id = incident WHERE monitor = ? AND '
            f'host = ? AND service = ? AND {EVIDENCE} ORDER BY number DESC LIMIT {MAX_EVIDENCE}',
            (monitor, host, service))]

    def open_evidence(self, until):
        """
        the same for all incidents which were open: {incident: [event]}, the oldest first
        """
        found = {}
        for row in self.read(f'SELECT {EVENT_COLUMNS} FROM events JOIN incidents ON id = incident WHERE {EVIDENCE} '
                             'AND observed <= ? AND (ended IS NULL OR ended > ?) ORDER BY number', (until, until)):
            found.setdefault(row[0], []).append(dict(zip(EVENT, row)))
        return found

    def coverage(self, since, until, monitor=''):
        """
        when the monitors were observed within this time: {monitor: [(begin, end)]}
        """
        spans = {}
        for name, started, ended in self.read(
                'SELECT monitor, started, ended FROM coverage WHERE started <= ? AND ended >= ? '
                "AND (? = '' OR monitor = ?) ORDER BY monitor, started", (until, since, monitor, monitor)):
            spans.setdefault(name, []).append((max(started, since), min(ended, until)))
        return spans

    def cases(self, since, until, monitor=''):
        """
        problems which existed within this time as they were known at its end
        """
        condition = "started <= ? AND (ended IS NULL OR ended >= ?) AND (? = '' OR monitor = ?)"
        values = until, since, monitor, monitor
        # the messages are not needed and may be long
        columns = ', '.join('substr(text, 1, 9)' if key == 'text' else key for key in EVENT)
        with closing(self.connect()) as db:
            # both answers have to be about the same moment
            db.execute('BEGIN')
            incidents = [read_incident(row) for row in db.execute(
                f'SELECT {", ".join(INCIDENT)} FROM incidents WHERE {condition} ORDER BY started, id', values)]
            events = {}
            for row in db.execute(f'SELECT {columns} FROM events WHERE {CASE_EVENTS} AND incident IN '
                                  f'(SELECT id FROM incidents WHERE {condition}) ORDER BY number', values):
                events.setdefault(row[0], []).append(dict(zip(EVENT, row)))
        return [case for incident in incidents
                for case in build_cases(incident, events.get(incident['id'], ()), self.gap, until)
                if case['ended'] is None or case['ended'][1] >= since]

    def actions(self, since, until, monitor=''):
        """
        how often something was done: [(action, author, outcome, number)]
        """
        return self.read('SELECT previous, author, outcome, COUNT(*) FROM events JOIN incidents ON id = incident '
                         f"WHERE {DONE} AND observed BETWEEN ? AND ? AND (? = '' OR monitor = ?) "
                         'GROUP BY previous, author, outcome ORDER BY previous, author, outcome',
                         (since, until, monitor, monitor))

    def last_actions(self, until):
        """
        what was done last about every open incident: {incident: (time, action, author)}
        """
        return {row[0]: row[2:] for row in self.read(
            'SELECT incident, MAX(number), observed, previous, author FROM events JOIN incidents ON id = incident '
            f"WHERE {DONE} AND observed <= ? AND (ended IS NULL OR ended > ?) GROUP BY incident",
            (until, until))}

    def search(self, text='', monitor='', since=None, limit=100, before=None, alert=None):
        """
        incidents, newest first, and if there are more - before is the last one of the page before,
        alert are host and service if only exactly this one is wanted
        """
        conditions, values = ['1'], []
        for word in split_words(text):
            conditions.append('(contains(?, host, service, status, message) OR EXISTS '
                              '(SELECT 1 FROM events WHERE incident = id AND contains(?, events.text)))')
            values.extend((word, word))
        if monitor:
            conditions.append('monitor = ?')
            values.append(monitor)
        if alert:
            conditions.append('host = ? AND service = ?')
            values.extend(alert)
        if since is not None:
            conditions.append('(ended IS NULL OR ended >= ?)')
            values.append(since)
        if before:
            conditions.append('(started, id) < (?, ?)')
            values.extend((before['started'], before['id']))
        with closing(self.connect()) as db:
            db.create_function('contains', -1, lambda word, *texts: word in simplify(' '.join(texts)),
                               deterministic=True)
            rows = db.execute(f'SELECT {", ".join(INCIDENT)} FROM incidents WHERE {" AND ".join(conditions)} '
                              'ORDER BY started DESC, id DESC LIMIT ?', (*values, limit + 1)).fetchall()
        return [read_incident(row) for row in rows[:limit]], len(rows) > limit

    # --- copies

    def backup(self, path):
        self.flush(BUSY_SECONDS)
        temporary = Path(f'{path}.new')
        temporary.unlink(missing_ok=True)
        with closing(self.connect()) as db, closing(sqlite3.connect(temporary)) as copy:
            db.backup(copy)
        os.replace(temporary, path)

    def restore(self, path):
        """
        replace everything by a copy made before
        """
        try:
            with closing(sqlite3.connect(f'{Path(path).absolute().as_uri()}?mode=ro', uri=True)) as copy:
                version = copy.execute('PRAGMA user_version').fetchone()[0]
                tables = {name for (name,) in copy.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                if not 0 < version <= len(MIGRATIONS) or not tables.issuperset(TABLES) or \
                        copy.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise HistoryError('This file is no usable copy of the history.')
                with self.lock:
                    self.flush(BUSY_SECONDS)
                    with closing(self.connect()) as db:
                        copy.backup(db)
                    self.forget_states()
        except sqlite3.DatabaseError as error:
            raise HistoryError(f'This file is no usable copy of the history: {error}') from error

    def clear(self):
        """
        remove everything, also what was put aside
        """
        with self.lock:
            self.flush(BUSY_SECONDS)
            with closing(self.connect()) as db:
                with db:
                    for table in (*TABLES, 'coverage'):
                        db.execute(f'DELETE FROM {table}')
                db.execute('VACUUM')
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
            for path in self.config_dir.glob(f'{self.path.stem}.b*.sqlite3'):
                path.unlink(missing_ok=True)
            self.forget_states()
            self.problem = self.broken = ''


def format_time(seconds):
    return datetime.fromtimestamp(seconds).strftime('%Y-%m-%d %H:%M:%S')


def describe(event):
    """
    one entry of the timeline - what was not observed is told and not guessed
    """
    kind = event['kind']
    if kind == 'change':
        return f'{format_time(event["observed"])}  {" ".join(event["text"].split())}'
    if kind == 'action':
        text = ACTIONS.get(event['previous'], event['previous'])
        if event['author']:
            text += f' by {event["author"]}'
        if event['outcome']:
            text += f' ({event["outcome"].replace("_", " ")})'
    else:
        text = {'opened': f'First seen as {event["status"]}',
                'status': f'{event["previous"]} → {event["status"]}',
                'revision': 'Message changed',
                'replaced': 'The monitor reports a new problem of the same name',
                'acknowledged': 'Acknowledged in the monitor',
                'unacknowledged': 'Not acknowledged anymore',
                'downtime': 'Downtime started',
                'downtime_end': 'Downtime ended',
                'resolved': 'Recovered or not reported anymore'}.get(kind, kind)
        if event['source_time'] is not None:
            text += f', since {format_time(event["source_time"])} according to the monitor'
        if event['not_before'] is None:
            if kind == 'opened':
                text += ', may be older than this history'
        elif event['observed'] - event['not_before'] > GAP_SECONDS:
            text += f', some time after {format_time(event["not_before"])}, not observed in between'
    line = f'{format_time(event["observed"])}  {text}'
    return f'{line}\n    {" ".join(event["text"].split())}' if event['text'] else line


_histories = {}
_histories_lock = threading.Lock()


def get_history(config_dir):
    """
    the same history for the window and all threads
    """
    with _histories_lock:
        key = str(config_dir)
        if key not in _histories:
            _histories[key] = History(config_dir)
        return _histories[key]


def stop_histories(deadline):
    for history in list(_histories.values()):
        history.stop(deadline)
