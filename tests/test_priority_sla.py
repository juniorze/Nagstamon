"""
priority by impact and urgency, and the remaining time of the service level agreement
"""

import json
from datetime import date, datetime, timedelta, tzinfo

import pytest

from Nagstamon.alert_marks import AlertMarks
from Nagstamon.priority import decide, find_problem, load_rules, save_rules
from Nagstamon.sla import (Calendar, Settings, evaluate, find_calendar_problem, load_calendar, load_targets, most_urgent,
                           save_calendar, save_targets, worked)
from test_history import DISK, MINUTE, clock, history, observe  # noqa: F401 - fixtures

HOUR, DAY = 3600, 86400


def rule(impact, monitor='', host='', service=''):
    return {'monitor': monitor, 'host': host, 'service': service, 'impact': impact}


# --- priority

@pytest.mark.parametrize('impact, status, expected', [
    ('high', 'CRITICAL', 1), ('high', 'WARNING', 2), ('high', 'INFORMATION', 3),
    ('medium', 'DOWN', 2), ('medium', 'WARNING', 3), ('medium', 'UNKNOWN', 3), ('medium', 'INFORMATION', 4),
    ('low', 'DISASTER', 3), ('low', 'AVERAGE', 4), ('low', 'INFORMATION', 5)])
def test_matrix(impact, status, expected):
    assert decide((rule(impact),), 'mon', 'a', 'disk', status)[0] == expected


def test_warning_can_be_more_important_than_critical():
    rules = load_rules(save_rules([rule('high', host='^erp'), rule('low', host='test')]))
    warning, why = decide(rules, 'mon', 'erp-test', 'disk', 'WARNING')
    critical, _ = decide(rules, 'mon', 'test1', 'disk', 'CRITICAL')
    assert warning < critical
    # the first rule which fits counts and is told
    assert 'rule 1' in why and 'high impact' in why and 'WARNING' in why


def test_without_rule_the_impact_is_medium():
    priority, why = decide((), 'mon', 'a', '', 'DOWN')
    assert priority == 2 and 'no rule' in why
    # a rule for services says nothing about hosts
    assert decide((rule('high', service='.'),), 'mon', 'a', '', 'DOWN')[0] == 2


@pytest.mark.parametrize('text', ['', 'x', '{}', '[1]', '[{"impact": "huge"}]',
                                  json.dumps([rule('high', host='(')]), None])
def test_broken_rules_are_ignored(text):
    assert load_rules(text) == ()


def test_rules_are_checked():
    assert find_problem([rule('high', host='ok')]) == ''
    assert 'Rule 2' in find_problem([rule('high', host='ok'), rule('high', service='(')])


# --- adjusted by hand

def test_adjustment_needs_a_reason_and_ends_with_the_alert(tmp_path):
    marks = AlertMarks(tmp_path)
    key = ('mon', 'a', 'disk')
    with pytest.raises(ValueError):
        marks.set_priority([key], 1, '  ')
    marks.set_priority([key], 1, 'the boss is watching')
    marks.pin([key], True)
    again = AlertMarks(tmp_path)
    assert again.get_priority(*key)['priority'] == 1 and again.is_pinned(*key)
    # other monitors say nothing about it
    again.update('other', {})
    again.update('mon', {('a', 'disk'): 'CRITICAL'})
    assert again.get_priority(*key)['reason'] == 'the boss is watching'
    again.update('mon', {})
    assert again.get_priority(*key) is None and AlertMarks(tmp_path).get_priority(*key) is None
    assert 'the boss is watching' in (tmp_path / 'agent_actions.log').read_text(encoding='utf-8')


def test_adjustment_can_be_removed(tmp_path):
    marks = AlertMarks(tmp_path)
    key = ('mon', 'a', 'disk')
    marks.set_priority([key], 4, 'test system')
    marks.set_priority([key], None, '')
    assert marks.get_priority(*key) is None


def test_broken_adjustments_are_ignored(tmp_path):
    entry = {'server': 'mon', 'host': 'a', 'service': 'x', 'reason': '', 'created': 1}
    (tmp_path / 'alert_marks.json').write_text(json.dumps({'priorities': [{**entry, 'priority': 9}, entry, 3]}))
    assert AlertMarks(tmp_path).get_priority('mon', 'a', 'x') is None


# --- working time

class Summer(tzinfo):
    """
    UTC+1, one hour more from 2026-03-29 01:00 to 2026-10-25 01:00 UTC
    """
    def utcoffset(self, moment):
        return timedelta(hours=1) + self.dst(moment)

    def dst(self, moment):
        summer = datetime(2026, 3, 29, 2) <= moment.replace(tzinfo=None) < datetime(2026, 10, 25, 3)
        return timedelta(hours=1 if summer else 0)

    def fromutc(self, moment):
        utc = moment.replace(tzinfo=None)
        summer = datetime(2026, 3, 29, 1) <= utc < datetime(2026, 10, 25, 1)
        return moment + timedelta(hours=2 if summer else 1)


ZONE = Summer()
OFFICE = Calendar(frozenset(range(5)), '08:00', '18:00', frozenset({date(2026, 12, 25)}), ZONE)


def at(*parts):
    return datetime(*parts, tzinfo=ZONE).timestamp()


def test_worked_time_in_service_hours():
    # 2026-12-16 is a wednesday
    assert worked(at(2026, 12, 16, 17), at(2026, 12, 17, 9), OFFICE) == 2 * HOUR
    assert worked(at(2026, 12, 16, 6), at(2026, 12, 16, 7), OFFICE) == 0
    # friday evening to monday
    assert worked(at(2026, 12, 18, 17), at(2026, 12, 21, 9), OFFICE) == 2 * HOUR
    # christmas is a friday
    assert worked(at(2026, 12, 24, 17), at(2026, 12, 28, 9), OFFICE) == 2 * HOUR
    assert worked(at(2026, 12, 16, 17), at(2026, 12, 17, 9), None) == 16 * HOUR
    assert worked(100, 50, None) == 0


def test_night_shift_and_whole_days():
    night = Calendar(frozenset({4}), '22:00', '06:00', frozenset(), ZONE)
    # the shift of friday ends on saturday
    assert worked(at(2026, 12, 18, 12), at(2026, 12, 19, 12), night) == 8 * HOUR
    assert worked(at(2026, 12, 19, 1), at(2026, 12, 19, 2), night) == HOUR
    whole = Calendar(frozenset({4}), '00:00', '00:00', frozenset(), ZONE)
    assert worked(at(2026, 12, 17, 0), at(2026, 12, 21, 0), whole) == DAY


def test_change_of_the_clock():
    whole = Calendar(frozenset(range(7)), '00:00', '00:00', frozenset(), ZONE)
    assert worked(at(2026, 3, 29), at(2026, 3, 30), whole) == 23 * HOUR
    assert worked(at(2026, 10, 25), at(2026, 10, 26), whole) == 25 * HOUR
    # 8 o'clock is 8 o'clock before and after
    everyday = Calendar(frozenset(range(7)), '08:00', '18:00', frozenset(), ZONE)
    assert worked(at(2026, 3, 28, 17), at(2026, 3, 29, 9), everyday) == 2 * HOUR


def test_pauses_are_not_worked():
    assert worked(0, 100, None, [(10, 20), (15, 30), (90, None)]) == 70


def test_settings_are_stored_and_checked():
    targets = {1: {'acknowledge': 900, 'resolve': 14400, 'service_hours': False}}
    assert load_targets(save_targets(targets)) == targets
    for broken in ('', 'x', '[]', '{"9": {}}', '{"1": 5}', '{"1": {"acknowledge": -1, "resolve": "x"}}', None):
        assert load_targets(broken) == {}, broken
    calendar = Calendar(frozenset({0, 6}), '07:30', '16:00', frozenset({date(2026, 1, 1)}))
    assert load_calendar(save_calendar(calendar)) == calendar
    for broken in ('', 'x', '[]', '{"days": [9], "start": "8", "end": "", "holidays": ["x"]}'):
        assert load_calendar(broken) == Calendar()
    assert find_calendar_problem('2026-12-25, 2027-01-01') == ''
    assert '25.12.' in find_calendar_problem('2026-12-25, 25.12.')


# --- remaining time

def settings(acknowledge=10 * MINUTE, resolve=HOUR, pause_downtime=False, **others):
    return Settings({3: {'acknowledge': acknowledge, 'resolve': resolve, 'service_hours': False, **others}}, None,
                    pause_downtime)


def live(history, clock, options=None, priority=3):
    case = history.live_case('mon', '', 'a', 'disk')
    return most_urgent(evaluate(case, priority, options or settings(), clock.now))


def test_countdown(history, clock):
    observe(history, clock)
    observe(history, clock, (*DISK, {'duration': '0d 0h 2m 0s'}))
    # it counts from when the monitor says it began
    state = live(history, clock)
    assert (state['kind'], state['remaining'], state['near']) == ('acknowledge', 8 * MINUTE, False)
    assert state['text'] == 'Ack in 8m'
    for _ in range(6):
        observe(history, clock, DISK)
    assert live(history, clock)['near'] and live(history, clock)['text'] == '⚠ Ack in 2m'
    for _ in range(5):
        observe(history, clock, DISK)
    assert live(history, clock)['text'] == '⚠ Ack overdue 3m'
    # acknowledged, so now it has to be solved
    observe(history, clock, (*DISK, {'acknowledged': True}))
    assert live(history, clock)['text'] == 'Solve in 46m'
    assert live(history, clock, priority=1) is None
    observe(history, clock)
    assert history.live_case('mon', '', 'a', 'disk') is None


def test_incomplete_start_is_shown(history, clock):
    observe(history, clock, DISK)
    assert live(history, clock)['text'].startswith('~')


def test_downtime_only_counts_if_wanted(history, clock):
    down = (*DISK, {'scheduled_downtime': True})
    observe(history, clock)
    observe(history, clock, DISK)
    for _ in range(5):
        observe(history, clock, down)
    assert live(history, clock)['remaining'] == 5 * MINUTE
    paused = live(history, clock, settings(pause_downtime=True))
    assert paused['remaining'] == 9 * MINUTE and paused['text'] == 'Ack in 9m (paused)'


def test_restart_keeps_the_start(history, clock, tmp_path):
    from Nagstamon.history import History
    observe(history, clock)
    observe(history, clock, DISK)
    observe(history, clock, (*DISK, {'acknowledged': True}))
    again = History(tmp_path, clock)
    observe(again, clock, (*DISK, {'acknowledged': True}))
    assert live(again, clock)['text'] == 'Solve in 58m'
    again.stop(0)


def test_gap_makes_the_result_uncertain(history, clock):
    observe(history, clock)
    observe(history, clock, DISK)
    observe(history, clock, after=2 * HOUR)
    case, = history.cases(0, clock.now)
    states = {state['kind']: state['state'] for state in evaluate(case, 3, settings(), clock.now)}
    assert states['resolve'] == 'unknown'
    states = {state['kind']: state['state'] for state in evaluate(case, 3, settings(resolve=3 * HOUR), clock.now)}
    assert states['resolve'] == 'met'
