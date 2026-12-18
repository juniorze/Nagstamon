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
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA

"""
health of the process: is it alive, is it collecting, is a collection stuck

- heartbeat.json in the config folder tells an external monitor both, written only if switched on
- the watchdog restarts a collection without progress, a few times with growing patience, then only warns
"""

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic

from Nagstamon.integration_health import tracker as integration_tracker

HEARTBEAT_FILE = 'heartbeat.json'
# seconds without the end of a poll - one request may take up to http_session.MAX_SECONDS
STALL_SECONDS = 300
MAX_RESTARTS = 3
# seconds between checks and heartbeats
CHECK_SECONDS = 30

_last_file = None
_lock = threading.Lock()


def stalled(server, now=None):
    started = getattr(server, 'poll_started', None)
    return started is not None and (now if now is not None else monotonic()) - started > STALL_SECONDS


class Watchdog:
    def __init__(self):
        # restarts in a row without success in between, per monitor name
        self.restarts = {}
        self.restarted_at = {}

    def check(self, servers, now=None):
        """
        list of (name, 'restart' or 'warn') for the stuck collections
        """
        now = monotonic() if now is None else now
        found = []
        for name, server in list(servers.items()):
            if not getattr(server, 'enabled', True):
                continue
            count = self.restarts.get(name, 0)
            restarted = self.restarted_at.get(name)
            if count and server.last_success is not None and restarted is not None and \
                    server.last_success > restarted:
                # it works again
                self.restarts.pop(name, None)
                self.restarted_at.pop(name, None)
                count = 0
            started = getattr(server, 'poll_started', None)
            if started is None:
                continue
            # every restart in a row doubles the patience
            if now - started <= STALL_SECONDS * 2 ** count:
                continue
            if count >= MAX_RESTARTS:
                found.append((name, 'warn'))
                continue
            self.restarts[name] = count + 1
            self.restarted_at[name] = datetime.now()
            found.append((name, 'restart'))
        return found


def iso(value):
    return value.astimezone().isoformat(timespec='seconds') if value else None


def heartbeat_data(servers, watchdog, version='', now=None):
    now = monotonic() if now is None else now
    wall = datetime.now()
    entries = {}
    for name, server in list(servers.items()):
        if not getattr(server, 'enabled', True):
            continue
        started = getattr(server, 'poll_started', None)
        entries[name] = {'state': getattr(server, 'source_state', 'UNKNOWN'),
                         'last_attempt': iso(getattr(server, 'last_attempt', None)),
                         'last_success': iso(getattr(server, 'last_success', None)),
                         'polling_since': iso(wall - timedelta(seconds=now - started)) if started is not None else None,
                         'stalled': stalled(server, now),
                         'restarts': watchdog.restarts.get(name, 0) if watchdog else 0}
    return {'running': True,
            'pid': os.getpid(),
            'version': version,
            'written': iso(wall),
            'check_seconds': CHECK_SECONDS,
            'servers': entries,
            'integrations': integration_tracker.snapshot()}


def write_file(path, data):
    temporary = path.with_suffix('.tmp')
    with open(temporary, 'w', encoding='utf-8') as file:
        file.write(json.dumps(data, ensure_ascii=False, indent=1))
    # a reader never sees half a file
    os.replace(temporary, path)


def write_heartbeat(config_dir, servers, watchdog, version=''):
    global _last_file
    path = Path(config_dir) / HEARTBEAT_FILE
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_file(path, heartbeat_data(servers, watchdog, version))
        _last_file = path
    return path


def mark_stopped():
    """
    Nagstamon is closed on purpose - an external monitor can tell that from a crash
    """
    global _last_file
    with _lock:
        if _last_file is None or not _last_file.exists():
            return
        try:
            data = json.loads(_last_file.read_text(encoding='utf-8'))
            data.update(running=False, written=iso(datetime.now()))
            write_file(_last_file, data)
        except (OSError, ValueError):
            pass
        _last_file = None
