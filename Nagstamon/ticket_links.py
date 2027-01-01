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
New links and changes of tickets are told to the timeline of the alert as long as it exists.

No GUI imports here.
"""

import json
import os
from pathlib import Path
import sys
import threading
import time
from traceback import print_exc

from Nagstamon.health import write_file
from Nagstamon.itsm import TicketRef

LINKS_FILE = 'ticket_links.json'
MAX_ALERTS = 5000
MAX_PER_ALERT = 20


def find_changes(link, fields):
    """
    texts about a new state or assignee - the first reading only tells what was there already
    """
    before, after = link.get('state'), fields.get('state')
    changes = [f'{before} -> {after}'] if before and after and before != after else []
    assignee = fields.get('assignee')
    if before and assignee and assignee != link.get('assignee', ''):
        changes.append(f'assigned to {assignee}')
    return changes


class TicketLinks:
    def __init__(self, config_dir, clock=time.time, tell=lambda alert, action, by, text: None):
        self.path = Path(config_dir) / LINKS_FILE
        self.clock = clock
        self.tell = tell
        self.lock = threading.Lock()
        self.links = {}
        try:
            for entry in json.loads(self.path.read_text(encoding='utf-8')).get('links', []):
                self.links.setdefault(tuple(entry['alert']), []).append(entry)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # kept for somebody who wants to have a look, the next link would overwrite it
            print_exc(file=sys.stdout)
            try:
                os.replace(self.path, self.path.with_suffix('.broken'))
            except OSError:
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
        self.tell(alert, 'ticket', str(by), f'{ref.id} linked: {url}')
        return True

    def all(self):
        with self.lock:
            return [(alert, dict(link)) for alert, links in self.links.items() for link in links]

    def update(self, alert, ticket_key, **fields):
        """
        what was read about a ticket, see ticket_sync.py
        """
        self.change([tuple(alert)], ticket_key, '', fields)

    def update_all(self, ticket_key, by='', **fields):
        """
        by is who changed the ticket here, empty if the ticket system told it
        """
        self.change(None, ticket_key, by, fields)

    def change(self, alerts, ticket_key, by, fields):
        told = []
        with self.lock:
            for alert in list(self.links) if alerts is None else alerts:
                for link in self.links.get(alert, []):
                    if link['ticket'] == ticket_key:
                        told += [(alert, text) for text in find_changes(link, fields)]
                        link.update(fields)
            self.store()
        for alert, text in told:
            self.tell(alert, 'ticket' if by else 'ticket_state', by, f'{TicketRef.from_key(ticket_key).id}: {text}')

    def store(self):
        write_file(self.path, {'schema': 1, 'links': [link for links in self.links.values() for link in links]})

    def describe(self, alert):
        from Nagstamon.ticket_sync import describe_link
        return '\n'.join(describe_link(link, self.clock()) for link in self.get(alert))


_links = {}
_links_lock = threading.Lock()


def record(config_dir, alert, action, by, text):
    from Nagstamon.history import get_history
    try:
        get_history(config_dir).record_action(*alert, action, by, text, '')
    except Exception:
        # the ticket is linked or changed already, whatever happens here
        print_exc()


def get_links(config_dir):
    with _links_lock:
        if str(config_dir) not in _links:
            _links[str(config_dir)] = TicketLinks(config_dir, tell=lambda *change: record(config_dir, *change))
        return _links[str(config_dir)]
