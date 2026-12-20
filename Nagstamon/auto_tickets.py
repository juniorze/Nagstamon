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
B-143 tickets opened by a policy and B-144 resolution which is only proposed

Opening, off until switched on, first as simulation which only tells what it would do:
- only states of the list (CRITICAL, DOWN by default) which last for the given minutes
- never with doubtful data: a monitor which failed, is stale or does not answer stops everything for it
- never for acknowledged, in downtime, flapping, waiting for a known cause, or already linked to a ticket
- never for alerts which already existed when the policy saw the monitor the first time
- at most so many per hour, also in simulation; reaching it is told in the integration health
- opens by the confirmed writes, so a lost answer never makes a second ticket

Resolution is never done here. After the given minutes of OK, counted only between valid collections, a linked
ticket is shown as ready to resolve, with the reason; somebody has to click and confirm it. An alert which comes back
takes the proposal away. A resource which was removed from the monitor looks the same as one which is OK for Nagstamon,
which only sees problems - that is why it is only proposed.

No GUI imports here.
"""

import json
from pathlib import Path
import threading
import time

from Nagstamon.health import write_file
from Nagstamon.integration_health import tracker

STATE_FILE = 'auto_tickets.json'
MAX_PREVIEW = 50
BY = 'automatic'


def number(value, default):
    try:
        return max(0, int(str(value).strip()))
    except ValueError:
        return default


def collect(monitor, hosts):
    """
    {(monitor, host, service): item} of all problems
    """
    found = {}
    for host in hosts.values():
        for item in [host] + list(host.services.values()):
            if item.status not in ('UP', 'OK', 'PENDING', ''):
                found[(monitor, item.get_host_name(), '' if item.is_host() else item.get_service_name())] = item
    return found


class AutoTickets:
    def __init__(self, config_dir, clock=time.time, create=None, links=None, run=None):
        self.path = Path(config_dir) / STATE_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.create = create
        self.links = links
        self.run = run or (lambda work: threading.Thread(target=work, name='auto-tickets', daemon=True).start())
        self.limited = False
        self.state = {'known': {}, 'seen': {}, 'opened': [], 'preview': [], 'previewed': [], 'ok': {}, 'checked': {},
                      'ready': {}}
        try:
            stored = json.loads(self.path.read_text(encoding='utf-8'))
            for name in self.state:
                if isinstance(stored.get(name), type(self.state[name])):
                    self.state[name] = stored[name]
        except (OSError, ValueError, AttributeError):
            pass

    @staticmethod
    def name(alert):
        return '\t'.join(alert)

    def store(self):
        try:
            write_file(self.path, self.state)
        except OSError:
            pass

    def get_links(self, conf):
        if self.links is None:
            from Nagstamon.ticket_links import get_links
            self.links = get_links(conf.configdir)
        return self.links

    def observe(self, monitor, hosts, conf, healthy):
        """
        one collection of a monitor - returns the decisions about opening, for the preview and the tests
        """
        opening = getattr(conf, 'auto_tickets_enabled', False) is True
        resolving = getattr(conf, 'auto_resolve_enabled', False) is True
        if not opening and not resolving:
            with self.lock:
                # switched on again later, the alerts of then are old ones
                self.state['known'].pop(monitor, None)
            return []
        now = self.clock()
        problems = collect(monitor, hosts) if healthy else {}
        decisions = []
        with self.lock:
            if resolving:
                self.follow(monitor, problems, conf, healthy, now)
            if opening and healthy:
                decisions = self.decide(monitor, problems, conf, now)
            self.store()
        for decision in decisions:
            if decision['action'] == 'open':
                self.run(lambda decision=decision: self.open(conf, decision))
        return decisions

    def decide(self, monitor, problems, conf, now):
        names = {self.name(alert): alert for alert in problems}
        seen = self.state['seen']
        for name in [name for name in seen if name.split('\t', 1)[0] == monitor and name not in names]:
            del seen[name]
        self.state['previewed'] = [name for name in self.state['previewed']
                                   if name.split('\t', 1)[0] != monitor or name in names]
        if monitor not in self.state['known']:
            # what is there now is not new
            self.state['known'][monitor] = sorted(names)
            for name in names:
                seen[name] = now
            return []
        old = set(self.state['known'][monitor]) & set(names)
        self.state['known'][monitor] = sorted(old)
        states = {part.strip().upper() for part in str(conf.auto_tickets_states).split(',') if part.strip()}
        minutes = number(conf.auto_tickets_minutes, 10)
        hourly = number(conf.auto_tickets_hourly, 5)
        self.state['opened'] = [moment for moment in self.state['opened'] if now - moment < 3600]
        simulate = getattr(conf, 'auto_tickets_simulate', True) is not False
        decisions = []
        for name, alert in sorted(names.items()):
            item = problems[alert]
            first = seen.setdefault(name, now)
            reason = self.why_not(conf, alert, item, name in old, states, minutes, now - first)
            if not reason and simulate and name in self.state['previewed']:
                reason = 'it is in the simulation already'
            if not reason and len(self.state['opened']) >= hourly:
                reason = f'the limit of {hourly} tickets per hour is reached'
                self.limited = True
                tracker.failure('Automatic tickets', 'itsm', reason)
            action = 'skip' if reason else 'preview' if simulate else 'open'
            if action != 'skip':
                self.state['opened'].append(now)
                if simulate:
                    # switched to real later, it gets its ticket then
                    self.state['previewed'].append(name)
                    self.state['preview'] = (self.state['preview'] + [
                        f'{time.strftime("%Y-%m-%d %H:%M", time.localtime(now))} {item.status} '
                        f'{alert[1]}{" / " + alert[2] if alert[2] else ""} ({alert[0]})'])[-MAX_PREVIEW:]
                else:
                    seen[name] = float('inf')
            decisions.append({'alert': alert, 'status': item.status, 'message': item.status_information,
                              'action': action, 'reason': reason})
        return decisions

    def why_not(self, conf, alert, item, old, states, minutes, lasting):
        if old:
            return 'it existed when the policy started'
        if item.status not in states:
            return f'{item.status} is not in the list of states'
        if item.is_acknowledged() or item.is_in_scheduled_downtime() or item.is_flapping():
            return 'acknowledged, in downtime or flapping'
        if lasting < 0:
            return 'a ticket was already asked for'
        if lasting < minutes * 60:
            return f'it lasts less than {minutes} min'
        if self.get_links(conf).get(alert):
            return 'it is linked to a ticket already'
        if getattr(conf, 'incidents_enabled', False) is True:
            from Nagstamon.incidents import why_inhibited
            if why_inhibited(conf, *alert):
                return 'it waits for a known cause'
        return ''

    def open(self, conf, decision):
        from Nagstamon import tickets
        monitor, host, service = decision['alert']
        title = f'{decision["status"]} {host}' + (f' / {service}' if service else '')
        text = tickets.make_draft(monitor, host, service, decision['status'], decision['message']).text \
            if self.create is None else decision['message']
        try:
            (self.create or tickets.create)(conf, decision['alert'], title, text, BY, conf.auto_tickets_system)
            tracker.success('Automatic tickets', 'itsm', 0)
        except Exception as error:
            tracker.failure('Automatic tickets', 'itsm', f'{type(error).__name__}: {error}'[:200])

    def follow(self, monitor, problems, conf, healthy, now):
        minutes = number(conf.auto_resolve_minutes, 30)
        for alert, link in self.get_links(conf).all():
            if alert[0] != monitor or link.get('state') in ('resolved', 'closed'):
                continue
            key = link['ticket']
            if not healthy:
                # the time of doubt does not count, also not the one up to the next valid collection
                self.state['checked'].pop(key, None)
                continue
            if tuple(alert) in problems:
                for name in ('ok', 'checked', 'ready'):
                    self.state[name].pop(key, None)
                continue
            last = self.state['checked'].get(key)
            self.state['checked'][key] = now
            if last is None:
                self.state['ok'].setdefault(key, 0)
                continue
            self.state['ok'][key] = self.state['ok'].get(key, 0) + now - last
            lasting = int(self.state['ok'][key] // 60)
            if lasting >= minutes and key not in self.state['ready']:
                self.state['ready'][key] = f'OK for {lasting} min with valid collections, ' \
                                           f'seen at {time.strftime("%Y-%m-%d %H:%M", time.localtime(now))}'

    def ready(self, ticket_key):
        with self.lock:
            return self.state['ready'].get(ticket_key, '')

    def done(self, ticket_key):
        with self.lock:
            for name in ('ok', 'checked', 'ready'):
                self.state[name].pop(ticket_key, None)
            self.store()

    def preview(self):
        with self.lock:
            return list(self.state['preview'])


machines = {}
machines_lock = threading.Lock()


def get_auto_tickets(config_dir):
    with machines_lock:
        if str(config_dir) not in machines:
            machines[str(config_dir)] = AutoTickets(config_dir)
        return machines[str(config_dir)]
