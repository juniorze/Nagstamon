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
GLPI as ticket system, by its REST API (apirest.php) - see itsm.py for the contract

- every call opens a session with the user token (and the App-Token, if any) and ends it, so an expired session
  never looks like a missing ticket: an invalid session is "auth"
- creates tickets with entity, category and group if they are set, follows up privately, reads and finds by the marker
- the text of the alert is escaped, GLPI keeps it as HTML
- no solution or closing from here: that stays in GLPI
- states: 1 new, 2 and 3 in progress, 4 pending, 5 solved, 6 closed; others, like approval, stay unknown

Read from the documentation of the API of GLPI 10, the numbers of the states, the fields of a ticket and the search
option 21 (description) are the usual ones of GLPI and were not confirmed there.

No GUI imports here.
"""

import html
import json
from urllib.parse import quote, urlsplit

import requests

from Nagstamon.itsm import Adapter, COMMENT, CREATE, FIND, ItsmError, READ, RESOLVE, CLOSE, REOPEN, Ticket, find_markers, normalize

TIMEOUT = 20
CONTENT_OPTION = 21


def as_html(text):
    return '<br>'.join(html.escape(line) for line in str(text).splitlines())


def send_request(method, url, headers, body=None):
    with requests.Session() as session:
        session.trust_env = False
        response = session.request(method, url, headers=headers, data=body, timeout=TIMEOUT, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer


class GlpiAdapter(Adapter):
    platform = 'glpi'
    capabilities = frozenset({READ, FIND, CREATE, COMMENT, RESOLVE, CLOSE, REOPEN})
    # solved, closed and in progress (assigned)
    targets = {RESOLVE: 5, CLOSE: 6, REOPEN: 2}
    states = {'1': 'new', '2': 'open', '3': 'open', '4': 'pending', '5': 'resolved', '6': 'closed'}

    def __init__(self, url, app_token, user_token, send=None, entity='', category='', group=''):
        parts = urlsplit(str(url).strip())
        if parts.scheme != 'https' or not parts.hostname:
            raise ItsmError('invalid', 'The address of GLPI has to start with https://')
        super().__init__(parts.hostname)
        self.api = str(url).strip().rstrip('/')
        # the pages of GLPI are next to apirest.php
        self.front = self.api.rsplit('/', 1)[0] + '/front'
        self.headers = {'Authorization': f'user_token {user_token}', 'Content-Type': 'application/json'}
        if app_token:
            self.headers['App-Token'] = app_token
        self.fields = {name: int(value) for name, value in (('entities_id', entity), ('itilcategories_id', category),
                                                             ('_groups_id_assign', group)) if str(value).isdecimal()}
        self.send = send or send_request

    def request(self, method, path, headers, body=None):
        try:
            return self.send(method, f'{self.api}{path}', headers, json.dumps(body) if body is not None else None)
        except Exception as error:
            raise ItsmError('unavailable', f'GLPI did not answer: {type(error).__name__}') from None

    def call(self, method, path, body=None):
        status, answer = self.request('GET', '/initSession/', self.headers)
        if status != 200 or not isinstance(answer, dict) or not answer.get('session_token'):
            self.fail(status, answer)
        session = {key: value for key, value in self.headers.items() if key != 'Authorization'}
        session['Session-Token'] = answer['session_token']
        try:
            status, answer = self.request(method, path, session, body)
        finally:
            try:
                self.request('GET', '/killSession/', session)
            except ItsmError:
                pass
        if status >= 300:
            self.fail(status, answer)
        return answer

    @staticmethod
    def fail(status, answer):
        text = ' '.join(map(str, answer))[:200] if isinstance(answer, list) else f'HTTP {status}'
        kind = {401: 'auth', 403: 'permission', 404: 'not_found'}.get(status)
        if kind is None:
            kind = 'unavailable' if status == 429 or status >= 500 else 'invalid'
        raise ItsmError(kind, f'GLPI: {text} (HTTP {status})')

    def check(self):
        self.call('GET', '/getMyProfiles/')
        return 'GLPI accepts the tokens.'

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        if not ref.id.isdecimal():
            raise ItsmError('not_found', 'A ticket of GLPI has a number.')
        found = self.call('GET', f'/Ticket/{ref.id}')
        followups = self.call('GET', f'/Ticket/{ref.id}/ITILFollowup')
        texts = [str(found.get('content', ''))] + [str(item.get('content', '')) for item in followups or []
                                                   if isinstance(item, dict)]
        native = str(found.get('status', ''))
        return Ticket(ref, html.unescape(str(found.get('name', ''))), normalize(native, self.states), native,
                      url=f'{self.front}/ticket.form.php?id={ref.id}', markers=find_markers('\n'.join(texts)))

    def find(self, marker):
        self.require(FIND)
        query = (f'criteria[0][field]={CONTENT_OPTION}&criteria[0][searchtype]=contains'
                 f'&criteria[0][value]={quote(marker)}&forcedisplay[0]=2&range=0-9')
        answer = self.call('GET', f'/search/Ticket?{query}')
        return [self.ref(str(row['2'])) for row in answer.get('data', []) if isinstance(row, dict) and row.get('2')]

    def create(self, draft, marker):
        self.require(CREATE)
        content = f'{as_html(draft.text)}<br><br>{marker}'
        answer = self.call('POST', '/Ticket/', {'input': {'name': draft.title, 'content': content, **self.fields}})
        if not isinstance(answer, dict) or not answer.get('id'):
            raise ItsmError('unavailable', 'GLPI answered without the number of the ticket.')
        return self.ref(str(answer['id']))

    def transition(self, ref, operation, text=''):
        """
        B-144 resolve, close or reopen - always confirmed by somebody before
        """
        self.require(operation)
        self.own(ref)
        self.call('PUT', f'/Ticket/{int(ref.id)}', {'input': {'id': int(ref.id), 'status': self.targets[operation]}})

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('POST', '/ITILFollowup/', {'input': {'itemtype': 'Ticket', 'items_id': int(ref.id),
                                                       'content': f'{as_html(text)}<br><br>{marker}', 'is_private': 1}})
