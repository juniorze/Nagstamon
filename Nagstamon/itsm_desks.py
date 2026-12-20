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
Adapters of the ticket systems of the catalog (B-158 to B-164), see docs/fork/ITSM-CATALOGO.md and itsm.py

Each one only reads, finds, creates and comments - by the hand of somebody, through the confirmed writes. Comments are
internal where the system knows that. None of the APIs could be checked against a real instance here, and some
details are marked as not confirmed in the catalog: the fields, the search of the marker and the shape of answers
come from the documentation of the vendors, so every adapter is experimental.

Secrets go into headers or the body, never into an address - except Movidesk, whose API wants the token in the
address; that address is never shown, logged or part of an error.

No GUI imports here.
"""

import base64
import json
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

import requests

from Nagstamon.itsm import Adapter, COMMENT, CREATE, FIND, ItsmError, READ, Ticket, find_markers, normalize

TIMEOUT = 20


def send_request(method, url, headers, body=None):
    with requests.Session() as session:
        session.trust_env = False
        response = session.request(method, url, headers=headers, data=body, timeout=TIMEOUT, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer


def basic(user, password):
    return 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()


def https_base(url, name):
    parts = urlsplit(str(url).strip())
    if parts.scheme != 'https' or not parts.hostname:
        raise ItsmError('invalid', f'The address of {name} has to start with https://')
    return f'https://{parts.netloc}{parts.path.rstrip("/")}', parts.hostname


class RestAdapter(Adapter):
    capabilities = frozenset({READ, FIND, CREATE, COMMENT})
    name = ''

    def __init__(self, base, instance, send=None):
        super().__init__(instance)
        self.base = base
        self.send = send or send_request

    def headers(self):
        return {}

    def call(self, method, path, body=None, query=None, base=None):
        url = (base or self.base) + path + ('?' + urlencode(query, safe=':/$,()\' ') if query else '')
        headers = {'Accept': 'application/json', 'Content-Type': 'application/json', **self.headers()}
        try:
            status, answer = self.send(method, url, headers, json.dumps(body) if body is not None else None)
        except ItsmError:
            raise
        except Exception as error:
            raise ItsmError('unavailable', f'{self.name} did not answer: {type(error).__name__}') from None
        if status < 300:
            return answer
        kind = {401: 'auth', 403: 'permission', 404: 'not_found'}.get(status)
        if kind is None:
            kind = 'unavailable' if status == 429 or status >= 500 else 'invalid'
        raise ItsmError(kind, f'{self.name} refused it (HTTP {status})')

    def check(self):
        self.read_probe()
        return f'{self.name} accepts the login.'

    def read_probe(self):
        self.find('nagstamon-login-check')

    def ticket(self, ref, title, native, state, url, assignee='', texts=()):
        return Ticket(ref, str(title or ''), state, str(native or ''), url=url, assignee=str(assignee or ''),
                      markers=find_markers('\n'.join(str(text or '') for text in texts)))


class ZendeskAdapter(RestAdapter):
    """
    B-158 marker in external_id, comments not public
    """
    platform, name = 'zendesk', 'Zendesk'
    states = {'new': 'new', 'open': 'open', 'pending': 'pending', 'hold': 'pending', 'solved': 'resolved',
              'closed': 'closed'}

    def __init__(self, url, email, token, send=None):
        super().__init__(*https_base(url, self.name), send=send)
        self.login = basic(f'{email}/token', token)

    def headers(self):
        return {'Authorization': self.login}

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        found = (self.call('GET', f'/api/v2/tickets/{quote(ref.id)}.json') or {}).get('ticket') or {}
        comments = (self.call('GET', f'/api/v2/tickets/{quote(ref.id)}/comments.json') or {}).get('comments') or []
        return self.ticket(ref, found.get('subject'), found.get('status'),
                           normalize(found.get('status', ''), self.states),
                           f'{self.base}/agent/tickets/{ref.id}', found.get('assignee_id'),
                           [found.get('external_id')] + [comment.get('body') for comment in comments])

    def find(self, marker):
        self.require(FIND)
        answer = self.call('GET', '/api/v2/tickets.json', query={'external_id': marker}) or {}
        return [self.ref(found['id']) for found in answer.get('tickets') or [] if found.get('id')]

    def create(self, draft, marker):
        self.require(CREATE)
        found = (self.call('POST', '/api/v2/tickets.json', {'ticket': {
            'subject': draft.title, 'comment': {'body': draft.text, 'public': False}, 'external_id': marker}})
            or {}).get('ticket') or {}
        if not found.get('id'):
            raise ItsmError('unavailable', 'Zendesk answered without the number of the ticket.')
        return self.ref(found['id'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('PUT', f'/api/v2/tickets/{quote(ref.id)}.json',
                  {'ticket': {'comment': {'body': f'{text}\n\n{marker}', 'public': False}}})


class FreshAdapter(RestAdapter):
    """
    B-159 Freshdesk and B-160 Freshservice - the API key as user of Basic, the marker in a custom text field
    """
    states = {'2': 'open', '3': 'pending', '4': 'resolved', '5': 'closed'}
    wrapped = False

    def __init__(self, url, key, field, requester, send=None):
        super().__init__(*https_base(url, self.name), send=send)
        self.login = basic(key, 'X')
        self.field, self.requester = str(field).strip(), str(requester).strip()
        if not self.field:
            raise ItsmError('invalid', f'{self.name} needs the name of the custom field for the marker.')

    def headers(self):
        return {'Authorization': self.login}

    def unwrap(self, answer, name):
        return (answer or {}).get(name) if self.wrapped else answer

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        found = self.unwrap(self.call('GET', f'/api/v2/tickets/{quote(ref.id)}'), 'ticket') or {}
        talks = self.unwrap(self.call('GET', f'/api/v2/tickets/{quote(ref.id)}/conversations'), 'conversations')
        native = str(found.get('status', ''))
        return self.ticket(ref, found.get('subject'), native, normalize(native, self.states),
                           f'{self.base}/a/tickets/{ref.id}', found.get('responder_id'),
                           [(found.get('custom_fields') or {}).get(self.field)] +
                           [talk.get('body_text') or talk.get('body') for talk in talks or []])

    def find(self, marker):
        self.require(FIND)
        answer = self.call('GET', self.search_path, query={'query': f'"{self.field}:\'{marker}\'"'}) or {}
        rows = answer.get(self.search_rows) or []
        return [self.ref(row['id']) for row in rows if row.get('id')]

    def create(self, draft, marker):
        self.require(CREATE)
        body = {'subject': draft.title, 'description': draft.text.replace('\n', '<br>'), 'status': 2, 'priority': 2,
                'email': self.requester, 'custom_fields': {self.field: marker}}
        found = self.unwrap(self.call('POST', '/api/v2/tickets', body), 'ticket') or {}
        if not found.get('id'):
            raise ItsmError('unavailable', f'{self.name} answered without the number of the ticket.')
        return self.ref(found['id'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('POST', f'/api/v2/tickets/{quote(ref.id)}/notes',
                  {'body': f'{text}\n\n{marker}'.replace('\n', '<br>'), 'private': True})


class FreshdeskAdapter(FreshAdapter):
    platform, name = 'freshdesk', 'Freshdesk'
    search_path, search_rows = '/api/v2/search/tickets', 'results'


class FreshserviceAdapter(FreshAdapter):
    platform, name = 'freshservice', 'Freshservice'
    search_path, search_rows = '/api/v2/tickets/filter', 'tickets'
    wrapped = True


class HubSpotAdapter(RestAdapter):
    """
    B-161 tickets of the CRM, marker in a property with unique values, comments are notes; the state is the stage of
    a pipeline, mapped by the user as stage=state
    """
    platform, name = 'hubspot', 'HubSpot'
    # note to ticket, defined by HubSpot - not confirmed against a portal
    NOTE_TO_TICKET = 228

    def __init__(self, token, prop, pipeline, stage, stages='', send=None):
        super().__init__('https://api.hubapi.com', 'hubspot', send=send)
        self.token, self.prop = token, str(prop).strip()
        self.pipeline, self.stage = str(pipeline).strip(), str(stage).strip()
        self.states = {}
        for pair in str(stages).split(','):
            native, _, state = pair.partition('=')
            if native.strip() and state.strip():
                self.states[native.strip().lower()] = state.strip().lower()
        if not self.prop:
            raise ItsmError('invalid', 'HubSpot needs the property for the marker.')

    def headers(self):
        return {'Authorization': f'Bearer {self.token}'}

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        found = self.call('GET', f'/crm/v3/objects/tickets/{quote(ref.id)}',
                          query={'properties': f'subject,hs_pipeline_stage,hubspot_owner_id,{self.prop}',
                                 'associations': 'notes'}) or {}
        properties = found.get('properties') or {}
        notes = [link.get('id') for link in ((found.get('associations') or {}).get('notes') or {}).get('results', [])
                 if link.get('id')]
        texts = [properties.get(self.prop)]
        if notes:
            answer = self.call('POST', '/crm/v3/objects/notes/batch/read',
                               {'inputs': [{'id': note} for note in notes[:100]], 'properties': ['hs_note_body']})
            texts += [(note.get('properties') or {}).get('hs_note_body') for note in (answer or {}).get('results', [])]
        native = properties.get('hs_pipeline_stage', '')
        return self.ticket(ref, properties.get('subject'), native, normalize(native, self.states),
                           f'https://app.hubspot.com/contacts/tickets/{ref.id}', properties.get('hubspot_owner_id'),
                           texts)

    def find(self, marker):
        self.require(FIND)
        answer = self.call('POST', '/crm/v3/objects/tickets/search', {'filterGroups': [{'filters': [
            {'propertyName': self.prop, 'operator': 'EQ', 'value': marker}]}], 'properties': ['subject']}) or {}
        return [self.ref(row['id']) for row in answer.get('results') or [] if row.get('id')]

    def create(self, draft, marker):
        self.require(CREATE)
        properties = {'subject': draft.title, 'content': draft.text, self.prop: marker}
        if self.pipeline:
            properties.update(hs_pipeline=self.pipeline, hs_pipeline_stage=self.stage)
        found = self.call('POST', '/crm/v3/objects/tickets', {'properties': properties}) or {}
        if not found.get('id'):
            raise ItsmError('unavailable', 'HubSpot answered without the id of the ticket.')
        return self.ref(found['id'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('POST', '/crm/v3/objects/notes', {
            'properties': {'hs_note_body': f'{text}\n\n{marker}', 'hs_timestamp': str(int(time.time() * 1000))},
            'associations': [{'to': {'id': ref.id}, 'types': [{'associationCategory': 'HUBSPOT_DEFINED',
                                                                'associationTypeId': self.NOTE_TO_TICKET}]}]})


class ZohoDeskAdapter(RestAdapter):
    """
    B-162 OAuth of Zoho with a refresh token, region in the address, the marker in a custom field
    """
    platform, name = 'zoho', 'Zoho Desk'
    states = {'open': 'open', 'on hold': 'pending', 'closed': 'closed'}

    def __init__(self, region, org, client, secret, refresh, field, department, email, send=None):
        region = str(region).strip().lstrip('.') or 'com'
        if not all(part.isalnum() for part in region.split('.')):
            raise ItsmError('invalid', 'The region of Zoho is like com, eu or in.')
        super().__init__(f'https://desk.zoho.{region}/api/v1', f'{org}.{region}', send=send)
        self.accounts = f'https://accounts.zoho.{region}/oauth/v2/token'
        self.org, self.client, self.secret, self.refresh = str(org).strip(), client, secret, refresh
        self.field, self.department, self.email = str(field).strip(), str(department).strip(), str(email).strip()
        self.token, self.until = '', 0
        self.lock = threading.Lock()
        if not self.field:
            raise ItsmError('invalid', 'Zoho Desk needs the custom field for the marker.')

    def headers(self):
        with self.lock:
            if not self.token or time.monotonic() >= self.until:
                answer = self.call_token()
                self.token = str(answer.get('access_token', ''))
                self.until = time.monotonic() + max(60, int(answer.get('expires_in', 3600)) - 300)
            return {'Authorization': f'Zoho-oauthtoken {self.token}', 'orgId': self.org}

    def call_token(self):
        body = urlencode({'refresh_token': self.refresh, 'client_id': self.client, 'client_secret': self.secret,
                          'grant_type': 'refresh_token'})
        try:
            status, answer = self.send('POST', self.accounts, {'Content-Type': 'application/x-www-form-urlencoded'},
                                       body)
        except Exception as error:
            raise ItsmError('unavailable', f'Zoho did not answer: {type(error).__name__}') from None
        if status != 200 or not isinstance(answer, dict) or not answer.get('access_token'):
            raise ItsmError('auth', 'Zoho refused the refresh token.')
        return answer

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        found = self.call('GET', f'/tickets/{quote(ref.id)}') or {}
        comments = (self.call('GET', f'/tickets/{quote(ref.id)}/comments') or {}).get('data') or []
        native = found.get('statusType', '')
        return self.ticket(ref, found.get('subject'), f'{found.get("status", "")} ({native})',
                           normalize(native, self.states), str(found.get('webUrl') or ''),
                           found.get('assigneeId'),
                           [(found.get('cf') or {}).get(self.field)] + [comment.get('content') for comment in comments])

    def find(self, marker):
        self.require(FIND)
        answer = self.call('GET', '/tickets/search', query={'customField1': f'{self.field}:{marker}'}) or {}
        return [self.ref(row['id']) for row in answer.get('data') or [] if row.get('id')]

    def create(self, draft, marker):
        self.require(CREATE)
        found = self.call('POST', '/tickets', {'subject': draft.title, 'description': draft.text,
                                               'departmentId': self.department, 'email': self.email,
                                               'cf': {self.field: marker}}) or {}
        if not found.get('id'):
            raise ItsmError('unavailable', 'Zoho Desk answered without the id of the ticket.')
        return self.ref(found['id'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('POST', f'/tickets/{quote(ref.id)}/comments', {'content': f'{text}\n\n{marker}', 'isPublic': False})


class MovideskAdapter(RestAdapter):
    """
    B-163 the token goes into the address, as the API wants it: that address is never shown
    """
    platform, name = 'movidesk', 'Movidesk'
    states = {'new': 'new', 'inattendance': 'open', 'stopped': 'pending', 'canceled': 'closed',
              'resolved': 'resolved', 'closed': 'closed'}

    def __init__(self, token, field, creator, client, send=None):
        super().__init__('https://api.movidesk.com/public/v1', 'movidesk', send=send)
        self.token, self.field = token, str(field).strip()
        self.creator, self.client = str(creator).strip(), str(client).strip()
        if not self.field.isdecimal():
            raise ItsmError('invalid', 'Movidesk needs the number of the additional field for the marker.')

    def call(self, method, path, body=None, query=None, base=None):
        return super().call(method, path, body, {'token': self.token, **(query or {})}, base)

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        found = self.call('GET', '/tickets', query={'id': ref.id}) or {}
        if not isinstance(found, dict) or not found.get('id'):
            raise ItsmError('not_found', f'{ref.id} is unknown or can not be seen.')
        fields = [value.get('value') for value in found.get('customFieldValues') or []
                  if str(value.get('customFieldId')) == self.field]
        native = found.get('baseStatus', '')
        return self.ticket(ref, found.get('subject'), f'{found.get("status", "")} ({native})',
                           normalize(native, self.states), f'https://movidesk.com/Ticket/Edit/{ref.id}',
                           (found.get('owner') or {}).get('businessName'),
                           fields + [action.get('description') for action in found.get('actions') or []])

    def find(self, marker):
        self.require(FIND)
        rows = self.call('GET', '/tickets', query={
            '$select': 'id', '$filter': f"customFieldValues/any(f: f/customFieldId eq {self.field} and "
                                        f"f/value eq '{marker}')"}) or []
        return [self.ref(row['id']) for row in rows if isinstance(row, dict) and row.get('id')]

    def create(self, draft, marker):
        self.require(CREATE)
        body = {'type': 2, 'subject': draft.title, 'createdBy': {'id': self.creator},
                'clients': [{'id': self.client or self.creator}],
                'actions': [{'type': 1, 'description': draft.text}],
                'customFieldValues': [{'customFieldId': int(self.field), 'line': 1, 'value': marker}]}
        found = self.call('POST', '/tickets', body) or {}
        if not found.get('id'):
            raise ItsmError('unavailable', 'Movidesk answered without the number of the ticket.')
        return self.ref(found['id'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('PATCH', '/tickets', {'actions': [{'type': 1, 'description': f'{text}\n\n{marker}'}]},
                  {'id': ref.id})


class OtrsAdapter(RestAdapter):
    """
    B-164 OTRS, Znuny and OTOBO by the web service of the administrator (routes of GenericTicketConnectorREST),
    a session per operation, the marker in a dynamic field, articles not visible for the customer
    """
    platform, name = 'otrs', 'OTRS/Znuny/OTOBO'
    states = {'new': 'new', 'open': 'open', 'pending reminder': 'pending', 'pending auto': 'pending',
              'closed': 'closed', 'removed': 'closed', 'merged': 'closed'}

    def __init__(self, url, service, user, password, field, queue, customer, send=None):
        base, host = https_base(url, self.name)
        service = str(service).strip()
        if not service:
            raise ItsmError('invalid', 'OTRS needs the name of the web service.')
        super().__init__(f'{base}/nph-genericinterface.pl/Webservice/{quote(service)}', host, send=send)
        self.agent = f'{base}/index.pl'
        self.user, self.password = user, password
        self.field, self.queue, self.customer = str(field).strip(), str(queue).strip(), str(customer).strip()

    def session(self):
        answer = super().call('POST', '/Session', {'UserLogin': self.user, 'Password': self.password}) or {}
        if not answer.get('SessionID'):
            raise ItsmError('auth', 'OTRS refused the login.')
        return answer['SessionID']

    def call(self, method, path, body=None, query=None, base=None):
        session = self.session()
        if method in ('GET', 'DELETE'):
            answer = super().call(method, path, query={'SessionID': session, **(query or {})})
        else:
            answer = super().call(method, path, {'SessionID': session, **(body or {})})
        if isinstance(answer, dict) and answer.get('Error'):
            code = str(answer['Error'].get('ErrorCode', ''))
            kind = 'auth' if 'Auth' in code else 'not_found' if 'AccessDenied' in code or 'NotFound' in code \
                else 'invalid'
            raise ItsmError(kind, f'OTRS: {code[:80]}')
        return answer

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        if not ref.id.isdecimal():
            raise ItsmError('not_found', f'{ref.id} is unknown or can not be seen.')
        rows = (self.call('GET', f'/Ticket/{ref.id}', query={'AllArticles': 1, 'DynamicFields': 1}) or {}) \
            .get('Ticket') or []
        if not rows:
            raise ItsmError('not_found', f'{ref.id} is unknown or can not be seen.')
        found = rows[0]
        fields = [field.get('Value') for field in found.get('DynamicField') or [] if field.get('Name') == self.field]
        return self.ticket(ref, found.get('Title'), found.get('State'), normalize(found.get('StateType', ''),
                                                                                  self.states),
                           f'{self.agent}?Action=AgentTicketZoom;TicketID={ref.id}', found.get('Owner'),
                           fields + [article.get('Body') for article in found.get('Article') or []])

    def find(self, marker):
        self.require(FIND)
        answer = self.call('GET', '/Ticket', query={f'DynamicField_{self.field}': json.dumps({'Equals': marker})})
        return [self.ref(number) for number in (answer or {}).get('TicketID') or []]

    def create(self, draft, marker):
        self.require(CREATE)
        answer = self.call('POST', '/Ticket', {
            'Ticket': {'Title': draft.title, 'Queue': self.queue, 'State': 'new', 'Priority': '3 normal',
                       'CustomerUser': self.customer},
            'Article': {'Subject': draft.title, 'Body': draft.text, 'ContentType': 'text/plain; charset=utf8',
                        'IsVisibleForCustomer': 0},
            'DynamicField': {'Name': self.field, 'Value': marker}}) or {}
        if not answer.get('TicketID'):
            raise ItsmError('unavailable', 'OTRS answered without the id of the ticket.')
        return self.ref(answer['TicketID'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('PATCH', f'/Ticket/{ref.id}', {'Article': {
            'Subject': 'Nagstamon', 'Body': f'{text}\n\n{marker}', 'ContentType': 'text/plain; charset=utf8',
            'IsVisibleForCustomer': 0}})
