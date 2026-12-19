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
What the control room wall shows - read only, nothing can be done from it

- customers, critical incidents, integrations and the last valid collection of every monitor
- a monitor which is not current is always told, so the wall never looks fine with old data
- views turn by themselves; a new critical alert stops the turning on the first view for a while

No GUI imports here.
"""

import time

from Nagstamon.helpers import STATES

CRITICAL = {'HIGH', 'CRITICAL', 'DISASTER', 'UNREACHABLE', 'DOWN'}


def is_critical(status):
    return status in CRITICAL


def worst(statuses):
    known = [status for status in statuses if status in STATES]
    return max(known, key=STATES.index) if known else ''


def plural(number, word):
    return f'{number} {word}' + ('' if number == 1 else 's')


def summarize(problems, sources):
    old = sorted(name for name, (state, _) in sources.items() if state != 'OK')
    text = f'{plural(len(problems), "alert")}, worst {worst(problem["status"] for problem in problems)}' \
        if problems else 'No alerts reported.'
    if old:
        text += f' The data of {", ".join(old)} is old or missing.'
    return text


def make_views(problems, sources, catalog, incidents, integrations):
    """
    sources: {monitor: (source state, time of the last valid collection)}
    """
    customers = {}
    for entry in problems:
        found = catalog.customer(entry['server'], entry['host'], entry['service'])[0] if catalog else None
        customers.setdefault(found['name'] if found else '', []).append(entry['status'])
    lines = []
    for name in sorted(customers, key=lambda name: (name == '', name.lower())):
        status = worst(customers[name])
        lines.append((f'{name or "Not mapped"}: {plural(len(customers[name]), "alert")}, worst {status}', status))
    views = [{'title': 'Customers', 'lines': lines or [('No alerts reported.', '')]}]

    critical = []
    for incident in incidents:
        if incident.get('state') in ('closed', 'resolved'):
            continue
        status = worst(member['status'] for member in incident['members'] if member.get('ended') is None)
        if is_critical(status):
            critical.append((f'{incident["name"]}: {status}', status))
    views.append({'title': 'Critical incidents', 'lines': critical or [('No critical incident open.', '')]})

    told = []
    for entry in integrations:
        if entry['state'] == 'off':
            continue
        text = f'{entry["name"]}: {entry["state"]}'
        if entry.get('error'):
            text += f' - {entry["error"]}'
        told.append((text, 'CRITICAL' if entry['state'] == 'failing' else ''))
    views.append({'title': 'Integrations', 'lines': told or [('No integration switched on.', '')]})

    monitors = []
    for name in sorted(sources):
        state, last = sources[name]
        text = f'{name}: {state}, last valid collection {last or "never"}'
        if state != 'OK':
            text += ' - the data is old'
        monitors.append((text, '' if state == 'OK' else 'UNKNOWN'))
    views.append({'title': 'Monitors', 'lines': monitors or [('No monitor switched on.', '')]})
    return views


class Rotation:
    PAUSE_SECONDS = 300

    def __init__(self, count, seconds=20, pause_on_critical=True, clock=time.monotonic):
        self.count, self.seconds, self.pause_on_critical, self.clock = count, seconds, pause_on_critical, clock
        self.current, self.turned, self.paused_until = 0, clock(), None
        self.seen = set()

    @property
    def paused(self):
        return self.paused_until is not None and self.clock() < self.paused_until

    def step(self, critical):
        """
        critical: keys of the critical alerts now - which view to show
        """
        now = self.clock()
        new = set(critical) - self.seen
        self.seen = set(critical)
        if new and self.pause_on_critical:
            self.current, self.turned, self.paused_until = 0, now, now + self.PAUSE_SECONDS
            return self.current
        if self.paused or self.seconds <= 0 or self.count < 2:
            return self.current
        if self.paused_until is not None:
            self.paused_until = None
            self.current, self.turned = (self.current + 1) % self.count, now
        elif now - self.turned >= self.seconds:
            self.current, self.turned = (self.current + 1) % self.count, now
        return self.current
