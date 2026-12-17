"""
checklist, review and messages of an incident
"""

import json

import pytest

from Nagstamon.agent_api import ACTIONS_LOG
from Nagstamon.catalog import CatalogError, check
from Nagstamon.history import History
from Nagstamon.incident_documents import add_message, attach_checklist, choose_checklists, describe_incident, \
    draft_message, find_message_problem, make_review, mark_step, save_review
from Nagstamon.incidents import IncidentError

from test_history import alerts
from test_incidents import alert, Lab, system

STEPS = [{'text': 'Check the disk', 'required': True}, {'text': 'Tell the team', 'required': False}]


def checklist(name='Shop', **others):
    return {'name': name, 'version': 1, 'systems': ['shop'], 'tags': [], 'steps': STEPS, **others}


@pytest.fixture
def lab(tmp_path):
    lab = Lab(tmp_path, (system('Shop', '^shop', tags=['web'], process='Sales'), system('Db', '^db')),
              checklists=[checklist(), checklist('Web', systems=[], tags=['WEB']), checklist('Db', systems=['db']),
                          checklist('All', systems=[])])
    lab.found = lab.see('m', alert('shop1', message='password=topsecret failed'))[0]['id']
    return lab


def test_checklists_of_the_catalog():
    assert check({'schema': 1, 'systems': [], 'checklists': [checklist()]})['checklists'][0]['version'] == 1
    for wrong in ({'steps': []}, {'version': 0}, {'name': ''}, {'steps': [{'text': ''}]}):
        with pytest.raises(CatalogError, match='(?i)checklist'):
            check({'schema': 1, 'systems': [], 'checklists': [checklist(**wrong)]})


def test_checklist_fits_by_system_or_tag(lab):
    incident = lab.incidents.get(lab.found)
    assert [entry['name'] for entry in choose_checklists(incident, lab.catalog)] == ['Shop', 'Web', 'All']


def test_closing_needs_the_required_steps(lab):
    attach_checklist(lab.incidents, lab.found, lab.catalog.checklists[0])
    with pytest.raises(IncidentError, match='Check the disk'):
        lab.incidents.close(lab.found)
    mark_step(lab.incidents, lab.found, 0, True, '12 % free', 'ana')
    step = lab.incidents.get(lab.found)['checklist']['steps'][0]
    assert step['done'] and step['evidence'] == '12 % free' and step['by'] == 'ana' and step['time']
    lab.incidents.close(lab.found)


def test_a_new_version_does_not_change_a_used_checklist(lab):
    attach_checklist(lab.incidents, lab.found, lab.catalog.checklists[0])
    mark_step(lab.incidents, lab.found, 0, True, '', 'ana')
    lab.catalog.checklists[0]['steps'].append({'text': 'New', 'required': True})
    used = lab.incidents.get(lab.found)['checklist']
    assert used['version'] == 1 and len(used['steps']) == 2
    # what was done would be lost
    with pytest.raises(IncidentError, match='already'):
        attach_checklist(lab.incidents, lab.found, lab.catalog.checklists[1])


def review(**others):
    return {'cause': 'disk', 'confirmed': False, 'impact': 'no orders', 'solution': 'more space',
            'actions': [{'text': 'alert earlier', 'owner': 'ana', 'due': '2026-12-31'}], **others}


def test_review_keeps_its_versions(lab):
    save_review(lab.incidents, lab.found, review(), 'ana')
    save_review(lab.incidents, lab.found, review(), 'ana')
    save_review(lab.incidents, lab.found, review(confirmed=True), 'bob')
    incident = lab.incidents.get(lab.found)
    assert incident['review']['version'] == 2 and incident['review']['author'] == 'bob'
    assert [entry['version'] for entry in incident['reviews']] == [1]
    with pytest.raises(IncidentError, match='cause'):
        save_review(lab.incidents, lab.found, review(cause='', confirmed=True), 'ana')
    with pytest.raises(IncidentError, match='2026-12-31'):
        save_review(lab.incidents, lab.found, review(actions=[{'text': 'x', 'owner': '', 'due': 'soon'}]), 'ana')


@pytest.mark.parametrize('others, text', [({'confirmed': True}, 'Confirmed cause'), ({}, 'Hypothesis'),
                                          ({'cause': ''}, 'not known')])
def test_review_tells_facts_from_guesses(lab, tmp_path, others, text):
    history = History(tmp_path, lab.clock)
    history.observe('m', alerts(alert('shop1', message='password=topsecret failed')))
    assert history.flush(5)
    save_review(lab.incidents, lab.found, review(**others), 'ana')
    report = make_review(lab.incidents.get(lab.found), history)
    content = json.dumps(report)
    assert text in content and 'alert earlier' in content and 'CRITICAL' in content and 'topsecret' not in content
    assert 'First seen' in content
    history.stop(0)


def test_messages(lab, tmp_path):
    incident = lab.incidents.get(lab.found)
    fields = {'service': 'Online shop', 'impact': 'Orders are not possible.', 'next_update': '15:00'}
    for audience in ('customers', 'management', 'technicians'):
        text = draft_message(incident, audience, **fields)
        assert 'Online shop' in text and '15:00' in text and 'shop1' not in text
        assert find_message_problem(incident, text) == ''
    assert 'impact' in find_message_problem(incident, draft_message(incident, 'customers', **{**fields, 'impact': ''}))
    for leak in ('see SHOP1', 'at 10.1.2.3', 'token=abcdef123', 'https://intern.example/x'):
        assert find_message_problem(incident, text + leak), leak
    assert find_message_problem(incident, ' ')


def test_only_approved_messages_are_noted(lab, tmp_path):
    with pytest.raises(IncidentError):
        add_message(lab.incidents, lab.found, 'customers', 'host shop1 is down', 'copied', 'ana')
    assert not lab.incidents.get(lab.found).get('messages')
    add_message(lab.incidents, lab.found, 'customers', 'We are working on it.', 'copied', 'ana')
    message, = lab.incidents.get(lab.found)['messages']
    assert message['by'] == 'ana' and message['channel'] == 'copied'
    assert 'We are working on it.' in (tmp_path / ACTIONS_LOG).read_text(encoding='utf-8')


def test_description(lab):
    text = '\n'.join(describe_incident(lab.incidents.get(lab.found)))
    assert 'shop1' in text and 'Shop (production)' in text and 'first alert' in text
