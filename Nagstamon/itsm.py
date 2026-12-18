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
Contract which every ticket system (ITSM) follows: GLPI, Jira, ServiceNow or a simulated one in the tests

- a ticket is known by platform, instance and its own id, so tickets of two systems never get mixed
- the state of a ticket is kept twice: normalized, the same for every platform, and native, as the platform calls it.
  A native state which is not known stays "unknown" and is never taken for resolved or closed
- an adapter declares what it can do. Everything else raises ItsmError('unsupported') instead of failing in silence
- nothing writes unless the operation is allowed by the Policy, which allows nothing by default
- the technical state of the monitor, the work of the team and the state of the ticket are independent - nothing here
  reads or writes a monitor

Writing goes through itsm_writes.py, which makes sure that nothing is written twice and that it really happened.

No GUI imports here: this module must stay importable without Qt.
"""

from dataclasses import dataclass, field
from datetime import datetime
import re

from Nagstamon.log_sanitizer import sanitize

# what an adapter may be able to do
READ, FIND, CREATE, COMMENT, RELATE = 'read', 'find', 'create', 'comment', 'relate'
RESOLVE, CLOSE, REOPEN = 'resolve', 'close', 'reopen'
CAPABILITIES = (READ, FIND, CREATE, COMMENT, RESOLVE, CLOSE, REOPEN, RELATE)
WRITES = (CREATE, COMMENT, RESOLVE, CLOSE, REOPEN, RELATE)
# what a ticket looks like afterwards
TRANSITIONS = {RESOLVE: ('resolved', 'closed'), CLOSE: ('closed',), REOPEN: ('new', 'open', 'pending')}

# the same for every platform - "resolved" means that the work is done, "closed" that the ticket is closed
STATES = ('new', 'open', 'pending', 'resolved', 'closed', 'unknown')

# kinds of errors - "unavailable" is the only one which may go away by trying again later
ERROR_KINDS = ('auth', 'permission', 'not_found', 'unavailable', 'rejected', 'unsupported', 'invalid', 'forbidden')
MAX_TITLE, MAX_TEXT, MAX_ERROR = 250, 20000, 300
# put into everything which is written, so it can be found again after a lost answer
MARKER = 'nagstamon-write-'
MARKER_PATTERN = re.compile(re.escape(MARKER) + r'[0-9a-f]{32}')


class ItsmError(Exception):
    """
    the text is shown to the user, it never contains a secret
    """

    def __init__(self, kind, text=''):
        if kind not in ERROR_KINDS:
            raise ValueError(f'unknown kind of error: {kind}')
        self.kind = kind
        super().__init__(sanitize(str(text or kind))[:MAX_ERROR])

    @property
    def permanent(self):
        """
        trying the same again is useless - but it may still have happened, see itsm_writes.py
        """
        return self.kind != 'unavailable'


@dataclass(frozen=True)
class TicketRef:
    platform: str
    instance: str
    id: str

    def __post_init__(self):
        for name in ('platform', 'instance', 'id'):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or ':' in value and name != 'id':
                raise ValueError(f'{name} of a ticket must be a text without ":"')

    @property
    def key(self):
        return f'{self.platform}:{self.instance}:{self.id}'

    @classmethod
    def from_key(cls, key):
        platform, instance, ticket = key.split(':', 2)
        return cls(platform, instance, ticket)


@dataclass
class Ticket:
    ref: TicketRef
    title: str = ''
    state: str = 'unknown'
    native_state: str = ''
    url: str = ''
    assignee: str = ''
    group: str = ''
    updated: datetime = None
    # when Nagstamon read it
    read_at: datetime = None
    # markers of Nagstamon found in it, see itsm_writes.py
    markers: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        if self.state not in STATES:
            raise ValueError(f'unknown state: {self.state}')


@dataclass(frozen=True)
class Draft:
    """
    what a new ticket gets - fields are the ones of the platform, like the category, checked by the adapter
    """
    title: str
    text: str
    fields: tuple = ()

    def check(self):
        if not self.title.strip():
            raise ItsmError('invalid', 'A ticket needs a title.')
        if len(self.title) > MAX_TITLE or len(self.text) > MAX_TEXT:
            raise ItsmError('invalid', f'Title or text are too long, at most {MAX_TITLE} and {MAX_TEXT} characters.')
        return self


def normalize(native, mapping):
    """
    normalized state of a native one - what the mapping does not know stays unknown
    """
    state = mapping.get(str(native).strip().lower(), 'unknown')
    return state if state in STATES else 'unknown'


def make_marker(write_id):
    return MARKER + write_id


def find_markers(text):
    return frozenset(MARKER_PATTERN.findall(str(text or '')))


@dataclass(frozen=True)
class Policy:
    """
    what Nagstamon may write in one instance - nothing by default
    """
    allowed: frozenset = frozenset()

    def check(self, operation):
        if operation in WRITES and operation not in self.allowed:
            raise ItsmError('forbidden', f'Nagstamon is not allowed to {operation} tickets here.')


class Adapter:
    """
    base of every ticket system

    methods which are not in capabilities raise ItsmError('unsupported'), the others raise ItsmError with the right kind
    for every failure: auth (login refused or expired), permission (the account may not), not_found (the ticket is gone
    or can not be seen), unavailable (network, timeout, 5xx, 429), rejected or invalid (the request was refused)

    a write which got no answer may still have happened, so after "unavailable" nothing is repeated here
    """
    platform = ''
    capabilities = frozenset()
    # native state, lower case -> normalized
    states = {}

    def __init__(self, instance):
        if not self.platform:
            raise ValueError('an adapter needs a platform')
        self.instance = instance

    def ref(self, ticket_id):
        return TicketRef(self.platform, self.instance, str(ticket_id))

    def require(self, capability):
        if capability not in self.capabilities:
            raise ItsmError('unsupported', f'{self.platform} can not {capability} here.')

    def own(self, ref):
        if (ref.platform, ref.instance) != (self.platform, self.instance):
            raise ItsmError('invalid', 'The ticket belongs to another ticket system.')

    # --- what an adapter implements

    def check(self):
        """
        can it be reached with these credentials - text for the user, ItsmError if not
        """
        raise ItsmError('unsupported', f'{self.platform} can not be checked.')

    def read(self, ref):
        self.require(READ)
        raise NotImplementedError

    def find(self, marker):
        """
        tickets which contain the marker, in their text or in a comment
        """
        self.require(FIND)
        raise NotImplementedError

    def create(self, draft, marker):
        """
        TicketRef of the new ticket - the marker must be stored in it, so find() finds it
        """
        self.require(CREATE)
        raise NotImplementedError

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        raise NotImplementedError

    def transition(self, ref, operation, text=''):
        """
        resolve, close or reopen it, text is the solution or the reason - the platform decides if that is allowed
        """
        self.require(operation)
        raise NotImplementedError

    def relate(self, ref, other):
        self.require(RELATE)
        raise NotImplementedError
