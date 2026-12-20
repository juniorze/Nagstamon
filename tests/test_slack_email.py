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
B-076 Slack by a bot token, B-077 e-mail by SMTP or Microsoft Graph - all through the delivery queue
"""

import json
import smtplib

import pytest

from Nagstamon.deliveries import DeliveryError
from Nagstamon.mail import GraphMail, MailSender, parse_recipients, SmtpMail
from Nagstamon.slack import parse_channels, SlackSender


def event(number=1, **others):
    return {'id': f'e{number}', 'payload': {'event': 'opened', 'monitor': 'm', 'host': f'web{number}',
                                            'service': 'HTTP', 'status': 'CRITICAL', 'priority': 'P1',
                                            'time': '2026-12-20T10:00:00.000+00:00', 'text': 'down token=abc123',
                                            **others}}


class Slack:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, method, body, token):
        self.asked.append((method, body, token))
        return self.answers.pop(0)


def test_channels_are_only_ids():
    assert parse_channels('C012AB3CD, #general, G1234567,  ') == ['C012AB3CD', 'G1234567']


def test_slack_posts_and_extends_its_message():
    slack = Slack((200, {'ok': True, 'channel': 'C1', 'ts': '1.1'}, {}), (200, {'ok': True}, {}))
    sender = SlackSender('xoxb-TOKEN', post=slack)
    first = sender.send('C1', [event(1)], None)
    assert first['ts'] == '1.1' and slack.asked[0][0] == 'chat.postMessage'
    assert 'abc123' not in slack.asked[0][1]['text'] and 'CRITICAL web1 / HTTP' in slack.asked[0][1]['text']
    second = sender.send('C1', [event(2)], first)
    method, body, token = slack.asked[1]
    assert method == 'chat.update' and body['ts'] == '1.1' and 'web1' in body['text'] and 'web2' in body['text']
    assert second['ts'] == '1.1' and token == 'xoxb-TOKEN'


def test_slack_errors():
    with pytest.raises(DeliveryError) as error:
        SlackSender('t', post=Slack((429, {'ok': False, 'error': 'ratelimited'}, {'Retry-After': '30'}))).send(
            'C1', [event()], None)
    assert not error.value.permanent and error.value.retry_after == 30
    with pytest.raises(DeliveryError) as error:
        SlackSender('t', post=Slack((200, {'ok': False, 'error': 'not_in_channel'}, {}))).send('C1', [event()], None)
    assert error.value.permanent and 'invite the app' in str(error.value)
    # the message to extend was deleted: a new one
    slack = Slack((200, {'ok': False, 'error': 'message_not_found'}, {}), (200, {'ok': True, 'ts': '2.2'}, {}))
    assert SlackSender('t', post=slack).send('C1', [event()], {'ts': '1.1', 'text': 'old'})['ts'] == '2.2'


def test_recipients_are_checked():
    assert parse_recipients('a@example.com; bad, b@example.org ,a@example.com') == ['a@example.com', 'b@example.org']


class FakeSmtp:
    sent = []

    def __init__(self, host, port, timeout, context=None):
        self.host, self.port, self.tls = host, port, False

    def starttls(self, context=None):
        self.tls = True

    def login(self, user, password):
        if password != 'PASS':
            raise smtplib.SMTPAuthenticationError(535, b'no')

    def send_message(self, message):
        assert self.tls
        FakeSmtp.sent.append(message)

    def quit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *arguments):
        pass


def test_smtp_needs_tls_and_tells_a_refused_login(monkeypatch):
    monkeypatch.setattr(smtplib, 'SMTP', FakeSmtp)
    transport = SmtpMail('smtp.example.com', 587, 'starttls', 'nagstamon@example.com', 'user', 'PASS')
    MailSender(transport, ['a@example.com']).send('mail', [event(1), event(2)], None)
    message = FakeSmtp.sent[-1]
    assert message['To'] == 'a@example.com' and 'CRITICAL' in message['Subject'] and '2 changes' in message['Subject']
    assert 'abc123' not in message.get_content() and 'web2' in message.get_content()
    with pytest.raises(DeliveryError) as error:
        MailSender(SmtpMail('smtp.example.com', 587, 'starttls', 'n@example.com', 'user', 'WRONG'),
                   ['a@example.com']).send('mail', [event()], None)
    assert error.value.permanent and 'WRONG' not in str(error.value)
    with pytest.raises(ValueError):
        SmtpMail('smtp.example.com', 25, 'none', 'n@example.com', 'user', 'PASS')


def test_graph_gets_a_token_and_sends():
    asked = []

    def post(url, headers, data):
        asked.append((url, headers, data))
        if 'oauth2' in url:
            return 200, {'access_token': 'AT', 'expires_in': 3600}
        return 202, {}
    transport = GraphMail('tenant1', 'client1', 'SECRET', 'nagstamon@example.com', post=post)
    MailSender(transport, ['a@example.com']).send('mail', [event()], None)
    assert asked[0][0] == 'https://login.microsoftonline.com/tenant1/oauth2/v2.0/token'
    assert asked[0][2]['scope'] == 'https://graph.microsoft.com/.default'
    url, headers, data = asked[1]
    assert url == 'https://graph.microsoft.com/v1.0/users/nagstamon%40example.com/sendMail'
    assert headers['Authorization'] == 'Bearer AT'
    message = json.loads(data)['message']
    assert message['toRecipients'] == [{'emailAddress': {'address': 'a@example.com'}}]
    # the token is used again until it ends
    MailSender(transport, ['a@example.com']).send('mail', [event()], None)
    assert sum('oauth2' in url for url, *_ in asked) == 1


def test_every_channel_gets_the_change_once(tmp_path):
    from tests.test_deliveries import Item, make, settings
    from Nagstamon.notifier import observe
    queue = make(tmp_path)
    queue.senders.clear()
    conf = settings(tmp_path, webhook_enabled=False, teams_enabled=False, teams_url='', slack_enabled=True,
                    slack_token='xoxb-T', slack_channels='C0000001, C0000002', mail_enabled=True, mail_method='smtp',
                    mail_from='n@example.com', mail_recipients='a@example.com', mail_smtp_host='smtp.example.com')
    for change in ((), (Item('h', 'disk', 'CRITICAL'),)):
        queue.clock_.now += 10
        observe('m', dict(enumerate(change)), conf, queue)
    queue.persist()
    rows = queue.latest(1000)
    assert sorted((row['channel'], row['target']) for row in rows) == [
        ('mail', 'mail'), ('slack', 'C0000001'), ('slack', 'C0000002')]
    assert all('xoxb' not in str(row) for row in rows)
