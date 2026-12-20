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
ServiceNow as ticket system, by the Table API of incidents - see itsm.py for the contract

- Basic login of an integration user, who should only have rights on incidents
- the marker goes into correlation_id, which is meant for integrations and found exactly
- comments are work_notes, internal - never "comments", which the caller sees
- states: 1 new, 2 in progress, 3 on hold, 6 resolved, 7 closed, 8 canceled; an instance may have its own ones, those
  stay unknown
- no resolution from here, it needs a code and a note of the instance

The Table API was not readable in the official documentation from here; the fields are the usual ones of the incident
table and have to be checked with the instance.

No GUI imports here.
"""

import base64
import json
from urllib.parse import quote, urlsplit

import requests

from Nagstamon.itsm import Adapter, COMMENT, CREATE, FIND, ItsmError, READ, Ticket, find_markers, normalize

TIMEOUT = 20
FIELDS = 'sys_id,number,short_description,state,correlation_id,assigned_to,assignment_group,sys_updated_on,work_notes'


def send_request(method, url, headers, body=None):
    with requests.Session() as session:
        session.trust_env = False
        response = session.request(method, url, headers=headers, data=body, timeout=TIMEOUT, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer if isinstance(answer, dict) else {}


class ServiceNowAdapter(Adapter):
    platform = 'servicenow'
    capabilities = frozenset({READ, FIND, CREATE, COMMENT})
    states = {'1': 'new', '2': 'open', '3': 'pending', '6': 'resolved', '7': 'closed', '8': 'closed'}

    def __init__(self, url, user, password, send=None, group=''):
        parts = urlsplit(str(url).strip())
        if parts.scheme != 'https' or not parts.hostname:
            raise ItsmError('invalid', 'The address of ServiceNow has to start with https://')
        super().__init__(parts.hostname)
        self.base = f'https://{parts.netloc}'
        login = base64.b64encode(f'{user}:{password}'.encode()).decode()
        self.headers = {'Authorization': f'Basic {login}', 'Accept': 'application/json',
                        'Content-Type': 'application/json'}
        self.group = str(group).strip()
        self.send = send or send_request

    def call(self, method, path, body=None):
        try:
            status, answer = self.send(method, f'{self.base}/api/now/table/incident{path}', self.headers,
                                       json.dumps(body) if body is not None else None)
        except Exception as error:
            raise ItsmError('unavailable', f'ServiceNow did not answer: {type(error).__name__}') from None
        if status < 300:
            return answer.get('result')
        text = str((answer.get('error') or {}).get('message', ''))[:200] or f'HTTP {status}'
        kind = {401: 'auth', 403: 'permission', 404: 'not_found'}.get(status)
        if kind is None:
            kind = 'unavailable' if status == 429 or status >= 500 else 'invalid'
        raise ItsmError(kind, f'ServiceNow: {text} (HTTP {status})')

    def search(self, field, value):
        rows = self.call('GET', f'?sysparm_query={quote(f"{field}={value}", safe="=")}&sysparm_fields={FIELDS}'
                                f'&sysparm_limit=10')
        return [row for row in rows or [] if isinstance(row, dict)]

    def check(self):
        self.call('GET', '?sysparm_limit=1&sysparm_fields=number')
        return 'ServiceNow accepts the login.'

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        rows = self.search('number', ref.id)
        if not rows:
            raise ItsmError('not_found', f'{ref.id} is unknown or can not be seen.')
        row = rows[0]
        native = str(row.get('state', ''))
        return Ticket(ref, str(row.get('short_description', '')), normalize(native, self.states), native,
                      url=f'{self.base}/nav_to.do?uri=incident.do?sys_id={row.get("sys_id", "")}',
                      markers=find_markers(f'{row.get("correlation_id", "")}\n{row.get("work_notes", "")}'))

    def find(self, marker):
        self.require(FIND)
        return [self.ref(row['number']) for row in self.search('correlation_id', marker) if row.get('number')]

    def create(self, draft, marker):
        self.require(CREATE)
        body = {'short_description': draft.title, 'description': draft.text, 'correlation_id': marker}
        if self.group:
            body['assignment_group'] = self.group
        row = self.call('POST', '', body) or {}
        if not row.get('number'):
            raise ItsmError('unavailable', 'ServiceNow answered without the number of the incident.')
        return self.ref(row['number'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        rows = self.search('number', ref.id)
        if not rows:
            raise ItsmError('not_found', f'{ref.id} is unknown or can not be seen.')
        self.call('PATCH', f'/{rows[0]["sys_id"]}', {'work_notes': f'{text}\n\n{marker}'})
