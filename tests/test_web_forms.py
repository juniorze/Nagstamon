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
Forms of DashManage: what comes back is checked like in the windows, and a wrong value changes nothing
"""

import json

import pytest
from test_history import alerts
from test_web_pages import do, read, world  # noqa: F401

from Nagstamon import catalog, triage, web_forms, web_pages
from Nagstamon.alert_marks import get_marks
from Nagstamon.incidents import get_incidents
from Nagstamon.oncall import get_oncall
from Nagstamon.runbooks import get_library, is_released
from Nagstamon.web_forms import FormError, Question

ALERT = ['nagios1', 'web02', 'HTTP']


def get_values(conf, kind, identifier=''):
    return {field['name']: field['value'] for field in web_forms.read(conf, kind, identifier)['fields']}


def add_incident(conf, name='Web shop', services=('HTTP',)):
    incidents = get_incidents(conf.configdir)
    members = [{'id': f'{name}-{service}', 'monitor': 'nagios1', 'host': 'web02', 'service': service, 'status': 'CRITICAL',
                'started': 1.7e9, 'ended': None, 'count': 1, 'acknowledged': False, 'reason': 'same system',
                'message': 'full', 'worst': 'CRITICAL', 'site': '', 'downtime': False, 'seen': 1.7e9}
               for service in services]
    incidents.edit(lambda: incidents.incidents.append(incidents.make(name, name, 'production', members, 1.7e9)))
    return incidents, next(entry['id'] for entry in incidents.all() if entry['name'] == name)


def test_every_new_form_can_be_sent(world):  # noqa: F811
    conf = world[0]
    for kind in ('triage', 'system', 'customer', 'changes', 'checklist', 'people', 'schedule', 'policy', 'mode', 'runbook'):
        form = web_forms.read(conf, kind, '')
        json.dumps(form)
        assert form['title'] and all(field['label'] for field in form['fields']), kind
        # what was sent is accepted as it is
        assert web_forms.check_values(form['fields'], {field['name']: field['value'] for field in form['fields']})
        for wrong in (None, [], {'nothing': 1}, {form['fields'][0]['name']: {'a': 1}}):
            with pytest.raises(FormError):
                web_forms.check_values(form['fields'], wrong)


def test_triage_rule(world):  # noqa: F811
    conf = world[0]
    web_forms.save(conf, 'triage', '', {'name': 'lab', 'action': 'suppress', 'host': '^web', 'statuses': 'critical',
                                        'reason': 'tests', 'enabled': True})
    web_forms.save(conf, 'triage', '', {'name': 'two', 'reason': 'x', 'host': 'b'})
    rule = triage.load(conf.configdir).rules[0]
    assert rule['statuses'] == ['CRITICAL'] and rule['created'] and rule['enabled'] is True
    for values in ({'host': '('}, {'name': 'two'}, {'effect': 'x'}, {'min_minutes': 'many'}):
        with pytest.raises(FormError):
            web_forms.save(conf, 'triage', 'lab', values)
    assert triage.load(conf.configdir).rules[0] == rule
    web_forms.save(conf, 'triage', 'lab', {'reason': 'other'})
    assert triage.load(conf.configdir).rules[0] == {**rule, 'reason': 'other'}
    do(world, do='triage_down', id='lab')
    assert [entry['name'] for entry in triage.load(conf.configdir).rules] == ['two', 'lab']
    assert 'current alerts' in web_pages.read(conf, world[1], '/api/text', {'kind': 'triage'})['text']
    web_forms.delete(conf, 'triage', 'lab')
    assert [entry['name'] for entry in triage.load(conf.configdir).rules] == ['two']
    with pytest.raises(FormError):
        web_forms.delete(conf, 'triage', 'lab')


def test_systems_keep_what_the_form_does_not_show(world):  # noqa: F811
    conf = world[0]
    web_forms.save(conf, 'customer', '', {'name': 'Shop Inc', 'monitors': 'nagios1'})
    web_forms.save(conf, 'system', '', {'name': 'Data', 'customer': 'shop-inc'})
    web_forms.save(conf, 'system', '', {'name': 'Web shop', 'tags': 'web, php', 'match': [
        {'monitor': '', 'host': '^web', 'service': ''}], 'depends_on': [{'system': 'Data', 'verified': True}]})
    data = catalog.load(conf.configdir)
    shop = next(system for system in data.systems if system['name'] == 'Web shop')
    assert shop['id'] == 'web-shop-production' and shop['tags'] == ['web', 'php']
    assert shop['depends_on'][0]['system'] == 'data-production' and shop['depends_on'][0]['verified'] is True
    # the id stays, others point to it
    web_forms.save(conf, 'system', 'data-production', {'name': 'Database'})
    assert get_values(conf, 'system', 'web-shop-production')['depends_on'] == [{'system': 'Database', 'verified': True}]
    with pytest.raises(FormError):
        web_forms.save(conf, 'system', 'web-shop-production', {'match': [{'monitor': '', 'host': '(', 'service': ''}]})
    with pytest.raises(FormError):
        web_forms.delete(conf, 'customer', 'shop-inc')
    web_forms.save(conf, 'checklist', '', {'name': 'Restart', 'steps': [{'text': 'look', 'required': True}]})
    web_forms.save(conf, 'checklist', 'Restart', {'steps': [{'text': 'look twice', 'required': True}]})
    assert catalog.load(conf.configdir).checklists[0]['version'] == 2
    web_forms.save(conf, 'changes', '', {'changes': [{'number': 'C1', 'start': '2026-01-01 08:00', 'end': '2026-01-01 09:00',
                                                      'systems': 'Web shop', 'note': ''}]})
    assert catalog.load(conf.configdir).changes[0]['systems'] == ['web-shop-production']
    for host in world[2].hosts.values():
        host.status = 'UP'
        host.services = {}
    tables = {table['title']: table for table in read(world, 'systems')['tables']}
    assert [len(tables[name]['rows']) for name in ('Systems', 'Checklists', 'Changes', 'Customers')] == [2, 1, 1, 1]
    assert 'Open alerts without a system' in web_pages.read(conf, world[1], '/api/text', {'kind': 'systems'})['text']


def test_people_on_call(world):  # noqa: F811
    conf = world[0]
    web_forms.save(conf, 'people', '', {'people': [{'name': 'Ana', 'chat': '12'}, {'name': 'Bia', 'chat': ''}], 'absent': [
        {'person': 'Bia', 'start': '2026-01-01 08:00', 'end': '2026-01-02 08:00'}]})
    web_forms.save(conf, 'schedule', '', {'name': 'Night', 'people': 'Ana, Bia'})
    web_forms.save(conf, 'policy', '', {'name': 'Urgent', 'levels': [{'minutes': 5, 'to': 'Night'}]})
    # whoever is told by its name is still told
    web_forms.save(conf, 'schedule', 'Night', {'name': 'All day'})
    data = get_oncall(conf.configdir).load()
    assert data['policies'][0]['levels'][0]['to'] == 'All day' and data['policies'][0]['priorities'] == [1, 2]
    assert data['people'][1]['absent'][0]['start'] == '2026-01-01 08:00'
    for kind, identifier, values in (('people', '', {'people': []}), ('schedule', 'All day', {'people': 'Nobody'}),
                                     ('mode', '', {'mode': 'x'})):
        with pytest.raises(FormError):
            web_forms.save(conf, kind, identifier, values)
    with pytest.raises(FormError):
        web_forms.delete(conf, 'schedule', 'All day')
    assert get_oncall(conf.configdir).load() == data
    web_forms.save(conf, 'mode', '', {'mode': 'simulate'})
    assert 'Only simulate' in read(world, 'oncall')['note']


def test_runbook_needs_a_new_release_after_a_change(world):  # noqa: F811
    conf = world[0]
    library = get_library(conf.configdir)
    step = {column['name']: column.get('choices', [['']])[0][0]
            for column in web_forms.read(conf, 'runbook', '')['fields'][-1]['columns']}
    step.update(kind='manual', text='look at the disk')
    web_forms.save(conf, 'runbook', '', {'name': 'Disk', 'steps': [step]})
    identifier = library.load()[0]['id']
    # what is read back is stored as the same version
    web_forms.save(conf, 'runbook', identifier, get_values(conf, 'runbook', identifier))
    assert library.get(identifier)['version'] == 1
    with pytest.raises(web_pages.Refused):
        do(world, do='runbook_release', id=identifier, value=7)
    do(world, do='runbook_release', id=identifier, value=1)
    assert is_released(library.get(identifier))
    web_forms.save(conf, 'runbook', identifier, {'text': 'other'})
    assert library.get(identifier)['version'] == 2 and not is_released(library.get(identifier))
    web_forms.delete(conf, 'runbook', identifier)
    assert not library.load()


def test_incident_is_merged_split_and_reviewed(world):  # noqa: F811
    conf = world[0]
    incidents, first = add_incident(conf, services=('HTTP', 'Load'))
    _, second = add_incident(conf, 'Data')
    web_forms.save(conf, 'split', first, {'Web shop-Load': True})
    assert len(incidents.all()) == 3
    web_forms.save(conf, 'merge', first, {second: True})
    assert len(incidents.all()) == 2
    with pytest.raises(FormError):
        web_forms.save(conf, 'review', first, {'confirmed': True})
    web_forms.save(conf, 'review', first, {'cause': 'full disk', 'confirmed': True, 'actions': [
        {'text': 'clean', 'owner': '', 'due': '2026-12-31'}]})
    assert incidents.get(first)['review']['cause'] == 'full disk'
    for kind in ('context', 'review'):
        assert web_pages.read(conf, world[1], '/api/text', {'kind': kind, 'id': first})['text']
    web_forms.save(conf, 'checklist', '', {'name': 'Any', 'steps': [{'text': 'look', 'required': True}]})
    web_forms.save(conf, 'steps', first, {})
    web_forms.save(conf, 'steps', first, {'done_0': True, 'evidence_0': 'seen'})
    assert incidents.get(first)['checklist']['steps'][0]['evidence'] == 'seen'


def test_message_is_only_approved_as_it_was_read(world):  # noqa: F811
    conf = world[0]
    incidents, identifier = add_incident(conf)
    values = {'service': 'Shop', 'impact': 'slow', 'next_update': '10:00'}
    with pytest.raises(FormError):
        # something is missing
        web_forms.save(conf, 'message', identifier, {})
    with pytest.raises(FormError):
        web_forms.save(conf, 'message', identifier, {'text': 'web02 is down'})
    with pytest.raises(Question) as question:
        web_forms.save(conf, 'message', identifier, values)
    with pytest.raises(Question):
        web_forms.save(conf, 'message', identifier, {**values, 'impact': 'gone'}, [str(question.value)])
    assert not incidents.get(identifier).get('messages')
    answer = web_forms.save(conf, 'message', identifier, values, [str(question.value)])
    assert answer['copy'].startswith('Shop') and incidents.get(identifier)['messages'][0]['text'] == answer['copy']


def test_handover_only_takes_what_may_be_written(world, monkeypatch):  # noqa: F811
    conf = world[0]
    found = {'items': [], 'coverage': 'all', 'observed': {'title': 'Observed', 'headers': (), 'rows': []}, 'monitor': '', 'since': 1.7e9, 'until': 1.7e9 + 28800}
    row = dict.fromkeys(('priority', 'monitor', 'host', 'service', 'status', 'since', 'acknowledged', 'downtime',
                         'responsible', 'last_action', 'next_step', 'due'), '')
    monkeypatch.setattr(web_forms, 'prepare', lambda *_: {**found, 'items': [{**row, 'host': 'web02'}]})
    items = get_values(conf, 'handover', [28800, ''])['items']
    people = {'from': 'Ana', 'to': 'Bia'}
    with pytest.raises(FormError):
        web_forms.save(conf, 'handover', [28800, ''], {**people, 'items': [{**items[0], 'host': 'other'}]})
    with pytest.raises(FormError):
        web_forms.save(conf, 'handover', [28800, ''], {'from': 'Ana'})
    answer = web_forms.save(conf, 'handover', [28800, ''], {**people, 'items': [{**items[0], 'next_step': 'call them'}]})
    assert 'call them' in answer['file']['text'] and answer['file']['name'].endswith('.csv')
    for wrong in ('', [0, ''], [28800, 'nobody'], [10 ** 9, '']):
        with pytest.raises(FormError):
            web_forms.read(conf, 'handover', wrong)


def test_snooze_pin_and_priority(world):  # noqa: F811
    conf, servers, server = world
    polled = []
    server.request_poll = lambda: polled.append(1)
    marks = get_marks(conf.configdir)
    for wrong in ({}, {'minutes': 0, 'reason': ''}, {'minutes': 10 ** 6, 'reason': ''}, {'minutes': 5, 'reason': None}):
        with pytest.raises(web_pages.Refused):
            do(world, do='snooze', alerts=[ALERT], **wrong)
    assert not marks.snoozed() and not polled
    do(world, do='snooze', alerts=[ALERT], minutes=30, reason='known')
    table = read(world, 'snoozed')['tables'][0]
    assert table['ids'] == [ALERT] and table['rows'][0][5] == 'known' and polled == [1]
    do(world, do='wake', id=ALERT)
    assert not marks.snoozed() and polled == [1, 1]
    with pytest.raises(web_pages.Refused):
        do(world, do='wake', id=ALERT)
    do(world, do='pin', alerts=[ALERT], value='yes')
    assert tuple(ALERT) in marks.pins
    do(world, do='pin', alerts=[ALERT], value='no')
    assert not marks.pins
    for wrong in ({'value': 'P1', 'reason': ' '}, {'value': 'P9', 'reason': 'x'}, {'value': 'P1'}):
        with pytest.raises(web_pages.Refused):
            do(world, do='priority', alerts=[ALERT], **wrong)
    do(world, do='priority', alerts=[ALERT], value='P1', reason='important')
    assert marks.priorities[tuple(ALERT)]['priority'] == 1
    do(world, do='priority', alerts=[ALERT], value='automatic', reason='')
    assert not marks.priorities
    assert not server.calls


def test_tests_of_integrations_tell_what_is_wrong(world):  # noqa: F811
    conf = world[0]
    for kind in ('mail', 'jira', 'telegram', 'teams', 'slack', 'webhook', 'auto_tickets', 'zendesk'):
        text = web_pages.run_test(conf, kind)
        assert text and 'Sent' not in text, (kind, text)
    with pytest.raises(web_pages.Refused):
        web_pages.run_test(conf, 'x')
