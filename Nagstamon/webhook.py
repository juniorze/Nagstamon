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
Changes of alerts as HTTP POST for another program, see the user guide for the format

It only tells something. Whatever the other side answers is never taken as a command.

No GUI imports here: this module must stay importable without Qt.
"""

from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import time
from urllib.parse import urlsplit
from urllib.request import getproxies
import uuid

import requests

from Nagstamon.deliveries import DeliveryError
from Nagstamon.http_session import retry_after_seconds

SCHEMA = 1
TIMEOUT = 10
# events of one message
MAX_EVENTS = 50
# answers which may be different next time
TEMPORARY = (408, 425, 429)


def is_local(host):
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def find_problem(url):
    """
    why the address can not be used, empty if it can
    """
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - reading it raises ValueError when the port is not valid
    except ValueError:
        return 'The address of the webhook is not valid.'
    if parts.scheme not in ('http', 'https') or not parts.hostname or any(char.isspace() for char in url):
        return 'The address of the webhook has to look like https://server/path.'
    if '@' in parts.netloc:
        return 'The address of the webhook must not contain a user name or password.'
    if parts.scheme == 'http' and not is_local(parts.hostname):
        return 'The webhook needs https, only programs on this computer may be reached by http.'
    return ''


class WebhookSender:
    edits, single = False, True

    def __init__(self, url, secret, timeout=TIMEOUT):
        self.url, self.secret, self.timeout = url, secret, timeout
        # the address may contain a key, so it is never stored or shown
        self.target = get_target(url)

    @staticmethod
    def fit(entries, previous):
        return min(len(entries), MAX_EVENTS)

    def send(self, target, entries, previous):
        identifier = hashlib.sha256('\n'.join(entry['id'] for entry in entries).encode()).hexdigest()[:32]
        timestamp = str(int(time.time()))
        body = json.dumps({'schema': SCHEMA, 'id': identifier, 'events': [entry['payload'] for entry in entries]},
                          ensure_ascii=False).encode('utf-8', 'replace')
        headers = {'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'Nagstamon',
                   'X-Nagstamon-Id': identifier, 'X-Nagstamon-Timestamp': timestamp}
        if self.secret:
            signature = hmac.new(self.secret.encode('utf-8'), timestamp.encode() + b'.' + body, hashlib.sha256)
            headers['X-Nagstamon-Signature'] = f'sha256={signature.hexdigest()}'
        try:
            with requests.Session() as session:
                # neither passwords out of .netrc nor other certificates than those of the system
                session.trust_env = False
                if not is_local(urlsplit(self.url).hostname):
                    session.proxies = getproxies()
                with session.post(self.url, data=body, headers=headers, timeout=self.timeout, allow_redirects=False,
                                  stream=True) as response:
                    # nobody reads what it answers
                    status, wait = response.status_code, response.headers.get('Retry-After', '')
        except requests.exceptions.SSLError:
            raise DeliveryError('The certificate could not be validated') from None
        except requests.exceptions.Timeout:
            raise DeliveryError('No answer in time') from None
        except (requests.exceptions.RequestException, OSError, ValueError) as error:
            # the text of the error contains the address
            raise DeliveryError(f'Not reachable: {type(error).__name__}') from None
        if 200 <= status < 300:
            return None
        raise DeliveryError(f'Redirected with HTTP {status}, which is not followed' if 300 <= status < 400
                            else f'HTTP {status}', permanent=status < 500 and status not in TEMPORARY,
                            retry_after=retry_after_seconds(wait))


def get_target(url):
    return f'{urlsplit(url).hostname} {hashlib.sha256(url.encode("utf-8", "replace")).hexdigest()[:8]}'


def send_test(url, secret):
    """
    test message from the settings dialog - returns an error text or None
    """
    problem = find_problem(url)
    if problem:
        return problem
    identifier = uuid.uuid4().hex
    event = {'schema': SCHEMA, 'id': identifier, 'event': 'test',
             'time': datetime.now(timezone.utc).isoformat(timespec='milliseconds')}
    try:
        WebhookSender(url, secret).send('', [{'id': identifier, 'payload': event}], None)
    except DeliveryError as error:
        return str(error)
    return None
