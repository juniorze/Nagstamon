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
B-072 Jira Cloud: create and comment only through the confirmed writes, links kept, duplicates found by the marker
"""

import base64
import json

import pytest
import requests

from Nagstamon.itsm import COMMENT, CREATE, Draft, ItsmError, make_marker, Policy, TicketRef
from Nagstamon.itsm_jira import JiraAdapter, adf_text
from Nagstamon.itsm_writes import Writes
from Nagstamon.ticket_links import TicketLinks
from tests.itsm_fake import contract_suite


class FakeJira:
    """
    answers like Jira Cloud REST v3, trouble makes the next call fail
    """
    def __init__(self):
        self.issues, self.trouble, self.asked = {}, [], []

    def add(self, summary, text='', labels=(), category='new', status='To Do'):
        key = f'OPS-{len(self.issues) + 1}'
        self.issues[key] = {'summary': summary, 'text': text, 'labels': list(labels), 'comments': [],
                            'status': {'name': status, 'statusCategory': {'key': category}}}
        return key

    def __call__(self, method, url, headers, body=None):
        self.asked.append((method, url, headers, body))
        trouble = self.trouble.pop(0) if self.trouble else None
        if isinstance(trouble, int):
            return trouble, {'errorMessages': ['no']}, {'Retry-After': '30'}
        if isinstance(trouble, Exception) and trouble.__class__ is not requests.exceptions.ReadTimeout:
            raise trouble
        path = url.split('/rest/api/3', 1)[1]
        answer = self.answer(method, path.split('?')[0], json.loads(body) if body else None, path)
        if trouble is not None:
            raise trouble
        return answer

    def answer(self, method, path, body, full):
        if method == 'POST' and path == '/issue':
            fields = body['fields']
            key = self.add(fields['summary'], adf_text(fields['description']), fields['labels'])
            return 201, {'id': '1', 'key': key, 'self': '...'}, {}
        if method == 'GET' and path == '/search/jql':
            label = full.split('labels%20%3D%20%22', 1)[1].split('%22', 1)[0]
            return 200, {'issues': [{'key': key} for key, issue in self.issues.items() if label in issue['labels']]}, {}
        key = path.split('/')[2]
        if key not in self.issues:
            return 404, {'errorMessages': ['Issue does not exist']}, {}
        issue = self.issues[key]
        if method == 'POST':
            issue['comments'].append(adf_text(body['body']))
            return 201, {'id': '10'}, {}
        return 200, {'key': key, 'fields': {
            'summary': issue['summary'], 'status': issue['status'], 'labels': issue['labels'],
            'description': {'type': 'doc', 'version': 1, 'content': [
                {'type': 'paragraph', 'content': [{'type': 'text', 'text': issue['text']}]}]},
            'comment': {'comments': [{'body': {'type': 'doc', 'version': 1, 'content': [
                {'type': 'paragraph', 'content': [{'type': 'text', 'text': text}]}]}} for text in issue['comments']]},
            'assignee': {'displayName': 'Ana'}, 'updated': '2026-12-20T10:00:00.000+0000'}}, {}


@pytest.fixture
def jira():
    fake = FakeJira()
    adapter = JiraAdapter('https://example.atlassian.net', 'ana@example.com', 'TOKEN', 'OPS', 'Task', send=fake)
    return adapter, fake


def test_contract_and_login(jira):
    adapter, fake = jira
    contract_suite(adapter, adapter.ref(fake.add('existing')))
    method, url, headers, body = fake.asked[0]
    assert headers['Authorization'] == 'Basic ' + base64.b64encode(b'ana@example.com:TOKEN').decode()
    assert url.startswith('https://example.atlassian.net/rest/api/3/')


def test_states_and_link(jira):
    adapter, fake = jira
    key = fake.add('x', category='indeterminate', status='In Progress')
    ticket = adapter.read(adapter.ref(key))
    assert (ticket.state, ticket.native_state) == ('open', 'In Progress')
    assert ticket.url == f'https://example.atlassian.net/browse/{key}' and ticket.assignee == 'Ana'
    fake.issues[key]['status'] = {'name': 'Strange', 'statusCategory': {'key': 'undefined'}}
    assert adapter.read(adapter.ref(key)).state == 'unknown'


@pytest.mark.parametrize('trouble, kind', [(401, 'auth'), (403, 'permission'), (400, 'invalid'), (429, 'unavailable'),
                                           (503, 'unavailable'), (requests.exceptions.ConnectionError(), 'unavailable')])
def test_failures_have_the_right_kind(jira, trouble, kind):
    adapter, fake = jira
    fake.trouble.append(trouble)
    with pytest.raises(ItsmError) as error:
        adapter.create(Draft('t', 'x'), make_marker('1' * 32))
    assert error.value.kind == kind and 'TOKEN' not in str(error.value)


def test_lost_answer_creates_only_one_issue(jira, tmp_path):
    adapter, fake = jira
    writes = Writes(tmp_path)
    policy = Policy(frozenset({CREATE, COMMENT}))
    fake.trouble.append(requests.exceptions.ReadTimeout())
    first = writes.write(adapter, policy, CREATE, 'jira:m:web1:HTTP:1', payload=Draft('HTTP on web1', 'down'))
    # found by its label when read again, so it is confirmed and not sent once more
    again = writes.write(adapter, policy, CREATE, 'jira:m:web1:HTTP:1', payload=Draft('HTTP on web1', 'down'))
    assert first.state == 'unknown' and len(fake.issues) == 1 and again.state == 'confirmed'
    assert again.ticket.key == 'jira:example.atlassian.net:OPS-1'
    writes.close()


def test_nothing_is_written_without_permission(jira, tmp_path):
    adapter, fake = jira
    writes = Writes(tmp_path)
    with pytest.raises(ItsmError) as error:
        writes.write(adapter, Policy(), CREATE, 'k', payload=Draft('t', 'x'))
    assert error.value.kind == 'forbidden' and fake.asked == []
    writes.close()


def test_links_are_kept_and_a_second_one_is_noticed(tmp_path):
    links = TicketLinks(tmp_path)
    alert = ('m', 'web1', 'HTTP')
    assert links.get(alert) == []
    links.add(alert, TicketRef('jira', 'example.atlassian.net', 'OPS-1'), 'https://example.atlassian.net/browse/OPS-1',
              'ana')
    links.add(alert, TicketRef('jira', 'example.atlassian.net', 'OPS-1'), 'https://x', 'bob')
    again = TicketLinks(tmp_path).get(alert)
    assert [link['ticket'] for link in again] == ['jira:example.atlassian.net:OPS-1'] and again[0]['by'] == 'ana'
    assert TicketLinks(tmp_path).describe(alert) == 'OPS-1 https://example.atlassian.net/browse/OPS-1'


def test_window_logic_creates_once_links_and_comments(tmp_path):
    from types import SimpleNamespace
    from Nagstamon import tickets as jira_tickets, ticket_links, itsm_writes
    fake = FakeJira()
    conf = SimpleNamespace(configdir=str(tmp_path), jira_url='https://example.atlassian.net', jira_email='a@example.com',
                           jira_token='TOKEN', jira_project='OPS', jira_issue_type='Task')
    alert = ('m', 'web1', 'HTTP')
    title, text = jira_tickets.make_draft('m', 'web1', 'HTTP', 'CRITICAL', 'down password=topsecret', '5m')
    assert title == 'CRITICAL HTTP on web1' and 'topsecret' not in text
    try:
        result = jira_tickets.create(conf, alert, title, text, 'ana', send=fake)
        assert result.ok and len(fake.issues) == 1
        assert ticket_links.get_links(tmp_path).get(alert)[0]['url'].endswith('/browse/OPS-1')
        # a second one for the same alert is another write, the window warns before
        other = fake.add('made by hand')
        ticket, added = jira_tickets.link(conf, alert, other.lower(), 'ana', send=fake)
        assert added and ticket.ref.id == other
        assert jira_tickets.comment(conf, 'jira:example.atlassian.net:OPS-1', 'restarted', 'ana', send=fake).ok
        assert fake.issues['OPS-1']['comments'][0].startswith('restarted')
        # pressed twice
        jira_tickets.comment(conf, 'jira:example.atlassian.net:OPS-1', 'restarted', 'ana', send=fake)
        assert len(fake.issues['OPS-1']['comments']) == 1
    finally:
        itsm_writes.stop_writes()
        ticket_links._links.clear()
    conf.jira_token = ''
    with pytest.raises(ItsmError, match='not set up'):
        jira_tickets.create(conf, alert, title, text, 'ana', send=fake)


def test_broken_links_are_kept_aside(tmp_path):
    links = TicketLinks(tmp_path)
    for name in ('web1', 'web2'):
        links.add(('m', name, ''), TicketRef('jira', 'x', name), 'https://x', 'ana')
    path = tmp_path / 'ticket_links.json'
    broken = path.read_bytes()[:-5]
    path.write_bytes(broken)
    TicketLinks(tmp_path).add(('m', 'web3', ''), TicketRef('jira', 'x', 'web3'), 'https://x', 'ana')
    assert path.with_suffix('.broken').read_bytes() == broken
    assert len(TicketLinks(tmp_path).all()) == 1


def test_links_are_read_from_disk_once(tmp_path, monkeypatch):
    from Nagstamon import ticket_links
    made = []

    class Counted(TicketLinks):
        def __init__(self, *args, **kwargs):
            made.append(args)
            super().__init__(*args, **kwargs)
    monkeypatch.setattr(ticket_links, 'TicketLinks', Counted)
    monkeypatch.setattr(ticket_links, '_links', {})
    assert ticket_links.get_links(tmp_path) is ticket_links.get_links(tmp_path) and len(made) == 1
