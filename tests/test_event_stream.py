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
B-154 numbered events of what changed: snapshot first, resume after the last event, no silent gap, limits
"""

from Nagstamon.event_stream import EventLog, format_event, Streams


def problem(host, status='CRITICAL', **more):
    return {'server': 'nag', 'host': host, 'service': 'svc', 'status': status, 'status_information': 'x',
            'acknowledged': False, 'scheduled_downtime': False, 'duration': '1m', 'last_check': 'now', **more}


def status(*problems, servers=None):
    return {'generated_at': 't', 'servers': servers or [{'name': 'nag', 'state': 'OK'}], 'problems': list(problems)}


def test_changes_become_numbered_events():
    log = EventLog()
    log.observe(status(problem('a')))
    assert [event['type'] for event in log.events] == ['problem.new']
    # only the time went on: nothing to tell
    log.observe(status(problem('a', duration='2m', last_check='later')))
    assert len(log.events) == 1
    log.observe(status(problem('a', acknowledged=True), problem('b')))
    log.observe(status(problem('b'), servers=[{'name': 'nag', 'state': 'STALE'}]))
    assert [(event['id'], event['type']) for event in log.events] == [
        (1, 'problem.new'), (2, 'problem.changed'), (3, 'problem.new'), (4, 'problem.gone'), (5, 'source.changed')]


def test_resume_or_snapshot():
    log = EventLog(keep=3)
    for number in range(5):
        log.observe(status(problem(f'h{number}')))
    assert [event['id'] for event in log.since(6)] == [7, 8, 9]
    assert log.since(9) == []
    # already thrown away, or never given out: a new snapshot instead of a silent gap
    assert log.since(2) is None and log.since(99) is None and log.since(None) is None


def test_first_snapshot_carries_the_last_number():
    log = EventLog()
    log.observe(status(problem('a')))
    event = log.make_snapshot(status(problem('a')))
    assert event['type'] == 'snapshot' and event['id'] == 1 and event['data']['problems'][0]['host'] == 'a'


def test_wire_format():
    text = format_event({'id': 3, 'type': 'problem.new', 'data': {'host': 'a'}})
    assert text == 'id: 3\nevent: problem.new\ndata: {"host": "a"}\n\n'
    assert format_event(None) == ': heartbeat\n\n'


def test_limit_of_streams():
    streams = Streams(limit=2)
    assert streams.enter() and streams.enter() and not streams.enter()
    streams.leave()
    assert streams.enter()
