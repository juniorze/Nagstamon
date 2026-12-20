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
B-075 alerts as Adaptive Cards in a channel of Microsoft Teams, by a flow of Workflows
"""

import json

import pytest

from Nagstamon.deliveries import DeliveryError
from Nagstamon import teams
from Nagstamon.teams import find_problem, make_card, TeamsSender, MAX_BYTES

URL = 'https://prod-1.westeurope.logic.azure.com:443/workflows/abc/triggers/manual/paths/invoke?sig=SECRET'


def event(number=1, **others):
    return {'id': f'e{number}', 'payload': {'event': 'opened', 'monitor': 'nagios1', 'host': f'web{number}',
                                            'service': 'HTTP', 'status': 'CRITICAL', 'previous': 'OK', 'priority': 'P1',
                                            'time': '2026-12-20T10:00:00.000+00:00',
                                            'text': 'down password=topsecret', **others}}


class Post:
    def __init__(self, status=202, body=''):
        self.status, self.body, self.sent = status, body, []

    def __call__(self, url, body):
        self.sent.append(json.loads(body))
        return self.status, self.body


def test_card_has_state_and_link_and_no_secret():
    card = make_card([event()['payload']], {'nagios1': 'https://nagios.example/nagios'})
    assert card['type'] == 'message'
    attachment = card['attachments'][0]
    assert attachment['contentType'] == 'application/vnd.microsoft.card.adaptive'
    content = json.dumps(attachment['content'])
    assert 'CRITICAL' in content and 'web1' in content and 'topsecret' not in content
    assert attachment['content']['actions'][0] == {'type': 'Action.OpenUrl', 'title': 'Open nagios1',
                                                   'url': 'https://nagios.example/nagios'}


def test_sent_and_throttled_is_tried_later(monkeypatch):
    post = Post()
    sender = TeamsSender(URL, {}, post=post)
    assert sender.send('', [event(1), event(2)], None) is None
    assert len(post.sent[0]['attachments'][0]['content']['body']) > 2
    # Teams answers throttling in the body, not always with the status
    with pytest.raises(DeliveryError) as error:
        TeamsSender(URL, {}, post=Post(200, 'Microsoft Teams endpoint returned HTTP error 429')).send(
            '', [event()], None)
    assert not error.value.permanent
    with pytest.raises(DeliveryError) as error:
        TeamsSender(URL, {}, post=Post(400, 'bad')).send('', [event()], None)
    assert error.value.permanent and 'SECRET' not in str(error.value)


def test_one_message_stays_below_the_limit():
    sender = TeamsSender(URL, {})
    entries = [event(number, text='x' * 3000) for number in range(40)]
    count = sender.fit(entries, None)
    assert 1 <= count < 40
    assert len(json.dumps(make_card([entry['payload'] for entry in entries[:count]], {})).encode()) <= MAX_BYTES


def test_only_addresses_of_workflows_and_the_target_hides_the_key():
    assert find_problem(URL) == ''
    assert find_problem('http://prod-1.logic.azure.com/x') != ''
    assert 'Office 365' in find_problem('https://contoso.webhook.office.com/webhookb2/x')
    assert 'SECRET' not in TeamsSender(URL, {}).target


def test_changes_go_to_the_channel_but_not_acknowledgements(tmp_path):
    from tests.test_deliveries import Item, make, settings
    from Nagstamon.notifier import observe
    queue = make(tmp_path)
    queue.senders.clear()
    conf = settings(tmp_path, webhook_enabled=False, teams_enabled=True, teams_url=URL)
    bad = Item('h', 'disk', 'CRITICAL')
    for change in ((), (bad,), 'ack'):
        if change == 'ack':
            bad.acknowledged, change = True, (bad,)
        queue.clock_.now += 10
        observe('m', dict(enumerate(change)), conf, queue)
    queue.persist()
    rows = queue.latest(1000)
    assert {row['channel'] for row in rows} == {'teams'} and [row['payload']['event'] for row in rows] == ['opened']
    assert all('SECRET' not in str(row['target']) for row in rows)
