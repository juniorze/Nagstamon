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
Relations between hosts which the monitors already know: parents in Nagios, trigger dependencies in Zabbix

- only read, never written to a monitor, and the alerts stay as they are
- a failed reading keeps the relations read before and tells its error; the age is always known
- a relation never keeps a notice back by itself: only after the user accepted it
- a circle is shown and never used

Stored in <configdir>/monitor_relations.json. No GUI imports here.
"""

import json
from pathlib import Path
import threading
import time

from Nagstamon.health import write_file

RELATIONS_FILE = 'monitor_relations.json'
SCHEMA = 1
# a monitor is asked at most once in this time
READ_SECONDS = 3600
MAX_RELATIONS = 20000


def parse_nagios(answer):
    """
    (parent, child) out of objectjson.cgi?query=hostlist&details=true
    """
    hosts = ((answer or {}).get('data') or {}).get('hostlist')
    if not isinstance(hosts, dict):
        raise ValueError('The monitor did not send a list of hosts.')
    return sorted({(str(parent), str(name)) for name, host in hosts.items() if isinstance(host, dict)
                   for parent in host.get('parents') or () if parent and str(parent) != str(name)})


def parse_zabbix(triggers):
    """
    (parent, child) out of trigger.get with selectHosts and selectDependencies: the host of a trigger depends on the
    hosts of the triggers it depends on, which are found among the same triggers
    """
    triggers = list(triggers or ())
    hosts = {str(trigger.get('triggerid')): [host.get('host') for host in trigger.get('hosts') or () if host.get('host')]
             for trigger in triggers}
    found = set()
    for trigger in triggers:
        for dependency in trigger.get('dependencies') or ():
            for parent in hosts.get(str(dependency.get('triggerid')), ()):
                for child in hosts[str(trigger.get('triggerid'))]:
                    if parent != child:
                        found.add((parent, child))
    return sorted(found)


def find_circles(pairs):
    """
    hosts which are their own parent somewhere up
    """
    parents = {}
    for parent, child in pairs:
        parents.setdefault(child, set()).add(parent)
    circled = set()
    for start in parents:
        seen, todo = set(), list(parents[start])
        while todo:
            current = todo.pop()
            if current == start:
                circled.add(start)
                break
            if current not in seen:
                seen.add(current)
                todo.extend(parents.get(current, ()))
    return circled


class Relations:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / RELATIONS_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.data = {'schema': SCHEMA, 'monitors': {}, 'accepted': []}
        self.problem = ''
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and data.get('schema') == SCHEMA and isinstance(data.get('monitors'), dict):
                self.data = {'schema': SCHEMA, 'monitors': data['monitors'],
                             'accepted': [list(entry) for entry in data.get('accepted') or ()]}
            else:
                self.problem = 'The relations file is from another version and is not used.'
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            self.problem = f'The relations file can not be read: {error}'

    def save(self):
        write_file(self.path, self.data)

    def is_due(self, monitor):
        entry = self.data['monitors'].get(monitor)
        return entry is None or self.clock() - entry.get('tried', 0) >= READ_SECONDS

    def store(self, monitor, source, pairs=None, error=''):
        """
        pairs None: the reading failed, what was read before stays
        """
        with self.lock:
            entry = self.data['monitors'].setdefault(monitor, {'source': source, 'read': None, 'relations': []})
            entry.update(source=source, tried=self.clock(), error=str(error)[:300])
            if pairs is not None:
                entry.update(read=self.clock(), relations=[list(pair) for pair in pairs[:MAX_RELATIONS]], error='')
            self.save()

    def accept(self, monitor, parent, child, accepted=True):
        with self.lock:
            key = [monitor, parent, child]
            self.data['accepted'] = [entry for entry in self.data['accepted'] if entry != key] + \
                ([key] if accepted else [])
            self.save()

    def is_accepted(self, monitor, parent, child):
        return [monitor, parent, child] in self.data['accepted']

    def all(self):
        """
        every relation with its monitor, source, age and whether it is accepted or in a circle
        """
        found = []
        for monitor, entry in sorted(self.data['monitors'].items()):
            pairs = [tuple(pair) for pair in entry.get('relations') or ()]
            circled = find_circles(pairs)
            for parent, child in pairs:
                found.append({'monitor': monitor, 'parent': parent, 'child': child, 'source': entry.get('source', ''),
                              'read': entry.get('read'), 'accepted': self.is_accepted(monitor, parent, child),
                              'circle': child in circled})
        return found

    def readings(self):
        return {monitor: {key: entry.get(key) for key in ('source', 'read', 'tried', 'error')}
                for monitor, entry in self.data['monitors'].items()}

    def accepted_parents(self, monitor, host):
        """
        parents of the host the user accepted, never out of a circle
        """
        entry = self.data['monitors'].get(monitor) or {}
        pairs = [tuple(pair) for pair in entry.get('relations') or ()]
        if not pairs:
            return []
        circled = find_circles(pairs)
        return [parent for parent, child in pairs if child == host and child not in circled
                and self.is_accepted(monitor, parent, child)]


_relations, _lock = {}, threading.Lock()


def get_relations(config_dir):
    with _lock:
        key = str(config_dir)
        if key not in _relations:
            _relations[key] = Relations(config_dir)
        return _relations[key]


def refresh(server, conf):
    """
    called after a good collection: reads the relations of the monitor if it is time - errors are kept, never raised
    """
    if conf.monitor_relations_enabled is not True or not hasattr(server, 'read_relations'):
        return
    relations = get_relations(conf.configdir)
    if not relations.is_due(server.name):
        return
    try:
        relations.store(server.name, server.TYPE, server.read_relations())
    except Exception as error:
        try:
            relations.store(server.name, server.TYPE, None, error)
        except OSError:
            pass
