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
What became of the scripts which were started by the automation, and which rules are paused for which alert

Everything is kept in <configdir>/automation_runs.sqlite3. If that is not possible scripts are run nevertheless, the
reason is told by Runs.problem and pauses are only known until Nagstamon is closed.

An exit code of 0 means that the script has worked, only the result tells if the alert is over.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import time
import uuid

from Nagstamon.history import format_time, HistoryError, is_on_network
from Nagstamon.log_sanitizer import sanitize

DATABASE = 'automation_runs.sqlite3'
VERSION = 1
MAX_RUNS, MAX_DAYS = 10000, 90
# written runs between two looks for old ones
PRUNE_EVERY = 500
# seconds to wait for a locked database and before the next attempt after a problem
BUSY_SECONDS, RETRY_SECONDS = 1, 30

STATES = ('waiting', 'running', 'succeeded', 'failed', 'canceled', 'unknown')
# what is known about the alert after a script has worked, empty if nobody wanted to know
RESULTS = ('checking', 'recovered', 'not_recovered', 'unverifiable')

RUN = ('id', 'rule', 'origin', 'monitor', 'host', 'service', 'status', 'incident', 'command', 'state', 'result',
       'queued', 'started', 'ended', 'exit_code', 'stdout', 'stderr', 'error', 'steps')
TARGET = ('rule', 'monitor', 'host', 'service')

SCHEMA = f"""
BEGIN IMMEDIATE;
CREATE TABLE runs (
    number INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    rule TEXT NOT NULL,
    origin TEXT NOT NULL,
    monitor TEXT NOT NULL,
    host TEXT NOT NULL,
    service TEXT NOT NULL,
    status TEXT NOT NULL,
    incident TEXT NOT NULL,
    command TEXT NOT NULL,
    state TEXT NOT NULL,
    result TEXT NOT NULL,
    queued REAL NOT NULL,
    started REAL,
    ended REAL,
    exit_code INTEGER,
    stdout TEXT NOT NULL,
    stderr TEXT NOT NULL,
    error TEXT NOT NULL,
    steps TEXT NOT NULL
);
CREATE INDEX runs_by_time ON runs(queued);
CREATE TABLE breakers (
    rule TEXT NOT NULL,
    monitor TEXT NOT NULL,
    host TEXT NOT NULL,
    service TEXT NOT NULL,
    failures INTEGER NOT NULL,
    until REAL,
    changed REAL NOT NULL,
    PRIMARY KEY (rule, monitor, host, service)
);
PRAGMA user_version = {VERSION};
COMMIT;
"""


def make_run(rule, origin, event, state='waiting', now=None, incident=''):
    now = time.time() if now is None else now
    return {'id': uuid.uuid4().hex, 'rule': rule, 'origin': origin, 'monitor': str(event.get('server', '')),
            'host': str(event.get('host', '')), 'service': str(event.get('service', '')),
            'status': str(event.get('status', '')), 'incident': incident or '', 'command': [], 'state': state,
            'result': '', 'queued': now, 'started': None, 'ended': None, 'exit_code': None, 'stdout': '',
            'stderr': '', 'error': '', 'steps': [{'at': now, 'text': 'waiting'}]}


RESULT_TEXTS = {'': 'not checked', 'checking': 'waiting for the monitor', 'recovered': 'alert is over',
                'not_recovered': 'alert still exists, somebody has to have a look',
                'unverifiable': 'unknown, the monitor did not tell in time, somebody has to have a look'}


def describe_result(run):
    return RESULT_TEXTS[run['result']] if run['state'] == 'succeeded' else ''


def describe_run(run):
    """
    everything about one run
    """
    lines = [f'Run {run["id"]}',
             f'Rule "{run["rule"]}" because of {run["status"]}, trigger: {run["origin"]}',
             f'Alert: {run["monitor"]}, {run["host"]} {run["service"]}'.rstrip(),
             f'Incident: {run["incident"] or "not known"}',
             f'Command: {subprocess.list2cmdline(run["command"]) or "-"}',
             f'State: {run["state"]}' + (f', exit code {run["exit_code"]}' if run['exit_code'] is not None else '')]
    if run['error']:
        lines.append(f'Error: {run["error"]}')
    if run['state'] == 'succeeded':
        lines.append(f'Result: {describe_result(run)}')
    lines += ['', *(f'{format_time(step["at"])}  {step["text"]}' for step in run['steps'])]
    for name, title in (('stdout', 'Output'), ('stderr', 'Errors')):
        if run[name]:
            lines += ['', f'{title}:', run[name]]
    return '\n'.join(lines)


def describe_summary(found):
    """
    an exit code of 0 is told as that and not as a solved problem
    """
    if not found['runs']:
        return 'No script was started.'

    def count(*names):
        return ', '.join(f'{found[key]} {text}' for key, text in names if found[key])
    unchecked = found['succeeded'] - sum(found[key] for key in RESULTS)
    states = count(('succeeded', 'worked'), ('failed', 'failed'), ('canceled', 'canceled'), ('unknown', 'unknown'),
                   ('waiting', 'waiting'), ('running', 'running'))
    text = f'{found["runs"]} run{"s" if found["runs"] != 1 else ""}: {states}.'
    if found['succeeded']:
        results = count(('recovered', f'alert{"s" if found["recovered"] != 1 else ""} recovered'),
                        ('not_recovered', 'not recovered'), ('unverifiable', 'without answer of the monitor'),
                        ('checking', 'waiting for the monitor'))
        text += f' After those which worked: {", ".join(filter(None, (results, f"{unchecked} not checked" if unchecked else "")))}.'
    if found['seconds'] is not None:
        text += f' Average duration: {found["seconds"]:.3g} s.'
    return text


def get_target(rule, event):
    return rule, event['server'], event['host'], event['service']


class RunsError(HistoryError):
    """
    the stored runs can not be used
    """


class Runs:
    """
    owner is the one who runs the scripts: what was not finished when it starts never will be
    """

    def __init__(self, config_dir, clock=time.time, owner=True):
        self.config_dir = Path(config_dir)
        self.path = self.config_dir / DATABASE
        self.clock = clock
        self.lock = threading.RLock()
        self.db = None
        # why nothing is stored, and when to try again
        self.problem, self.retry_at = '', 0
        self.unchecked = owner
        # {target: {'failures', 'until', 'trying'}}, until is None as long as the rule is not paused
        self.breakers = {}
        self.written = 0

    # --- database

    def connect(self, create=False):
        """
        None if there is nothing yet
        """
        if self.db is None:
            if not create and not self.path.exists():
                return None
            if is_on_network(self.config_dir):
                raise RunsError('The configuration is in a network folder, a local disk is needed.')
            try:
                self.db = self.open()
            except sqlite3.OperationalError:
                # locked, full or not writable - says nothing about the content
                raise
            except sqlite3.DatabaseError:
                os.replace(self.path, self.path.with_suffix('.broken.sqlite3'))
                for ending in ('-wal', '-shm'):
                    Path(f'{self.path}{ending}').unlink(missing_ok=True)
                self.db = self.open()
            if self.unchecked:
                self.recover()
                self.unchecked = False
        return self.db

    def open(self):
        db = sqlite3.connect(self.path, timeout=BUSY_SECONDS, check_same_thread=False)
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > VERSION:
                raise RunsError('It was written by a newer version of Nagstamon and stays as it is.')
            if not version:
                db.execute('PRAGMA journal_mode = WAL')
                db.executescript(SCHEMA)
            db.execute('SELECT COUNT(*) FROM breakers').fetchone()
            db.execute('PRAGMA synchronous = NORMAL')
            return db
        except BaseException:
            db.close()
            raise

    def recover(self):
        """
        Nagstamon was ended in the middle of something, nobody knows what became of it
        """
        for run in self.select("state IN ('waiting', 'running') OR result = 'checking'"):
            if run['state'] in ('waiting', 'running'):
                run['state'] = 'canceled' if run['state'] == 'waiting' else 'unknown'
                run['error'] = 'Nagstamon was closed before the end'
            if run['result'] == 'checking':
                run['result'] = 'unverifiable'
            run['steps'].append({'at': self.clock(), 'text': 'Nagstamon was closed meanwhile'})
            self.write(run)
        for *target, failures, until in self.db.execute(f'SELECT {", ".join(TARGET)}, failures, until FROM breakers'):
            self.breakers.setdefault(tuple(target), {'failures': failures, 'until': until, 'trying': False})

    def store(self, action):
        """
        whatever happens to the disk must not keep scripts from being run
        """
        with self.lock:
            if time.monotonic() < self.retry_at:
                return
            try:
                self.connect(create=True)
                action()
                self.problem, self.retry_at = '', 0
            except (sqlite3.Error, RunsError, OSError) as error:
                self.problem = f'The history of scripts could not be written: {error}'
                self.retry_at = time.monotonic() + RETRY_SECONDS

    def close(self):
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None

    # --- runs

    def write(self, run):
        run = sanitize(run)
        values = [json.dumps(run[key], ensure_ascii=False) if key in ('command', 'steps') else run[key] for key in RUN]
        with self.db:
            self.db.execute(f'INSERT INTO runs ({", ".join(RUN)}) VALUES ({", ".join("?" * len(RUN))}) '
                            f'ON CONFLICT(id) DO UPDATE SET {", ".join(f"{key} = excluded.{key}" for key in RUN[1:])}',
                            values)

    def save(self, run):
        with self.lock:
            self.store(lambda: self.write(run))
            self.written += 1
            if self.written % PRUNE_EVERY == 1:
                self.prune()

    def add_step(self, run, text):
        """
        tells what has happened and stores the run
        """
        run['steps'].append({'at': self.clock(), 'text': text})
        self.save(run)

    def prune(self):
        def remove():
            oldest = self.clock() - MAX_DAYS * 86400
            with self.db:
                self.db.execute('DELETE FROM runs WHERE queued < ? OR number <= '
                                '(SELECT number FROM runs ORDER BY number DESC LIMIT 1 OFFSET ?)', (oldest, MAX_RUNS))
                self.db.execute('DELETE FROM breakers WHERE changed < ?', (oldest,))
        self.store(remove)

    def select(self, condition='1', values=(), limit=-1):
        runs = []
        for row in self.db.execute(f'SELECT {", ".join(RUN)} FROM runs WHERE {condition} ORDER BY number DESC LIMIT ?',
                                   (*values, limit)).fetchall():
            run = dict(zip(RUN, row))
            run.update(command=json.loads(run['command']), steps=json.loads(run['steps']))
            runs.append(run)
        return runs

    def get(self, identifier):
        with self.lock:
            if self.connect() is None:
                return None
            return next(iter(self.select('id = ?', (identifier,))), None)

    def latest(self, limit=200, monitor=''):
        """
        newest first
        """
        with self.lock:
            if self.connect() is None:
                return []
            return self.select("? = '' OR monitor = ?", (monitor, monitor), limit)

    def summarize(self, since, until, monitor=''):
        """
        how many runs had which state and result, and their average duration
        """
        found = dict.fromkeys((*STATES, *RESULTS), 0)
        found.update(runs=0, seconds=None)
        with self.lock:
            if self.connect() is None:
                return found
            condition = "queued BETWEEN ? AND ? AND (? = '' OR monitor = ?)"
            values = since, until, monitor, monitor
            for state, result, number in self.db.execute(
                    f'SELECT state, result, COUNT(*) FROM runs WHERE {condition} GROUP BY state, result', values):
                found['runs'] += number
                found[state] += number
                if result:
                    found[result] += number
            found['seconds'] = self.db.execute(f'SELECT AVG(ended - started) FROM runs WHERE {condition}',
                                               values).fetchone()[0]
        return found

    # --- pauses after failures

    def load_breakers(self):
        if self.unchecked and self.path.exists():
            self.store(lambda: None)

    def is_allowed(self, target):
        """
        after a pause only one attempt is made until its end is known
        """
        with self.lock:
            self.load_breakers()
            breaker = self.breakers.get(target)
            if breaker is None or breaker['until'] is None:
                return True
            if breaker['trying'] or self.clock() < breaker['until']:
                return False
            breaker['trying'] = True
            return True

    def report(self, target, worked, limit, seconds):
        """
        the end of a run, returns 'breaker_open' or 'breaker_closed' if it changes something
        """
        with self.lock:
            self.load_breakers()
            breaker = self.breakers.get(target)
            paused = breaker is not None and breaker['until'] is not None
            if worked or not limit:
                self.forget(target)
                return 'breaker_closed' if paused else None
            breaker = self.breakers.setdefault(target, {'failures': 0, 'until': None, 'trying': False})
            breaker['failures'] += 1
            # several may have been started at the same time before
            opened = breaker['trying'] if paused else breaker['failures'] >= limit
            if opened:
                breaker.update(until=self.clock() + seconds, trying=False)
            self.store(lambda: self.write_breaker(target, breaker))
            return 'breaker_open' if opened else None

    def write_breaker(self, target, breaker):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO breakers VALUES (?, ?, ?, ?, ?, ?, ?)',
                            (*target, breaker['failures'], breaker['until'], self.clock()))

    def release(self, target):
        """
        the attempt did not tell anything, the next one may
        """
        with self.lock:
            if target in self.breakers:
                self.breakers[target]['trying'] = False

    def forget(self, target):
        with self.lock:
            if self.breakers.pop(target, None) is None:
                return False

            def remove():
                with self.db:
                    self.db.execute('DELETE FROM breakers WHERE rule = ? AND monitor = ? AND host = ? AND service = ?',
                                    target)
            self.store(remove)
            return True

    def paused(self):
        with self.lock:
            self.load_breakers()
            return [dict(zip(TARGET, target), failures=breaker['failures'], until=breaker['until'])
                    for target, breaker in sorted(self.breakers.items()) if breaker['until'] is not None]
