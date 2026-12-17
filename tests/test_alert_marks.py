"""
local marks of alerts: snoozed and pinned ones
"""

import json
import threading

import pytest

from Nagstamon.alert_marks import MAX_SNOOZE_SECONDS, PIN_DAYS, AlertMarks

DISK = ('mon', 'a', 'disk')
HOUR = 3600


@pytest.fixture
def clock():
    class Clock:
        now = 1_000_000.0

        def __call__(self):
            return self.now
    return Clock()


@pytest.fixture
def marks(tmp_path, clock):
    return AlertMarks(tmp_path, clock)


def log(tmp_path):
    path = tmp_path / 'agent_actions.log'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def test_snooze_hides_until_its_end(marks, clock, tmp_path):
    assert not marks.is_snoozed(*DISK, 'WARNING')
    marks.snooze([(*DISK, 'WARNING')], HOUR, 'known problem')
    assert marks.is_snoozed(*DISK, 'WARNING')
    assert not marks.is_snoozed('other', 'a', 'disk', 'WARNING') and not marks.is_snoozed('mon', 'a', 'cpu', 'WARNING')
    clock.now += HOUR - 1
    assert marks.is_snoozed(*DISK, 'WARNING')
    clock.now += 1
    assert not marks.is_snoozed(*DISK, 'WARNING')
    # still known until the monitor was asked again, because only then the alert comes back
    assert len(marks.snoozed()) == 1
    marks.update('mon', {DISK[1:]: 'WARNING'})
    assert marks.snoozed() == []
    entries = log(tmp_path)
    assert [(entry['request']['action'], entry['outcome']) for entry in entries] == \
        [('snooze', 'confirmed'), ('snooze_end', 'expired')]
    assert entries[0]['request']['comment'] == 'known problem' and entries[0]['request']['minutes'] == 60
    assert entries[0]['source'] == 'window'


@pytest.mark.parametrize('status, hidden', [('WARNING', True), ('INFORMATION', True), ('UNKNOWN', False),
                                            ('AVERAGE', False), ('CRITICAL', False), ('NEW STATE', False)])
def test_worse_status_comes_back(marks, tmp_path, status, hidden):
    marks.snooze([(*DISK, 'WARNING')], HOUR, '')
    assert marks.is_snoozed(*DISK, status) is hidden
    marks.update('mon', {DISK[1:]: status})
    # and stays visible when it gets better again
    assert marks.is_snoozed(*DISK, 'WARNING') is hidden
    assert (log(tmp_path)[-1]['outcome'] == 'worse') is not hidden


def test_recovery_ends_the_snooze(marks, tmp_path):
    marks.snooze([(*DISK, 'WARNING'), ('mon', 'b', '', 'DOWN'), ('other', 'a', 'disk', 'WARNING')], HOUR, '')
    marks.update('mon', {('b', ''): 'DOWN'})
    assert [entry['host'] for entry in marks.snoozed()] == ['b', 'a']
    assert not marks.is_snoozed(*DISK, 'WARNING') and marks.is_snoozed('mon', 'b', '', 'DOWN')
    assert log(tmp_path)[-1]['outcome'] == 'recovered'


def test_wake_up(marks, tmp_path):
    marks.snooze([(*DISK, 'WARNING')], HOUR, '')
    marks.wake([DISK, ('mon', 'never', 'seen')])
    assert not marks.is_snoozed(*DISK, 'WARNING')
    assert [entry['outcome'] for entry in log(tmp_path)] == ['confirmed', 'cancelled']


def test_restart(marks, tmp_path, clock):
    marks.snooze([(*DISK, 'WARNING')], HOUR, 'reason')
    marks.pin([DISK], True)
    again = AlertMarks(tmp_path, clock)
    assert again.is_snoozed(*DISK, 'WARNING') and again.is_pinned(*DISK)
    assert again.snoozed()[0]['reason'] == 'reason'
    clock.now += 2 * HOUR
    assert not AlertMarks(tmp_path, clock).is_snoozed(*DISK, 'WARNING')


@pytest.mark.parametrize('content', ['', 'no json', '[]', '{"snoozes": 5, "pins": "x"}',
                                     '{"snoozes": [1, {"server": "mon"}, {"server": "mon", "host": "a", '
                                     '"service": "disk", "status": "WARNING", "created": "x", "until": 5}], '
                                     '"pins": [[], {"server": 1}]}'])
def test_broken_file_hides_nothing(tmp_path, clock, content):
    (tmp_path / 'alert_marks.json').write_text(content, encoding='utf-8')
    marks = AlertMarks(tmp_path, clock)
    assert marks.snoozed() == [] and not marks.is_snoozed(*DISK, 'WARNING') and not marks.is_pinned(*DISK)
    marks.snooze([(*DISK, 'WARNING')], HOUR, '')
    assert AlertMarks(tmp_path, clock).is_snoozed(*DISK, 'WARNING')


def test_clock_and_limit(marks, clock):
    marks.snooze([(*DISK, 'WARNING')], 365 * 24 * HOUR, '')
    assert marks.snoozed()[0]['until'] == clock.now + MAX_SNOOZE_SECONDS
    # a clock which was wrong must not extend it
    clock.now -= 24 * HOUR
    assert not marks.is_snoozed(*DISK, 'WARNING')


def test_unwritable_folder_hides_nothing(tmp_path, clock):
    marks = AlertMarks(tmp_path / 'missing' / 'folder', clock)
    with pytest.raises(OSError):
        marks.snooze([(*DISK, 'WARNING')], HOUR, '')
    assert not marks.is_snoozed(*DISK, 'WARNING') and marks.snoozed() == []


def test_pins_survive_recovery_but_not_forever(marks, clock):
    marks.pin([DISK], True)
    marks.update('mon', {})
    clock.now += (PIN_DAYS - 1) * 24 * HOUR
    marks.update('mon', {DISK[1:]: 'WARNING'})
    clock.now += (PIN_DAYS - 1) * 24 * HOUR
    marks.update('mon', {})
    assert marks.is_pinned(*DISK)
    clock.now += 2 * 24 * HOUR
    marks.update('mon', {})
    assert not marks.is_pinned(*DISK)
    marks.pin([DISK], True)
    marks.pin([DISK], False)
    assert not marks.is_pinned(*DISK)


def test_threads(marks):
    def work(number):
        for step in range(20):
            marks.snooze([('mon', f'h{number}', f's{step}', 'WARNING')], HOUR, '')
            marks.update('other', {})
    threads = [threading.Thread(target=work, args=(number,)) for number in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(marks.snoozed()) == 100


# --- who cares for an alert

def test_responsible_is_taken_handed_over_and_kept(marks, clock, tmp_path):
    marks.set_responsible([DISK], ' Ana ')
    assert marks.get_responsible(*DISK) == 'Ana' and marks.get_responsible('mon', 'a', 'cpu') == ''
    marks.set_responsible([DISK], 'Bia')
    assert AlertMarks(tmp_path, clock).get_responsible(*DISK) == 'Bia'
    # snoozing, pinning and priorities keep it
    marks.pin([DISK], True)
    marks.snooze([(*DISK, 'WARNING')], HOUR, '')
    marks.set_priority([DISK], 1, 'why')
    marks.update('other', {})
    assert marks.get_responsible(*DISK) == 'Bia' and marks.responsibles() == ['Bia']
    marks.set_responsible([DISK], '')
    marks.set_responsible([DISK], '')
    assert marks.get_responsible(*DISK) == ''
    assert [entry['request']['comment'] for entry in log(tmp_path) if entry['request']['action'] == 'responsible'] == \
        ['Ana', 'Bia', 'nobody']


def test_responsible_belongs_to_the_problem(marks):
    marks.set_responsible([DISK], 'Ana')
    marks.update('mon', {DISK[1:]: 'CRITICAL'})
    assert marks.get_responsible(*DISK) == 'Ana'
    marks.update('mon', {})
    assert marks.get_responsible(*DISK) == ''
