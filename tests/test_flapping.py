"""
alerts which change all the time
"""

from types import SimpleNamespace

import pytest

from Nagstamon import flapping
from test_status_files import hosts

DISK = ('db01', 'Disk', 'CRITICAL')


@pytest.fixture
def watch():
    entry = flapping.Flapping()
    now = [0]

    def observe(*alerts, after=60, changes=4, minutes=60):
        now[0] += after
        found = hosts(*alerts)
        entry.observe('srv', found, now[0], minutes, changes)
        return {service.name: service.unstable for host in found.values() for service in host.services.values()}
    observe.entry = entry
    return observe


def test_alternation_marks_and_stability_clears(watch):
    watch()
    assert [watch(*alerts).get('Disk') for alerts in ([DISK], [], [DISK], [], [DISK])] == [0, None, 0, None, 5]
    # it stays until it has calmed down: at most half of the changes are left
    assert watch(DISK, after=56 * 60)['Disk'] == 5
    assert watch(DISK, after=60)['Disk'] == 4
    assert watch(DISK, after=2 * 60)['Disk'] == 0


def test_stable_alert_is_not_marked(watch):
    watch()
    assert not any(watch(DISK)['Disk'] for _ in range(50))


def test_first_look_is_no_change(watch):
    assert watch(DISK, changes=1)['Disk'] == 0


def test_changed_severity_counts(watch):
    watch(DISK)
    assert watch((*DISK[:2], 'WARNING'), changes=1)['Disk'] == 1


def test_what_happened_in_a_gap_is_not_guessed(watch):
    watch(DISK, changes=1)
    assert watch(after=3600, changes=1) == {}
    assert watch(DISK, after=3600, changes=1)['Disk'] == 0


def test_alerts_are_independent_and_forgotten(watch):
    watch()
    for _ in range(3):
        watch(DISK, ('db02', 'Disk', 'WARNING'))
        found = watch(('db02', 'Disk', 'WARNING'))
    assert found == {'Disk': 0}
    watch(after=2 * 3600)
    watch(after=60)
    assert not watch.entry.monitors['srv'].changes


def test_switched_off_means_no_mark():
    conf = SimpleNamespace(flapping_enabled=False, flapping_minutes=60, flapping_changes=1, update_interval_seconds=60)
    found = hosts(DISK)
    flapping.update('srv', found, conf, now=0)
    assert next(iter(found.values())).services['Disk'].unstable == 0
