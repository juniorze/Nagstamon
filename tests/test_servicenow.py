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
B-073 incidents of ServiceNow by the Table API: marker in correlation_id, internal work notes, nothing doubled
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from Nagstamon.itsm import COMMENT, CREATE, Draft, ItsmError, make_marker, Policy
from Nagstamon.itsm_servicenow import ServiceNowAdapter
from Nagstamon.itsm_writes import Writes
from tests.itsm_fake import contract_suite


class FakeNow:
    def __init__(self):
        self.rows, self.trouble, self.asked = {}, [], []

    def add(self, short, state='1', correlation=''):
        number = f'INC{len(self.rows) + 1:07d}'
        self.rows[number] = {'sys_id': f'id{len(self.rows) + 1}', 'number': number, 'short_description': short,
                             'state': state, 'correlation_id': correlation, 'work_notes': ''}
        return number

    def __call__(self, method, url, headers, body=None):
        self.asked.append((method, url, dict(headers), body))
        trouble = self.trouble.pop(0) if self.trouble else None
        if isinstance(trouble, int):
            return trouble, {'error': {'message': 'refused'}}
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        path = parts.path.split('/api/now/table/incident', 1)[1].strip('/')
        data = json.loads(body) if body else {}
        if method == 'POST':
            number = self.add(data['short_description'], correlation=data['correlation_id'])
            answer = 201, {'result': self.rows[number]}
        elif method == 'PATCH':
            row = next((row for row in self.rows.values() if row['sys_id'] == path), None)
            if row is None:
                answer = 404, {'error': {'message': 'No Record found'}}
            else:
                row['work_notes'] += '\n' + data['work_notes']
                answer = 200, {'result': row}
        else:
            wanted = query.get('sysparm_query', [''])[0]
            field, _, value = wanted.partition('=')
            answer = 200, {'result': [row for row in self.rows.values() if row.get(field) == value]}
        if trouble is not None:
            raise trouble
        return answer


@pytest.fixture
def now():
    fake = FakeNow()
    return ServiceNowAdapter('https://acme.service-now.com', 'integration', 'PASS', send=fake, group='g1'), fake


def test_contract(now):
    adapter, fake = now
    contract_suite(adapter, adapter.ref(fake.add('existing')))
    assert fake.asked[0][2]['Authorization'].startswith('Basic ')


def test_states_link_and_fields(now):
    adapter, fake = now
    for state, ours in (('1', 'new'), ('2', 'open'), ('3', 'pending'), ('6', 'resolved'), ('7', 'closed'),
                        ('8', 'closed'), ('99', 'unknown')):
        number = fake.add('x', state)
        ticket = adapter.read(adapter.ref(number))
        assert ticket.state == ours
        assert ticket.url.endswith(f'nav_to.do?uri=incident.do?sys_id={fake.rows[number]["sys_id"]}')
    adapter.create(Draft('t', 'x'), make_marker('4' * 32))
    sent = json.loads(fake.asked[-1][3])
    assert sent['assignment_group'] == 'g1' and sent['correlation_id'] == make_marker('4' * 32)


def test_lost_answer_is_found_by_correlation(now, tmp_path):
    adapter, fake = now
    writes = Writes(tmp_path)
    policy = Policy(frozenset({CREATE, COMMENT}))
    fake.trouble.append(requests.exceptions.ReadTimeout())
    assert writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x')).state == 'unknown'
    result = writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x'))
    assert result.ok and len(fake.rows) == 1
    assert writes.write(adapter, policy, COMMENT, 'c', target=result.ticket, payload='note').ok
    # internal, never seen by the caller
    assert 'note' in fake.rows['INC0000001']['work_notes']
    assert all('"comments"' not in (asked[3] or '') for asked in fake.asked)
    writes.close()


@pytest.mark.parametrize('status, kind', [(401, 'auth'), (403, 'permission'), (429, 'unavailable'), (400, 'invalid')])
def test_refusals(now, status, kind):
    adapter, fake = now
    fake.trouble.append(status)
    with pytest.raises(ItsmError) as error:
        adapter.create(Draft('t', 'x'), make_marker('5' * 32))
    assert error.value.kind == kind and 'PASS' not in str(error.value)
