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
B-141 tickets of GLPI by its REST API: read, find, create and follow up, every write confirmed
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from Nagstamon.itsm import COMMENT, CREATE, Draft, ItsmError, make_marker, Policy
from Nagstamon.itsm_glpi import GlpiAdapter
from Nagstamon.itsm_writes import Writes
from tests.itsm_fake import contract_suite


class FakeGlpi:
    def __init__(self):
        self.tickets, self.trouble, self.asked, self.sessions = {}, [], [], 0
        self.expired = False

    def add(self, name, content='', status=1):
        number = len(self.tickets) + 1
        self.tickets[number] = {'name': name, 'content': content, 'status': status, 'followups': []}
        return str(number)

    def __call__(self, method, url, headers, body=None):
        self.asked.append((method, url, dict(headers), body))
        path = urlsplit(url).path.split('/apirest.php', 1)[1].rstrip('/')
        if path == '/initSession':
            self.sessions += 1
            return 200, {'session_token': f'S{self.sessions}'}
        if path == '/killSession':
            return 200, {}
        if self.expired:
            return 401, ['ERROR_SESSION_TOKEN_INVALID', 'session expired']
        trouble = self.trouble.pop(0) if self.trouble else None
        if isinstance(trouble, int):
            return trouble, ['ERROR', 'refused']
        if isinstance(trouble, Exception) and not isinstance(trouble, requests.exceptions.ReadTimeout):
            raise trouble
        answer = self.answer(method, path, json.loads(body) if body else None, parse_qs(urlsplit(url).query))
        if trouble is not None:
            raise trouble
        return answer

    def answer(self, method, path, body, query):
        if method == 'POST' and path == '/Ticket':
            return 201, {'id': int(self.add(body['input']['name'], body['input']['content']))}
        if method == 'POST' and path == '/ITILFollowup':
            ticket = self.tickets.get(int(body['input']['items_id']))
            if ticket is None:
                return 400, ['ERROR_GLPI_ADD', 'no such ticket']
            ticket['followups'].append(body['input'])
            return 201, {'id': 7}
        if path == '/search/Ticket':
            value = query['criteria[0][value]'][0]
            rows = [{'2': number} for number, ticket in self.tickets.items() if value in ticket['content']]
            return 200, {'totalcount': len(rows), 'data': rows}
        parts = path.split('/')
        ticket = self.tickets.get(int(parts[2])) if parts[2].isdecimal() else None
        if ticket is None:
            return 404, ['ERROR_ITEM_NOT_FOUND', 'not found']
        if method == 'PUT':
            ticket['status'] = body['input']['status']
            return 200, [{parts[2]: True, 'message': ''}]
        if len(parts) == 4:
            return 200, [{'content': followup['content']} for followup in ticket['followups']]
        return 200, {'id': int(parts[2]), 'name': ticket['name'], 'content': ticket['content'],
                     'status': ticket['status'], 'date_mod': '2026-12-20 10:00:00'}


@pytest.fixture
def glpi():
    fake = FakeGlpi()
    return GlpiAdapter('https://glpi.example/apirest.php', 'APP', 'USER', send=fake, entity='3', category='12'), fake


def test_contract_and_session(glpi):
    adapter, fake = glpi
    contract_suite(adapter, adapter.ref(fake.add('existing')))
    login = fake.asked[0]
    assert login[2]['Authorization'] == 'user_token USER' and login[2]['App-Token'] == 'APP'
    # every session is ended
    assert sum(1 for asked in fake.asked if asked[1].endswith('/killSession/')) == fake.sessions


def test_states_and_unknown_ones(glpi):
    adapter, fake = glpi
    for status, state in ((1, 'new'), (2, 'open'), (3, 'open'), (4, 'pending'), (5, 'resolved'), (6, 'closed'),
                          (10, 'unknown')):
        number = fake.add('x', status=status)
        ticket = adapter.read(adapter.ref(number))
        assert ticket.state == state and ticket.url == f'https://glpi.example/front/ticket.form.php?id={number}'


def test_text_of_the_alert_is_escaped_and_fields_are_sent(glpi):
    adapter, fake = glpi
    adapter.create(Draft('<b>CRITICAL</b>', 'x <script>alert(1)</script>\nsecond'), make_marker('2' * 32))
    sent = json.loads(fake.asked[-2][3])['input']
    assert '<script>' not in sent['content'] and '&lt;script&gt;' in sent['content'] and '<br>' in sent['content']
    assert (sent['entities_id'], sent['itilcategories_id']) == (3, 12)
    assert sent['name'] == '<b>CRITICAL</b>'


def test_expired_session_is_no_missing_ticket(glpi):
    adapter, fake = glpi
    number = fake.add('x')
    fake.expired = True
    with pytest.raises(ItsmError) as error:
        adapter.read(adapter.ref(number))
    assert error.value.kind == 'auth'


def test_lost_answer_creates_one_ticket_and_followups_are_private(glpi, tmp_path):
    adapter, fake = glpi
    writes = Writes(tmp_path)
    policy = Policy(frozenset({CREATE, COMMENT}))
    fake.trouble.append(requests.exceptions.ReadTimeout())
    assert writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x')).state == 'unknown'
    result = writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x'))
    assert result.ok and len(fake.tickets) == 1
    assert writes.write(adapter, policy, COMMENT, 'c', target=result.ticket, payload='note').ok
    assert fake.tickets[1]['followups'][0]['is_private'] == 1
    writes.close()


def test_refused_ones(glpi):
    adapter, fake = glpi
    fake.trouble.append(403)
    with pytest.raises(ItsmError) as error:
        adapter.create(Draft('t', 'x'), make_marker('3' * 32))
    assert error.value.kind == 'permission' and 'USER' not in str(error.value)


def test_resolving_is_a_confirmed_write(glpi, tmp_path):
    from Nagstamon.itsm import RESOLVE
    adapter, fake = glpi
    ref = adapter.ref(fake.add('Disk', 'x'))
    writes = Writes(tmp_path)
    result = writes.write(adapter, Policy(frozenset({RESOLVE})), RESOLVE, 'r', target=ref, payload='OK again')
    assert result.ok and adapter.read(ref).state == 'resolved'
    writes.close()


def test_close_and_reopen_by_the_window_logic(glpi, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from Nagstamon import tickets
    from Nagstamon.itsm import CLOSE, REOPEN, RESOLVE
    from Nagstamon.ticket_links import get_links
    adapter, fake = glpi
    monkeypatch.setattr(tickets, 'get_adapter', lambda conf, platform, send=None: adapter)
    conf = SimpleNamespace(configdir=str(tmp_path))
    ref = adapter.ref(fake.add('Disk', 'x'))
    get_links(tmp_path).add(('m', 'h', 's'), ref, 'u', 'ana')
    assert tickets.transition(conf, ref.key, RESOLVE, 'OK', 'ana').ok
    assert tickets.transition(conf, ref.key, REOPEN, 'back', 'ana').ok
    assert adapter.read(ref).state == 'open'
    assert tickets.transition(conf, ref.key, CLOSE, 'done', 'ana').ok
    with pytest.raises(ItsmError) as error:
        tickets.transition(conf, ref.key, REOPEN, 'back', 'ana')
    assert error.value.kind == 'forbidden'
    assert get_links(tmp_path).get(('m', 'h', 's'))[0]['state'] == 'closed'
