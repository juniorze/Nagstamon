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
Which tickets belong to which alert, in <configdir>/ticket_links.json

Kept when the alert is over, so a ticket can be found again. A ticket is linked once per alert.

No GUI imports here.
"""

import json
from pathlib import Path
import threading
import time

from Nagstamon.health import write_file
from Nagstamon.itsm import TicketRef

LINKS_FILE = 'ticket_links.json'
MAX_ALERTS = 5000
MAX_PER_ALERT = 20


class TicketLinks:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / LINKS_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.links = {}
        try:
            for entry in json.loads(self.path.read_text(encoding='utf-8')).get('links', []):
                self.links.setdefault(tuple(entry['alert']), []).append(entry)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def get(self, alert):
        return list(self.links.get(tuple(alert), []))

    def add(self, alert, ref, url, by):
        """
        False if it was linked already
        """
        alert = tuple(alert)
        with self.lock:
            known = self.links.setdefault(alert, [])
            if any(link['ticket'] == ref.key for link in known):
                return False
            known.append({'alert': list(alert), 'ticket': ref.key, 'url': str(url), 'by': str(by)[:100],
                          'time': self.clock()})
            del known[:-MAX_PER_ALERT]
            # the oldest alerts go first
            while len(self.links) > MAX_ALERTS:
                oldest = min(self.links, key=lambda key: max(link['time'] for link in self.links[key]))
                del self.links[oldest]
            self.store()
        return True

    def all(self):
        with self.lock:
            return [(alert, dict(link)) for alert, links in self.links.items() for link in links]

    def update(self, alert, ticket_key, **fields):
        """
        what was read about a ticket, see ticket_sync.py
        """
        with self.lock:
            for link in self.links.get(tuple(alert), []):
                if link['ticket'] == ticket_key:
                    link.update(fields)
            self.store()

    def update_all(self, ticket_key, **fields):
        with self.lock:
            for links in self.links.values():
                for link in links:
                    if link['ticket'] == ticket_key:
                        link.update(fields)
            self.store()

    def store(self):
        write_file(self.path, {'schema': 1, 'links': [link for links in self.links.values() for link in links]})

    def describe(self, alert):
        from Nagstamon.ticket_sync import describe_link
        return '\n'.join(describe_link(link, self.clock()) for link in self.get(alert))


_links = {}


def get_links(config_dir):
    return _links.setdefault(str(config_dir), TicketLinks(config_dir))
