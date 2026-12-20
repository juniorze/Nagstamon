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
Changes of alerts in channels of Slack, by an app with a bot token (scope chat:write)

- only channels of the allowed list, by their id; the app has to be invited into them
- a group of changes is one message, which is extended by chat.update while the group lasts, like Telegram
- 429 or "ratelimited" waits as long as Slack asks; other refusals are not repeated
- texts of alerts are masked like in the other channels

No GUI imports here.
"""

import re

import requests

from Nagstamon.deliveries import DeliveryError
from Nagstamon.http_session import retry_after_seconds
from Nagstamon.log_sanitizer import sanitize

TIMEOUT = 15
MAX_MESSAGE = 3500
CHANNEL = re.compile(r'[CG][A-Z0-9]{6,20}')
HINTS = {'not_in_channel': 'invite the app into the channel', 'channel_not_found': 'the id of the channel is wrong',
         'invalid_auth': 'the token is not valid', 'token_revoked': 'the token was revoked',
         'missing_scope': 'the app needs the scope chat:write', 'is_archived': 'the channel is archived'}


def parse_channels(text):
    return [part.strip() for part in str(text or '').split(',') if CHANNEL.fullmatch(part.strip())]


def line(payload):
    target = payload['host'] + (f' / {payload["service"]}' if payload.get('service') else '')
    text = sanitize(str(payload.get('text') or ''))[:300]
    return f'*{payload.get("status", "")} {target}* ({payload.get("event", "")}, {payload.get("priority", "")}, ' \
           f'{payload.get("monitor", "")})' + (f'\n> {text}' if text else '')


def post_api(method, body, token):
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(f'https://slack.com/api/{method}', json=body, timeout=TIMEOUT,
                                    headers={'Authorization': f'Bearer {token}',
                                             'Content-Type': 'application/json; charset=utf-8'})
            try:
                answer = response.json()
            except ValueError:
                answer = {}
            return response.status_code, answer if isinstance(answer, dict) else {}, response.headers
    except requests.exceptions.Timeout:
        raise DeliveryError('No answer in time') from None
    except (requests.exceptions.RequestException, OSError, ValueError) as error:
        raise DeliveryError(f'Not reachable: {type(error).__name__}') from None


class SlackSender:
    edits, single = True, False

    def __init__(self, token, post=None):
        self.token, self.post = token, post or post_api

    @staticmethod
    def join(entries, previous):
        return '\n'.join(([previous['text']] if previous else []) + [line(entry['payload']) for entry in entries])

    def fit(self, entries, previous):
        count = 0
        while count < len(entries) and len(self.join(entries[:count + 1], previous)) <= MAX_MESSAGE:
            count += 1
        return count if count or previous else 1

    def call(self, method, body):
        status, answer, headers = self.post(method, body, self.token)
        if status == 429 or answer.get('error') in ('ratelimited', 'rate_limited'):
            raise DeliveryError('Slack asks to wait', retry_after=retry_after_seconds(headers.get('Retry-After', '')))
        if status >= 500:
            raise DeliveryError(f'HTTP {status}')
        return answer

    def send(self, target, entries, previous):
        text = self.join(entries, previous)[:MAX_MESSAGE]
        if previous:
            answer = self.call('chat.update', {'channel': target, 'ts': previous['ts'], 'text': text})
            if answer.get('ok'):
                return {**previous, 'text': text}
            if answer.get('error') not in ('message_not_found', 'cant_update_message', 'edit_window_closed'):
                self.refuse(answer)
            text = self.join(entries, None)[:MAX_MESSAGE]
        answer = self.call('chat.postMessage', {'channel': target, 'text': text, 'unfurl_links': False})
        if not answer.get('ok'):
            self.refuse(answer)
        return {'ts': answer.get('ts'), 'text': text} if answer.get('ts') else None

    @staticmethod
    def refuse(answer):
        error = str(answer.get('error', 'refused'))[:80]
        raise DeliveryError(f'Slack: {error}' + (f' - {HINTS[error]}' if error in HINTS else ''), permanent=True)


def send_test(token, channels):
    found = parse_channels(channels)
    if not token or not found:
        return 'A bot token and at least one id of a channel are needed.'
    try:
        SlackSender(token).send(found[0], [{'id': 'test', 'payload': {
            'event': 'test', 'monitor': 'Nagstamon', 'host': 'Test message', 'status': 'OK',
            'text': 'Nagstamon can post into this channel.'}}], None)
    except DeliveryError as error:
        return str(error)
    return None
