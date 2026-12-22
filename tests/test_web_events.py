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
DashManage in real time: what changed, coming back after a gap, and what the page keeps for the next time
"""

import http.client
import json
from pathlib import Path
import random
import re
import socket
import threading
import time

import pytest

from Nagstamon import web_events, web_pages, web_view
from Nagstamon.web_events import StatusLog
from Nagstamon.web_panel import WebPanel
from test_web_panel import ask, Clock, sign_in


def alert(host, **values):
    return {'monitor': 'm', 'host': host, 'service': 'disk', 'status': 'WARNING', 'seconds': 60, 'remaining': 100, 'sla': '1m',
            'filters': [], **values}


class Source:
    """
    what the window would tell
    """
    def __init__(self, *hosts):
        self.alerts, self.monitors, self.reads, self.error = [alert(host) for host in hosts], ['up'], 0, None

    def __call__(self):
        self.reads += 1
        if self.error:
            raise self.error
        return {'generated': self.reads, 'monitors': list(self.monitors), 'alerts': [dict(entry) for entry in self.alerts]}


def apply(status, events):
    """
    the same the page does, see patch() in web/src/stream.ts
    """
    for event in events:
        data = dict(event['data'])
        if event['type'] == 'change':
            alerts = []
            for part in data.pop('parts'):
                alerts += status['alerts'][part[0]:part[0] + part[1]] if isinstance(part, (list, tuple)) else [part]
            assert len(alerts) == data.pop('count')
            data = {**status, **data, 'alerts': alerts}
        status = json.loads(json.dumps(data))
    return status


@pytest.fixture
def log():
    source, clock = Source('a', 'b', 'c'), Clock()
    log = StatusLog(source, clock=clock)
    log.source, log.test_clock = source, clock

    def refresh(news=True, seconds=1):
        if news:
            log.expect_news()
        clock.now += seconds
        log.update()
    log.refresh = refresh
    log.update()
    return log


def test_only_the_difference_is_sent(log):
    first = log.since('')
    assert [event['type'] for event in first] == ['snapshot']
    status = apply(None, first)
    log.source.alerts[1]['status'] = 'CRITICAL'
    log.source.alerts.insert(0, alert('new'))
    del log.source.alerts[-1]
    log.refresh()
    events = log.since(first[-1]['id'])
    assert [event['type'] for event in events] == ['change']
    # the untouched one is not sent again, nor what did not change besides the alerts
    assert events[0]['data']['parts'] == [alert('new'), [0, 1], alert('b', status='CRITICAL')]
    assert 'monitors' not in events[0]['data']
    assert apply(status, events)['alerts'] == log.source.alerts
    assert log.since(events[-1]['id']) == []


def test_nothing_gets_lost_or_doubled(log):
    """
    readers which come back at any time end with exactly what the window tells
    """
    chance = random.Random(170)
    readers = [{'id': '', 'status': None} for _ in range(4)]
    for step in range(300):
        alerts = log.source.alerts
        for _ in range(chance.randrange(3)):
            what = chance.randrange(4)
            if what == 0:
                alerts.insert(chance.randint(0, len(alerts)), alert(f'h{step}-{chance.random()}'))
            elif what == 1 and alerts:
                alerts.pop(chance.randrange(len(alerts)))
            elif what == 2 and alerts:
                chance.choice(alerts)['status'] = chance.choice(['OK', 'CRITICAL', 'WARNING'])
            else:
                chance.shuffle(alerts)
        log.source.monitors = ['up' if chance.random() < 0.9 else 'down']
        log.refresh()
        for reader in readers:
            if chance.random() < 0.3 or step == 299:
                events = log.since(reader['id'])
                reader['status'] = apply(reader['status'], events)
                if events:
                    reader['id'] = events[-1]['id']
                assert reader['status']['alerts'] == alerts and reader['status']['monitors'] == log.source.monitors


def test_unknown_and_too_old_places_get_everything(log):
    old = log.since('')[0]['id']
    for number in range(web_events.KEEP + 1):
        log.source.alerts[0]['status'] = str(number)
        log.refresh()
    for last in (old, 'x', '1', f'{old.split("-")[0]}-999999', StatusLog(Source('z')).run + '-1', 'ü-1', f'{old}-1'):
        assert [event['type'] for event in log.since(last)] == ['snapshot'], last


def test_large_changes_are_not_kept_forever(log, monkeypatch):
    monkeypatch.setattr(web_events, 'KEEP_ALERTS', 5)
    for number in range(10):
        for entry in log.source.alerts:
            entry['status'] = str(number)
        log.refresh()
    assert sum(size for _, size in log.changes) <= 5


def test_time_going_on_is_no_change_at_once(log):
    last = log.since('')[0]['id']
    log.source.alerts[0].update(seconds=61, remaining=99, sla='now')
    log.refresh()
    assert log.since(last) == []
    # but the page must not show an old time left for long
    log.refresh(seconds=web_events.TIMES_SECONDS)
    assert apply({'alerts': []}, [event for event in log.since('')])['alerts'][0]['remaining'] == 99
    assert [event['type'] for event in log.since(last)] == ['change']


def test_window_is_asked_only_if_there_may_be_news(log):
    for _ in range(5):
        log.refresh(news=False)
    assert log.source.reads == 1
    # several at once are one question
    for _ in range(5):
        log.expect_news()
    log.refresh()
    log.update()
    assert log.source.reads == 2
    # nobody told anything, it might have been forgotten
    log.refresh(news=False, seconds=web_events.LOOK_SECONDS)
    assert log.source.reads == 3


def test_news_in_a_row_are_one_question(log):
    # a monitor tells more than once that its table is filled
    for _ in range(2):
        log.expect_news()
        log.update()
        log.test_clock.now += 0.1
    assert log.source.reads == 1
    log.test_clock.now += 1
    log.update()
    log.update()
    assert log.source.reads == 2


def test_a_large_list_does_not_keep_the_window_busy(log):
    read = log.get_status

    def slow():
        log.test_clock.now += 0.2
        return read()
    log.get_status = slow
    log.refresh()
    before = log.source.reads
    # news all the time
    for _ in range(100):
        log.refresh(seconds=0.5)
    assert 0 < (log.source.reads - before) * 0.2 / 50 <= 0.05
    # a very slow one is still told as soon as the page which asks gets it
    log.cost, before = 60, log.source.reads
    log.refresh(seconds=web_events.MAX_SECONDS)
    assert log.source.reads == before + 1


def test_news_survives_a_busy_window(log):
    log.source.error = TimeoutError()
    with pytest.raises(TimeoutError):
        log.refresh()
    log.source.error = None
    log.source.alerts.clear()
    log.refresh(news=False)
    assert apply(None, log.since(''))['alerts'] == []


# --- over the net

class Reader:
    def __init__(self, panel, token, last='', **headers):
        self.socket = socket.create_connection(('127.0.0.1', panel.port), timeout=5)
        lines = {'Host': f'127.0.0.1:{panel.port}', 'Cookie': f'{panel.cookie}={token}', 'X-DashManage': '1', **headers}
        self.socket.sendall(f'GET /api/stream?last={last} HTTP/1.1\r\n'.encode() +
                            ''.join(f'{name}: {value}\r\n' for name, value in lines.items()).encode() + b'\r\n')
        self.file = self.socket.makefile('rb')
        self.status = int(self.file.readline().split()[1])
        self.headers = {}
        while line := self.file.readline().strip():
            name, _, value = line.decode().partition(': ')
            self.headers[name] = value

    def next(self, kind=None):
        """
        the next event, or the next one of this kind; None at the end
        """
        event = {}
        while line := self.file.readline():
            if line.strip():
                name, _, value = line.decode().strip().partition(': ')
                event[name] = value
            elif kind in (None, event.get('event')):
                return {'id': event.get('id'), 'type': event['event'], 'data': json.loads(event['data'])}
            else:
                event = {}
        return None

    def close(self):
        self.file.close()
        self.socket.close()


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(web_events, 'MIN_SECONDS', 0.05)
    monkeypatch.setattr(web_events, 'ALIVE_SECONDS', 0.3)
    source = Source('a', 'b')
    panel = WebPanel(source, lambda monitor, period: {}).start()
    panel.source, panel.token = source, sign_in(panel)[1]
    yield panel
    panel.stop()


def wait_for(condition):
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, 'nothing happened'
        time.sleep(0.02)


def test_stream_tells_changes_and_goes_on_after_a_gap(live):
    reader = Reader(live, live.token)
    assert reader.status == 200 and reader.headers['Content-Type'].startswith('text/event-stream')
    assert reader.headers['Cache-Control'] == 'no-store' and "default-src 'none'" in reader.headers['Content-Security-Policy']
    first = reader.next()
    assert first['type'] == 'snapshot' and [entry['host'] for entry in first['data']['alerts']] == ['a', 'b']
    # a sign of life without any change, with the time of the last look
    assert reader.next('alive')['data']['generated'] >= 1
    live.source.alerts[0]['status'] = 'CRITICAL'
    live.log.expect_news()
    change = reader.next('change')
    reader.close()
    live.source.alerts.append(alert('c'))
    live.log.expect_news()
    reader = Reader(live, live.token, change['id'])
    after = reader.next('change')
    status = apply(None, [first, change, after])
    assert [(entry['host'], entry['status']) for entry in status['alerts']] == [('a', 'CRITICAL'), ('b', 'WARNING'), ('c', 'WARNING')]
    reader.close()


def test_stream_is_protected_like_everything_else(live):
    assert ask(live, '/api/stream')[0].status == 401
    for headers in ({'Sec_Fetch_Site': 'cross-site'}, {'Origin': 'https://evil.example'}, {'Host': 'evil.example'}):
        assert ask(live, '/api/stream', token=live.token, **headers)[0].status == 403
    # EventSource of a browser can not send it, on purpose
    reader = Reader(live, live.token, **{'X-DashManage': '1', 'Sec-Fetch-Site': 'same-site'})
    assert reader.status == 403
    reader.close()


def test_stream_takes_no_address_of_a_page(live):
    # the former page asks there what happened to an alert in the history
    live.get_page = lambda path, query: {'path': path, **query}
    for path in re.findall(r"path == '(/api/[\w/]+)'", Path(web_pages.__file__).read_text(encoding='utf-8')):
        connection = http.client.HTTPConnection('127.0.0.1', live.port, timeout=2)
        connection.request('GET', f'{path}?id=7', headers={'X-DashManage': '1', 'Cookie': f'{live.cookie}={live.token}'})
        response = connection.getresponse()
        # a stream never ends, so its kind is looked at first
        assert response.getheader('Content-Type').startswith('application/json'), path
        assert json.loads(response.read()) == {'path': path, 'id': '7'}
        connection.close()


def test_busy_window_is_told_and_the_stream_goes_on(live):
    reader = Reader(live, live.token)
    reader.next()
    live.source.error = TimeoutError()
    live.log.expect_news()
    assert reader.next('busy')['data'] == {'error': 'Nagstamon is busy'}
    live.source.error = OSError('C:/secret/path')
    live.log.expect_news()
    while (told := reader.next('busy')['data']['error']) == 'Nagstamon is busy':
        pass
    assert 'secret' not in told
    live.source.error = None
    live.source.alerts.clear()
    live.log.expect_news()
    assert reader.next('change')['data']['count'] == 0
    reader.close()


def test_number_of_streams_is_limited_and_free_again(live):
    readers = [Reader(live, live.token) for _ in range(web_events.MAX_STREAMS)]
    assert {reader.status for reader in readers} == {200}
    refused = Reader(live, live.token)
    assert refused.status == 503
    refused.close()
    # everything else still works meanwhile
    assert ask(live, '/api/status', token=live.token)[0].status == 200
    for reader in readers:
        reader.close()
    wait_for(lambda: live.log.streams.open == 0)


def test_stream_ends_with_its_session_and_with_nagstamon(live):
    reader = Reader(live, live.token)
    reader.next()
    live.sessions.clear()
    assert reader.next('never') is None
    other = Reader(live, sign_in(live)[1])
    other.next()
    live.stop()
    assert other.next('never') is None


def test_slow_reader_does_not_stop_the_others(live, monkeypatch):
    monkeypatch.setattr(web_events, 'SEND_SECONDS', 0.5)
    live.source.alerts = [alert(f'h{number}', info='x' * 1000) for number in range(20000)]
    # never reads the 20 MB
    slow = socket.create_connection(('127.0.0.1', live.port))
    slow.sendall(f'GET /api/stream HTTP/1.1\r\nHost: 127.0.0.1:{live.port}\r\nCookie: {live.cookie}={live.token}\r\nX-DashManage: 1\r\n\r\n'.encode())
    wait_for(lambda: live.log.streams.open == 1)
    reader = Reader(live, live.token)
    assert reader.next()['type'] == 'snapshot'
    reader.close()
    wait_for(lambda: live.log.streams.open == 0)
    slow.close()


# --- what the page keeps

class Conf:
    dashmanage_view = ''
    saved = 0

    def save_config(self):
        self.saved += 1


def test_view_is_kept_and_reset():
    conf = Conf()
    assert web_view.read(conf) == {}
    view = {'theme': 'light', 'density': 'compact', 'reduced': True, 'columns': ['status', 'host', 'sla'], 'sorting': {'column': 'host', 'down': True}, 'group': 'monitor'}
    assert web_view.change(conf, view) == view and web_view.read(conf) == view and conf.saved == 1
    # nothing new is nothing to write
    web_view.change(conf, view)
    assert conf.saved == 1
    assert web_view.change(conf, {}) == {} and conf.dashmanage_view == '' and conf.saved == 2


@pytest.mark.parametrize('bad', [
    None, [], {'theme': 'pink'}, {'theme': []}, {'words': 'srv-db'}, {'monitor': 'm'}, {'token': 'x'}, {'columns': ['status', 'nothing']},
    {'columns': ['host']}, {'columns': ['status', 'host', 'host']}, {'columns': 'status'}, {'columns': [[]]}, {'reduced': 1}, {'sorting': {'column': 'x', 'down': False}},
    {'sorting': {'column': 'host'}}, {'sorting': 'host'}, {'group': 'x'}])
def test_only_the_look_is_kept(bad):
    conf = Conf()
    with pytest.raises(ValueError):
        web_view.change(conf, bad)
    assert conf.dashmanage_view == '' and not conf.saved


def test_broken_or_newer_view_does_not_harm():
    conf = Conf()
    for text in ('{', '[]', 'null', '[' * 60000):
        conf.dashmanage_view = text
        assert web_view.read(conf) == {}
    # what is not known here is left out, the rest is used
    conf.dashmanage_view = json.dumps({'theme': 'light', 'group': 'x', 'new': 1})
    assert web_view.read(conf) == {'theme': 'light'}


def test_view_fits_to_the_page():
    source = Path(__file__).parent.parent / 'web' / 'src'
    table, model, app = ((source / name).read_text(encoding='utf-8') for name in ('components/alert-table.tsx', 'model.ts', 'app.tsx'))
    columns = re.search(r'COLUMNS: Record<string, Column> = {(.*?)\n}', table, re.S)[1]
    assert tuple(re.findall(r'^  (\w+): {', columns, re.M)) == web_view.COLUMNS
    assert re.findall(r"'?(\w*)'?: '", re.search(r'GROUPS = {(.*?)}', model)[1]) == list(web_view.CHOICES['group'])
    for name, values in (('THEMES', 'theme'), ('DENSITIES', 'density')):
        assert re.findall(r'(\w+): ', re.search(rf'{name} = {{(.*?)}}', app)[1]) == list(web_view.CHOICES[values])
