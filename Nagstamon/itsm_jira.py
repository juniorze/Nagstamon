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
Jira Cloud as ticket system, by the REST API v3 - see itsm.py for the contract

- login with the e-mail of the account and an API token (Basic), both kept in the keyring
- creates issues in one project, comments on them, reads them and finds them by the marker of Nagstamon
- the marker of a new issue is a label, so a lost answer is found again by JQL and never creates a second issue;
  the search index of Jira may lag behind for a moment, then the write stays unknown until it is looked at again
- states come from the category of the status: To Do is new, In Progress is open, Done is resolved; others unknown
- no transitions: the workflows of Jira differ in every project, so resolving and closing stay in Jira

No GUI imports here.
"""

import base64
import json
from urllib.parse import quote, urlsplit

import requests

from Nagstamon.itsm import Adapter, COMMENT, CREATE, FIND, ItsmError, READ, Ticket, find_markers, normalize

TIMEOUT = 20
FIELDS = 'summary,status,assignee,updated,labels,description,comment'
LABEL = 'nagstamon'


def adf(text):
    """
    plain text as Atlassian Document Format, one paragraph a line
    """
    lines = str(text).splitlines() or ['']
    return {'type': 'doc', 'version': 1, 'content': [
        {'type': 'paragraph', 'content': [{'type': 'text', 'text': line}] if line else []} for line in lines]}


def adf_text(node):
    """
    the text of a document in Atlassian Document Format
    """
    if isinstance(node, dict):
        if node.get('type') == 'text':
            return str(node.get('text', ''))
        parts = [adf_text(child) for child in node.get('content', [])]
        return ('\n' if node.get('type') in ('doc', None) else '').join(parts) if node.get('type') == 'doc' else \
            ''.join(parts)
    if isinstance(node, str):
        return node
    return ''


def send_request(method, url, headers, body=None):
    with requests.Session() as session:
        # neither passwords of .netrc nor proxies of the environment
        session.trust_env = False
        response = session.request(method, url, headers=headers, data=body, timeout=TIMEOUT, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer if isinstance(answer, dict) else {}, response.headers


class JiraAdapter(Adapter):
    platform = 'jira'
    capabilities = frozenset({READ, FIND, CREATE, COMMENT})
    states = {'new': 'new', 'indeterminate': 'open', 'done': 'resolved'}

    def __init__(self, url, email, token, project, issue_type='Task', send=None):
        parts = urlsplit(str(url).strip())
        if parts.scheme != 'https' or not parts.hostname:
            raise ItsmError('invalid', 'The address of Jira has to start with https://')
        super().__init__(parts.hostname)
        self.base = f'https://{parts.netloc}'
        self.project, self.issue_type = str(project).strip(), str(issue_type).strip() or 'Task'
        login = base64.b64encode(f'{email}:{token}'.encode()).decode()
        self.headers = {'Authorization': f'Basic {login}', 'Accept': 'application/json',
                        'Content-Type': 'application/json'}
        self.send = send or send_request

    def call(self, method, path, body=None):
        try:
            status, answer, headers = self.send(method, f'{self.base}/rest/api/3{path}', self.headers,
                                                json.dumps(body) if body is not None else None)
        except Exception as error:
            # the request may have gone out
            raise ItsmError('unavailable', f'Jira did not answer: {type(error).__name__}') from None
        if status < 300:
            return answer
        text = '; '.join(map(str, answer.get('errorMessages', [])))[:200] or f'HTTP {status}'
        kind = {401: 'auth', 403: 'permission', 404: 'not_found'}.get(status)
        if kind is None:
            kind = 'unavailable' if status == 429 or status >= 500 else 'invalid'
        raise ItsmError(kind, f'Jira: {text} (HTTP {status})')

    def check(self):
        answer = self.call('GET', '/myself')
        return f'Logged in as {answer.get("displayName", "?")}'

    def read(self, ref):
        self.require(READ)
        self.own(ref)
        fields = self.call('GET', f'/issue/{quote(ref.id, safe="")}?fields={FIELDS}').get('fields', {})
        status = fields.get('status') or {}
        texts = [adf_text(fields.get('description')), ' '.join(fields.get('labels') or [])]
        texts += [adf_text(comment.get('body')) for comment in (fields.get('comment') or {}).get('comments', [])]
        return Ticket(ref, str(fields.get('summary', '')),
                      normalize((status.get('statusCategory') or {}).get('key', ''), self.states),
                      str(status.get('name', '')), url=f'{self.base}/browse/{ref.id}',
                      assignee=str((fields.get('assignee') or {}).get('displayName', '')),
                      markers=find_markers('\n'.join(texts)))

    def find(self, marker):
        self.require(FIND)
        jql = quote(f'labels = "{marker}"', safe='')
        answer = self.call('GET', f'/search/jql?jql={jql}&fields=key&maxResults=10')
        return [self.ref(issue['key']) for issue in answer.get('issues', []) if issue.get('key')]

    def create(self, draft, marker):
        self.require(CREATE)
        fields = {'project': {'key': self.project}, 'summary': draft.title, 'issuetype': {'name': self.issue_type},
                  'description': adf(f'{draft.text}\n\n{marker}'), 'labels': [LABEL, marker]}
        answer = self.call('POST', '/issue', {'fields': fields})
        if not answer.get('key'):
            raise ItsmError('unavailable', 'Jira answered without the key of the issue.')
        return self.ref(answer['key'])

    def comment(self, ref, text, marker):
        self.require(COMMENT)
        self.own(ref)
        self.call('POST', f'/issue/{quote(ref.id, safe="")}/comment', {'body': adf(f'{text}\n\n{marker}')})
