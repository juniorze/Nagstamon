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
Everything Nagstamon writes into a ticket system, written once and confirmed

- every write has a key from the caller, for example "create:<alert>:<occurrence>". The same key is never written twice:
  asking again gives the result of the first time
- the write is stored before it is sent, with a marker which goes into the ticket or the comment
- afterwards the ticket is read again: only what is found there is "confirmed". A success without the change is "unknown"
- a lost answer, a timeout or a crash in the middle leaves "unknown". Before anything is sent again, the ticket system
  is searched for the marker: found is "confirmed", certainly not there may be sent once more, everything else stays
  "unknown" until somebody decides
- a refusal is "failed" and never repeated with the same key. Asking again on purpose needs a new one, see retry_key()
- only one write per key at a time, also between threads

Kept in <configdir>/itsm_writes.sqlite3, which must be on a local disk. Without it nothing is written at all, because
a write which can not be remembered could be repeated.

No GUI imports here: this module must stay importable without Qt.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
import uuid

from Nagstamon.history import is_on_network
from Nagstamon.integration_health import tracker
from Nagstamon.itsm import COMMENT, CREATE, Draft, FIND, ItsmError, READ, RELATE, TicketRef, TRANSITIONS, WRITES, \
    make_marker
from Nagstamon.log_sanitizer import sanitize

DATABASE = 'itsm_writes.sqlite3'
VERSION = 1
# finished writes are forgotten after this time, the others never
KEEP_SECONDS = 90 * 86400
MAX_ERROR = 300

SENDING, CONFIRMED, FAILED, UNKNOWN, CANCELLED = 'sending', 'confirmed', 'failed', 'unknown', 'cancelled'
STATES = (SENDING, CONFIRMED, FAILED, UNKNOWN, CANCELLED)
OPERATIONS = WRITES
COLUMNS = ('id', 'key', 'platform', 'instance', 'operation', 'target', 'payload', 'digest', 'state', 'ticket',
           'attempts', 'created', 'updated', 'actor', 'origin', 'error')

SCHEMA = f"""
BEGIN IMMEDIATE;
CREATE TABLE writes (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL,
    instance TEXT NOT NULL,
    operation TEXT NOT NULL,
    target TEXT NOT NULL,
    payload TEXT NOT NULL,
    digest TEXT NOT NULL,
    state TEXT NOT NULL,
    ticket TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    origin TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX writes_by_state ON writes(state);
CREATE TABLE steps (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    write TEXT NOT NULL,
    moment REAL NOT NULL,
    state TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX steps_by_write ON steps(write);
PRAGMA user_version = {VERSION};
COMMIT;
"""


class WriteError(Exception):
    """
    nothing was sent - the text is for the user
    """


@dataclass(frozen=True)
class Result:
    state: str
    key: str
    ticket: TicketRef = None
    error: str = ''

    @property
    def ok(self):
        return self.state == CONFIRMED


def health_name(adapter):
    return f'{adapter.platform} {adapter.instance}'


class Writes:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / DATABASE
        self.clock = clock
        self.db = None
        # while using the database
        self.lock = threading.RLock()
        # {key: lock} - one write per key at a time
        self.key_locks = {}

    # --- database

    def connect(self):
        if self.db is None:
            if is_on_network(self.path.parent):
                raise WriteError('The configuration is in a network folder, tickets need a local disk.')
            try:
                self.db = self.open(self.path)
            except sqlite3.Error as error:
                raise WriteError(f'The list of ticket writes can not be used: {error}') from None
        return self.db

    @staticmethod
    def open(path):
        db = sqlite3.connect(path, timeout=5, check_same_thread=False)
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > VERSION:
                raise WriteError('The list of ticket writes was made by a newer version of Nagstamon.')
            if not version:
                db.execute('PRAGMA journal_mode = WAL')
                db.executescript(SCHEMA)
            # a write must survive a crash right after it was stored
            db.execute('PRAGMA synchronous = FULL')
            return db
        except BaseException:
            db.close()
            raise

    def close(self):
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None

    def get(self, key):
        with self.lock:
            row = self.connect().execute(f'SELECT {", ".join(COLUMNS)} FROM writes WHERE key = ?', (key,)).fetchone()
        return dict(zip(COLUMNS, row)) if row else None

    def retry_key(self, key):
        """
        the key itself, or the next one after writes which were refused: nothing happened then, and the reason may be
        gone, for example a new password
        """
        found, number = key, 1
        while (row := self.get(found)) and row['state'] == FAILED:
            number += 1
            found = f'{key}:try{number}'
        return found

    def latest(self, limit=200, states=STATES):
        with self.lock:
            rows = self.connect().execute(
                f'SELECT {", ".join(COLUMNS)} FROM writes WHERE state IN ({", ".join("?" * len(states))}) '
                'ORDER BY updated DESC LIMIT ?', (*states, limit)).fetchall()
        return [dict(zip(COLUMNS, row)) for row in rows]

    def steps(self, write_id):
        with self.lock:
            return self.connect().execute('SELECT moment, state, detail FROM steps WHERE write = ? ORDER BY number',
                                          (write_id,)).fetchall()

    def store(self, row, state, detail, **changes):
        """
        state and step together, written through before anything else happens
        """
        now = self.clock()
        changes.update(state=state, updated=now)
        if 'error' in changes:
            changes['error'] = sanitize(str(changes['error']))[:MAX_ERROR]
        with self.lock:
            db = self.connect()
            with db:
                db.execute(f'UPDATE writes SET {", ".join(f"{name} = ?" for name in changes)} WHERE id = ?',
                           (*changes.values(), row['id']))
                db.execute('INSERT INTO steps (write, moment, state, detail) VALUES (?, ?, ?, ?)',
                           (row['id'], now, state, sanitize(detail)[:MAX_ERROR]))
        row.update(changes)

    def forget_old(self):
        with self.lock:
            db = self.connect()
            with db:
                old = [(row[0],) for row in db.execute(
                    'SELECT id FROM writes WHERE state IN (?, ?, ?) AND updated < ?',
                    (CONFIRMED, FAILED, CANCELLED, self.clock() - KEEP_SECONDS))]
                db.executemany('DELETE FROM steps WHERE write = ?', old)
                db.executemany('DELETE FROM writes WHERE id = ?', old)
        return len(old)

    @contextmanager
    def only_one(self, key):
        with self.lock:
            lock = self.key_locks.setdefault(key, threading.Lock())
        with lock:
            yield

    # --- writing

    def write(self, adapter, policy, operation, key, *, target=None, payload=None, actor='', origin=''):
        """
        Result of the write with this key - sent at most once unless it was certainly not done

        payload: create - Draft, comment - text, resolve, close and reopen - text, relate - TicketRef
        target: the TicketRef written to, None for create
        """
        if operation not in OPERATIONS:
            raise WriteError(f'Unknown operation: {operation}')
        if not isinstance(key, str) or not key.strip():
            raise WriteError('A write needs a key.')
        policy.check(operation)
        adapter.require(operation)
        if target is not None:
            adapter.own(target)
        if operation == CREATE:
            payload.check()
            content = {'title': payload.title, 'text': payload.text, 'fields': list(payload.fields)}
        elif operation == RELATE:
            adapter.own(payload)
            content = payload.key
        else:
            content = payload
        content = json.dumps(content, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(f'{operation}\n{target.key if target else ""}\n{content}'.encode()).hexdigest()
        with self.only_one(key):
            row = self.get(key)
            if row is None:
                row = {'id': uuid.uuid4().hex, 'key': key, 'platform': adapter.platform, 'instance': adapter.instance,
                       'operation': operation, 'target': target.key if target else '', 'payload': content,
                       'digest': digest, 'state': SENDING, 'ticket': '', 'attempts': 0, 'created': self.clock(),
                       'updated': self.clock(), 'actor': actor[:100], 'origin': origin[:100], 'error': ''}
                with self.lock:
                    db = self.connect()
                    with db:
                        db.execute(f'INSERT INTO writes ({", ".join(COLUMNS)}) VALUES '
                                   f'({", ".join("?" * len(COLUMNS))})', tuple(row[name] for name in COLUMNS))
                        db.execute('INSERT INTO steps (write, moment, state, detail) VALUES (?, ?, ?, ?)',
                                   (row['id'], row['created'], 'stored', f'by {actor or "?"} from {origin or "?"}'))
            elif row['digest'] != digest and (operation != CREATE or row['state'] not in (SENDING, UNKNOWN)):
                raise WriteError('This key was already used for a different write.')
            elif row['state'] in (CONFIRMED, FAILED, CANCELLED):
                return self.result(row)
            else:
                # sending (Nagstamon stopped in the middle) or unknown
                if not self.reconcile(adapter, row):
                    return self.result(row)
                if row['digest'] != digest:
                    # the first ticket was certainly not created, so the text of now is the right one
                    self.store(row, row['state'], 'text changed', payload=content, digest=digest)
            return self.send(adapter, row)

    def send(self, adapter, row):
        name = health_name(adapter)
        self.store(row, SENDING, 'sent', attempts=row['attempts'] + 1)
        tracker.attempt(name, 'itsm')
        started = time.monotonic()
        try:
            ticket = self.call(adapter, row)
        except ItsmError as error:
            tracker.failure(name, 'itsm', str(error))
            if error.kind == 'unavailable':
                self.store(row, UNKNOWN, f'no answer: {error}', error=str(error))
            else:
                self.store(row, FAILED, f'refused: {error}', error=str(error))
            return self.result(row)
        except Exception as error:
            # anything else may also have happened after the request went out
            tracker.failure(name, 'itsm', type(error).__name__)
            self.store(row, UNKNOWN, f'internal error: {type(error).__name__}', error=type(error).__name__)
            return self.result(row)
        tracker.success(name, 'itsm', time.monotonic() - started)
        if ticket is not None:
            self.store(row, SENDING, 'answered', ticket=ticket.key)
        self.confirm(adapter, row)
        return self.result(row)

    @staticmethod
    def call(adapter, row):
        marker = make_marker(row['id'])
        target = TicketRef.from_key(row['target']) if row['target'] else None
        payload = json.loads(row['payload'])
        if row['operation'] == CREATE:
            return adapter.create(Draft(payload['title'], payload['text'], tuple(map(tuple, payload['fields']))),
                                  marker)
        if row['operation'] == COMMENT:
            adapter.comment(target, payload, marker)
        elif row['operation'] in TRANSITIONS:
            adapter.transition(target, row['operation'], payload or '')
        else:
            adapter.relate(target, TicketRef.from_key(payload))
        return None

    def look(self, adapter, row):
        """
        True if the write is in the ticket system, False if certainly not, None if that can not be told
        """
        marker = make_marker(row['id'])
        try:
            if row['operation'] == CREATE:
                if FIND not in adapter.capabilities:
                    return None
                found = adapter.find(marker)
                if found:
                    if len(found) > 1:
                        row['warning'] = f'Found {len(found)} times in the ticket system.'
                    self.store(row, row['state'], 'found', ticket=sorted(found, key=lambda one: one.key)[0].key)
                    return True
                return False
            if READ not in adapter.capabilities:
                return None
            ticket = adapter.read(TicketRef.from_key(row['target']))
            if row['operation'] == COMMENT:
                return marker in ticket.markers
            if row['operation'] in TRANSITIONS:
                # accepted without the state is not done - but it is not certainly undone either
                return True if ticket.state in TRANSITIONS[row['operation']] else None
            # a relation can not be seen from the outside in all systems
            return None
        except ItsmError as error:
            self.store(row, row['state'], f'could not look: {error}', error=str(error))
            return None

    def confirm(self, adapter, row):
        found = self.look(adapter, row)
        if found:
            self.store(row, CONFIRMED, 'read again and found', error=row.pop('warning', ''))
        else:
            # accepted, but not to be seen - it may still happen later, so it is not sent again without looking
            self.store(row, UNKNOWN, 'answered, but not found when read again' if found is False else
                       'answered, could not be read again',
                       error='The ticket system answered, but the change was not found.')

    def reconcile(self, adapter, row):
        """
        True if it may be sent (again) - it was certainly not done
        """
        found = self.look(adapter, row)
        if found:
            self.store(row, CONFIRMED, 'found later', error=row.pop('warning', ''))
            return False
        if found is False:
            self.store(row, row['state'], 'not found, may be sent again')
            return True
        if row['state'] == SENDING:
            self.store(row, UNKNOWN, 'interrupted, can not be checked', error='Interrupted, it is not known if it '
                                                                             'happened. Look in the ticket system.')
        return False

    def check_unknown(self, adapters):
        """
        look again at everything which is unknown - adapters is {(platform, instance): adapter}
        """
        changed = 0
        for row in self.latest(states=(SENDING, UNKNOWN)):
            adapter = adapters.get((row['platform'], row['instance']))
            if adapter is None:
                continue
            with self.only_one(row['key']):
                row = self.get(row['key'])
                if row and row['state'] in (SENDING, UNKNOWN) and self.look(adapter, row):
                    self.store(row, CONFIRMED, 'found later', error=row.pop('warning', ''))
                    changed += 1
        return changed

    def cancel(self, key, actor):
        """
        somebody looked at an unknown write and decided - it is never sent again
        """
        with self.only_one(key):
            row = self.get(key)
            if row is None or row['state'] not in (SENDING, UNKNOWN):
                return False
            self.store(row, CANCELLED, f'cancelled by {actor}', error='')
            return True

    @staticmethod
    def result(row):
        return Result(row['state'], row['key'], TicketRef.from_key(row['ticket']) if row['ticket'] else None,
                      row['error'])


_writes = {}
_writes_lock = threading.Lock()


def get_writes(config_dir):
    with _writes_lock:
        key = str(config_dir)
        if key not in _writes:
            _writes[key] = Writes(config_dir)
        return _writes[key]


def stop_writes():
    with _writes_lock:
        found = list(_writes.values())
        _writes.clear()
    for writes in found:
        writes.close()
