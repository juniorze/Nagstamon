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
Alerts which come and go or change their severity all the time, found by what was observed

This is independent of the flapping some monitors tell about: it works for all of them, filters nothing and is only
shown. Nothing is stored, after a start it has to be observed again.

No GUI imports here: this module must stay importable without Qt.
"""

from collections import deque
import threading
import time

from Nagstamon.alert_occurrences import NON_ALERT_STATES
from Nagstamon.history import GAP_SECONDS

DEFAULT_MINUTES, MAX_MINUTES = 60, 1440
DEFAULT_CHANGES, MIN_CHANGES, MAX_CHANGES = 4, 2, 100


class Observed:
    """
    one monitor
    """

    def __init__(self):
        self.last = None
        self.states = {}
        # times of the changes by host and service
        self.changes = {}
        self.unstable = set()


class Flapping:

    def __init__(self):
        self.monitors = {}
        self.lock = threading.Lock()

    def observe(self, monitor, hosts, now, minutes=DEFAULT_MINUTES, limit=DEFAULT_CHANGES, gap=GAP_SECONDS):
        """
        mark alerts with at least limit changes within these minutes, until only half as many are left
        """
        items = {}
        for host in hosts.values():
            for key, item in [((host.name, ''), host)] + [((host.name, service.name), service)
                                                          for service in host.services.values()]:
                if item.status and item.status not in NON_ALERT_STATES:
                    items[key] = item
        with self.lock:
            known = self.monitors.setdefault(monitor, Observed())
            states = {key: item.status for key, item in items.items()}
            # nobody knows how often something changed while nobody looked
            if known.last is not None and now - known.last <= gap:
                for key in states.keys() | known.states.keys():
                    if states.get(key) != known.states.get(key):
                        known.changes.setdefault(key, deque(maxlen=MAX_CHANGES)).append(now)
            known.last, known.states = now, states
            for key, times in list(known.changes.items()):
                while times and times[0] < now - minutes * 60:
                    times.popleft()
                if len(times) >= limit:
                    known.unstable.add(key)
                elif len(times) <= limit / 2:
                    known.unstable.discard(key)
                if not times:
                    del known.changes[key]
            for key, item in items.items():
                item.unstable = len(known.changes[key]) if key in known.unstable else 0

    def forget(self, monitor):
        with self.lock:
            self.monitors.pop(monitor, None)


_flapping = Flapping()


def bounded(value, default, lowest, highest):
    try:
        return min(highest, max(lowest, int(value)))
    except (TypeError, ValueError):
        return default


def update(monitor, hosts, conf, now=None):
    """
    after a successful collection
    """
    if conf.flapping_enabled is not True:
        _flapping.forget(monitor)
        return
    _flapping.observe(monitor, hosts, time.monotonic() if now is None else now,
                      bounded(conf.flapping_minutes, DEFAULT_MINUTES, 1, MAX_MINUTES),
                      bounded(conf.flapping_changes, DEFAULT_CHANGES, MIN_CHANGES, MAX_CHANGES),
                      # rarely asked monitors have no gaps either
                      max(GAP_SECONDS, 3 * bounded(conf.update_interval_seconds, 60, 1, 86400)))
