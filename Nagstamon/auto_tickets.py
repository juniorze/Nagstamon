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
- a ticket which could not be opened is tried again as long as the alert lasts, after RETRY_SECONDS and then always later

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
# how bad a state is, for telling that an alert got worse
RANK = {'INFORMATION': 1, 'WARNING': 2, 'AVERAGE': 3, 'UNKNOWN': 3, 'HIGH': 4, 'CRITICAL': 5, 'UNREACHABLE': 5,
        'DISASTER': 6, 'DOWN': 6}
MAX_PREVIEW = 50
# first and longest time until a ticket which could not be opened is tried again
RETRY_SECONDS = 300
MAX_RETRY_SECONDS = 4 * 3600
BY = 'automatic'


def number(value, default):
    try:
        return max(0, int(str(value).strip()))
    except ValueError:
        return default


def priority_of(conf, alert, status):
    """
    the priority as Nagstamon shows it: set by hand, else by the rules
    """
    from Nagstamon.alert_marks import get_marks
    from Nagstamon.priority import decide, load_rules
    adjusted = get_marks(conf.configdir).get_priority(*alert)
    return adjusted['priority'] if adjusted else decide(load_rules(conf.priority_rules), *alert, status)[0]


def customer_of(conf, alert):
    """
    name of the customer by the catalog, empty if none or not clear
    """
    from Nagstamon import catalog
    found = catalog.load(conf.configdir).customer(*alert)[0]
    return found['name'] if found else ''


def incident_members(conf, alert):
    """
    the open alerts of the incident of an alert, empty without incidents
    """
    if getattr(conf, 'incidents_enabled', False) is not True:
        return []
    from Nagstamon.incidents import get_incidents
    for incident in get_incidents(conf.configdir).all():
        members = [(member['monitor'], member['host'], member['service']) for member in incident['members']
                   if member.get('ended') is None]
        if tuple(alert) in members:
            return members
    return []


def finished_runs(conf, monitor):
    """
    runs of automations and runbooks of a monitor which have a result
    """
    from Nagstamon import automation
    # only an engine which runs already: creating one here would start automations as a side effect
    engine = automation._engine
    if engine is None:
        return []
    try:
        return [run for run in engine.runs.latest(200, monitor) if run.get('ended')]
    except Exception:
        return []


def get_stage_marks(conf):
    from Nagstamon.alert_marks import get_marks
    return get_marks(conf.configdir)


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
    def __init__(self, config_dir, clock=time.time, create=None, links=None, run=None, comment=None):
        self.path = Path(config_dir) / STATE_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.create = create
        self.comment = comment
        self.links = links
        self.run = run or (lambda work: threading.Thread(target=work, name='auto-tickets', daemon=True).start())
        self.limited = False
        self.state = {'known': {}, 'seen': {}, 'opened': [], 'preview': [], 'previewed': [], 'ok': {}, 'checked': {},
                      'ready': {}, 'proposals': {}, 'worst': {}, 'told': [],
                      # {name: {first, tries, next}} of the tickets which are asked for, but not confirmed
                      'asked': {}}
        try:
            stored = json.loads(self.path.read_text(encoding='utf-8'))
            for name in self.state:
                if isinstance(stored.get(name), type(self.state[name])):
                    self.state[name] = stored[name]
        except (OSError, ValueError, AttributeError):
            pass
        for name in self.state['asked']:
            # Nagstamon ended before the answer, asking again never makes a second ticket
            self.ask_again(name)

    def ask_again(self, name):
        if name in self.state['seen'] and name in self.state['asked']:
            self.state['seen'][name] = self.state['asked'][name]['first']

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
        if healthy:
            self.requeue(monitor, collect(monitor, hosts), conf)
        if not opening and not resolving:
            with self.lock:
                # switched on again later, the alerts of then are old ones
                self.state['known'].pop(monitor, None)
            return []
        now = self.clock()
        problems = collect(monitor, hosts) if healthy else {}
        decisions = []
        with self.lock:
            self.follow(monitor, problems, conf, healthy, now, opening, resolving)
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
            self.state['asked'].pop(name, None)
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
            asked = self.state['asked'].get(name)
            if not reason and asked and now < asked['next']:
                reason = 'the ticket could not be opened, it is tried again later'
            if not reason and simulate and name in self.state['previewed']:
                reason = 'it is in the simulation already'
            if not reason and len(self.state['opened']) >= hourly:
                reason = f'the limit of {hourly} tickets per hour is reached'
                self.limited = True
                tracker.failure('Automatic tickets', 'itsm', reason)
            joined = self.joinable(conf, alert) if not reason else None
            if joined:
                # B-143 one ticket for the incident: the alert joins the ticket of another alert of it
                decisions.append({'alert': alert, 'status': item.status, 'message': item.status_information,
                                  'action': 'join', 'reason': f'its incident has {joined["ticket"]}'})
                if simulate:
                    # switched to real later, it joins then
                    self.state['previewed'].append(name)
                else:
                    seen[name] = float('inf')
                    from Nagstamon.itsm import TicketRef
                    self.get_links(conf).add(alert, TicketRef.from_key(joined['ticket']), joined['url'], BY)
                continue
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
                    tries = asked['tries'] + 1 if asked else 1
                    self.state['asked'][name] = {
                        'first': first, 'tries': tries,
                        'next': now + min(RETRY_SECONDS * 2 ** min(tries - 1, 10), MAX_RETRY_SECONDS)}
            decisions.append({'alert': alert, 'status': item.status, 'message': item.status_information,
                              'action': action, 'reason': reason})
        return decisions

    def joinable(self, conf, alert):
        links = self.get_links(conf)
        for other in incident_members(conf, alert):
            if other != tuple(alert):
                found = [link for link in links.get(other) if link.get('state') not in ('resolved', 'closed')]
                if found:
                    return found[0]
        return None

    def why_not(self, conf, alert, item, old, states, minutes, lasting):
        if old:
            return 'it existed when the policy started'
        if item.status not in states:
            return f'{item.status} is not in the list of states'
        if item.is_acknowledged() or item.is_in_scheduled_downtime() or item.is_flapping():
            return 'acknowledged, in downtime or flapping'
        customers = {part.strip().lower() for part in str(getattr(conf, 'auto_tickets_customers', '') or '')
                     .split(',') if part.strip()}
        if customers and customer_of(conf, alert).lower() not in customers:
            return 'its customer is not in the list'
        priorities = {part.strip().upper() for part in str(getattr(conf, 'auto_tickets_priorities', '') or '')
                      .split(',') if part.strip()}
        if priorities:
            priority = f'P{priority_of(conf, alert, item.status)}'
            if priority not in priorities:
                return f'{priority} is not in the list of priorities'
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
        name = self.name(decision['alert'])
        try:
            text = tickets.make_draft(monitor, host, service, decision['status'], decision['message'])[1]
            result = (self.create or tickets.create)(conf, decision['alert'], title, text, BY,
                                                     conf.auto_tickets_system)
            problem = '' if result.ok else f'{result.state}: {result.error}'
        except Exception as error:
            problem = f'{type(error).__name__}: {error}'
        with self.lock:
            if problem:
                self.ask_again(name)
            else:
                self.state['asked'].pop(name, None)
            self.store()
        if problem:
            tracker.failure('Automatic tickets', 'itsm', problem[:200])
        else:
            tracker.success('Automatic tickets', 'itsm', 0)

    def follow(self, monitor, problems, conf, healthy, now, opening, resolving):
        minutes = number(conf.auto_resolve_minutes, 30)
        for alert, link in self.get_links(conf).all():
            if alert[0] != monitor:
                continue
            key = link['ticket']
            item = problems.get(tuple(alert))
            if link.get('state') in ('resolved', 'closed'):
                # B-074 the ticket says done, the monitor does not: reopen or a new one, never by itself
                if not healthy:
                    continue
                if item is not None and resolving:
                    finished = link['state']
                    self.state['proposals'][key] = (
                        'reopen' if finished == 'resolved' else 'new',
                        f'the ticket is {finished} but the alert is {item.status} again, seen at '
                        f'{time.strftime("%Y-%m-%d %H:%M", time.localtime(now))}')
                else:
                    self.state['proposals'].pop(key, None)
                continue
            if opening and item is not None and link.get('by') == BY:
                self.tell_worse(conf, alert, key, item)
                self.tell_facts(conf, alert, key, item)
            if not resolving:
                continue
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

    def requeue(self, monitor, problems, conf):
        """
        B-145 a ticket which ends while the alert does not: the alert goes back into the queue, once per ending
        """
        links = self.get_links(conf)
        for alert, link in links.all():
            item = problems.get(tuple(alert))
            state = link.get('state')
            if alert[0] != monitor or item is None or state not in ('resolved', 'closed') or \
                    link.get('requeued') == state:
                continue
            links.update(alert, link['ticket'], requeued=state)
            marks = get_stage_marks(conf)
            if marks.get_stage(*alert) != 'new':
                from Nagstamon.itsm import TicketRef
                marks.set_stage([tuple(alert)], 'new', BY, f'{TicketRef.from_key(link["ticket"]).id} is {state} but '
                                                           f'the alert is still {item.status}')

    def say(self, conf, key, text):
        def work():
            from Nagstamon import tickets
            try:
                (self.comment or tickets.comment)(conf, key, text[:2000], BY)
            except Exception as error:
                tracker.failure('Automatic tickets', 'itsm', f'{type(error).__name__}: {error}'[:200])
        self.run(work)

    def tell_facts(self, conf, alert, key, item):
        """
        B-143 results of automations and runbooks, acknowledgement and downtime - each once for a ticket
        """
        from Nagstamon.automation_runs import RESULT_TEXTS
        told = self.state['told']
        facts = []
        for run in finished_runs(conf, alert[0]):
            if (run.get('host'), run.get('service')) == tuple(alert[1:]) and f'{key}|run|{run["id"]}' not in told:
                facts.append((f'{key}|run|{run["id"]}',
                              f'Nagstamon: automation {run.get("rule", "")} {run.get("state", "")}, '
                              f'{RESULT_TEXTS.get(run.get("result", ""), run.get("result", ""))}.'))
        for name, flag in (('acknowledged', item.is_acknowledged()), ('in downtime', item.is_in_scheduled_downtime())):
            if flag and f'{key}|{name}' not in told:
                facts.append((f'{key}|{name}', f'Nagstamon: the alert is {name} in the monitor.'))
        for mark, text in facts:
            told.append(mark)
            self.say(conf, key, text)
        del told[:-2000]

    def tell_worse(self, conf, alert, key, item):
        """
        B-143 an automatic ticket gets one comment for every new worst state, never the same twice
        """
        worst = self.state['worst'].get(key)
        rank = RANK.get(item.status, 0)
        if worst is not None and rank <= RANK.get(worst, 0):
            return
        self.state['worst'][key] = item.status
        if worst is None:
            return
        self.say(conf, key, f'Nagstamon: {alert[1]}{" / " + alert[2] if alert[2] else ""} got worse: {worst} -> '
                            f'{item.status}. {item.status_information}')

    def proposal(self, ticket_key):
        """
        (what, why) - resolve, reopen or new, or nothing
        """
        with self.lock:
            if ticket_key in self.state['ready']:
                return 'resolve', self.state['ready'][ticket_key]
            return tuple(self.state['proposals'].get(ticket_key, ('', '')))

    def ready(self, ticket_key):
        with self.lock:
            return self.state['ready'].get(ticket_key, '')

    def done(self, ticket_key):
        with self.lock:
            for name in ('ok', 'checked', 'ready', 'proposals', 'worst'):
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
