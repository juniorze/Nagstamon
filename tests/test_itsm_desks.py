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
B-158 to B-164 every adapter of the catalog against a simulation of its API: contract, a lost answer gives one
ticket, comments are internal and secrets never show up in errors
"""

import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from Nagstamon.itsm import CREATE, COMMENT, Draft, ItsmError, make_marker, Policy
from Nagstamon import itsm_desks
from Nagstamon.itsm_writes import Writes
from tests.itsm_fake import contract_suite

SECRET = 'SECRET-1'


class Fake:
    """
    tickets in memory, the answers of one system come from route()
    """
    def __init__(self):
        self.tickets, self.trouble, self.asked = {}, [], []

    def add(self, title, marker='', state=None):
        number = str(100 + len(self.tickets))
        self.tickets[number] = {'title': title, 'marker': marker, 'notes': [], 'state': state or self.NEW}
        return number

    def __call__(self, method, url, headers, body=None):
        self.asked.append((method, url, dict(headers), body))
        trouble = self.trouble.pop(0) if self.trouble else None
        if isinstance(trouble, int):
            return trouble, {}
        parts = urlsplit(url)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        answer = self.route(method, parts.path, query, json.loads(body) if body and body.startswith('{') else body)
        if trouble is not None:
            raise trouble
        return answer

    def missing(self, number):
        return number not in self.tickets


class FakeZendesk(Fake):
    NEW = 'new'

    def route(self, method, path, query, body):
        found = re.fullmatch(r'/api/v2/tickets(?:/([^/]+?))?(/comments)?\.json', path)
        number, comments = found.group(1), found.group(2)
        if method == 'POST':
            ticket = body['ticket']
            assert ticket['comment']['public'] is False
            return 201, {'ticket': {'id': int(self.add(ticket['subject'], ticket['external_id']))}}
        if number is None:
            return 200, {'tickets': [{'id': int(key)} for key, value in self.tickets.items()
                                     if value['marker'] == query['external_id']]}
        if self.missing(number):
            return 404, {'error': 'RecordNotFound'}
        ticket = self.tickets[number]
        if method == 'PUT':
            assert body['ticket']['comment']['public'] is False
            ticket['notes'].append(body['ticket']['comment']['body'])
            return 200, {'ticket': {}}
        if comments:
            return 200, {'comments': [{'body': note} for note in ticket['notes']]}
        return 200, {'ticket': {'id': int(number), 'subject': ticket['title'], 'status': ticket['state'],
                                'external_id': ticket['marker']}}


class FakeFresh(Fake):
    NEW = 2
    wrapped = False

    def wrap(self, name, value):
        return {name: value} if self.wrapped else value

    def route(self, method, path, query, body):
        if path in ('/api/v2/search/tickets', '/api/v2/tickets/filter'):
            marker = re.search(r"'(.*)'", query['query']).group(1)
            rows = [{'id': int(key)} for key, value in self.tickets.items() if value['marker'] == marker]
            return 200, {'results' if not self.wrapped else 'tickets': rows}
        if method == 'POST' and path == '/api/v2/tickets':
            assert body['email'] == 'noc@example.com'
            return 201, self.wrap('ticket', {'id': int(self.add(body['subject'], body['custom_fields']['cf_mark']))})
        number = path.split('/')[4]
        if self.missing(number):
            return 404, {}
        ticket = self.tickets[number]
        if path.endswith('/notes'):
            assert body['private'] is True
            ticket['notes'].append(body['body'])
            return 201, self.wrap('conversation', {})
        if path.endswith('/conversations'):
            return 200, self.wrap('conversations', [{'body_text': note} for note in ticket['notes']])
        return 200, self.wrap('ticket', {'id': int(number), 'subject': ticket['title'], 'status': ticket['state'],
                                         'custom_fields': {'cf_mark': ticket['marker']}})


class FakeFreshservice(FakeFresh):
    wrapped = True


class FakeHubSpot(Fake):
    NEW = '1'

    def route(self, method, path, query, body):
        if path == '/crm/v3/objects/tickets/search':
            value = body['filterGroups'][0]['filters'][0]['value']
            return 200, {'results': [{'id': key} for key, ticket in self.tickets.items() if ticket['marker'] == value]}
        if path == '/crm/v3/objects/tickets':
            return 201, {'id': self.add(body['properties']['subject'], body['properties']['nagstamon_mark'])}
        if path == '/crm/v3/objects/notes':
            number = body['associations'][0]['to']['id']
            self.tickets[number]['notes'].append(body['properties']['hs_note_body'])
            return 201, {'id': 'n1'}
        if path == '/crm/v3/objects/notes/batch/read':
            notes = [note for ticket in self.tickets.values() for note in ticket['notes']]
            return 200, {'results': [{'properties': {'hs_note_body': notes[int(item['id'])]}}
                                     for item in body['inputs']]}
        number = path.rsplit('/', 1)[1]
        if self.missing(number):
            return 404, {}
        ticket = self.tickets[number]
        offset = sum(len(other['notes']) for key, other in self.tickets.items() if key < number)
        return 200, {'id': number, 'properties': {'subject': ticket['title'], 'hs_pipeline_stage': ticket['state'],
                                                  'nagstamon_mark': ticket['marker']},
                     'associations': {'notes': {'results': [{'id': str(offset + index)}
                                                            for index in range(len(ticket['notes']))]}}}


class FakeZoho(Fake):
    NEW = 'Open'

    def route(self, method, path, query, body):
        if path == '/oauth/v2/token':
            return 200, {'access_token': 'AT', 'expires_in': 3600}
        path = path.removeprefix('/api/v1')
        if path == '/tickets/search':
            marker = query['customField1'].split(':', 1)[1]
            rows = [{'id': key} for key, ticket in self.tickets.items() if ticket['marker'] == marker]
            return (200, {'data': rows}) if rows else (204, {})
        if path == '/tickets':
            return 200, {'id': self.add(body['subject'], body['cf']['cf_mark'])}
        number = path.split('/')[2]
        if self.missing(number):
            return 404, {}
        ticket = self.tickets[number]
        if path.endswith('/comments'):
            if method == 'POST':
                assert body['isPublic'] is False
                ticket['notes'].append(body['content'])
                return 200, {}
            return 200, {'data': [{'content': note} for note in ticket['notes']]}
        return 200, {'id': number, 'subject': ticket['title'], 'status': 'Open', 'statusType': ticket['state'],
                     'cf': {'cf_mark': ticket['marker']}}


class FakeMovidesk(Fake):
    NEW = 'New'

    def route(self, method, path, query, body):
        assert query.pop('token') == SECRET
        if method == 'POST':
            assert body['actions'][0]['type'] == 1
            return 200, {'id': int(self.add(body['subject'], body['customFieldValues'][0]['value']))}
        if '$filter' in query:
            marker = re.search(r"f/value eq '(.*)'\)", query['$filter']).group(1)
            return 200, [{'id': int(key)} for key, ticket in self.tickets.items() if ticket['marker'] == marker]
        number = query['id']
        if self.missing(number):
            return 404, {}
        ticket = self.tickets[number]
        if method == 'PATCH':
            assert body['actions'][0]['type'] == 1
            ticket['notes'].append(body['actions'][0]['description'])
            return 200, {}
        return 200, {'id': int(number), 'subject': ticket['title'], 'status': 'Novo', 'baseStatus': ticket['state'],
                     'customFieldValues': [{'customFieldId': 7, 'value': ticket['marker']}],
                     'actions': [{'description': note} for note in ticket['notes']]}


class FakeOtrs(Fake):
    NEW = 'new'

    def route(self, method, path, query, body):
        path = path.split('/Webservice/nagstamon', 1)[1]
        if path == '/Session':
            assert body['Password'] == SECRET
            return 200, {'SessionID': 'S1'}
        session = (body or {}).get('SessionID') if isinstance(body, dict) else query.get('SessionID')
        assert session == 'S1'
        if method == 'POST' and path == '/Ticket':
            assert body['Article']['IsVisibleForCustomer'] == 0
            return 200, {'TicketID': self.add(body['Ticket']['Title'], body['DynamicField']['Value'])}
        if path == '/Ticket':
            marker = json.loads(query['DynamicField_NagstamonMark'])['Equals']
            return 200, {'TicketID': [key for key, ticket in self.tickets.items() if ticket['marker'] == marker]}
        number = path.split('/')[2]
        if self.missing(number):
            return 200, {'Error': {'ErrorCode': 'TicketGet.AccessDenied', 'ErrorMessage': 'no'}}
        ticket = self.tickets[number]
        if method == 'PATCH':
            assert body['Article']['IsVisibleForCustomer'] == 0
            ticket['notes'].append(body['Article']['Body'])
            return 200, {'TicketID': number}
        return 200, {'Ticket': [{'TicketID': number, 'Title': ticket['title'], 'State': 'new',
                                 'StateType': ticket['state'],
                                 'DynamicField': [{'Name': 'NagstamonMark', 'Value': ticket['marker']}],
                                 'Article': [{'Body': note} for note in ticket['notes']]}]}


SYSTEMS = {
    'zendesk': (FakeZendesk, lambda send: itsm_desks.ZendeskAdapter('https://acme.zendesk.com', 'noc@example.com',
                                                                    SECRET, send=send)),
    'freshdesk': (FakeFresh, lambda send: itsm_desks.FreshdeskAdapter('https://acme.freshdesk.com', SECRET, 'cf_mark',
                                                                      'noc@example.com', send=send)),
    'freshservice': (FakeFreshservice, lambda send: itsm_desks.FreshserviceAdapter(
        'https://acme.freshservice.com', SECRET, 'cf_mark', 'noc@example.com', send=send)),
    'hubspot': (FakeHubSpot, lambda send: itsm_desks.HubSpotAdapter(SECRET, 'nagstamon_mark', '0', '1',
                                                                    '1=new,4=closed', send=send)),
    'zoho': (FakeZoho, lambda send: itsm_desks.ZohoDeskAdapter('eu', 'org1', 'client', SECRET, SECRET, 'cf_mark', 'd1',
                                                               'noc@example.com', send=send)),
    'movidesk': (FakeMovidesk, lambda send: itsm_desks.MovideskAdapter(SECRET, '7', 'p1', 'c1', send=send)),
    'otrs': (FakeOtrs, lambda send: itsm_desks.OtrsAdapter('https://desk.example.com/otrs', 'nagstamon', 'nagstamon',
                                                           SECRET, 'NagstamonMark', 'Raw', 'noc', send=send)),
}


@pytest.fixture(params=sorted(SYSTEMS))
def system(request):
    fake_class, make = SYSTEMS[request.param]
    fake = fake_class()
    return make(fake), fake


def test_contract(system):
    adapter, fake = system
    contract_suite(adapter, adapter.ref(fake.add('existing')))
    # every simulated first state is mapped
    assert adapter.read(adapter.ref(fake.add('x'))).state in ('new', 'open')


def test_lost_answer_gives_one_ticket_and_internal_comments(system, tmp_path):
    adapter, fake = system
    writes = Writes(tmp_path)
    policy = Policy(frozenset({CREATE, COMMENT}))
    # the answer of the creation is lost after it happened - Zoho and OTRS first get a token or a session
    fake.trouble[:] = ([None] if adapter.platform in ('zoho', 'otrs') else []) + [requests.exceptions.ReadTimeout()]
    assert writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x')).state == 'unknown'
    result = writes.write(adapter, policy, CREATE, 'k', payload=Draft('t', 'x'))
    assert result.ok and len(fake.tickets) == 1
    assert writes.write(adapter, policy, COMMENT, 'c', target=result.ticket, payload='note').ok
    writes.close()


def test_refusals_without_secrets(system):
    adapter, fake = system
    fake.trouble[:] = [401]
    with pytest.raises(ItsmError) as error:
        adapter.create(Draft('t', 'x'), make_marker('6' * 32))
    assert error.value.kind == 'auth' and SECRET not in str(error.value)
    fake.trouble[:] = [requests.exceptions.ConnectionError(f'https://x/?token={SECRET}')]
    with pytest.raises(ItsmError) as error:
        adapter.find(make_marker('7' * 32))
    assert error.value.kind == 'unavailable' and SECRET not in str(error.value)
