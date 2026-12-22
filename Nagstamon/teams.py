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
Changes of alerts as Adaptive Cards in a channel of Microsoft Teams

The address is the one of a flow of Workflows with the trigger "When a Teams webhook request is received" - the
connectors of Office 365 were retired by Microsoft in 2026. The address contains its key, so it is kept like a password
and never shown or logged. Teams answers throttling sometimes only in the text, so the text is read too.

It only tells something, nothing Teams answers is taken as a command.

No GUI imports here: this module must stay importable without Qt.
"""

import hashlib
import json
from urllib.parse import urlsplit
from urllib.request import getproxies

import requests

from Nagstamon.deliveries import DeliveryError
from Nagstamon.http_session import retry_after_seconds
from Nagstamon.log_sanitizer import sanitize

TIMEOUT = 15
# Teams refuses bigger messages
MAX_BYTES = 27 * 1024
MAX_EVENTS = 20
MAX_TEXT = 500
RETIRED = ('webhook.office.com', 'outlook.office.com')
COLORS = {'CRITICAL': 'Attention', 'DOWN': 'Attention', 'UNREACHABLE': 'Attention', 'DISASTER': 'Attention',
          'HIGH': 'Attention', 'WARNING': 'Warning', 'AVERAGE': 'Warning', 'OK': 'Good', 'UP': 'Good'}


def find_problem(url):
    """
    why the address can not be used, empty if it can
    """
    try:
        parts = urlsplit(str(url))
        parts.port  # noqa: B018 - reading it raises ValueError when the port is not valid
    except ValueError:
        return 'The address of the flow is not valid.'
    if parts.scheme != 'https' or not parts.hostname or any(char.isspace() for char in str(url)):
        return 'The address of the flow has to start with https://'
    if any(parts.hostname == host or parts.hostname.endswith('.' + host) for host in RETIRED):
        return ('This is a connector of Office 365, which Microsoft retired. Create a flow with Workflows in Teams '
                'and use its address.')
    return ''


def get_target(url):
    return f'{urlsplit(url).hostname} {hashlib.sha256(str(url).encode("utf-8", "replace")).hexdigest()[:8]}'


def make_card(events, links):
    """
    one card with a line for every change, a button for every monitor which has an address
    """
    body = [{'type': 'TextBlock', 'text': 'Nagstamon', 'weight': 'Bolder', 'size': 'Medium'}]
    for event in events:
        target = event['host'] + (f' / {event["service"]}' if event.get('service') else '')
        body.append({'type': 'TextBlock', 'wrap': True, 'weight': 'Bolder',
                     'color': COLORS.get(str(event.get('status', '')).upper(), 'Default'),
                     'text': f'{event.get("status", "")} {target}'})
        details = ' · '.join(filter(None, (event.get('event'), event.get('priority'), event.get('monitor'),
                                           event.get('time', '')[:19].replace('T', ' '))))
        body.append({'type': 'TextBlock', 'wrap': True, 'isSubtle': True, 'spacing': 'None', 'text': details})
        text = sanitize(str(event.get('text') or ''))[:MAX_TEXT]
        if text:
            body.append({'type': 'TextBlock', 'wrap': True, 'spacing': 'None', 'text': text})
    monitors = dict.fromkeys(event.get('monitor', '') for event in events)
    actions = [{'type': 'Action.OpenUrl', 'title': f'Open {monitor}', 'url': links[monitor]}
               for monitor in monitors if str(links.get(monitor, '')).startswith(('https://', 'http://'))][:5]
    content = {'$schema': 'http://adaptivecards.io/schemas/adaptive-card.json', 'type': 'AdaptiveCard',
               'version': '1.2', 'body': body}
    if actions:
        content['actions'] = actions
    return {'type': 'message', 'attachments': [{'contentType': 'application/vnd.microsoft.card.adaptive',
                                                'contentUrl': None, 'content': content}]}


def post_json(url, body):
    try:
        with requests.Session() as session:
            session.trust_env = False
            session.proxies = getproxies()
            with session.post(url, data=body, headers={'Content-Type': 'application/json; charset=utf-8',
                                                       'User-Agent': 'Nagstamon'},
                              timeout=TIMEOUT, allow_redirects=False) as response:
                return response.status_code, response.text[:2000], response.headers.get('Retry-After', '')
    except requests.exceptions.SSLError:
        raise DeliveryError('The certificate could not be validated') from None
    except requests.exceptions.Timeout:
        raise DeliveryError('No answer in time') from None
    except (requests.exceptions.RequestException, OSError, ValueError) as error:
        # the text of the error contains the address with its key
        raise DeliveryError(f'Not reachable: {type(error).__name__}') from None


class TeamsSender:
    edits, single = False, True

    def __init__(self, url, links, post=None):
        self.url, self.links, self.post = url, links, post or post_json
        self.target = get_target(url)

    def fit(self, entries, previous):
        count = min(len(entries), MAX_EVENTS)
        while count > 1 and len(self.encode(entries[:count])) > MAX_BYTES:
            count -= 1
        return count

    def encode(self, entries):
        return json.dumps(make_card([entry['payload'] for entry in entries], self.links),
                          ensure_ascii=False).encode('utf-8', 'replace')

    def send(self, target, entries, previous):
        answer = self.post(self.url, self.encode(entries))
        status, text, wait = (*answer, '')[:3]
        if '429' in str(text) and 'Teams' in str(text) or status == 429:
            raise DeliveryError('Teams asks to wait (HTTP 429)', retry_after=retry_after_seconds(wait))
        if 200 <= status < 300:
            return None
        raise DeliveryError(f'HTTP {status}', permanent=400 <= status < 500 and status not in (408, 425))


def send_test(url, links):
    problem = find_problem(url)
    if problem:
        return problem
    try:
        TeamsSender(url, links).send('', [{'id': 'test', 'payload': {
            'event': 'test', 'monitor': 'Nagstamon', 'host': 'Test message', 'service': '', 'status': 'OK',
            'text': 'Nagstamon can post into this channel.'}}], None)
    except DeliveryError as error:
        return str(error)
    return None
