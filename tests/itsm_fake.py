"""
A simulated ticket system for the tests, and the contract suite which every adapter has to pass

usage for a real adapter later: contract_suite(make_adapter, make_ticket) with a test instance
"""

import itertools
import threading

from Nagstamon.itsm import Adapter, CAPABILITIES, COMMENT, CREATE, FIND, ItsmError, READ, Ticket, TRANSITIONS, \
    find_markers, normalize


class FakeItsm(Adapter):
    """
    keeps tickets in memory - "trouble" makes the next calls fail in the ways real ones do:

    - lost: does it, then the answer gets lost
    - ignored: answers fine, but nothing changes
    - 429, 401, 403, 500: the platform refuses or breaks before doing anything
    """
    platform = 'fake'
    states = {'novo': 'new', 'em andamento': 'open', 'aguardando': 'pending', 'solucionado': 'resolved',
              'fechado': 'closed'}
    NATIVE = {'new': 'novo', 'open': 'em andamento', 'pending': 'aguardando', 'resolved': 'solucionado',
              'closed': 'fechado'}

    def __init__(self, instance='lab', capabilities=CAPABILITIES):
        super().__init__(instance)
        self.capabilities = frozenset(capabilities)
        self.tickets = {}
        self.numbers = itertools.count(1)
        self.trouble = []
        self.calls = []
        self.lock = threading.Lock()

    def add(self, title='existing', native='novo', text=''):
        number = str(next(self.numbers))
        self.tickets[number] = {'title': title, 'native': native, 'texts': [text], 'related': set()}
        return self.ref(number)

    def fail_first(self):
        """
        what goes wrong now, None if nothing
        """
        trouble = self.trouble.pop(0) if self.trouble else None
        errors = {429: ('unavailable', 'HTTP 429'), 500: ('unavailable', 'HTTP 500'), 401: ('auth', 'HTTP 401'),
                  403: ('permission', 'HTTP 403')}
        if trouble in errors:
            raise ItsmError(*errors[trouble])
        return trouble

    def finish(self, trouble, value=None):
        if trouble == 'lost':
            raise ItsmError('unavailable', 'timeout')
        return value

    def ticket(self, ref):
        self.own(ref)
        found = self.tickets.get(ref.id)
        if found is None:
            raise ItsmError('not_found', 'no such ticket')
        return found

    def check(self):
        self.fail_first()
        return 'reachable'

    def read(self, ref):
        self.require(READ)
        found = self.ticket(ref)
        return Ticket(ref, found['title'], normalize(found['native'], self.states), found['native'],
                      markers=find_markers('\n'.join(found['texts'])))

    def find(self, marker):
        self.require(FIND)
        return [self.ref(number) for number, found in self.tickets.items() if marker in '\n'.join(found['texts'])]

    def create(self, draft, marker):
        self.require(CREATE)
        with self.lock:
            self.calls.append(CREATE)
            trouble = self.fail_first()
            if trouble == 'ignored':
                return self.ref('0')
            ref = self.add(draft.title, 'novo', f'{draft.text}\n{marker}')
        return self.finish(trouble, ref)

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        with self.lock:
            self.calls.append(COMMENT)
            found = self.ticket(ref)
            trouble = self.fail_first()
            if trouble != 'ignored':
                found['texts'].append(f'{text}\n{marker}')
        self.finish(trouble)

    def transition(self, ref, operation, text=''):
        self.require(operation)
        with self.lock:
            self.calls.append(operation)
            found = self.ticket(ref)
            trouble = self.fail_first()
            if trouble != 'ignored':
                found['native'] = self.NATIVE[TRANSITIONS[operation][0]]
        self.finish(trouble)

    def relate(self, ref, other):
        self.require('relate')
        with self.lock:
            self.calls.append('relate')
            self.ticket(ref)['related'].add(other.key)
            self.ticket(other)


def contract_suite(adapter, existing):
    """
    what every adapter must do - existing is a ticket which may be read, the adapter may support only a part
    """
    from Nagstamon.itsm import Draft, TicketRef, make_marker
    import pytest
    assert adapter.platform and adapter.instance
    assert set(adapter.capabilities) <= set(CAPABILITIES)
    marker = make_marker('0' * 32)
    for capability in CAPABILITIES:
        if capability in adapter.capabilities:
            continue
        with pytest.raises(ItsmError) as error:
            if capability == READ:
                adapter.read(existing)
            elif capability == FIND:
                adapter.find(marker)
            elif capability == CREATE:
                adapter.create(Draft('t', 'x'), marker)
            elif capability == COMMENT:
                adapter.comment(existing, 'x', marker)
            elif capability == 'relate':
                adapter.relate(existing, existing)
            else:
                adapter.transition(existing, capability)
        assert error.value.kind == 'unsupported'
    if READ in adapter.capabilities:
        ticket = adapter.read(existing)
        assert ticket.ref == existing
        assert ticket.state in ('new', 'open', 'pending', 'resolved', 'closed', 'unknown')
        with pytest.raises(ItsmError) as error:
            adapter.read(TicketRef(adapter.platform, adapter.instance, 'does-not-exist'))
        assert error.value.kind == 'not_found'
        with pytest.raises(ItsmError) as error:
            adapter.read(TicketRef('other', adapter.instance, existing.id))
        assert error.value.kind == 'invalid'
    if CREATE in adapter.capabilities and FIND in adapter.capabilities:
        created = adapter.create(Draft('contract', 'text'), marker)
        assert adapter.find(marker) == [created]
    if COMMENT in adapter.capabilities and READ in adapter.capabilities:
        adapter.comment(existing, 'contract', marker)
        assert marker in adapter.read(existing).markers
