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
from Nagstamon.nagvis_maps import import_map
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


def ask(world, path, **query):
    return web_pages.read(world[0], world[1], path, query)


def test_map_is_told_with_its_states_and_its_picture(world, tmp_path):
    from test_nagvis_maps import CFG, png
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'shop.cfg').write_text(CFG + 'define host {\n host_name=db01\n x=900\n y=20\n}\n', encoding='utf-8')
    (source / 'back.png').write_bytes(png())
    import_map(source / 'shop.cfg', tmp_path)
    found = ask(world, '/api/map', name='shop')
    json.dumps(found, allow_nan=False)
    assert found['alias'] == 'Shop' and found['picture'] == {'kind': 'image/png', 'width': 40, 'height': 30}
    states = {element.get('name', element['kind']): element['state'] for element in found['elements']}
    assert states['db01'] == 'down' and states['db1'] == 'ok' and states['inner'] == 'missing' and states['line'] == ''
    assert [element['alerts'] for element in found['elements'] if element.get('name') == 'db01'] == [['nagios1: DOWN']]
    assert found['unsupported'] == ['shape in line 32']
    assert ask(world, '/api/map/picture', name='shop') == png()
    # whoever changes the file later does not get anything else out of it
    (tmp_path / 'maps' / 'shop' / 'background.png').write_text('secret', encoding='utf-8')
    with pytest.raises(Refused):
        ask(world, '/api/map/picture', name='shop')
    for name in ('', 'other', '../maps/shop', '..'):
        for path in ('/api/map', '/api/map/picture'):
            with pytest.raises(Refused):
                ask(world, path, name=name)


def test_picture_is_only_the_one_of_the_map(world, tmp_path):
    folder = tmp_path / 'maps' / 'shop'
    folder.mkdir(parents=True)
    from test_nagvis_maps import png
    (tmp_path / 'secret.png').write_bytes(png())
    (folder / 'map.json').write_text(json.dumps({'name': 'shop', 'elements': [], 'background': {'file': '../../secret.png'}}), encoding='utf-8')
    with pytest.raises(Refused):
        ask(world, '/api/map/picture', name='shop')


def test_systems_are_drawn_with_the_state_of_their_own_alerts(world, monkeypatch):
    systems = [{'id': name, 'name': name.upper(), 'environment': environment, 'match': [{'host': f'{name}*'}],
                'depends_on': [{'system': other, 'verified': False} for other in needed]}
               for name, environment, needed in (('shop', 'production', ['db', 'gone']), ('db', 'production', []), ('lab', 'test', []))]
    monkeypatch.setattr(web_pages, 'load_catalog', lambda folder: catalog.Catalog(catalog.check({'schema': 1, 'systems': systems})))
    monkeypatch.setattr(web_pages, 'get_open_alerts', lambda servers: [('nagios1', 'db01', '', 'DOWN')])
    found = ask(world, '/api/systems')
    json.dumps(found, allow_nan=False)
    assert {name: node['state'] for name, node in found['nodes'].items()} == {'shop': '', 'db': 'not working', 'lab': '', 'gone': 'not in the catalog'}
    assert [(edge['from'], edge['to'], edge['verified']) for edge in found['edges']] == [('shop', 'db', False), ('shop', 'gone', False)]
    assert [value for value, _ in found['choices']] == ['', 'environment:production', 'environment:test', 'system:db', 'system:lab', 'system:shop']
    assert set(ask(world, '/api/systems', around='system:db')['nodes']) == {'db', 'shop'}
    assert set(ask(world, '/api/systems', around='environment:test')['nodes']) == {'lab'}
    # a system which was deleted meanwhile
    with pytest.raises(Refused):
        ask(world, '/api/systems', around='system:other')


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
    for wrong in (None, [], [alert] * 201, [['nagios1', 'web02']], [['nagios1', 'gone', '']], [['x', 'web02', '']],
                   [[1, 2, 3]]):
        with pytest.raises(Refused):
            do(world, do='take', alerts=wrong)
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


def test_ruled_out_on_the_page(world):
    conf, servers, server = world
    alert = ['nagios1', 'web02', 'HTTP']
    history = get_history(conf.configdir)
    request = {'alerts': [alert], 'value': 'dns', 'reason': 'resolves'}
    # the history has not seen it yet
    with pytest.raises(Refused, match='does not know'):
        do(world, do='rule_out', **request)
    history.observe('nagios1', alerts(('web02', 'HTTP', 'CRITICAL', 'refused')), explain=lambda *_: ['From GMUD: CHG1'])
    do(world, do='rule_out', **request)
    with pytest.raises(Refused, match='Tell which'):
        do(world, do='rule_out', **{**request, 'value': ''})
    query = {'monitor': 'nagios1', 'host': 'web02', 'service': 'HTTP'}
    found = ask(world, '/api/evidence', **query)
    assert found['before'] == [] and 'dns - resolves' in found['now'][0] and 'From GMUD: CHG1' in found['now'][1]
    assert ask(world, '/api/evidence', monitor='nagios1', host='x') == {'now': [], 'before': []}
    # nothing of this is told to the monitor
    assert not server.calls
