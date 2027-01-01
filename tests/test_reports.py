"""
recurrence, response times, availability and shift report out of the local history
"""

import csv
import io
import json
import sqlite3
from datetime import datetime

import pytest

from Nagstamon import history as history_module
from Nagstamon import report_files, reports
from Nagstamon.history import GAP_SECONDS, History
from Nagstamon.priority import save_rules
from Nagstamon.sla import save_targets
from test_history import DAY, DISK, MINUTE, alerts, clock, history, observe  # noqa: F401 - fixtures

HOUR = 3600
CPU = ('b', 'cpu', 'CRITICAL', 'busy')


class Settings:
    priority_rules = sla_targets = sla_calendar = ''
    sla_pause_downtime = False


def make(history, kind, since, until, monitor='', settings=Settings):
    return reports.make_report(history, kind, since, until, monitor, settings)


def table(report, title):
    found = next(table for table in report['tables'] if table['title'].startswith(title))
    return [dict(zip(found['headers'], row)) for row in found['rows']]


def summary(report):
    return {row['What']: row['Number'] for row in table(report, 'Summary')}


def occurrences(report, title='Alerts'):
    return {tuple(row[key] for key in ('Monitor', 'Host', 'Service') if key in row): row['Occurrences']
            for row in table(report, title)}


# --- observed time

def test_coverage_has_gaps(history, clock):
    for _ in range(5):
        observe(history, clock)
    first = clock.now - 4 * MINUTE
    middle = clock.now
    observe(history, clock, after=HOUR)
    observe(history, clock)
    assert history.coverage(first - DAY, clock.now) == {'mon': [(first, middle), (middle + HOUR, clock.now)]}
    # only the part within the period
    assert history.coverage(first + 10, first + 70) == {'mon': [(first + 10, first + 70)]}


def test_slow_polling_is_no_gap(history, clock):
    history.gap = 2 * HOUR
    observe(history, clock)
    observe(history, clock, after=HOUR)
    assert history.coverage(0, clock.now) == {'mon': [(clock.now - HOUR, clock.now)]}


def test_removed_incidents_are_not_covered(history, clock):
    """
    otherwise the missing ones would look like good times
    """
    start = clock.now
    for day in range(40):
        observe(history, clock, DISK, after=HOUR)
        observe(history, clock)
    history.prune(1, 200)
    assert history.coverage(0, clock.now)['mon'][0][0] >= clock.now - DAY > start


def test_history_of_the_first_version_is_migrated(tmp_path, clock):
    db = sqlite3.connect(tmp_path / history_module.DATABASE)
    db.executescript(f'{history_module.MIGRATIONS[0]}; PRAGMA user_version = 1;')
    db.execute("INSERT INTO monitors VALUES ('mon', ?)", (clock.now,))
    db.commit()
    db.close()
    history = History(tmp_path, clock)
    observe(history, clock, DISK)
    assert history.coverage(0, clock.now) == {'mon': [(clock.now, clock.now)]}
    history.clear()
    assert history.coverage(0, clock.now) == {}
    history.stop(clock.now)


# --- recurrence

def test_recurrence_counts_returns_only(history, clock):
    observe(history, clock, CPU)
    since = clock.now - 1
    for number in range(3):
        observe(history, clock, CPU, DISK)
        # neither collections, states nor messages count
        observe(history, clock, CPU, ('a', 'disk', 'CRITICAL', f'full {"x" * number}'))
        observe(history, clock, CPU)
    observe(history, clock, CPU, ('c', 'disk', 'WARNING', 'full'))
    report = make(history, 'recurrence', since, clock.now + 1)
    assert occurrences(report) == {('mon', 'a', 'disk'): 3, ('mon', 'c', 'disk'): 1}
    assert occurrences(report, 'Services') == {('disk',): 4}
    assert occurrences(report, 'Hosts') == {('mon', 'a'): 3, ('mon', 'c'): 1}
    assert occurrences(report, 'Monitors') == {('mon',): 4}
    # it was there before anybody looked
    assert any('1 alert' in note and 'not counted' in note for note in report['notes'])
    # the same number comes out of the stored events
    assert history.read("SELECT COUNT(*) FROM events WHERE kind = 'opened' AND not_before IS NOT NULL") == [(4,)]


def test_new_problem_of_the_same_name_is_an_occurrence(history, clock):
    observe(history, clock)
    observe(history, clock, (*DISK, {'eventid': '1'}))
    observe(history, clock, (*DISK, {'eventid': '2'}))
    assert occurrences(make(history, 'recurrence', 0, clock.now + 1)) == {('mon', 'a', 'disk'): 2}


def test_recurrence_respects_period_and_monitor(history, clock):
    for monitor in ('mon', 'other'):
        observe(history, clock, monitor=monitor)
        observe(history, clock, DISK, monitor=monitor)
        observe(history, clock, monitor=monitor)
    middle = clock.now
    observe(history, clock, DISK)
    assert occurrences(make(history, 'recurrence', 0, middle + 1)) == {('mon', 'a', 'disk'): 1,
                                                                       ('other', 'a', 'disk'): 1}
    assert occurrences(make(history, 'recurrence', middle, clock.now + 1)) == {('mon', 'a', 'disk'): 1}
    assert occurrences(make(history, 'recurrence', 0, clock.now + 1, 'mon')) == {('mon', 'a', 'disk'): 2}


def test_coverage_is_always_told(history, clock):
    observe(history, clock)
    for _ in range(10):
        observe(history, clock)
    for kind in reports.REPORTS:
        report = make(history, kind, clock.now - 20 * MINUTE, clock.now)
        assert table(report, 'Observed')[0]['Observed'] == '50.00 %', kind
        assert report['coverage'] == '50.00 %'
    # nothing at all
    report = make(history, 'shift', DAY, 2 * DAY)
    assert report['coverage'] == 'nothing observed'


# --- response times

def test_response_times(history, clock):
    observe(history, clock)
    # acknowledged after 2 minutes, over after 4
    observe(history, clock, DISK, CPU)
    observe(history, clock, DISK, CPU)
    observe(history, clock, (*DISK, {'acknowledged': True}), CPU)
    observe(history, clock, (*DISK, {'acknowledged': True}), CPU)
    # the other one after 4 minutes without anybody, a third one stays
    observe(history, clock, ('c', 'disk', 'WARNING', 'full'))
    row = table(make(history, 'response', 0, clock.now + 1), 'Response')[-1]
    assert row['Priority'] == 'All' and row['Alerts'] == 3
    assert (row['Acknowledged'], row['Mean time to acknowledge']) == (1, '0:02:00')
    assert (row['Recovered'], row['Mean time to recover'], row['Median time to recover']) == (2, '0:04:00', '0:04:00')
    assert row['Still open'] == 1


def test_unknown_times_are_left_out(history, clock):
    observe(history, clock, (*DISK, {'acknowledged': True}))
    observe(history, clock)
    observe(history, clock, CPU)
    # it recovered somewhere in between
    observe(history, clock, after=GAP_SECONDS + 1)
    row = table(make(history, 'response', 0, clock.now + 1), 'Response')[-1]
    assert (row['Acknowledged'], row['Mean time to acknowledge'], row['Median time to acknowledge']) == (1, '-', '-')
    assert (row['Recovered'], row['Mean time to recover'], row['Not measurable']) == (2, '-', 2)


def test_response_times_know_the_sla(history, clock):
    class WithTargets(Settings):
        sla_targets = save_targets({3: {'acknowledge': 90, 'resolve': 3600, 'service_hours': False}})
    observe(history, clock)
    observe(history, clock, DISK)
    observe(history, clock, DISK)
    observe(history, clock, (*DISK, {'acknowledged': True}))
    observe(history, clock)
    row = table(make(history, 'response', 0, clock.now + 1, settings=WithTargets), 'SLA')[0]
    assert (row['Priority'], row['Target'], row['Met'], row['Missed']) == ('P3', 'Acknowledge within 0:01:30', 0, 1)
    row = table(make(history, 'response', 0, clock.now + 1, settings=WithTargets), 'SLA')[1]
    assert (row['Target'], row['Met'], row['Missed']) == ('Resolve within 1:00:00', 1, 0)


# --- availability

def test_availability(history, clock):
    observe(history, clock)
    since = clock.now
    for _ in range(10):
        observe(history, clock, CPU, DISK)
    for _ in range(10):
        observe(history, clock)
    rows = {row['Host']: row for row in table(make(history, 'availability', since, clock.now), 'Availability')}
    # first seen after one minute, gone after eleven
    assert (rows['b']['Availability'], rows['b']['Unavailable'], rows['b']['Observed']) == ('50.00 %', '0:10:00',
                                                                                           '100.00 %')
    # a warning still works
    assert rows['a']['Availability'] == '100.00 %'


def test_availability_leaves_out_downtime_gaps_and_unknown(history, clock):
    observe(history, clock)
    since = clock.now
    for _ in range(5):
        observe(history, clock, CPU)
    for _ in range(5):
        observe(history, clock, (*CPU, {'scheduled_downtime': True}))
    for _ in range(5):
        observe(history, clock, ('b', 'cpu', 'UNKNOWN', 'no answer'))
    observe(history, clock, after=HOUR)
    for _ in range(4):
        observe(history, clock)
    row = table(make(history, 'availability', since, clock.now), 'Availability')[0]
    # seen 1..6 as critical, 6..16 not counted, then an hour of which nothing is known and 4 fine minutes
    assert (row['Unavailable'], row['Not counted']) == ('0:05:00', '0:09:00')
    assert row['Availability'] == '50.00 %' and float(row['Observed'].split()[0]) < 25


def test_availability_never_looks_perfect_if_it_is_not():
    assert reports.percent(99999, 100000) == '99.99 %' and reports.percent(5, 5) == '100.00 %'
    assert reports.percent(0, 0) == '-'


# --- shift report

def test_shift_totals_fit(history, clock):
    observe(history, clock)
    observe(history, clock, DISK)
    since = clock.now + 1
    observe(history, clock, DISK, CPU)
    observe(history, clock, ('a', 'disk', 'CRITICAL', 'full'), (*CPU, {'acknowledged': True}))
    history.record_action('mon', 'b', 'cpu', 'acknowledge', 'ana', 'on it', 'sent')
    history.record_action('mon', 'a', 'disk', 'recheck', 'automatic_downtime', '', 'confirmed')
    observe(history, clock, ('c', 'mem', 'WARNING', 'swaps'), (*CPU, {'acknowledged': True}))
    report = make(history, 'shift', since, clock.now + 1)
    numbers = summary(report)
    assert numbers == {'Open at the beginning': 1, 'New': 2, 'First seen, may be older': 0, 'Acknowledged': 1,
                       'Status changes': 1, 'Changed messages': 0, 'Recovered or not reported anymore': 1,
                       'Open at the end': 2}
    assert [row['Host'] for row in table(report, 'Open at the end')] == ['b', 'c']
    assert [row['Host'] for row in table(report, 'Recovered')] == ['a']
    actions = {(row['Action'], row['By'], row['Outcome']): row['Number'] for row in table(report, 'Actions')}
    assert actions == {('Acknowledge', 'ana', 'sent'): 1, ('Recheck', 'automatic_downtime', 'confirmed'): 1}
    # what monitors and people wrote does not belong into a report which gets passed on
    assert 'on it' not in json.dumps(report) and 'swaps' not in json.dumps(report)


def test_report_of_the_past_ignores_what_came_later(history, clock):
    observe(history, clock)
    observe(history, clock, DISK)
    until = clock.now + 1
    observe(history, clock, (*DISK, {'acknowledged': True}))
    observe(history, clock)
    report = make(history, 'shift', 0, until)
    assert summary(report)['Open at the end'] == 1 and summary(report)['Acknowledged'] == 0


def test_shift_without_anything(history, clock):
    report = make(history, 'shift', clock.now, clock.now + HOUR)
    assert set(summary(report).values()) == {0}


def test_adjusted_priority_counts_in_reports(history, clock):
    class WithRules(Settings):
        priority_rules = save_rules([{'monitor': '', 'host': '^a$', 'service': '', 'impact': 'high'}])
    observe(history, clock)
    observe(history, clock, DISK, CPU)
    history.record_action('mon', 'b', 'cpu', 'priority', 'window', 'P5: only a test system', 'confirmed')
    history.flush(5)
    rows = table(make(history, 'shift', 0, clock.now + 1, settings=WithRules), 'Open at the end')
    assert {row['Host']: row['Priority'] for row in rows} == {'a': 'P2', 'b': 'P5'}
    history.record_action('mon', 'b', 'cpu', 'priority', 'window', 'automatic', 'confirmed')
    history.flush(5)
    rows = table(make(history, 'shift', 0, clock.now + 1), 'Open at the end')
    assert {row['Host']: row['Priority'] for row in rows} == {'a': 'P3', 'b': 'P2'}


# --- files

HOSTILE = ('=cmd()', '+1', '-1', '@x', '\tx', ' =x', '<b>"ação";,\n')


def hostile_report():
    return {'title': 'Test', 'period': 'now', 'time_zone': 'UTC', 'generated': 'now', 'monitor': 'all',
            'coverage': '0.00 %', 'notes': ['=note'],
            'tables': [{'title': 'One', 'headers': ['Name', 'Number'], 'alerts': None,
                        'rows': [[text, -5] for text in HOSTILE]}]}


def test_csv_has_no_formulas():
    data = report_files.to_csv(hostile_report())
    assert data.startswith(b'\xef\xbb\xbf')
    rows = list(csv.reader(io.StringIO(data.decode('utf-8-sig'), newline='')))
    cells = [row for row in rows if len(row) == 2 and row[1] == '-5']
    assert [cell[0] for cell in cells] == ["'" + text for text in HOSTILE[:-1]] + [HOSTILE[-1]]
    assert ["'=note"] in [row[1:] for row in rows]


def test_json_is_complete():
    data = json.loads(report_files.to_json(hostile_report()))
    assert data['tables'][0]['rows'][0] == ['=cmd()', -5] and data['time_zone'] == 'UTC'


def test_html_is_escaped_and_limited():
    report = hostile_report()
    text = report_files.to_html(report)
    assert '<b>"' not in text and '&lt;b&gt;' in text
    report['tables'][0]['rows'] *= 100
    text = report_files.to_html(report, limit=10)
    assert text.count('=cmd()') == 2 and '690 more' in text


def test_broken_export_leaves_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / 'report.csv'
    report_files.write(path, b'old')

    def full(*_):
        raise OSError('disk full')
    monkeypatch.setattr(report_files.os, 'fsync', full)
    with pytest.raises(OSError):
        report_files.write(path, b'new')
    assert path.read_bytes() == b'old' and list(tmp_path.iterdir()) == [path]


def test_period_is_told_with_time_zone(history, clock):
    report = make(history, 'shift', clock.now, clock.now + HOUR)
    assert datetime.fromtimestamp(clock.now).strftime('%Y-%m-%d %H:%M') in report['period']
    assert report['time_zone'].startswith('UTC')


def test_copied_text_is_tab_separated_and_complete():
    report = {'title': 'Recurrence', 'period': 'p', 'time_zone': 'UTC', 'monitor': 'all', 'coverage': 'c',
              'generated': 'g', 'notes': ['a note'],
              'tables': [{'title': 'Ranking', 'headers': ('Host', 'Count'),
                          'rows': [(f'h{number}', number) for number in range(300)]}]}
    text = report_files.to_text(report)
    lines = text.split('\n')
    assert lines[0] == 'Recurrence' and 'Time zone\tUTC' in lines and 'Note\ta note' in lines
    assert 'Host\tCount' in lines and 'h299\t299' in lines
    # a tab or a line break inside a cell never breaks the columns
    report['tables'][0]['rows'] = [('a\tb\nc', 1)]
    assert 'a b c\t1' in report_files.to_text(report).split('\n')


def test_copied_text_has_no_formulas():
    report = hostile_report()
    report['tables'][0]['rows'].append(['"=1+1"', -5])
    lines = report_files.to_text(report).split('\n')
    cells = [line.split('\t')[0] for line in lines if line.endswith('\t-5')]
    assert cells[-1] == "'\"=1+1\"" and "Note\t'=note" in lines
    assert [cell[0] for cell in cells[:len(HOSTILE) - 1]] == ["'"] * (len(HOSTILE) - 1)
