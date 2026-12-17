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
New versions of services, told by the program which installs them, see Nagstamon/inbound.py

They are shown beside alerts of the same system. That is a coincidence in time, never a cause. Which system a service
belongs to is decided when it is shown, so a system which is added later finds its deploys too.

Stored in <configdir>/deploys.json. No GUI imports here: this module must stay importable without Qt.
"""

import json
import os
from pathlib import Path
import threading
import time

from Nagstamon.health import write_file

DEPLOYS_FILE = 'deploys.json'
SCHEMA = 1
KEEP_SECONDS, MAX_DEPLOYS = 90 * 24 * 3600, 1000


class Deploys:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / DEPLOYS_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.entries = self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data['schema'] != SCHEMA:
                raise ValueError('unknown schema')
            return [{key: entry[key] for key in ('id', 'source', 'service', 'version', 'environment', 'time', 'url',
                                                 'digest')} for entry in data['deploys']]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError):
            # kept for somebody who wants to have a look
            try:
                os.replace(self.path, self.path.with_suffix('.broken'))
            except OSError:
                pass
            return []

    def add(self, entry):
        """
        returns False if it is already known, None if another one has the same id
        """
        with self.lock:
            for known in self.entries:
                if (known['source'], known['id']) == (entry['source'], entry['id']):
                    return False if known['digest'] == entry['digest'] else None
            entries = [known for known in self.entries if known['time'] > self.clock() - KEEP_SECONDS] + [entry]
            entries = sorted(entries, key=lambda known: known['time'])[-MAX_DEPLOYS:]
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_file(self.path, {'schema': SCHEMA, 'deploys': entries})
            self.entries = entries
            return True

    def of_systems(self, catalog, systems):
        """
        [(deploy, system)] of some systems, the oldest first
        """
        return [(entry, system) for entry in self.entries for system in [find_system(entry, catalog)]
                if system and system['id'] in systems]

    def unknown(self, catalog):
        return [entry for entry in self.entries if find_system(entry, catalog) is None]


def find_system(entry, catalog):
    """
    names are unique in one environment, and another environment is another system
    """
    name, environment = entry['service'].lower(), entry['environment'].lower()
    return next((system for system in catalog.systems if system['environment'].lower() == environment and
                 name in (system['id'].lower(), system['name'].lower(), *map(str.lower, system['aliases']))), None)


def describe(entry):
    return f'Deploy of {entry["service"]} {entry["version"]} ({entry["environment"]}), told by {entry["source"]}'


_deploys, _lock = {}, threading.Lock()


def get_deploys(config_dir):
    with _lock:
        key = str(config_dir)
        if key not in _deploys:
            _deploys[key] = Deploys(config_dir)
        return _deploys[key]
