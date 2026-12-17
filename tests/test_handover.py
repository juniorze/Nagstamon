"""
handing over a shift: every open alert with its responsible, last action, next step and deadline
"""

import json

import pytest

from Nagstamon.alert_marks import AlertMarks
from Nagstamon.handover import find_problem, finish, HandoverError, load_handovers, prepare
from test_history import clock, DISK, history, MINUTE, observe  # noqa: F401 - fixtures
from test_reports import CPU, HOUR, Settings, table


def look(history, clock, tmp_path, since=HOUR):
    # actions are written by a thread, the window waits for it too
    assert history.flush(5)
    return prepare(history, clock.now - since, clock.now, '', Settings, AlertMarks(tmp_path, clock), tmp_path)


def test_every_open_alert_is_in_it(history, clock, tmp_path):
    observe(history, clock)
    old = [('h%d' % number, 'disk', 'WARNING', 'x') for number in range(300)]
    observe(history, clock, *old)
    observe(history, clock, CPU, DISK, *old, after=2 * HOUR)
    observe(history, clock, CPU, *old)
    found = look(history, clock, tmp_path, since=10 * MINUTE)
    assert len(found['items']) == 301
    assert (found['items'][0]['host'], found['items'][0]['priority']) == ('b', 'P2')


def test_nothing_open(history, clock, tmp_path):
    observe(history, clock)
    found = look(history, clock, tmp_path)
    report = finish(found, 'Ana', 'Bia', '', tmp_path)
    assert found['items'] == [] and table(report, 'Open') == []
    assert any('Nothing is open' in note for note in report['notes'])


def test_contents_and_the_next_shift(history, clock, tmp_path):
    observe(history, clock)
    observe(history, clock, CPU)
    marks = AlertMarks(tmp_path, clock)
    marks.set_responsible([('mon', 'b', 'cpu')], 'Ana')
    history.record_action('mon', 'b', 'cpu', 'recheck', 'window', 'token=geheim')
    history.record_action('mon', 'b', 'cpu', 'acknowledge', 'window', 'private words')
    found = look(history, clock, tmp_path)
    item = found['items'][0]
    assert item['responsible'] == 'Ana' and item['last_action'].startswith('Acknowledge by window, ')
    assert item['next_step'] == item['due'] == ''
    item.update(next_step='call the supplier', due='2026-12-17 08:00')
    report = finish(found, 'Ana', 'Bia', 'quiet night', tmp_path)
    assert report['title'] == 'Shift handover' and {'From: Ana', 'To: Bia', 'Remark: quiet night'} <= set(report['notes'])
    row = table(report, 'Open')[0]
    assert (row['Responsible'], row['Next step'], row['Due']) == ('Ana', 'call the supplier', '2026-12-17 08:00')
    assert 'private words' not in json.dumps(report)

    # the next one begins with what was agreed, as long as it is the same problem
    observe(history, clock, CPU)
    again = look(history, clock, tmp_path)
    assert again['items'][0]['next_step'] == 'call the supplier'
    finish(again, 'Bia', 'Cai', '', tmp_path)
    assert [entry['from'] for entry in load_handovers(tmp_path)] == ['Ana', 'Bia']
    observe(history, clock)
    observe(history, clock, CPU)
    assert look(history, clock, tmp_path)['items'][0]['next_step'] == ''


def test_broken_file_is_kept(tmp_path):
    (tmp_path / 'handovers.json').write_text('{broken')
    assert load_handovers(tmp_path) == []
    assert (tmp_path / 'handovers.broken.json').read_text() == '{broken'


def test_what_is_missing():
    assert find_problem('', 'b', []) and find_problem('a', ' ', [])
    assert find_problem('a', 'b', [{'host': 'h', 'due': '2026-13-01 10:00'}])
    assert find_problem('a', 'b', [{'host': 'h', 'due': ''}, {'host': 'h', 'due': '2026-12-01 10:00'}]) == ''


def test_not_stored_is_told(history, clock, tmp_path):
    observe(history, clock)
    found = look(history, clock, tmp_path)
    with pytest.raises(HandoverError):
        finish(found, 'a', 'b', '', tmp_path / 'missing')
