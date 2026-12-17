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
Approval of exactly one action: what is done, with which values, by which version of a runbook and for which state
of the alert

It is checked when the action is executed and not by the window which asked for it. It is valid once, for some
minutes, for the person who gave it, and is gone when Nagstamon is closed.

No GUI imports here: this module must stay importable without Qt.
"""

from hashlib import sha256
import json
import secrets
import threading
import time

SECONDS = 300
# what has to be the same when the action is executed
BOUND = {'runbook': 'the runbook', 'version': 'the version of the runbook', 'step': 'the step', 'kind': 'the action',
         'target': 'the alert', 'parameters': 'a parameter', 'request': 'what is sent to the monitor',
         'command': 'the command', 'script': 'the content of the script', 'state': 'the state of the alert'}


class Denied(Exception):
    """
    the text is meant for the user
    """


def get_digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8', 'replace')).hexdigest()


class Approvals:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        # {id: {'bound': {key: digest}, 'by', 'until', 'used'}}
        self.entries = {}

    def approve(self, plan, by, permitted, seconds=SECONDS):
        """
        returns the id the action can be executed with
        """
        if not permitted:
            raise Denied('Runbooks may only be read. Settings, Automation changes that.')
        if not by:
            raise Denied('Nobody can be told as the one who approves.')
        with self.lock:
            now = self.clock()
            # a used one is remembered until it would have ended anyway
            self.entries = {key: entry for key, entry in self.entries.items() if entry['until'] + SECONDS > now}
            identifier = secrets.token_urlsafe(24)
            self.entries[identifier] = {'bound': {key: get_digest(plan.get(key)) for key in BOUND}, 'by': by,
                                        'until': now + seconds, 'used': False,
                                        'event': dict(plan.get('event', {}))}
            return identifier

    def recall(self, identifier):
        """
        message, duration and the like as they were approved, they change all the time
        """
        with self.lock:
            return dict(self.entries.get(identifier, {}).get('event', {}))

    def take(self, identifier, plan, by, permitted):
        """
        raises Denied if this is not what was approved, whatever happens it can not be used again
        """
        with self.lock:
            entry = self.entries.get(identifier)
            if entry is None:
                raise Denied('This was never approved.')
            if entry['used']:
                raise Denied('This approval was already used.')
            entry['used'] = True
            if not permitted:
                raise Denied('Runbooks may only be read. Settings, Automation changes that.')
            if by != entry['by']:
                raise Denied('Somebody else has approved this.')
            if self.clock() >= entry['until']:
                raise Denied('The approval is too old.')
            changed = [name for key, name in BOUND.items() if get_digest(plan.get(key)) != entry['bound'][key]]
            if changed:
                raise Denied(f'Since the approval {" and ".join(changed)} changed.')
