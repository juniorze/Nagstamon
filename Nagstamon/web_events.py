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
What changed for the page in the browser, told at once instead of asking for everything in a loop

- a new stream gets everything first, then only what is different
- a stream which comes back gets what it missed, or everything again when that is gone: never a silent gap
- the window is only asked when there may be news, and once for all streams
- times go on with every check of a monitor, they are told together now and then
- a limited number of streams; a reader which does not read is dropped by its own thread

Not event_stream.py: that one is for programs, by alert, and does not know the order, stages or SLA the page shows.
No GUI imports here, web_panel.py lets the page in.
"""

from collections import deque
import json
import secrets
import threading
import time

from Nagstamon.event_stream import Streams

# a browser has 6 connections for a page, some must stay free for everything else
MAX_STREAMS = 4
# seconds: between two looks, until a look without any news, between signs of life, and until a slow reader is dropped
MIN_SECONDS, LOOK_SECONDS, ALIVE_SECONDS, SEND_SECONDS = 1, 10, 10, 10
# reading many alerts takes the window some time, it needs most of it for itself; but nobody waits longer than with
# the page which asks every 5 seconds
MAX_SHARE, MAX_SECONDS = 0.05, 5
# seconds: how old a time without any other change may get
TIMES_SECONDS = 30
TIMES = {'seconds', 'remaining', 'sla', 'duration', 'last_check'}
# changes, and the alerts in all of them
KEEP, KEEP_ALERTS = 200, 20000


def get_key(alert):
    return alert['monitor'], alert['host'], alert['service']


def is_same(one, other):
    """
    nothing but the time went on
    """
    return one | {name: other[name] for name in TIMES if name in other} == other


def make_parts(before, now):
    """
    the list as new alerts and [first, number] of those which are the same as before
    """
    places = {get_key(alert): place for place, alert in enumerate(before)}
    parts = []
    for alert in now:
        place = places.get(get_key(alert))
        if place is None or before[place] != alert:
            parts.append(alert)
        elif parts and isinstance(parts[-1], list) and sum(parts[-1]) == place:
            parts[-1][1] += 1
        else:
            parts.append([place, 1])
    return parts


def format_event(event):
    number = f'id: {event["id"]}\n' if event.get('id') else ''
    data = json.dumps(event['data'], ensure_ascii=False, default=str)
    return f'{number}event: {event["type"]}\ndata: {data}\n\n'.encode('utf-8', 'replace')


class StatusLog:
    def __init__(self, get_status, clock=time.monotonic):
        self.get_status, self.clock = get_status, clock
        # numbers of another start of Nagstamon mean nothing here
        self.run, self.number = secrets.token_hex(8), 0
        self.lock = threading.Lock()
        self.streams = Streams(MAX_STREAMS)
        self.news = threading.Event()
        self.status = None
        # (change, number of alerts in it), the oldest first
        self.changes = deque()
        self.looked_at = self.times_at = self.news_at = self.cost = 0
        self.error, self.failed_at = None, 0

    def expect_news(self):
        if not self.news.is_set():
            self.news_at = self.clock()
        self.news.set()

    def update(self):
        """
        look at the window if there may be news, raises what the window raises
        """
        with self.lock:
            now = self.clock()
            # the others which waited meanwhile do not have to wait for the same again
            if self.error and now - self.failed_at < MIN_SECONDS:
                raise self.error
            if self.status and not self.error:
                if self.news.is_set():
                    # news come in pairs, so the first one waits for the other
                    due = max(self.looked_at + max(MIN_SECONDS, min(self.cost / MAX_SHARE, MAX_SECONDS)), self.news_at + MIN_SECONDS / 2)
                else:
                    due = self.looked_at + LOOK_SECONDS
                if now < due:
                    return
            # before looking: what comes while looking needs another look
            self.news.clear()
            try:
                status = self.get_status()
            except Exception as error:
                self.error, self.failed_at = error, self.clock()
                raise
            self.error, self.looked_at, self.cost = None, now, self.clock() - now
            self.compare(status, now)

    def compare(self, status, now):
        if self.status is None:
            self.status, self.times_at = status, now
            return
        before = self.status
        if now - self.times_at >= TIMES_SECONDS:
            self.times_at = now
        else:
            old = {get_key(alert): alert for alert in before['alerts']}
            alerts = [(old.get(get_key(alert)), alert) for alert in status['alerts']]
            status = {**status, 'alerts': [known if known and is_same(known, alert) else alert for known, alert in alerts]}
        self.status = status
        more = {name: value for name, value in status.items() if name not in ('generated', 'alerts') and before.get(name) != value}
        if not more and status['alerts'] == before['alerts']:
            return
        parts = make_parts(before['alerts'], status['alerts'])
        self.number += 1
        self.changes.append(({'id': f'{self.run}-{self.number}', 'type': 'change',
                              'data': {**more, 'generated': status['generated'], 'count': len(status['alerts']), 'parts': parts}},
                             sum(isinstance(part, dict) for part in parts)))
        while len(self.changes) > KEEP or sum(size for _, size in self.changes) > KEEP_ALERTS:
            self.changes.popleft()

    def since(self, last):
        """
        events after this id, everything if they can not all be given
        """
        run, _, number = last.partition('-')
        with self.lock:
            if run == self.run and len(number) < 16 and number.isdecimal():
                missed = self.number - int(number)
                if 0 <= missed <= len(self.changes):
                    return [event for event, _ in list(self.changes)[len(self.changes) - missed:]]
            return [{'id': f'{self.run}-{self.number}', 'type': 'snapshot', 'data': self.status}]

    def tell(self, last, send, is_wanted, wait):
        """
        send(event) until is_wanted() says no or the reader is gone, wait(seconds) is the pause in between
        """
        told, quiet = '', self.clock()
        while is_wanted():
            try:
                self.update()
            except Exception as error:
                # the reason may tell paths, the page only gets to know that there is one
                text = 'Nagstamon is busy' if isinstance(error, TimeoutError) else 'not available now'
                if text != told or self.clock() - quiet >= ALIVE_SECONDS:
                    send({'type': 'busy', 'data': {'error': text}})
                    told, quiet = text, self.clock()
            else:
                events = self.since(last)
                for event in events:
                    send(event)
                    last = event['id']
                if not events and (told or self.clock() - quiet >= ALIVE_SECONDS):
                    send({'type': 'alive', 'data': {'generated': self.status['generated']}})
                    events = [None]
                if events:
                    told, quiet = '', self.clock()
            wait(MIN_SECONDS / 2)
