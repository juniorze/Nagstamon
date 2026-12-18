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
Incidents: alerts of several monitors which belong to one system of the catalog and began at about the same time

- one rule puts alerts together: the same system, so also the same environment, and begun within some minutes
- the user may merge and split incidents, which stays so
- the monitors stay the authority: an incident is over when all of its alerts are, and never because a monitor is silent

The alerts are followed like in the history, so a repetition only counts and a return is another occurrence.
Everything is stored in <configdir>/incidents.json. The same data tells storms of alerts and which notifications
should wait because a system the alert depends on does not work.

No GUI imports here: this module must stay importable without Qt.
"""

from copy import deepcopy
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

from Nagstamon.alert_marks import get_marks, is_worse
from Nagstamon.automatic_downtime import load_gmud_rules
from Nagstamon.catalog import describe, DOWN_STATES, load, TIME_FORMAT
from Nagstamon.deploys import describe as describe_deploy, get_deploys
from Nagstamon.health import write_file
from Nagstamon.history import collect_alerts, compare
from Nagstamon.log_sanitizer import print_exc
from Nagstamon.priority import decide, load_rules

INCIDENTS_FILE = 'incidents.json'
SCHEMA = 1
MAX_INCIDENTS, MAX_MEMBERS = 500, 1000
STATES = ('new', 'open', 'acknowledged', 'in treatment', 'resolved', 'closed')
# seconds in which the alerts of a storm are counted
STORM_SECONDS = 300
# a change might still be the cause for a while
CHANGE_SECONDS = 2 * 3600
INHIBIT_SECONDS = 3600
# an alert of the cause may be found a little later
CAUSE_SECONDS = 300
# what a monitor told before that is too old to silence something
SILENT_SECONDS = 600
# messages are grouped at least so long during a storm
STORM_GROUP_SECONDS = 60
MEMBER = ('monitor', 'site', 'host', 'service', 'status', 'worst', 'message', 'acknowledged', 'downtime', 'started',
          'ended', 'count', 'seen')
# what the user tells about an incident
FIELDS = ('working', 'review', 'reviews', 'checklist', 'messages', 'diagnosis', 'verdicts')


class IncidentError(Exception):
    """
    the text is meant for the user
    """


def get_words(text):
    return {word for word in re.findall(r'[^\W\d_]{3,}', text.lower())}


def get_priority(conf, monitor, host, service, status, marks=None):
    """
    adjusted by the user or out of the rules
    """
    adjusted = (marks or get_marks(conf.configdir)).get_priority(monitor, host, service)
    return adjusted['priority'] if adjusted else \
        decide(load_rules(conf.priority_rules), monitor, host, service, status)[0]


def get_state(incident):
    if incident['closed']:
        return 'closed'
    active = [member for member in incident['members'] if member['ended'] is None]
    if not active:
        return 'resolved'
    if incident.get('working'):
        return 'in treatment'
    if all(member['acknowledged'] for member in active):
        return 'acknowledged'
    return 'open' if incident['seen'] else 'new'


class Incidents:
    """
    used by the window and by all collecting threads
    """

    def __init__(self, config_dir, clock=time.time):
        self.path, self.clock, self.lock = Path(config_dir) / INCIDENTS_FILE, clock, threading.RLock()
        self.config_dir = config_dir
        # {monitor: {'last': time, 'alerts': [...]}}
        self.monitors, self.incidents = {}, []
        # {alert id: {'reason', 'status', 'since'}}, and those which are never inhibited anymore
        self.inhibited, self.overruled = {}, set()
        # {(monitor, host, service): reason}
        self.reasons = {}
        # {scope: times of new alerts}, {scope: begin of the storm}
        self.recent, self.active_storms = {}, {}
        self.load()

    # --- file

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data['schema'] != SCHEMA:
                raise ValueError
            monitors, incidents = data['monitors'], data['incidents']
            for monitor in monitors.values():
                monitor['alerts'] = [{**entry, 'remembered': list(entry['remembered'])} for entry in monitor['alerts']]
            for incident in incidents:
                get_state(incident)
            self.monitors, self.incidents = monitors, incidents
            self.overruled = set(data['overruled'])
        except FileNotFoundError:
            pass
        except OSError:
            print_exc(file=sys.stdout)
        except (ValueError, KeyError, TypeError, AttributeError):
            # might be repaired
            try:
                os.replace(self.path, self.path.with_suffix('.broken.json'))
            except OSError:
                print_exc(file=sys.stdout)

    def save(self):
        if len(self.incidents) > MAX_INCIDENTS:
            over = [entry for entry in self.incidents if get_state(entry) in ('resolved', 'closed')]
            drop = {entry['id'] for entry in over[:len(self.incidents) - MAX_INCIDENTS]}
            self.incidents = [entry for entry in self.incidents if entry['id'] not in drop]
        write_file(self.path, {'schema': SCHEMA, 'monitors': self.monitors, 'incidents': self.incidents,
                               'overruled': sorted(self.overruled)})

    # --- collections

    def observe(self, monitor, hosts, conf, catalog=None):
        """
        a collection has succeeded
        """
        if conf.incidents_enabled is not True:
            return
        catalog = catalog or load(self.config_dir)
        items = collect_alerts(hosts)
        with self.lock:
            now = self.clock()
            before = self.monitors.get(monitor)
            known = {(entry['site'], entry['host'], entry['service']): entry
                     for entry in (before or {}).get('alerts', ())}
            current, changed, events, _ = compare(monitor, known, items, now, before and before['last'])
            for entry in current.values():
                entry['count'], entry['seen'] = entry.get('count', 0) + 1, now
            # an entry which did not change is still the known one
            self.monitors[monitor] = {'last': now, 'alerts': list(current.values())}
            over = [entry for entry in changed if entry['ended'] is not None]
            members = {member['id']: member for incident in self.incidents for member in incident['members']}
            for entry in [*current.values(), *over]:
                if entry['id'] in members:
                    members[entry['id']].update({key: entry[key] for key in MEMBER})
                elif entry['ended'] is None:
                    self.group(entry, conf, catalog)
            self.overruled -= {entry['id'] for entry in over}
            self.count_storms([entry for entry in current.values() if entry['started'] == now and before], now, conf,
                              catalog)
            self.inhibit(now, conf, catalog)
            if before is None or changed or events:
                self.save()

    def group(self, entry, conf, catalog):
        system, _ = catalog.find(entry['monitor'], entry['host'], entry['service'])
        if system is None:
            return
        window = max(1, int(conf.incident_minutes))
        member = {'id': entry['id'], **{key: entry[key] for key in MEMBER}}
        for incident in reversed(self.incidents):
            if incident['system'] == system['id'] and not incident['closed'] and not incident['fixed'] and \
                    len(incident['members']) < MAX_MEMBERS and \
                    entry['started'] - max(other['started'] for other in incident['members']) <= window * 60:
                member['reason'] = f'{describe(system)}, began within {window} minutes after another alert of it'
                incident['members'].append(member)
                return
        member['reason'] = f'{describe(system)}, first alert'
        self.incidents.append(self.make(system['id'], describe(system), system['environment'], [member],
                                        entry['started']))

    @staticmethod
    def make(system, name, environment, members, created):
        return {'id': uuid.uuid4().hex, 'system': system, 'name': name, 'environment': environment,
                'created': created, 'closed': None, 'seen': False,
                # made by hand, so nothing joins it by itself
                'fixed': False, 'members': members}

    # --- storms

    def count_storms(self, fresh, now, conf, catalog):
        limit = int(conf.storm_alerts)
        if limit <= 0:
            self.recent, self.active_storms = {}, {}
            return
        for entry in fresh:
            system, _ = catalog.find(entry['monitor'], entry['host'], entry['service'])
            scope = describe(system) if system else f'{entry["monitor"]}, not in the catalog'
            self.recent.setdefault(scope, []).append(now)
        for scope in list(self.recent):
            times = self.recent[scope] = [moment for moment in self.recent[scope] if now - moment < STORM_SECONDS]
            # it ends at half of the limit, so it does not come and go
            if len(times) >= limit:
                self.active_storms.setdefault(scope, {'since': now, 'alerts': 0})
            elif len(times) <= limit // 2:
                self.active_storms.pop(scope, None)
            if scope in self.active_storms:
                self.active_storms[scope]['alerts'] = max(self.active_storms[scope]['alerts'], len(times))
            if not times:
                del self.recent[scope]

    def storms(self):
        with self.lock:
            return [{'scope': scope, **storm} for scope, storm in sorted(self.active_storms.items())]

    # --- notifications which wait for their cause

    def inhibit(self, now, conf, catalog):
        if conf.inhibit_enabled is not True:
            self.inhibited, self.reasons = {}, {}
            return
        marks = get_marks(self.config_dir)
        entries, broken = [], {}
        for monitor in self.monitors.values():
            for entry in monitor['alerts']:
                system, _ = catalog.find(entry['monitor'], entry['host'], entry['service'])
                if system:
                    entries.append((entry, system))
                    if entry['status'] in DOWN_STATES and now - monitor['last'] <= SILENT_SECONDS:
                        broken[system['id']] = min(broken.get(system['id'], now), entry['started'])
        found, ways = {}, {system['id']: catalog.causes(system['id']) for system in catalog.systems} if broken else {}
        for entry, system in entries:
            alert = entry['monitor'], entry['host'], entry['service']
            causes = ways.get(system['id'], {})
            cause = next((other for other in causes if other in broken
                          and broken[other] <= entry['started'] + CAUSE_SECONDS
                          and catalog.by_id[other]['environment'] == system['environment']
                          # in a circle nobody knows the cause
                          and system['id'] not in ways[other]), None)
            before = self.inhibited.get(entry['id'])
            if cause is None or entry['id'] in self.overruled:
                continue
            if get_priority(conf, *alert, entry['status'], marks) == 1 or now - entry['started'] >= INHIBIT_SECONDS or \
                    before and is_worse(entry['status'], before['status']):
                self.overruled.add(entry['id'])
                continue
            way = ' > '.join(describe(catalog.by_id[step]) for step in causes[cause])
            until = datetime.fromtimestamp(entry['started'] + INHIBIT_SECONDS).strftime('%H:%M')
            found[entry['id']] = {'alert': alert, 'status': before['status'] if before else entry['status'],
                                  'reason': f'Not told because {describe(catalog.by_id[cause])} does not work '
                                            f'({way}), at most until {until}.'}
        self.inhibit_by_relations(now, conf, marks, found)
        self.inhibited, self.reasons = found, {entry['alert']: entry['reason'] for entry in found.values()}

    def inhibit_by_relations(self, now, conf, marks, found):
        """
        a parent the monitor names and the user accepted is down: its children wait, by the same limits
        """
        from Nagstamon.monitor_relations import get_relations
        relations = get_relations(self.config_dir)
        if not relations.data['accepted']:
            return
        down = {}
        for monitor in self.monitors.values():
            if now - monitor['last'] > SILENT_SECONDS:
                continue
            for entry in monitor['alerts']:
                if entry['service'] == '' and entry['status'] in DOWN_STATES:
                    down[entry['monitor'], entry['host']] = entry['started']
        if not down:
            return
        for monitor in self.monitors.values():
            for entry in monitor['alerts']:
                if entry['id'] in found or entry['id'] in self.overruled:
                    continue
                parent = next((parent for parent in relations.accepted_parents(entry['monitor'], entry['host'])
                               if (entry['monitor'], parent) in down
                               and down[entry['monitor'], parent] <= entry['started'] + CAUSE_SECONDS), None)
                if parent is None:
                    continue
                alert = entry['monitor'], entry['host'], entry['service']
                before = self.inhibited.get(entry['id'])
                if get_priority(conf, *alert, entry['status'], marks) == 1 or \
                        now - entry['started'] >= INHIBIT_SECONDS or before and is_worse(entry['status'], before['status']):
                    self.overruled.add(entry['id'])
                    continue
                until = datetime.fromtimestamp(entry['started'] + INHIBIT_SECONDS).strftime('%H:%M')
                found[entry['id']] = {'alert': alert, 'status': before['status'] if before else entry['status'],
                                      'reason': f'Not told because {parent} is down, which the monitor names as a '
                                                f'parent of {entry["host"]} (relation accepted), at most until {until}.'}

    def why_inhibited(self, monitor, host, service):
        with self.lock:
            return self.reasons.get((monitor, host, service), '')

    def overrule(self, monitor, host, service):
        """
        the user wants to be told about this alert
        """
        with self.lock:
            found = [key for key, entry in self.inhibited.items() if entry['alert'] == (monitor, host, service)]
            for key in found:
                del self.inhibited[key]
            self.reasons.pop((monitor, host, service), None)
            self.overruled.update(found)
            self.save()

    # --- reading

    def present(self, incident):
        # the stage of the team, beside the state - older incidents have none
        return {'stage': 'new', **deepcopy(incident), 'state': get_state(incident)}

    def all(self):
        """
        the latest one first
        """
        with self.lock:
            return [self.present(incident) for incident in reversed(self.incidents)]

    def find(self, identifier):
        incident = next((entry for entry in self.incidents if entry['id'] == identifier), None)
        if incident is None:
            raise IncidentError('This incident does not exist anymore.')
        return incident

    def get(self, identifier):
        with self.lock:
            return self.present(self.find(identifier))

    def alerts(self):
        """
        all alerts which are open now
        """
        with self.lock:
            return [(entry['monitor'], entry['host'], entry['service'], entry['status'])
                    for monitor in self.monitors.values() for entry in monitor['alerts']]

    def healthy(self):
        with self.lock:
            return {name for name, monitor in self.monitors.items() if self.clock() - monitor['last'] <= SILENT_SECONDS}

    # --- changes by the user

    def edit(self, change):
        """
        nothing changes if it can not be stored
        """
        with self.lock:
            before = self.incidents
            self.incidents = deepcopy(before)
            try:
                result = change()
                self.save()
                return result
            except OSError as error:
                self.incidents = before
                raise IncidentError(f'The incident could not be stored: {error}') from error
            except IncidentError:
                self.incidents = before
                raise

    def look_at(self, identifier):
        if not self.get(identifier)['seen']:
            self.edit(lambda: self.find(identifier).update(seen=True))

    def change(self, identifier, **values):
        if not set(values) <= set(FIELDS):
            raise ValueError(values)
        self.edit(lambda: self.find(identifier).update(values))

    def set_stage(self, identifier, stage):
        from Nagstamon.alert_marks import STAGES
        if stage not in STAGES:
            raise IncidentError(f'There is no stage "{stage}".')
        self.edit(lambda: self.find(identifier).update(stage=stage))

    def close(self, identifier, closed=True):
        def change():
            incident = self.find(identifier)
            missing = [step['text'] for step in (incident.get('checklist') or {}).get('steps', ())
                       if step['required'] and not step['done']]
            if closed and missing:
                raise IncidentError('These steps of the checklist are still needed: ' + ', '.join(missing))
            incident['closed'] = self.clock() if closed else None
        self.edit(change)

    def merge(self, identifiers):
        """
        into the oldest one
        """
        def change():
            incidents = sorted(map(self.find, identifiers), key=lambda entry: entry['created'])
            if len(incidents) < 2:
                raise IncidentError('Choose at least two incidents.')
            if len({entry['environment'] for entry in incidents}) > 1:
                raise IncidentError('Incidents of different environments can not be merged.')
            if any(entry['closed'] for entry in incidents):
                raise IncidentError('Open the closed incidents again before you merge them.')
            target, *others = incidents
            if any(entry.get(key) for entry in others for key in FIELDS if key not in ('working', 'diagnosis')):
                raise IncidentError('Only the oldest incident may have a checklist, a review or messages.')
            for other in others:
                # it only has been read, so it can be read again
                target['diagnosis'] = target.get('diagnosis') or other.get('diagnosis')
                target['members'].extend({**member, 'reason': f'merged by hand, before: {member["reason"]}'}
                                         for member in other['members'])
                self.incidents.remove(other)
            return target['id']
        return self.edit(change)

    def split(self, identifier, members):
        def change():
            incident = self.find(identifier)
            moved = [member for member in incident['members'] if member['id'] in members]
            if not moved or len(moved) == len(incident['members']):
                raise IncidentError('Choose some of the alerts, but not all of them.')
            incident['members'] = [member for member in incident['members'] if member not in moved]
            new = self.make(incident['system'], incident['name'], incident['environment'], [
                {**member, 'reason': f'split by hand, before: {member["reason"]}'} for member in moved], self.clock())
            new.update(fixed=True, seen=True)
            self.incidents.append(new)
            return new['id']
        return self.edit(change)

    # --- context

    def find_changes(self, identifier, conf, catalog=None):
        """
        changes which were done when the incident began, as evidence for the user
        """
        catalog = catalog or load(self.config_dir)
        incident = self.get(identifier)
        begin = datetime.fromtimestamp(min(member['started'] for member in incident['members']))
        systems = {incident['system'], *catalog.causes(incident['system'])}
        found = []
        for change in catalog.changes:
            start, end = (datetime.strptime(change[key], TIME_FORMAT) for key in ('start', 'end'))
            touched = [describe(catalog.by_id[name]) for name in change['systems'] if name in systems and
                       name in catalog.by_id and catalog.by_id[name]['environment'] == incident['environment']]
            if touched and start <= begin <= end + timedelta(seconds=CHANGE_SECONDS):
                when = 'during it' if begin <= end else f'{int((begin - end).total_seconds() // 60)} min after the end'
                found.append(f'{change["number"]}, {change["start"]} to {change["end"]}, {", ".join(touched)}: '
                             f'the incident began {when}. This is a coincidence in time and no proof.')
        for deploy, system in get_deploys(self.config_dir).of_systems(catalog, systems):
            moment = datetime.fromtimestamp(deploy['time'])
            if system['environment'] == incident['environment'] and \
                    moment <= begin <= moment + timedelta(seconds=CHANGE_SECONDS):
                found.append(f'{moment:{TIME_FORMAT}} {describe_deploy(deploy)}: the incident began '
                             f'{int((begin - moment).total_seconds() // 60)} min later. This is a coincidence in time '
                             'and no proof.')
        for rule in load_gmud_rules(conf.gmud_downtime_rules):
            if rule.enabled and rule.validate() and begin <= rule.deadline and any(
                    member['monitor'] == rule.server and
                    any(word.casefold() in member['service'].casefold() for word in rule.keywords)
                    for member in incident['members']):
                found.append(f'{rule.number}, until {rule.deadline:{TIME_FORMAT}}: an alert fits to this GMUD. Its begin '
                             'is not known, so this is no proof.')
        return found

    def hypotheses(self, identifier, conf, catalog=None):
        """
        possible causes by fixed rules, with their signals and what speaks against them - never certain, never acted on
        [{'cause', 'strength': 'likely', 'possible' or 'no evidence', 'signals', 'against', 'verdict'}]
        """
        catalog = catalog or load(self.config_dir)
        incident = self.get(identifier)
        begin = min(member['started'] for member in incident['members'])
        found = []

        def add(cause, strength, signals, against=()):
            found.append({'cause': cause, 'strength': strength, 'signals': list(signals), 'against': list(against)})

        # systems it depends on which do not work
        ways = catalog.causes(incident['system']) if incident['system'] in catalog.by_id else {}
        for other in self.all():
            if other['id'] == identifier or other['system'] not in ways or other['state'] in ('resolved', 'closed') or \
                    other['environment'] != incident['environment']:
                continue
            down = [member for member in other['members'] if member['ended'] is None and member['status'] in DOWN_STATES]
            if not down:
                continue
            started = min(member['started'] for member in down)
            way = ' > '.join(describe(catalog.by_id[step]) for step in ways[other['system']])
            signals = [f'verified dependency: {way}', f'{len(down)} alerts there say it does not work']
            against = []
            if started <= begin:
                signals.append(f'it began {int((begin - started) // 60)} min before this incident')
            else:
                against.append(f'it began {int((started - begin) // 60)} min after this incident')
            add(f'{describe(catalog.by_id[other["system"]])} does not work', 'possible' if against else 'likely',
                signals, against)
        # parents the monitors name and the user accepted
        from Nagstamon.monitor_relations import get_relations
        relations = get_relations(self.config_dir)
        hosts_down = {(entry['monitor'], entry['host']): entry['started'] for monitor in self.monitors.values()
                      for entry in monitor['alerts'] if entry['service'] == '' and entry['status'] in DOWN_STATES}
        for member in incident['members']:
            for parent in relations.accepted_parents(member['monitor'], member['host']):
                if (member['monitor'], parent) in hosts_down and \
                        not any(entry['cause'] == f'{parent} is down' for entry in found):
                    add(f'{parent} is down', 'likely', [f'{member["monitor"]} names {parent} as parent of '
                                                        f'{member["host"]} (relation accepted)'])
        # changes at that time
        for text in self.find_changes(identifier, conf, catalog):
            add(text.split(':')[0], 'possible', [text], ['a coincidence in time is no proof'])
        # the first alert of the incident
        first = min(incident['members'], key=lambda member: member['started'])
        if len(incident['members']) > 1 and first['service'] == '' and first['status'] in DOWN_STATES:
            add(f'{first["host"]} went down first', 'possible', [f'its alert is the oldest of the incident'],
                ['the first alert seen need not be the cause'])
        # what was found before
        for entry in self.find_similar(identifier, catalog, 3):
            if entry['cause'] and entry['confirmed']:
                add(f'as before: {entry["cause"]}', 'possible', [f'similar incident of {datetime.fromtimestamp(
                    entry["created"]):{TIME_FORMAT}}, {entry["relevance"]}%: {entry["why"]}'])
        missing = []
        if not ways:
            missing.append('no verified dependency of this system in the catalog')
        if not relations.data['accepted']:
            missing.append('no accepted relation from the monitors')
        add('nothing else is known', 'no evidence', [], missing)
        verdicts = incident.get('verdicts') or {}
        for entry in found:
            entry['verdict'] = verdicts.get(entry['cause']) if entry['strength'] != 'no evidence' else None
        # confirmed first, refused last
        order = {'likely': 0, 'possible': 1, 'no evidence': 2}
        found.sort(key=lambda entry: (entry['verdict'] is not None and entry['verdict']['right'] is False,
                                      not (entry['verdict'] or {}).get('right'), order[entry['strength']]))
        return found

    def judge_hypothesis(self, identifier, cause, right, by, note=''):
        """
        the analyst says whether a hypothesis was right - kept with the incident
        """
        def change():
            incident = self.find(identifier)
            incident.setdefault('verdicts', {})[cause] = {'right': bool(right), 'by': by, 'note': note[:500],
                                                         'at': self.clock()}
        self.edit(change)

    def find_similar(self, identifier, catalog=None, limit=5):
        """
        earlier incidents which look alike, with the reasons for it
        """
        catalog = catalog or load(self.config_dir)

        def get_features(incident):
            system = catalog.by_id.get(incident['system'])
            return ({(member['monitor'], member['host'], member['service']) for member in incident['members']},
                    get_words(' '.join(member['message'] for member in incident['members'])),
                    set(map(str.lower, system['tags'])) if system else set())
        this = self.get(identifier)
        alerts, words, tags = get_features(this)
        found = []
        for other in self.all():
            if other['id'] == identifier or other['created'] > this['created']:
                continue
            other_alerts, other_words, other_tags = get_features(other)
            why, relevance = [], 0
            if this['system'] and other['system'] == this['system']:
                why.append('same system')
                relevance += 30
            if alerts & other_alerts:
                why.append('same alert')
                relevance += 30
            likeness = len(words & other_words) / len(words | other_words) if words and other_words else 0
            if likeness >= 0.5:
                why.append(f'{round(likeness * 100)}% of the words of the message')
                relevance += round(30 * likeness)
            if tags & other_tags:
                why.append('tags ' + ', '.join(sorted(tags & other_tags)))
                relevance += 10
            if relevance >= 30:
                review = other.get('review') or {}
                found.append({'id': other['id'], 'name': other['name'], 'created': other['created'],
                              'relevance': relevance, 'why': ', '.join(why), 'cause': review.get('cause', ''),
                              'confirmed': review.get('confirmed') is True, 'solution': review.get('solution', '')})
        return sorted(found, key=lambda entry: (-entry['relevance'], not entry['solution'], -entry['created']))[:limit]


_incidents, _lock = {}, threading.Lock()


def get_incidents(config_dir):
    """
    the same incidents for the window and all threads
    """
    with _lock:
        if config_dir not in _incidents:
            _incidents[config_dir] = Incidents(config_dir)
        return _incidents[config_dir]


def why_inhibited(conf, monitor, host, service):
    """
    reason why nobody should be told about an alert yet
    """
    if conf.incidents_enabled is not True or conf.inhibit_enabled is not True:
        return ''
    return get_incidents(conf.configdir).why_inhibited(monitor, host, service)


def is_storm(conf):
    return conf.incidents_enabled is True and int(conf.storm_alerts) > 0 and \
        bool(get_incidents(conf.configdir).storms())


def get_group_seconds(conf):
    """
    how long messages are grouped
    """
    return max(0, int(conf.notify_group_seconds), STORM_GROUP_SECONDS if is_storm(conf) else 0)
