"""
who is on call and whom an escalation tells, with clock and calendar of the test
"""

from datetime import date, datetime
import json
from zoneinfo import ZoneInfo

import pytest

from Nagstamon.alert_marks import get_marks
from Nagstamon.catalog import CatalogError
from Nagstamon.oncall import check, describe_system, escalate, export, find_person, get_oncall, plan, read
from test_deliveries import collect, Item  # noqa: F401 - a fixture

PEOPLE = [{'name': 'ana', 'chat': '11'}, {'name': 'bob', 'chat': '12'}, {'name': 'eva', 'chat': '13'},
          {'name': 'kim', 'chat': ''}]


def schedule(**others):
    return {'name': 'N1', 'zone': 'America/Sao_Paulo', 'start': '2026-01-05 08:00', 'days': 7,
            'people': ['ana', 'bob'], **others}


def make(*schedules, people=PEOPLE, policies=(), mode='off'):
    return check({'schema': 1, 'mode': mode, 'people': people, 'schedules': list(schedules) or [schedule()],
                  'policies': list(policies)})


def policy(*levels, **others):
    return {'name': 'P', 'priorities': [1, 2], 'levels': [{'minutes': minutes, 'to': to} for minutes, to in levels],
            **others}


def at(text, zone='America/Sao_Paulo', fold=0):
    return datetime.strptime(text, '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo(zone), fold=fold).timestamp()


def who(data, text, holidays=frozenset(), **others):
    return find_person(data, data['schedules'][0], at(text, **others), holidays)


def test_turns():
    data = make()
    for text, name in (('2026-01-05 07:59', ''), ('2026-01-05 08:00', 'ana'), ('2026-01-12 07:59', 'ana'),
                       ('2026-01-12 08:00', 'bob'), ('2026-01-19 08:00', 'ana')):
        assert who(data, text)[0] == name, text


def test_somebody_stands_in_and_reserve():
    people = [{'name': 'ana', 'chat': '1', 'absent': [{'start': '2026-01-06 00:00', 'end': '2026-01-08 00:00'}]},
              *PEOPLE[1:]]
    data = make(schedule(reserve='eva', instead=[
        {'person': 'bob', 'start': '2026-01-09 00:00', 'end': '2026-01-10 00:00'}]), people=people)
    assert who(data, '2026-01-06 12:00') == ('eva', 'reserve, because ana is absent')
    assert who(data, '2026-01-08 00:00')[0] == 'ana' and who(data, '2026-01-09 12:00') == ('bob', 'stands in')
    data = make(people=people)
    assert who(data, '2026-01-06 12:00') == ('', 'ana is absent and there is no reserve')


def test_hours_and_holidays():
    data = make(schedule(windows=[{'days': 'mon-fri', 'from': '08:00', 'to': '18:00'},
                                  {'days': 'fri', 'from': '22:00', 'to': '06:00'}]))
    holidays = {date(2026, 1, 13)}
    for text, name in (('2026-01-06 08:00', 'ana'), ('2026-01-06 18:00', ''), ('2026-01-10 05:59', 'ana'),
                       ('2026-01-10 06:00', ''), ('2026-01-11 05:00', ''), ('2026-01-13 12:00', '')):
        assert who(data, text, holidays)[0] == name, text
    data = make(schedule(windows=[{'days': 'holiday', 'from': '00:00', 'to': '00:00'}]))
    assert who(data, '2026-01-13 12:00', holidays)[0] == 'bob' and who(data, '2026-01-14 12:00', holidays)[0] == ''
    data = make(schedule(windows=[{'days': 'sat-mon', 'from': '00:00', 'to': '00:00'}]))
    assert [who(data, f'2026-01-{day:02} 12:00')[0] for day in (9, 10, 11, 12, 13)] == ['', 'ana', 'ana', 'bob', '']


def test_turn_begins_at_the_same_hour_after_the_clock_changed():
    # Berlin: summer time began at 2026-03-29, winter time at 2026-10-25
    data = make(schedule(zone='Europe/Berlin', start='2026-03-23 08:00'))
    zone = {'zone': 'Europe/Berlin'}
    assert who(data, '2026-03-30 07:59', **zone)[0] == 'ana' and who(data, '2026-03-30 08:00', **zone)[0] == 'bob'
    parts = plan(data, data['schedules'][0], at('2026-03-23 08:00', **zone), 14)
    assert [part[2] for part in parts][:2] == ['ana', 'bob'] and (parts[0][1] - parts[0][0]) / 3600 == 7 * 24 - 1


def test_hour_which_comes_twice():
    data = make(schedule(zone='Europe/Berlin', start='2026-10-01 00:00', days=100, windows=[
        {'days': 'sun', 'from': '00:00', 'to': '02:30'}]))
    begin = at('2026-10-25 00:00', zone='Europe/Berlin')
    parts = plan(data, data['schedules'][0], begin, 1)
    assert [(part[2], (part[1] - part[0]) / 3600) for part in parts] == [
        ('ana', 2.5), ('', 0.5), ('ana', 0.5), ('', 20.5)]


def test_plan_shows_gaps_without_holes():
    data = make(schedule(windows=[{'days': 'mon-fri', 'from': '08:00', 'to': '18:00'}],
                         instead=[{'person': 'eva', 'start': '2026-01-06 09:15', 'end': '2026-01-06 10:00'},
                                  {'person': 'eva', 'start': '1950-01-01 00:00', 'end': '1950-01-02 00:00'}]))
    begin = at('2026-01-05 00:00')
    parts = plan(data, data['schedules'][0], begin, 7)
    assert parts[0][0] == begin and parts[-1][1] == begin + 7 * 86400
    assert all(before[1] == after[0] for before, after in zip(parts, parts[1:]))
    assert [part[2] for part in parts[:6]] == ['', 'ana', '', 'ana', 'eva', 'ana']
    assert parts[-1][2:] == ('', 'nobody is planned at this time')


@pytest.mark.parametrize('wrong, text', (
    ({'schedules': [schedule(zone='Mars/City')]}, 'time zone'), ({'schedules': [schedule(people=[])]}, 'nobody'),
    ({'schedules': [schedule(people=['joe'])]}, 'joe is not'), ({'schedules': [schedule(days=0)]}, 'whole number'),
    ({'schedules': [schedule(name='ana')]}, 'used twice'), ({'schedules': [schedule(start='now')]}, '2026-12-31'),
    ({'schedules': [schedule(windows=[{'days': 'someday', 'from': '08:00', 'to': '09:00'}])]}, 'days look'),
    ({'schedules': [schedule(instead=[{'person': 'ana', 'start': '2026-01-02 00:00', 'end': '2026-01-01 00:00'}])]},
     'end after'), ({'people': [{'name': 'x', 'chat': '@x'}]}, 'number'), ({'mode': 'yes'}, 'mode'),
    ({'policies': [policy()]}, 'levels'), ({'policies': [policy((5, 'N1'), (5, 'ana'))]}, 'later'),
    ({'policies': [policy((5, 'x'))]}, 'neither'), ({'policies': [policy((5, 'N1'), priorities=[])]}, 'priority'),
    ({'schema': 2}, 'version')))
def test_wrong_ones_are_refused(wrong, text):
    with pytest.raises(CatalogError, match=text):
        check({'schema': 1, 'people': PEOPLE, 'schedules': [schedule()], **wrong})


def test_file(tmp_path):
    oncall = get_oncall(str(tmp_path))
    assert oncall.load()['mode'] == 'off'
    data = make(schedule(systems=['shop']), mode='notify')
    oncall.save(data)
    assert oncall.load() == data and oncall.get_chats() == {'11', '12', '13'}
    assert describe_system(data, 'shop', at('2026-01-06 08:00')) == ['N1: ana (has the turn)']
    export(tmp_path / 'out.json', data)
    shared = read(tmp_path / 'out.json')
    assert shared['mode'] == 'off' and {person['chat'] for person in shared['people']} == {''}
    oncall.path.write_text('{broken')
    assert oncall.load()['mode'] == 'off' and oncall.problem
    with pytest.raises(CatalogError, match='not changed'):
        oncall.save(data)
    assert oncall.path.read_text() == '{broken'


def levels(found):
    return [(step['level'], step['person'] and step['person']['name']) for step in found]


def test_levels():
    data = make(policies=[policy((5, 'N1'), (15, 'kim'), (30, 'eva'))])
    rules, moment = data['policies'][0], at('2026-01-06 08:00')
    assert escalate(data, rules, 0, 299, moment) == []
    assert levels(escalate(data, rules, 0, 300, moment)) == [(1, 'ana')]
    assert escalate(data, rules, 1, 899, moment) == []
    # kim can not be reached, so eva does not wait
    assert levels(escalate(data, rules, 1, 900, moment)) == [(2, None), (3, 'eva')]
    assert escalate(data, rules, 3, 99999, moment) == []


NOTIFY = {'webhook_enabled': False, 'telegram_enabled': True, 'telegram_bot_token': 't', 'telegram_chat_ids': '5',
          'sla_calendar': ''}


def prepare(collect, tmp_path, *steps, mode='notify', **others):  # noqa: F811
    # the turn began long before the clock of the test
    data = make(schedule(zone='', start='1970-01-02 00:00', days=366, people=['ana']), mode=mode,
                policies=[policy(*steps, **others)])
    get_oncall(str(tmp_path)).save(data)
    collect(**NOTIFY)
    return lambda: [entry['result'] for entry in get_oncall(str(tmp_path)).log()]


def sent(collect):  # noqa: F811
    return [(row['target'], row['payload']['text'].split(':')[0]) for row in reversed(collect.queue.latest(100))]


def test_tells_until_somebody_cares(collect, tmp_path):  # noqa: F811
    log = prepare(collect, tmp_path, (10, 'N1'), (20, 'bob'))
    collect.queue.clock_.now = 10 * 86400
    bad = Item('h', 'disk', 'CRITICAL')
    collect()
    collect(bad)
    assert collect(bad, after=599) == []
    assert len(collect(bad, after=1)) == 1 and collect(bad, after=10) == []
    bad.acknowledged = True
    collect(bad, after=600)
    bad.acknowledged = False
    # it begins again
    assert collect(bad, after=590) == []
    collect(bad)
    collect(bad, after=600)
    assert sent(collect) == [('11', 'Escalation 1 of 2'), ('11', 'Escalation 1 of 2'), ('12', 'Escalation 2 of 2')]
    assert log() == ['sent to the Telegram queue'] * 3
    assert 'text' not in get_oncall(str(tmp_path)).log()[0]


def test_responsible_stops_it(collect, tmp_path):  # noqa: F811
    prepare(collect, tmp_path, (10, 'bob'))
    bad = Item('h', 'disk', 'CRITICAL')
    collect(bad)
    get_marks(str(tmp_path)).set_responsible([('m', 'h', 'disk')], 'eva')
    assert collect(bad, after=800) == [] and sent(collect) == []
    get_marks(str(tmp_path)).set_responsible([('m', 'h', 'disk')], '')


def test_time_without_nagstamon_does_not_count(collect, tmp_path):  # noqa: F811
    prepare(collect, tmp_path, (10, 'bob'))
    bad = Item('h', 'disk', 'CRITICAL')
    collect(bad)
    assert collect(bad, after=50000) == []
    assert len(collect(bad, after=600)) == 1


def test_nobody_is_reached(collect, tmp_path):  # noqa: F811
    log = prepare(collect, tmp_path, (1, 'kim'))
    bad = Item('h', 'disk', 'CRITICAL')
    collect(bad)
    text = collect(bad, after=60)[0]['text']
    assert 'Nobody on call was reached: kim has no Telegram chat' in text
    assert sent(collect)[0][0] == '5' and 'usual chats' in log()[0]


def test_simulation_sends_nothing(collect, tmp_path):  # noqa: F811
    log = prepare(collect, tmp_path, (1, 'bob'), mode='simulate')
    bad = Item('h', 'disk', 'CRITICAL')
    collect(bad, telegram_enabled=False)
    assert collect(bad, after=60) == [] and log() == ['only simulated']
    # nothing waits for a sender which never comes
    assert collect.queue.inbox == []
    again = json.loads((tmp_path / 'escalations.json').read_text(encoding='utf-8'))['entries'][0]
    assert again['person'] == 'bob' and again['priority'] == 2


def test_other_priorities_warnings_and_hidden_ones(collect, tmp_path):  # noqa: F811
    log = prepare(collect, tmp_path, (1, 'bob'), priorities=[1])
    bad, hidden = Item('h', 'disk', 'CRITICAL'), Item('h', 'x', 'DISASTER', visible=False)
    collect(bad, hidden)
    collect(bad, hidden, after=600)
    assert log() == []


def test_switched_off_telegram_is_told(collect, tmp_path):  # noqa: F811
    log = prepare(collect, tmp_path, (1, 'bob'))
    bad = Item('h', 'disk', 'CRITICAL')
    collect(bad, telegram_enabled=False)
    collect(bad, after=60)
    assert log() == ['not sent, Telegram is switched off'] and sent(collect) == []
