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
Queue of everything which is sent to somebody outside: messages of the Telegram bot and the webhook

- what could not be sent is tried again, later and later, until it is too old or was tried too often
- everything is kept in <configdir>/deliveries.sqlite3, so closing Nagstamon loses nothing. If that is not possible
  it is sent nevertheless and only known until Nagstamon is closed
- every channel has a thread of its own, the collection of the monitors never waits for one
- commands for monitors never get here, they must not be repeated

A destination which took a message without telling it gets it once more, so every event has an id which stays the same.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import os
from pathlib import Path
import sqlite3
import threading
import time

from Nagstamon.history import is_on_network
from Nagstamon.integration_health import tracker
from Nagstamon.log_sanitizer import print_exc, sanitize

DATABASE = 'deliveries.sqlite3'
VERSION = 1
# seconds between the attempts
DELAYS = (10, 30, 60, 120, 300, 600, 900)
MAX_ATTEMPTS = len(DELAYS) + 1
# for every destination
MAX_WAITING = 1000
VALID_SECONDS, KEEP_SECONDS = 3600, 7 * 86400
MAX_ERROR = 300

STATES = ('waiting', 'sent', 'failed', 'expired')
COLUMNS = ('number', 'id', 'channel', 'target', 'summary', 'payload', 'urgent', 'created', 'expires', 'ended', 'state',
           'attempts', 'error')

SCHEMA = f"""
BEGIN IMMEDIATE;
CREATE TABLE deliveries (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL,
    channel TEXT NOT NULL,
    target TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload TEXT NOT NULL,
    urgent INTEGER NOT NULL,
    created REAL NOT NULL,
    expires REAL NOT NULL,
    ended REAL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    UNIQUE (channel, target, id)
);
CREATE INDEX deliveries_by_state ON deliveries(state, channel, target);
CREATE TABLE known (monitor TEXT PRIMARY KEY, state TEXT NOT NULL);
PRAGMA user_version = {VERSION};
COMMIT;
"""


class DeliveryError(Exception):
    """
    permanent means that trying again is useless, the text is shown to the user and must not contain secrets
    """

    def __init__(self, text, permanent=False, retry_after=0):
        super().__init__(text)
        self.permanent, self.retry_after = permanent, retry_after


class Deliveries:
    """
    senders have
    - send(target, entries, previous) - previous is what it gave back for the message which should be extended, or None
    - fit(entries, previous): how many of them one message can take
    - edits: a message can be extended later
    - single: one message for every entry as long as they are not grouped
    """

    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / DATABASE
        self.clock = clock
        # seconds in which messages are grouped, 0 is off
        self.window = 0
        self.valid_seconds = VALID_SECONDS
        # what the user should know, empty if all is fine
        self.problem = ''
        self.senders, self.threads = {}, {}
        self.db = None
        # entries and states of monitors which are not stored yet
        self.inbox = []
        self.condition = threading.Condition()
        # while using the database, never while sending
        self.lock = threading.RLock()
        # {monitor: what was told about it}, used by the notifier
        self.known = {}
        # {(channel, target): time}
        self.blocked = {}
        # {(channel, target): (end, what the sender gave back)}
        self.groups = {}
        self.stopped = False

    # --- database

    def connect(self):
        if self.db is None:
            try:
                if is_on_network(self.path.parent):
                    raise OSError('The configuration is in a network folder, a local disk is needed.')
                try:
                    self.db = self.open(self.path)
                except sqlite3.OperationalError:
                    raise
                except sqlite3.DatabaseError:
                    os.replace(self.path, self.path.with_suffix('.broken.sqlite3'))
                    for ending in ('-wal', '-shm'):
                        Path(f'{self.path}{ending}').unlink(missing_ok=True)
                    self.db = self.open(self.path)
            except (sqlite3.Error, OSError) as error:
                self.use_memory(error)
        return self.db

    def use_memory(self, error):
        self.problem = f'Notifications are lost when Nagstamon is closed, they can not be stored: {error}'
        if self.db is not None:
            self.db.close()
        self.db = self.open(':memory:')

    @staticmethod
    def open(path):
        db = sqlite3.connect(path, timeout=1, check_same_thread=False)
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > VERSION:
                raise OSError('The file was written by a newer version of Nagstamon and stays as it is.')
            if not version:
                db.execute('PRAGMA journal_mode = WAL')
                db.executescript(SCHEMA)
            db.execute('SELECT COUNT(*) FROM known').fetchone()
            db.execute('PRAGMA synchronous = NORMAL')
            return db
        except BaseException:
            db.close()
            raise

    def change(self, *statements):
        """
        all or nothing - (sql, list of values)
        """
        db = self.connect()
        with db:
            for sql, values in statements:
                db.executemany(sql, values)

    def select(self, condition='1', values=(), order='number'):
        rows = self.connect().execute(
            f'SELECT {", ".join(COLUMNS)} FROM deliveries WHERE {condition} ORDER BY {order}', values).fetchall()
        rows = [dict(zip(COLUMNS, row)) for row in rows]
        for row in rows:
            row['payload'] = json.loads(row['payload'])
        return rows

    # --- filling

    def add(self, channel, target, entries, known=None):
        """
        entries have id, summary, urgent and payload, known is (monitor, what is known about it, None to forget it)
        nothing is written here, because a disk may be slow
        """
        now = self.clock()
        with self.condition:
            if self.stopped:
                return
            self.inbox.append((channel, target, list(entries), now, now + self.valid_seconds, known))
            self.condition.notify_all()

    def persist(self):
        """
        write what was added
        """
        with self.lock:
            with self.condition:
                jobs = list(self.inbox)
            if not jobs:
                return
            rows, states = [], {}
            for channel, target, entries, created, expires, known in jobs:
                rows += [(entry['id'], channel, target, sanitize(entry['summary']),
                          json.dumps(sanitize(entry['payload']), ensure_ascii=False), int(entry['urgent']),
                          created, expires) for entry in entries]
                if known:
                    states[known[0]] = known[1]
            statements = [
                ('INSERT OR IGNORE INTO deliveries (id, channel, target, summary, payload, urgent, created, expires, '
                 "state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'waiting')", rows),
                ('DELETE FROM known WHERE monitor = ?', [(name,) for name, state in states.items() if state is None]),
                ('INSERT OR REPLACE INTO known VALUES (?, ?)',
                 [(name, json.dumps(sanitize(state), ensure_ascii=False)) for name, state in states.items()
                  if state is not None]),
                ("DELETE FROM deliveries WHERE state != 'waiting' AND ended < ?", [(self.clock() - KEEP_SECONDS,)])]
            # the oldest ones have to go, urgent ones last
            statements += [
                ("UPDATE deliveries SET state = 'failed', ended = ?, error = 'Too many were waiting' WHERE number IN "
                 "(SELECT number FROM deliveries WHERE state = 'waiting' AND channel = ? AND target = ? "
                 'ORDER BY urgent DESC, number DESC LIMIT -1 OFFSET ?)',
                 [(self.clock(), channel, target, MAX_WAITING)])
                for channel, target in {job[:2] for job in jobs if job[2]}]
            try:
                self.change(*statements)
            except sqlite3.Error as error:
                self.use_memory(error)
                self.change(*statements)
            with self.condition:
                del self.inbox[:len(jobs)]

    def load_known(self, monitor):
        """
        what was told about a monitor, None if nothing
        """
        with self.lock:
            self.persist()
            found = self.connect().execute('SELECT state FROM known WHERE monitor = ?', (monitor,)).fetchone()
        return json.loads(found[0]) if found else None

    def is_unused(self):
        """
        no file is needed as long as nobody wants to send something
        """
        return self.db is None and not self.inbox and not self.path.exists()

    def forget_known(self):
        if self.is_unused():
            return
        with self.lock:
            self.persist()
            self.change(('DELETE FROM known', [()]))

    # --- sending

    def deliver(self, channel):
        """
        one round for a channel, returns if something is still waiting
        """
        sender = self.senders.get(channel)
        with self.lock:
            self.persist()
            now = self.clock()
            self.change(("UPDATE deliveries SET state = 'expired', ended = ?, error = CASE error WHEN '' THEN "
                         "'Too old' ELSE error END WHERE state = 'waiting' AND expires <= ?", [(now, now)]))
            waiting = self.select("state = 'waiting' AND channel = ?", (channel,))
        if sender is None:
            return bool(waiting)
        targets = {}
        for row in waiting:
            targets.setdefault(row['target'], []).append(row)
        for target, rows in targets.items():
            key = channel, target
            while rows and self.blocked.get(key, 0) <= self.clock() and not self.stopped and \
                    self.senders.get(channel) is sender:
                count, previous = self.choose(sender, key, rows)
                if not count:
                    break
                self.send(sender, key, rows[:count], previous)
                rows = rows[count:]
        with self.lock:
            return bool(self.inbox or self.connect().execute(
                "SELECT 1 FROM deliveries WHERE state = 'waiting' AND channel = ? LIMIT 1", (channel,)).fetchone())

    def choose(self, sender, key, rows):
        """
        how many of the waiting ones are sent now, and the message which they extend
        """
        end, message = self.groups.get(key, (0, None))
        if self.window and self.clock() < end and not any(row['urgent'] for row in rows):
            if not sender.edits:
                return 0, None
            count = sender.fit(rows, message)
            if message and count:
                return count, message
        return (1 if sender.single and not self.window else max(1, sender.fit(rows, None))), None

    def send(self, sender, key, rows, previous):
        numbers = [(row['number'],) for row in rows]
        name = key[0].capitalize()
        tracker.attempt(name, 'channel')
        started = time.monotonic()
        try:
            message = sender.send(key[1], rows, previous)
        except Exception as error:
            if not isinstance(error, DeliveryError):
                # a bug must not be repeated
                print_exc()
                error = DeliveryError(f'Internal error: {type(error).__name__}', permanent=True)
            tracker.failure(name, 'channel', str(error))
            attempts = max(row['attempts'] for row in rows) + 1
            failed = error.permanent or attempts >= MAX_ATTEMPTS
            now = self.clock()
            if not error.permanent:
                self.blocked[key] = now + max(error.retry_after, DELAYS[min(attempts, len(DELAYS)) - 1])
            with self.lock:
                self.change(('UPDATE deliveries SET attempts = ?, state = ?, ended = ?, error = ? WHERE number = ?',
                             [(attempts, 'failed' if failed else 'waiting', now if failed else None,
                               str(error)[:MAX_ERROR], *number) for number in numbers]))
            return
        tracker.success(name, 'channel', time.monotonic() - started)
        now = self.clock()
        self.blocked.pop(key, None)
        # extending does not make the group last longer
        end = self.groups[key][0] if previous else now + self.window
        self.groups[key] = end, message
        with self.lock:
            self.change(("UPDATE deliveries SET attempts = attempts + 1, state = 'sent', ended = ?, error = '' "
                         'WHERE number = ?', [(now, *number) for number in numbers]))

    # --- threads

    def start(self, channel, sender):
        """
        a new sender takes over from the one before
        """
        with self.condition:
            if self.stopped:
                return
            self.senders[channel] = sender
            thread = threading.Thread(target=self.work, args=(channel, sender), name=f'deliveries {channel}',
                                      daemon=True)
            self.threads[channel] = thread
        thread.start()

    def end(self, channel):
        with self.condition:
            self.senders.pop(channel, None)
            self.threads.pop(channel, None)
            self.condition.notify_all()

    def work(self, channel, sender):
        while not self.stopped and self.senders.get(channel) is sender:
            try:
                waiting = self.deliver(channel)
            except Exception:
                print_exc()
                waiting = True
            with self.condition:
                if not self.stopped and not self.inbox:
                    self.condition.wait(1 if waiting else 60)
            if waiting and not self.stopped:
                # something which can not be written must not keep the processor busy
                time.sleep(0.05)

    def drop_others(self, channel, targets):
        """
        nothing is sent to destinations which the user does not want anymore
        """
        if self.is_unused():
            return
        with self.lock:
            self.persist()
            self.change(("UPDATE deliveries SET state = 'failed', ended = ?, error = 'Switched off or another "
                         "destination' WHERE state = 'waiting' AND channel = ? AND target = ?",
                         [(self.clock(), channel, row['target'])
                          for row in self.select("state = 'waiting' AND channel = ?", (channel,))
                          if row['target'] not in targets]))

    def stop(self, deadline):
        """
        what was not sent waits for the next start
        """
        with self.condition:
            self.stopped = True
            self.condition.notify_all()
        for thread in list(self.threads.values()):
            thread.join(max(0.0, deadline - time.monotonic()))
        with self.lock:
            self.persist()
            if self.db is not None and not any(thread.is_alive() for thread in self.threads.values()):
                self.db.close()
                self.db = None

    # --- looking at it

    def latest(self, limit=500):
        """
        newest first
        """
        if self.is_unused():
            return []
        with self.lock:
            self.persist()
            return self.select(f'1 ORDER BY number DESC LIMIT {int(limit)} --', order='1')

    def retry(self, numbers):
        """
        the user wants failed ones to be sent nevertheless
        """
        now = self.clock()
        with self.lock:
            self.change(("UPDATE deliveries SET state = 'waiting', attempts = 0, error = '', ended = NULL, expires = ? "
                         "WHERE number = ? AND state IN ('failed', 'expired')",
                         [(now + self.valid_seconds, number) for number in numbers]))
        self.blocked.clear()
        with self.condition:
            self.condition.notify_all()


_queues = {}
_queues_lock = threading.Lock()


def get_deliveries(config_dir, create=True):
    """
    the same queue for everybody, None if nobody needed it yet
    """
    with _queues_lock:
        key = str(config_dir)
        if key not in _queues and create:
            _queues[key] = Deliveries(config_dir)
        return _queues.get(key)


def stop_deliveries(deadline):
    with _queues_lock:
        queues = list(_queues.values())
        _queues.clear()
    for queue in queues:
        queue.stop(deadline)
