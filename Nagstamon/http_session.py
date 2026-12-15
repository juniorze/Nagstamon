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
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA

"""
limits valid for every connection to a monitor: time, size and redirects
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import threading
import time
from urllib.parse import urlsplit

import requests
import requests.adapters
import urllib3

# seconds without any sign of the monitor
TIMEOUT = 30
# seconds for a whole answer, however slowly it arrives
MAX_SECONDS = 120
# size of an answer after decompression
MAX_BYTES = 64 * 1024 * 1024
CHUNK_BYTES = 64 * 1024
# longest time a monitor can ask to be left alone
MAX_RETRY_AFTER = 900
# logging in with these may lead via other servers
SINGLE_SIGN_ON = ('web', 'ecp', 'kerberos')

# set while the current thread gets the status, so commands are never affected
_poll = threading.local()


class MonitorError(requests.exceptions.RequestException):
    """
    the message is made to be shown to the user
    """


class ResponseTooLarge(MonitorError):
    pass


class ResponseTooSlow(MonitorError, requests.exceptions.Timeout):
    pass


class RedirectRefused(MonitorError):
    pass


class RetryLater(MonitorError):
    pass


class PollStopped(MonitorError):
    pass


@contextmanager
def polling(stopped=None):
    """
    requests of the current thread belong to a poll, which ends as soon as stopped() is true
    """
    _poll.active, _poll.stopped = True, stopped
    try:
        yield
    finally:
        _poll.active, _poll.stopped = False, None


def check_stopped():
    stopped = getattr(_poll, 'stopped', None)
    if stopped and stopped():
        raise PollStopped('The monitor is not asked any longer')


def retry_after_seconds(value):
    """
    value of the header Retry-After is either a number of seconds or a date
    """
    value = value.strip()
    if value.isascii() and value.isdigit():
        # a longer number would not be accepted by int()
        return min(int(value[:20]), MAX_RETRY_AFTER)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        seconds = (date - datetime.now(timezone.utc)).total_seconds()
    except (TypeError, ValueError, OverflowError):
        return 0
    return min(max(seconds, 0), MAX_RETRY_AFTER)


def read_limited(response):
    """
    read the whole body like requests does, but neither endlessly nor without limit
    """
    end = time.monotonic() + MAX_SECONDS
    raw = response.raw
    # read1() gives back what is there, older versions of urllib3 wait until the chunk is full
    if hasattr(raw, 'read1'):
        chunks = iter(lambda: raw.read1(CHUNK_BYTES, decode_content=True), b'')
    else:
        chunks = raw.stream(CHUNK_BYTES, decode_content=True)
    body = bytearray()
    try:
        for chunk in chunks:
            body += chunk
            if len(body) > MAX_BYTES:
                raise ResponseTooLarge(f'The answer of the monitor is too large, the limit is '
                                       f'{MAX_BYTES // 1024 // 1024} MB', response=response)
            if time.monotonic() > end:
                raise ResponseTooSlow(f'Timeout, the answer of the monitor took more than {MAX_SECONDS} seconds',
                                      response=response)
            check_stopped()
    except urllib3.exceptions.ReadTimeoutError as error:
        raise requests.exceptions.ReadTimeout(error, response=response) from error
    except urllib3.exceptions.DecodeError as error:
        raise requests.exceptions.ContentDecodingError(error, response=response) from error
    except urllib3.exceptions.HTTPError as error:
        raise requests.exceptions.ConnectionError(error, response=response) from error
    return bytes(body)


class LimitedAdapter(requests.adapters.HTTPAdapter):
    """
    every single request goes through here, also those caused by redirects and logins
    """
    def __init__(self, monitor=None):
        self.monitor = monitor
        super().__init__()

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        check_stopped()
        if self.monitor and getattr(_poll, 'active', False):
            self.monitor.check_retry_after()
        response = super().send(request, stream=True, timeout=timeout or TIMEOUT, verify=verify, cert=cert,
                                proxies=proxies)
        try:
            # this is where requests keeps a body which has been read
            response._content = read_limited(response)
            response._content_consumed = True
        except BaseException:
            response.close()
            raise
        if self.monitor and response.status_code in (429, 503):
            self.monitor.set_retry_after(retry_after_seconds(response.headers.get('Retry-After', '')))
        return response


class MonitorSession(requests.Session):
    """
    monitor is the server this session belongs to
    any_host allows redirects to other servers, only for requests without credentials
    """
    def __init__(self, monitor=None, any_host=False):
        super().__init__()
        self.monitor, self.any_host = monitor, any_host
        self.mount('https://', LimitedAdapter(monitor))
        self.mount('http://', LimitedAdapter(monitor))

    def rebuild_auth(self, prepared_request, response):
        """
        called by requests for every redirect before it is followed
        """
        old, new = urlsplit(response.request.url), urlsplit(prepared_request.url)
        if old.scheme == 'https' and new.scheme != 'https':
            raise RedirectRefused(f'The monitor redirects to an unencrypted connection: {new.hostname}',
                                  response=response)
        if old.hostname != new.hostname and not self.any_host:
            single_sign_on = getattr(self.monitor, 'authentication', '') in SINGLE_SIGN_ON
            # the body might contain the password or a command
            if not single_sign_on or prepared_request.body:
                raise RedirectRefused(f'The monitor redirects to another server: {new.hostname} - '
                                      f'if this is correct use its address in the monitor settings',
                                      response=response)
        super().rebuild_auth(prepared_request, response)
