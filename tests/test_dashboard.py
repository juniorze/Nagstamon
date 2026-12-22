"""
numbers of the dashboard, which have to be the same as in the reports
"""

from datetime import datetime, timedelta, timezone, tzinfo

from Nagstamon.dashboard import Alert, count_alerts, make_heatmap, make_overview, make_trend, pick, split_hours
from test_history import DAY, DISK, MINUTE, clock, history, observe  # noqa: F401 - fixtures
from test_reports import CPU, HOUR, make, occurrences, Settings, summary, table

UTC = timezone.utc


class Summer(tzinfo):
    """
    the clock goes from 2:00 to 3:00 at 2026-03-29 1:00 UTC and back from 3:00 to 2:00 at 2026-10-25 1:00 UTC
    """
    def utcoffset(self, moment):
        return timedelta(hours=1) + self.dst(moment)

    def dst(self, moment):
        return timedelta(0)

    def fromutc(self, moment):
        summer = datetime(2026, 3, 29, 1) <= moment.replace(tzinfo=None) < datetime(2026, 10, 25, 1)
        return moment + timedelta(hours=2 if summer else 1)


def overview(history, since, until, monitor=''):
    return make_overview(history, since, until, monitor, Settings)


def counted(heatmap):
    return sum(cell['number'] for row in heatmap['cells'] for cell in row)


def moment(*parts):
    return datetime(*parts, tzinfo=UTC).timestamp()


# --- active alerts

ALERTS = (Alert('m', 'a', 'disk', 'CRITICAL', 1, False), Alert('m', 'a', 'cpu', 'WARNING', 3, True),
          Alert('n', 'b', '', 'DOWN', 1, False))


def test_active_alerts_are_counted():
    counts = count_alerts(ALERTS)
    assert counts['status'] == {'CRITICAL': 1, 'WARNING': 1, 'DOWN': 1}
    assert counts['priority'] == {1: 2, 3: 1}
    assert counts['monitor'] == {'m': 2, 'n': 1}
    assert counts['unhandled'] == {'m': 1, 'n': 1}


def test_every_number_leads_to_its_alerts():
    for kind in ('status', 'priority', 'monitor'):
        for value, number in count_alerts(ALERTS)[kind].items():
            assert len(pick(ALERTS, (kind, value))) == number
    # the most important ones first
    assert [alert.status for alert in pick(ALERTS, None)] == ['DOWN', 'CRITICAL', 'WARNING']


# --- heatmap

def test_hours_are_split():
    begin = moment(2026, 12, 14, 9, 30)
    assert list(split_hours(begin, begin + 2 * HOUR, UTC)) == [((0, 9), 1800), ((0, 10), 3600), ((0, 11), 1800)]


def test_hours_follow_the_clock_change():
    zone = Summer()
    spring = dict(split_hours(moment(2026, 3, 29, 0), moment(2026, 3, 29, 3), zone))
    assert spring == {(6, 1): 3600, (6, 3): 3600, (6, 4): 3600}
    autumn = list(split_hours(moment(2026, 10, 25, 0), moment(2026, 10, 25, 3), zone))
    assert autumn == [((6, 2), 3600), ((6, 2), 3600), ((6, 3), 3600)]


def test_heatmap_knows_what_nobody_observed():
    since = moment(2026, 12, 14, 8)
    heatmap = make_heatmap([since + 60, since + 70], 1, {'m': [(since, since + HOUR), (since + 2 * HOUR,
                                                                                    since + 2.5 * HOUR)]},
                           since, since + 4 * HOUR, UTC)
    monday = heatmap['cells'][0]
    assert (monday[8]['number'], monday[8]['observed']) == (2, 1)
    assert (monday[9]['number'], monday[9]['observed']) == (0, 0)
    assert (monday[10]['number'], monday[10]['observed']) == (0, 0.5)
    # not even a part of the period
    assert monday[12]['observed'] is None and heatmap['cells'][1][8]['observed'] is None
    assert heatmap['unknown'] == 1


def test_zone_moves_the_cells():
    since = moment(2026, 12, 14, 0)
    spans = {'m': [(since, since + DAY)]}
    heatmap = make_heatmap([since + 60], 0, spans, since, since + DAY, timezone(timedelta(hours=-3)))
    assert heatmap['cells'][6][21]['number'] == 1


# --- trend

def test_trend_counts_days_or_hours_and_knows_what_nobody_observed():
    since = moment(2026, 12, 14, 12)
    spans = {'m': [(since, since + DAY)]}
    trend = make_trend([since + 60, since + 70, since + DAY], spans, since, since + 2 * DAY, UTC)
    assert trend == [{'begin': '2026-12-14', 'number': 2, 'observed': 1}, {'begin': '2026-12-15', 'number': 1, 'observed': 0.5},
                     {'begin': '2026-12-16', 'number': 0, 'observed': 0}]
    trend = make_trend([since + HOUR], spans, since, since + DAY, UTC)
    assert len(trend) == 24 and [entry['begin'] for entry in trend if entry['number']] == ['2026-12-14 13:00']


def test_trend_has_every_day_once_when_the_clock_changes():
    trend = make_trend([], {}, moment(2026, 3, 27), moment(2026, 4, 1), Summer())
    assert [entry['begin'] for entry in trend] == [f'2026-03-{day}' for day in range(27, 32)] + ['2026-04-01']
    trend = make_trend([], {}, moment(2026, 10, 24, 12), moment(2026, 10, 25, 12), Summer())
    # the hour which comes twice is told once
    assert len(trend) == len({entry['begin'] for entry in trend}) == 23


# --- history

def test_numbers_are_those_of_the_reports(history, clock):
    observe(history, clock, CPU)
    since = clock.now - 1
    for _ in range(3):
        observe(history, clock, CPU, DISK)
        observe(history, clock, CPU, (*DISK, {'acknowledged': True}))
        observe(history, clock, CPU)
    until = clock.now + 1
    found = overview(history, since, until)
    shift = summary(make(history, 'shift', since, until))
    assert found['numbers'] == shift
    ranking = make(history, 'recurrence', since, until)
    assert found['ranking'] == ranking['tables'][0]
    assert found['response']['rows'] == make(history, 'response', since, until)['tables'][0]['rows']
    assert found['coverage'] == ranking['coverage']
    for zone in ('local', 'utc'):
        new, acknowledged = found['heatmaps']['new', zone], found['heatmaps']['acknowledged', zone]
        assert counted(new) + new['unknown'] == sum(occurrences(ranking).values()) == 3
        assert counted(acknowledged) + acknowledged['unknown'] == shift['Acknowledged'] == 3
        assert new['unknown'] == acknowledged['unknown'] == 0
        assert sum(entry['number'] for entry in found['trends']['new', zone]) == 3
        assert sum(entry['number'] for entry in found['trends']['acknowledged', zone]) == 3


def test_hour_of_what_came_in_a_gap_is_unknown(history, clock):
    observe(history, clock)
    since = clock.now - 1
    observe(history, clock, DISK, after=5 * HOUR)
    observe(history, clock, (*DISK, {'acknowledged': True}), after=5 * HOUR)
    found = overview(history, since, clock.now + 1)
    for metric in ('new', 'acknowledged'):
        heatmap = found['heatmaps'][metric, 'utc']
        assert (counted(heatmap), heatmap['unknown']) == (0, 1)


def test_monitor_is_respected(history, clock):
    since = clock.now
    for monitor in ('mon', 'other'):
        observe(history, clock, monitor=monitor)
        observe(history, clock, DISK, monitor=monitor)
    assert counted(overview(history, since, clock.now + 1)['heatmaps']['new', 'utc']) == 2
    assert counted(overview(history, since, clock.now + 1, 'mon')['heatmaps']['new', 'utc']) == 1


def test_nothing_was_observed(history, clock):
    found = overview(history, clock.now - DAY, clock.now)
    assert found['coverage'] == 'nothing observed'
    # unknown is not zero
    assert {cell['observed'] for row in found['heatmaps']['new', 'utc']['cells'] for cell in row} <= {0, None}
