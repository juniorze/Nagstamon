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
B-074 linked tickets are read again: state, assignee and changes are known, failures are told by their kind,
a ticket is only called inaccessible after repeated refusals for some time, and nothing is ever closed by it
"""

from Nagstamon.itsm import ItsmError, Ticket
from Nagstamon.ticket_links import TicketLinks
from Nagstamon.ticket_sync import describe_link, INACCESSIBLE_SECONDS, SYNC_SECONDS, sync
from tests.itsm_fake import FakeItsm

ALERT = ('m', 'web1', 'HTTP')


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def setup(tmp_path):
    clock = Clock()
    fake = FakeItsm()
    links = TicketLinks(tmp_path, clock=clock)
    ref = fake.add('HTTP down')
    links.add(ALERT, ref, 'https://lab/1', 'ana')
    return clock, fake, links, ref


def test_changes_are_found_and_only_now_and_then(tmp_path):
    clock, fake, links, ref = setup(tmp_path)
    assert sync(links, {('fake', 'lab'): fake}, clock()) == [f'{ref.id}: new']
    link = links.get(ALERT)[0]
    assert (link['state'], link['native']) == ('new', 'novo')
    fake.tickets[ref.id]['native'] = 'solucionado'
    # not yet again
    assert sync(links, {('fake', 'lab'): fake}, clock()) == []
    clock.now += SYNC_SECONDS
    assert sync(links, {('fake', 'lab'): fake}, clock()) == [f'{ref.id}: new -> resolved']
    assert 'resolved' in describe_link(links.get(ALERT)[0], clock())
    # known after a restart
    assert TicketLinks(tmp_path).get(ALERT)[0]['state'] == 'resolved'


def test_closed_ones_are_not_read_forever(tmp_path):
    clock, fake, links, ref = setup(tmp_path)
    fake.tickets[ref.id]['native'] = 'fechado'
    sync(links, {('fake', 'lab'): fake}, clock())
    fake.tickets[ref.id]['native'] = 'novo'
    clock.now += 2 * 86400
    sync(links, {('fake', 'lab'): fake}, clock())
    assert links.get(ALERT)[0]['state'] == 'closed'


class Broken(FakeItsm):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def read(self, ref):
        raise ItsmError(self.kind, f'HTTP for {self.kind}')


def test_failures_keep_the_link_and_only_long_refusals_make_it_inaccessible(tmp_path):
    clock, fake, links, ref = setup(tmp_path)
    sync(links, {('fake', 'lab'): fake}, clock())
    for kind in ('unavailable', 'auth'):
        clock.now += SYNC_SECONDS
        sync(links, {('fake', 'lab'): Broken(kind)}, clock())
        link = links.get(ALERT)[0]
        assert link['state'] == 'new' and kind in link['error'] and not link.get('inaccessible')
    clock.now += SYNC_SECONDS
    sync(links, {('fake', 'lab'): Broken('not_found')}, clock())
    assert not links.get(ALERT)[0].get('inaccessible')
    clock.now += INACCESSIBLE_SECONDS
    changes = sync(links, {('fake', 'lab'): Broken('permission')}, clock())
    link = links.get(ALERT)[0]
    assert link['inaccessible'] and changes == [f'{ref.id}: can not be read anymore'] and link['ticket']
    # it comes back
    clock.now += SYNC_SECONDS
    sync(links, {('fake', 'lab'): fake}, clock())
    assert not links.get(ALERT)[0]['inaccessible']


def test_system_which_is_not_set_up_is_skipped(tmp_path):
    clock, fake, links, ref = setup(tmp_path)
    assert sync(links, {}, clock()) == []
    assert 'not set up' in links.get(ALERT)[0]['error']


def test_reassigned_is_a_change(tmp_path):
    class Assigned(FakeItsm):
        assignee = 'ana'

        def read(self, ref):
            ticket = super().read(ref)
            return Ticket(ticket.ref, ticket.title, ticket.state, ticket.native_state, assignee=self.assignee)
    clock, _, links, ref = setup(tmp_path)
    fake = Assigned()
    fake.add('HTTP down')
    sync(links, {('fake', 'lab'): fake}, clock())
    fake.assignee = 'bob'
    clock.now += SYNC_SECONDS
    assert sync(links, {('fake', 'lab'): fake}, clock()) == [f'{ref.id}: assigned to bob']
