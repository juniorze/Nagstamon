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
Health of everything Nagstamon talks to besides the monitors: ticket systems, message channels, storage, local services

- every integration has its own entry: last attempt, last success, latency of the last success, last error
- an integration which is switched off is "off", never "failing"
- the process being alive is told by health.py, this tells only if the integrations work
- a check on demand is allowed at most every MIN_CHECK_SECONDS per integration
- errors are sanitized and cut, they never contain a secret or an address with a password

No GUI imports here: this module must stay importable without Qt.
"""

from dataclasses import dataclass
from datetime import datetime
import threading
from time import monotonic

from Nagstamon.log_sanitizer import sanitize

MIN_CHECK_SECONDS = 30
MAX_ERROR = 200
KINDS = ('itsm', 'channel', 'storage', 'service')
# ok: the last attempt worked, failing: it did not, unknown: never tried yet, off: switched off
STATES = ('ok', 'failing', 'unknown', 'off')


def clean(text):
    return sanitize(' '.join(str(text or '').split()))[:MAX_ERROR]


@dataclass
class Entry:
    name: str
    kind: str
    enabled: bool = True
    last_attempt: datetime = None
    last_success: datetime = None
    # seconds
    latency: float = None
    error: str = ''
    failing: bool = False
    checked_at: float = None

    @property
    def state(self):
        if not self.enabled:
            return 'off'
        if self.failing:
            return 'failing'
        return 'ok' if self.last_success else 'unknown'

    def to_dict(self, now=None):
        now = now or datetime.now()
        return {'name': self.name, 'kind': self.kind, 'state': self.state,
                'last_attempt': iso(self.last_attempt), 'last_success': iso(self.last_success),
                'age_seconds': int((now - self.last_success).total_seconds()) if self.last_success else None,
                'latency_ms': round(self.latency * 1000) if self.latency is not None else None,
                'error': self.error if self.enabled else ''}


def iso(value):
    return value.astimezone().isoformat(timespec='seconds') if value else None


class Tracker:
    def __init__(self, clock=datetime.now, ticks=monotonic):
        self.clock, self.ticks = clock, ticks
        self.entries = {}
        # {name: function which raises if it does not work and may return a text}
        self.checkers = {}
        # {name: function which tells a problem now, '' if none} - for parts which only keep a problem text
        self.probes = {}
        self.lock = threading.Lock()

    def get(self, name, kind):
        if kind not in KINDS:
            raise ValueError(f'unknown kind: {kind}')
        entry = self.entries.get(name)
        if entry is None:
            entry = self.entries[name] = Entry(name, kind)
        return entry

    # --- told by the integrations

    def register(self, name, kind, enabled=True, checker=None, probe=None):
        with self.lock:
            entry = self.get(name, kind)
            entry.enabled = bool(enabled)
            if not enabled:
                entry.failing, entry.error = False, ''
            if checker is not None:
                self.checkers[name] = checker
            if probe is not None:
                self.probes[name] = probe

    def forget(self, name):
        with self.lock:
            self.entries.pop(name, None)
            self.checkers.pop(name, None)
            self.probes.pop(name, None)

    def attempt(self, name, kind):
        with self.lock:
            self.get(name, kind).last_attempt = self.clock()

    def success(self, name, kind, latency=None):
        with self.lock:
            entry = self.get(name, kind)
            entry.last_attempt = entry.last_attempt or self.clock()
            entry.last_success = self.clock()
            entry.latency = latency
            entry.failing, entry.error = False, ''

    def failure(self, name, kind, error):
        with self.lock:
            entry = self.get(name, kind)
            entry.last_attempt = entry.last_attempt or self.clock()
            entry.failing, entry.error = True, clean(error) or 'failed'

    # --- asked

    def check(self, name):
        """
        try it now, if it may be tried - False if it was tried too short ago or can not be tried
        """
        with self.lock:
            entry, checker = self.entries.get(name), self.checkers.get(name)
            if entry is None or checker is None or not entry.enabled:
                return False
            now = self.ticks()
            if entry.checked_at is not None and now - entry.checked_at < MIN_CHECK_SECONDS:
                return False
            entry.checked_at = now
        self.attempt(name, entry.kind)
        started = self.ticks()
        try:
            checker()
        except Exception as error:
            self.failure(name, entry.kind, str(error) or type(error).__name__)
        else:
            self.success(name, entry.kind, self.ticks() - started)
        return True

    def read_probes(self):
        """
        parts which only keep a problem text are asked when somebody looks
        """
        for name, probe in list(self.probes.items()):
            entry = self.entries.get(name)
            if entry is None or not entry.enabled:
                continue
            try:
                problem = probe()
            except Exception as error:
                problem = type(error).__name__
            if problem:
                self.failure(name, entry.kind, problem)
            elif entry.failing or not entry.last_success:
                self.success(name, entry.kind)

    def snapshot(self):
        self.read_probes()
        now = self.clock()
        with self.lock:
            return [entry.to_dict(now) for entry in sorted(self.entries.values(), key=lambda one: (one.kind, one.name))]

    def summary(self):
        """
        (failing, all switched on)
        """
        found = [entry for entry in self.snapshot() if entry['state'] != 'off']
        return sum(entry['state'] == 'failing' for entry in found), len(found)


tracker = Tracker()


def describe(entry):
    """
    one line for people
    """
    text = f'{entry["name"]}: {entry["state"]}'
    if entry['state'] == 'off':
        return text
    if entry['age_seconds'] is not None:
        minutes = entry['age_seconds'] // 60
        text += f', last success {minutes} min ago' if minutes else ', last success just now'
    if entry['latency_ms'] is not None:
        text += f', {entry["latency_ms"]} ms'
    if entry['error']:
        text += f' - {entry["error"]}'
    return text


def describe_all():
    found = tracker.snapshot()
    return '\n'.join(describe(entry) for entry in found) if found else 'Nothing to watch yet.'


def watch_services():
    """
    entries for what runs in this Nagstamon, following the settings - called after start and after OK in settings
    """
    from Nagstamon import agent_api, deliveries, history, inbound, status_files
    from Nagstamon.config import conf
    folder = conf.configdir
    queue = deliveries.get_deliveries(folder, create=False)
    tracker.register('Webhook', 'channel', enabled=bool(conf.webhook_enabled and conf.webhook_url))
    tracker.register('Teams', 'channel', enabled=bool(conf.teams_enabled is True and conf.teams_url))
    tracker.register('Slack', 'channel', enabled=bool(conf.slack_enabled is True and conf.slack_token))
    tracker.register('Mail', 'channel', enabled=conf.mail_enabled is True)
    tracker.register('Telegram', 'channel', enabled=bool(conf.telegram_enabled and conf.telegram_bot_token))
    tracker.register('Delivery queue', 'storage', enabled=queue is not None, probe=lambda: getattr(
        deliveries.get_deliveries(folder, create=False), 'problem', ''))
    tracker.register('History', 'storage', enabled=bool(conf.history_enabled),
                     probe=lambda: history.get_history(folder).problem)
    tracker.register('Status files', 'storage', enabled=conf.status_files_enabled is True, probe=lambda: getattr(
        status_files.get_status_files(folder, create=False), 'problem', ''))
    tracker.register('Inbound alerts', 'service', enabled=conf.inbound_enabled is True,
                     probe=lambda: inbound.problem or ('' if inbound.current else 'Not running'))
    tracker.register('CMDB (GLPI)', 'itsm', enabled=bool(conf.cmdb_enabled is True and str(conf.cmdb_url).strip()))
    tracker.register('Local API', 'service', enabled=bool(conf.agent_api_enabled),
                     probe=lambda: '' if agent_api.current else 'Not running')
