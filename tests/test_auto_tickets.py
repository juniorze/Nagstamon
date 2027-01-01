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
B-143 tickets opened by a policy, B-144 resolution only proposed - nothing of it with doubtful data
"""

from types import SimpleNamespace

import pytest

from Nagstamon.auto_tickets import AutoTickets
from Nagstamon.itsm import TicketRef
from Nagstamon.ticket_links import TicketLinks
from Nagstamon.objects import GenericHost, GenericService


def hosts(*problems):
    found = {}
    for host_name, service_name, status, *flags in problems:
        host = found.setdefault(host_name, GenericHost())
        host.name, host.status = host_name, host.status or 'UP'
        service = GenericService()
        service.host, service.name, service.status = host_name, service_name, status
        for flag in flags:
            setattr(service, flag, True)
        host.services[service_name] = service
    return found


class Clock:
    now = 100000.0

    def __call__(self):
        return self.now


@pytest.fixture
def auto(tmp_path):
    clock = Clock()
    conf = SimpleNamespace(configdir=str(tmp_path), auto_tickets_enabled=True, auto_tickets_simulate=False,
                           auto_tickets_system='glpi', auto_tickets_minutes='10', auto_tickets_states='CRITICAL,DOWN',
                           auto_tickets_hourly='2', auto_resolve_enabled=True, auto_resolve_minutes='30',
                           auto_tickets_priorities='',
                           incidents_enabled=False, inhibit_enabled=False)
    opened = []
    links = TicketLinks(tmp_path, clock=clock)

    def create(conf, alert, title, text, by, platform):
        opened.append((alert, title, by, platform))
        ref = TicketRef(platform, 'lab', str(len(opened)))
        links.add(alert, ref, f'https://lab/{len(opened)}', by)
        return SimpleNamespace(ok=True, ticket=ref, state='confirmed', error=None)
    machine = AutoTickets(tmp_path, clock=clock, create=create, links=links, run=lambda work: work())
    return machine, conf, clock, opened, links


def step(machine, conf, clock, minutes, problems, healthy=True):
    clock.now += minutes * 60
    return machine.observe('m', problems, conf, healthy)


def test_old_alerts_are_left_and_new_ones_need_time(auto):
    machine, conf, clock, opened, _ = auto
    step(machine, conf, clock, 0, hosts(('web1', 'HTTP', 'CRITICAL')))
    step(machine, conf, clock, 1, hosts(('web1', 'HTTP', 'CRITICAL'), ('db1', 'Disk', 'CRITICAL'),
                                       ('db1', 'Load', 'WARNING')))
    step(machine, conf, clock, 9, hosts(('web1', 'HTTP', 'CRITICAL'), ('db1', 'Disk', 'CRITICAL')))
    assert opened == []
    decisions = step(machine, conf, clock, 1, hosts(('web1', 'HTTP', 'CRITICAL'), ('db1', 'Disk', 'CRITICAL')))
    assert [alert for alert, *_ in opened] == [('m', 'db1', 'Disk')]
    assert opened[0][2] == 'automatic' and 'CRITICAL' in opened[0][1]
    assert any('existed when' in decision['reason'] for decision in decisions)
    # never a second one while it is linked
    step(machine, conf, clock, 20, hosts(('web1', 'HTTP', 'CRITICAL'), ('db1', 'Disk', 'CRITICAL')))
    assert len(opened) == 1


@pytest.mark.parametrize('flag', ['acknowledged', 'scheduled_downtime', 'flapping'])
def test_handled_alerts_get_none(auto, flag):
    machine, conf, clock, opened, _ = auto
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL', flag)))
    step(machine, conf, clock, 20, hosts(('db1', 'Disk', 'CRITICAL', flag)))
    assert opened == []


def test_doubtful_data_stops_everything(auto):
    machine, conf, clock, opened, _ = auto
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    step(machine, conf, clock, 20, hosts(('db1', 'Disk', 'CRITICAL')), healthy=False)
    assert opened == []


def test_simulation_only_tells_and_the_hourly_limit_holds(auto):
    machine, conf, clock, opened, _ = auto
    conf.auto_tickets_simulate = True
    step(machine, conf, clock, 0, {})
    problems = hosts(*[(f'db{number}', 'Disk', 'CRITICAL') for number in range(4)])
    step(machine, conf, clock, 1, problems)
    step(machine, conf, clock, 11, problems)
    assert opened == [] and len(machine.preview()) == 2
    assert machine.limited
    conf.auto_tickets_simulate = False
    step(machine, conf, clock, 1, problems)
    assert opened == []
    step(machine, conf, clock, 60, problems)
    assert len(opened) == 2
    step(machine, conf, clock, 60, problems)
    # the ones of the simulation get theirs too
    assert sorted(alert[1] for alert, *_ in opened) == ['db0', 'db1', 'db2', 'db3']


def test_off_does_nothing(auto):
    machine, conf, clock, opened, _ = auto
    conf.auto_tickets_enabled = False
    conf.auto_resolve_enabled = False
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    assert step(machine, conf, clock, 20, hosts(('db1', 'Disk', 'CRITICAL'))) == [] and opened == []


def test_resolution_is_only_proposed_after_valid_ok_time(auto):
    machine, conf, clock, opened, links = auto
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'ana')
    key = 'glpi:lab:7'
    step(machine, conf, clock, 0, hosts(('db1', 'Disk', 'CRITICAL')))
    step(machine, conf, clock, 1, {})
    step(machine, conf, clock, 20, {})
    # stale collections do not count
    step(machine, conf, clock, 60, {}, healthy=False)
    step(machine, conf, clock, 1, {})
    assert machine.ready(key) == ''
    step(machine, conf, clock, 10, {})
    assert 'OK for 30 min' in machine.ready(key)
    # it comes back: nothing proposed anymore
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'WARNING')))
    assert machine.ready(key) == ''
    assert opened == []


def test_priority_rule(auto, monkeypatch):
    machine, conf, clock, opened, _ = auto
    conf.auto_tickets_priorities = 'P1'
    monkeypatch.setattr('Nagstamon.auto_tickets.priority_of', lambda conf, alert, status: 1 if alert[1] == 'db1' else 3)
    step(machine, conf, clock, 0, {})
    problems = hosts(('db1', 'Disk', 'CRITICAL'), ('db2', 'Disk', 'CRITICAL'))
    step(machine, conf, clock, 1, problems)
    step(machine, conf, clock, 11, problems)
    assert [alert[1] for alert, *_ in opened] == ['db1']


def test_worse_state_is_commented_once(auto):
    machine, conf, clock, opened, links = auto
    comments = []
    machine.comment = lambda conf, ticket, text, by: comments.append((ticket, text, by))
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'automatic')
    step(machine, conf, clock, 0, hosts(('db1', 'Disk', 'WARNING')))
    for _ in range(3):
        step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'WARNING')))
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    assert [(ticket, by) for ticket, _, by in comments] == [('glpi:lab:7', 'automatic')]
    assert 'WARNING -> CRITICAL' in comments[0][1]


@pytest.mark.parametrize('state, proposal', [('resolved', 'reopen'), ('closed', 'new')])
def test_problem_back_on_a_finished_ticket_is_only_proposed(auto, state, proposal):
    machine, conf, clock, opened, links = auto
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'ana')
    links.update(('m', 'db1', 'Disk'), 'glpi:lab:7', state=state)
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    action, reason = machine.proposal('glpi:lab:7')
    assert action == proposal and f'ticket is {state}' in reason
    assert opened == []
    step(machine, conf, clock, 1, {})
    assert machine.proposal('glpi:lab:7') == ('', '')


def test_ticket_closed_without_recovery_puts_the_alert_back_into_the_queue(auto, monkeypatch):
    machine, conf, clock, opened, links = auto
    conf.auto_tickets_enabled = conf.auto_resolve_enabled = False
    moved = []

    class Marks:
        stage = 'working'

        def get_stage(self, *alert):
            return self.stage

        def set_stage(self, keys, stage, operator, reason=''):
            moved.append((keys, stage, operator, reason))
            self.stage = stage
    marks = Marks()
    monkeypatch.setattr('Nagstamon.auto_tickets.get_stage_marks', lambda conf: marks)
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'ana')
    step(machine, conf, clock, 0, hosts(('db1', 'Disk', 'CRITICAL')))
    assert moved == []
    links.update(('m', 'db1', 'Disk'), 'glpi:lab:7', state='closed')
    for _ in range(2):
        step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL')))
    # doubtful data moves nothing
    step(machine, conf, clock, 1, {}, healthy=False)
    assert moved == [([('m', 'db1', 'Disk')], 'new', 'automatic', '7 is closed but the alert is still CRITICAL')]


def test_customer_rule(auto, monkeypatch):
    machine, conf, clock, opened, _ = auto
    conf.auto_tickets_customers = 'ACME'
    monkeypatch.setattr('Nagstamon.auto_tickets.customer_of', lambda conf, alert: 'acme' if alert[1] == 'db1' else '')
    step(machine, conf, clock, 0, {})
    problems = hosts(('db1', 'Disk', 'CRITICAL'), ('db2', 'Disk', 'CRITICAL'))
    step(machine, conf, clock, 1, problems)
    step(machine, conf, clock, 11, problems)
    assert [alert[1] for alert, *_ in opened] == ['db1']


def test_alert_of_an_incident_with_a_ticket_joins_it(auto, monkeypatch):
    machine, conf, clock, opened, links = auto
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'automatic')
    monkeypatch.setattr('Nagstamon.auto_tickets.incident_members',
                        lambda conf, alert: [('m', 'db1', 'Disk'), ('m', 'db2', 'Disk')])
    step(machine, conf, clock, 0, {})
    problems = hosts(('db2', 'Disk', 'CRITICAL'))
    step(machine, conf, clock, 1, problems)
    decisions = step(machine, conf, clock, 11, problems)
    assert opened == [] and [link['ticket'] for link in links.get(('m', 'db2', 'Disk'))] == ['glpi:lab:7']
    assert decisions[0]['action'] == 'join'


def test_simulated_join_is_done_once_it_is_real(auto, monkeypatch):
    machine, conf, clock, opened, links = auto
    conf.auto_tickets_simulate = True
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'automatic')
    monkeypatch.setattr('Nagstamon.auto_tickets.incident_members',
                        lambda conf, alert: [('m', 'db1', 'Disk'), ('m', 'db2', 'Disk')])
    step(machine, conf, clock, 0, {})
    problems = hosts(('db2', 'Disk', 'CRITICAL'))
    step(machine, conf, clock, 1, problems)
    assert step(machine, conf, clock, 11, problems)[0]['action'] == 'join'
    # told once
    assert step(machine, conf, clock, 1, problems)[0]['action'] == 'skip' and links.get(('m', 'db2', 'Disk')) == []
    conf.auto_tickets_simulate = False
    step(machine, conf, clock, 1, problems)
    assert opened == [] and [link['ticket'] for link in links.get(('m', 'db2', 'Disk'))] == ['glpi:lab:7']


def test_facts_are_commented_once(auto, monkeypatch):
    machine, conf, clock, opened, links = auto
    comments = []
    machine.comment = lambda conf, ticket, text, by: comments.append(text)
    links.add(('m', 'db1', 'Disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'automatic')
    runs = [{'id': 'r1', 'rule': 'clean disk', 'host': 'db1', 'service': 'Disk', 'state': 'succeeded',
             'result': 'not_recovered', 'ended': 1}]
    monkeypatch.setattr('Nagstamon.auto_tickets.finished_runs', lambda conf, monitor: runs)
    step(machine, conf, clock, 0, hosts(('db1', 'Disk', 'CRITICAL')))
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL', 'acknowledged')))
    step(machine, conf, clock, 1, hosts(('db1', 'Disk', 'CRITICAL', 'acknowledged')))
    assert len(comments) == 2
    assert 'clean disk' in comments[0] and 'alert still exists' in comments[0]
    assert 'acknowledged' in comments[1]


def problem():
    return hosts(('db1', 'Disk', 'CRITICAL'))


def refuse(*_):
    raise OSError('down')


def test_ticket_which_failed_is_tried_again_later(auto):
    machine, conf, clock, opened, _ = auto
    works, tries = machine.create, []
    answers = [refuse, lambda *_: SimpleNamespace(ok=False, ticket=None, state='failed', error='refused'), works]

    def create(*args):
        tries.append(clock.now)
        return answers[len(tries) - 1](*args)
    machine.create = create
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, problem())
    step(machine, conf, clock, 11, problem())
    step(machine, conf, clock, 1, problem())
    # not with every collection
    assert len(tries) == 1
    step(machine, conf, clock, 5, problem())
    step(machine, conf, clock, 6, problem())
    assert len(tries) == 2 and opened == []
    step(machine, conf, clock, 60, problem())
    assert len(opened) == 1
    step(machine, conf, clock, 600, problem())
    assert len(tries) == 3


def test_ticket_interrupted_by_the_end_of_nagstamon_is_tried_again(auto, tmp_path):
    machine, conf, clock, opened, links = auto
    works, machine.run = machine.create, lambda work: None
    step(machine, conf, clock, 0, {})
    step(machine, conf, clock, 1, problem())
    step(machine, conf, clock, 11, problem())
    again = AutoTickets(tmp_path, clock=clock, create=works, links=links, run=lambda work: work())
    step(again, conf, clock, 6, problem())
    assert len(opened) == 1


def test_tries_count_for_the_hourly_limit(auto):
    machine, conf, clock, opened, _ = auto
    tries = []
    machine.create = lambda *args: (tries.append(args), refuse())
    problems = hosts(*[(f'db{number}', 'Disk', 'CRITICAL') for number in range(4)])
    step(machine, conf, clock, 0, {})
    for _ in range(50):
        step(machine, conf, clock, 1, problems)
    assert len(tries) == 2


def test_real_ticket_is_written(auto, monkeypatch):
    from Nagstamon import itsm_writes, ticket_links, tickets
    from tests.itsm_fake import FakeItsm
    machine, conf, clock, _, _ = auto
    fake = FakeItsm()
    monkeypatch.setattr(tickets, 'get_adapter', lambda *_, **__: fake)
    machine.create = machine.links = None
    try:
        step(machine, conf, clock, 0, {})
        step(machine, conf, clock, 1, problem())
        step(machine, conf, clock, 11, problem())
        assert len(fake.tickets) == 1 and 'Host: db1' in str(fake.tickets)
    finally:
        itsm_writes.stop_writes()
        ticket_links._links.clear()
