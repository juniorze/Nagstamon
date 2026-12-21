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
What DashManage shows beside the alerts and what may be done there, without a window and without a real monitor
"""

import json
from types import SimpleNamespace

import pytest
from test_agent_api import DEFAULTS, FakeServer
from test_history import alerts

from Nagstamon import agent_api, catalog, triage, web_pages
from Nagstamon.alert_marks import get_marks
from Nagstamon.deliveries import get_deliveries
from Nagstamon.history import get_history, stop_histories
from Nagstamon.incidents import get_incidents
from Nagstamon.oncall import get_oncall
from Nagstamon.web_pages import Refused

ACK = {'action': 'acknowledge', 'server': 'nagios1', 'host': 'web02', 'service': 'HTTP', 'comment': 'ok'}


class Conf(SimpleNamespace):
    def __getattr__(self, name):
        # settings which do not matter here
        return ''


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_api, 'conf_defaults', lambda conf: DEFAULTS)
    server = FakeServer('nagios1')
    monitor = SimpleNamespace(name='nagios1', type='Nagios', enabled=True, password='very-secret',
                              monitor_url='https://someone:very-secret@nagios.example/nagios')
    conf = Conf(configdir=str(tmp_path), servers={'nagios1': monitor}, history_enabled=True,
                incidents_enabled=True, inhibit_enabled=False)
    server.source_state = 'OK'
    yield conf, {'nagios1': server}, server
    stop_histories(0)


def read(world, name):
    return web_pages.read(world[0], world[1], f'/api/page/{name}', {})


def do(world, **request):
    return web_pages.do_something(world[0], world[1], request)


def get_log(conf):
    path = f'{conf.configdir}/{agent_api.ACTIONS_LOG}'
    return [json.loads(line) for line in open(path, encoding='utf-8')]


def test_every_page_can_be_sent_even_if_nothing_is_there(world):
    for name in web_pages.PAGES:
        page = read(world, name)
        json.dumps(page, allow_nan=False)
        for table in page['tables']:
            for key in ('ids', 'details', 'buttons', 'indents'):
                assert key not in table or len(table[key]) == len(table['rows']), (name, key)
            assert all(len(row) == len(table['headers']) for row in table['rows']), name
    assert read(world, 'nothing') is None
    with pytest.raises(Refused):
        web_pages.read(world[0], world[1], '/api/history', {'monitor': 'other'})


def test_monitors_tell_neither_user_nor_password(world):
    text = json.dumps(read(world, 'monitors'))
    assert 'nagios.example' in text and 'secret' not in text and 'someone' not in text


def test_command_is_sent_and_logged(world):
    conf, servers, server = world
    assert web_pages.act(conf, servers, ACK)['ok']
    assert [name for name, _ in server.calls] == ['acknowledge'] and server.calls[0][1]['comment'] == 'ok'
    assert get_log(conf)[-1]['source'] == 'dashmanage'


def test_refused_commands_are_not_sent_but_logged(world):
    conf, servers, server = world
    for wrong in ({'host': 'nobody'}, {'server': 'other'}, {'action': 'delete'}, {'comment': 'x' * 5000}):
        with pytest.raises(Refused):
            web_pages.act(conf, servers, {**ACK, **wrong})
    # a page may be older than the monitor
    server.source_state, server.status_description = 'ERROR', 'timeout'
    with pytest.raises(Refused, match='uncertain'):
        web_pages.act(conf, servers, ACK)
    assert not server.calls and len(get_log(conf)) == 5


def test_marks_only_for_known_alerts(world):
    conf, _, server = world
    alert = ['nagios1', 'web02', 'HTTP']
    do(world, do='stage', alerts=[alert], value='waiting')
    # whoever takes over something which waits does not start again
    do(world, do='take', alerts=[alert])
    marks = get_marks(conf.configdir)
    assert marks.get_stage(*alert) == 'waiting' and marks.get_responsible(*alert)
    do(world, do='responsible', alerts=[alert], value='')
    assert not marks.get_responsible(*alert)
    for alerts in (None, [], [alert] * 201, [['nagios1', 'web02']], [['nagios1', 'gone', '']], [['x', 'web02', '']],
                   [[1, 2, 3]]):
        with pytest.raises(Refused):
            do(world, do='take', alerts=alerts)
    with pytest.raises(Refused):
        do(world, do='stage', alerts=[alert], value='nonsense')
    # nothing of this is told to the monitor
    assert not server.calls


def test_unknown_requests_are_refused(world):
    for request in ({}, {'do': 'delete'}, {'do': ['x']}, {'do': 'retry', 'id': '1 OR 1'}, {'do': 'retry', 'id': True},
                    {'do': 'resume', 'id': ['a', 'b', 'c', 'd']}, {'do': 'triage_on', 'id': 'x'},
                    {'do': 'incident_close', 'id': 'x'}):
        with pytest.raises(Refused):
            do(world, **request)


def test_incidents(world):
    conf = world[0]
    incidents = get_incidents(conf.configdir)
    alert = {'monitor': 'nagios1', 'host': 'web02', 'service': 'HTTP', 'status': 'CRITICAL', 'started': 1000.0,
             'ended': None, 'count': 1, 'acknowledged': False, 'reason': 'same system'}
    incidents.edit(lambda: incidents.incidents.append(incidents.make('web', 'Web shop', 'production', [alert], 1000.0)))
    table = read(world, 'incidents')['tables'][0]
    identifier = table['ids'][0]
    assert table['rows'][0][2] == 'Web shop' and table['rows'][0][5] == 'CRITICAL' and 'same system' in table['details'][0]
    close = next(button for button in table['buttons'][0] if button['do'] == 'incident_close')
    assert 'still open in the monitor' in close['confirm']
    do(world, do='incident_stage', id=identifier, value='waiting')
    do(world, do='incident_working', id=identifier, value='yes')
    assert incidents.get(identifier)['stage'] == 'waiting' and incidents.get(identifier)['working'] is True
    do(world, do='incident_close', id=identifier)
    assert incidents.get(identifier)['state'] == 'closed'
    assert any(button['do'] == 'incident_open' for button in read(world, 'incidents')['tables'][0]['buttons'][0])
    conf.incidents_enabled = False
    assert not read(world, 'incidents')['tables'] and 'switched off' in read(world, 'incidents')['note']
    with pytest.raises(Refused):
        do(world, do='incident_open', id=identifier)


def test_triage_rule_is_switched_and_nothing_else(world):
    conf = world[0]
    rule = {'name': 'lab', 'effect': 'notify', 'action': 'suppress', 'enabled': False, 'host': '^lab', 'reason': 'tests'}
    triage.save(conf.configdir, {'schema': triage.SCHEMA, 'rules': [rule, {**rule, 'name': 'other'}]})
    before = triage.load(conf.configdir).rules
    do(world, do='triage_on', id='lab')
    after = triage.load(conf.configdir).rules
    assert after == ({**before[0], 'enabled': True}, before[1])
    buttons = read(world, 'triage')['tables'][0]['buttons']
    assert [row[1]['do'] for row in buttons] == ['triage_off', 'triage_on']


def test_systems_tree_and_people(world):
    conf = world[0]
    catalog.save(conf.configdir, {'schema': catalog.SCHEMA, 'changes': [], 'checklists': [], 'systems': [
        {'id': 'web', 'name': 'Web shop', 'match': [{'host': '^web'}], 'depends_on': [{'system': 'db'}]},
        {'id': 'db', 'name': 'Data'}]})
    rows = {row[0]: row for row in read(world, 'systems')['tables'][0]['rows']}
    assert rows['Web shop'][6] == 'Data (production) (suggested)'
    tree = read(world, 'tree')['tables'][0]
    assert ['Web shop', 'System'] in [row[:2] for row in tree['rows']] and tree['indents'][0] == 0 and max(tree['indents']) == 4
    get_oncall(conf.configdir).save({
        'mode': 'off', 'policies': [], 'people': [{'name': 'Ana', 'chat': '', 'absent': []}],
        'schedules': [{'name': 'Shop', 'zone': '', 'start': '2020-01-01 08:00', 'days': 7, 'people': ['Ana'],
                       'reserve': '', 'systems': [], 'windows': [], 'instead': []}]})
    now, _, calendar, _ = read(world, 'oncall')['tables']
    assert now['rows'][0][:2] == ['Shop', 'Ana'] and len(calendar['rows']) == web_pages.CALENDAR_DAYS
    assert calendar['headers'] == ('Day', 'Shop') and calendar['rows'][3][1] == 'Ana'


def test_failed_notification_is_sent_again(world):
    deliveries = get_deliveries(world[0].configdir)
    deliveries.add('webhook', 'target', [{'id': 'a', 'summary': 'disk full', 'urgent': True, 'payload': {'text': 'x'}}])
    deliveries.latest()
    deliveries.change(("UPDATE deliveries SET state = 'failed', error = 'no answer'", [()]))
    table = read(world, 'deliveries')['tables'][0]
    assert table['buttons'][0][0]['do'] == 'retry'
    do(world, do='retry', id=table['ids'][0])
    assert read(world, 'deliveries')['tables'][0]['rows'][0][4] == 'waiting'


def test_history_pages_events_and_reports(world, monkeypatch):
    conf, servers, server = world
    monkeypatch.setattr(web_pages, 'PAGE', 1)
    history = get_history(conf.configdir)
    now = history.clock()
    history.observe('nagios1', {}, observed=now - 500)
    history.observe('nagios1', alerts(('a', 'disk', 'CRITICAL', 'full'), ('b', 'cpu', 'WARNING', 'high')),
                    observed=now - 300)
    history.flush(5)
    first = web_pages.read(conf, servers, '/api/history', {'period': '86400'})
    assert len(first['tables'][0]['rows']) == 1 and first['next']
    second = web_pages.read(conf, servers, '/api/history', {'period': '86400', **first['next']})
    assert not second['next'] and {first['tables'][0]['rows'][0][3], second['tables'][0]['rows'][0][3]} == {'a', 'b'}
    text = web_pages.read(conf, servers, '/api/events', {'id': first['tables'][0]['ids'][0]})['text']
    assert text and 'anymore' not in text
    for kind in web_pages.REPORTS:
        report = web_pages.read(conf, servers, '/api/report', {'kind': kind, 'period': '86400'})
        assert report['tables'], kind
        json.dumps(report, allow_nan=False)
    for form, mark in (('csv', ','), ('json', '{'), ('txt', '\t')):
        assert mark in web_pages.read(conf, servers, '/api/report', {'period': '86400', 'format': form})['text']
    for query in ({'kind': 'x', 'period': '1'}, {'period': 'nan'}, {'period': '-1'}, {'since': '5', 'until': '4'}, {},
                  {'period': '86400', 'format': 'exe'}):
        with pytest.raises(Refused):
            web_pages.read(conf, servers, '/api/report', query)
