"""
alerts hidden by their duration or number of attempts
"""
import pytest

from Nagstamon.config import conf
from Nagstamon.numeric_filters import attempt_is_hidden, current_attempt, duration_is_hidden, duration_seconds
from Nagstamon.objects import GenericHost, GenericService, Result
from test_alert_table import run
from test_source_state import make_server


@pytest.fixture(autouse=True)
def profile(monkeypatch, tmp_path):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield
    conf.servers.pop('fake', None)


def set_filter(monkeypatch, name, operator, value, unit='minutes'):
    for key, setting in (('enabled', True), ('operator', operator), ('value', value), ('unit', unit)):
        monkeypatch.setattr(conf, f'filter_{name}_{key}', setting, raising=False)


@pytest.mark.parametrize('text, seconds', (
    # Nagios
    ('0d 0h 5m 3s', 303), ('12d  3h  0m  0s', 12 * 86400 + 3 * 3600), (' 1w 2d', 9 * 86400),
    # Zabbix
    ('3d 4h 05m 06s', 3 * 86400 + 4 * 3600 + 306), ('4h 05m 06s', 4 * 3600 + 306), ('06s', 6),
    # others
    ('45 min', 2700), ('2 hrs', 7200), ('3 days', 3 * 86400), ('12.5 sec', 12),
    # nothing to compare
    ('', None), (None, None), ('N/A', None), ('5', None), ('5 apples', None), ('12d of something', None)))
def test_duration_is_read_from_every_connector(text, seconds):
    assert duration_seconds(text) == seconds


@pytest.mark.parametrize('text, number', (
    ('1/3', 1), ('12/12', 12), (' 2 / 4 ', 2), ('3/3 #5', 3), ('2', 2),
    ('', None), (None, None), ('N/A', None), ('disk 2/3', None)))
def test_attempt_is_read_from_every_connector(text, number):
    assert current_attempt(text) == number


@pytest.mark.parametrize('operator, value, unit, duration, hidden', (
    ('less', 5, 'minutes', '0d 0h 4m 59s', True), ('less', 5, 'minutes', '0d 0h 5m 0s', False),
    ('more', 5, 'minutes', '0d 0h 5m 0s', False), ('more', 5, 'minutes', '0d 0h 5m 1s', True),
    ('less', 2, 'hours', '1h 59m 59s', True), ('less', 2, 'hours', '0d 2h 0m 0s', False),
    ('more', 1, 'days', '1d 0h 0m 1s', True), ('more', 1, 'days', '0d 23h 59m 59s', False),
    # an alert without a known duration is never hidden
    ('less', 5, 'minutes', 'N/A', False), ('more', 5, 'minutes', '', False),
    # neither is one because of a damaged configuration
    ('nonsense', 5, 'minutes', '0d 0h 1m 0s', False), ('less', 'x', 'minutes', '0d 0h 1m 0s', False),
    ('less', 5, 'years', '0d 0h 1m 0s', False)))
def test_duration_filter(monkeypatch, operator, value, unit, duration, hidden):
    set_filter(monkeypatch, 'duration', operator, value, unit)
    assert duration_is_hidden(duration, conf) is hidden
    monkeypatch.setattr(conf, 'filter_duration_enabled', False)
    assert duration_is_hidden(duration, conf) is False


@pytest.mark.parametrize('operator, value, attempt, hidden', (
    ('less', 3, '2/3', True), ('less', 3, '3/3', False), ('more', 3, '3/5', False), ('more', 3, '4/5', True),
    ('less', 3, '', False), ('less', 3, 'N/A', False)))
def test_attempt_filter(monkeypatch, operator, value, attempt, hidden):
    set_filter(monkeypatch, 'attempt', operator, value)
    assert attempt_is_hidden(attempt, conf) is hidden
    monkeypatch.setattr(conf, 'filter_attempt_enabled', False)
    assert attempt_is_hidden(attempt, conf) is False


def poll(server, *alerts):
    """
    names of the displayed alerts after the monitor reported (host, service, duration, attempt, groups)
    """
    def collect():
        server.new_hosts = {}
        for host_name, service_name, duration, attempt, groups in alerts:
            host = server.new_hosts.setdefault(host_name, GenericHost())
            host.name, host.server, host.status = host_name, server.name, 'UP'
            item = host
            if service_name:
                item = host.services[service_name] = GenericService()
                item.name = item.service = service_name
                item.host, item.server = host_name, server.name
            item.status = 'WARNING' if service_name else 'DOWN'
            item.duration, item.attempt, item.groups = duration, attempt, groups
            item.last_check, item.status_information, item.status_type = '12-13-2026 10:00:00', 'text', 'hard'
        return Result()
    server._get_status, server.init_http = collect, lambda: None
    server.get_status()
    found = server.nagitems_filtered
    return sorted([item.name for state in found['hosts'].values() for item in state] +
                  [item.name for state in found['services'].values() for item in state])


ALERTS = (('new-host', '', '0d 0h 1m 0s', '3/3', ''), ('old-host', '', '1d 0h 0m 0s', '3/3', ''),
          ('up', 'new', '0d 0h 1m 0s', '3/3', 'web'), ('up', 'old', '1d 0h 0m 0s', '3/3', 'web'),
          ('up', 'old-db', '1d 0h 0m 0s', '1/3', 'db'), ('up', 'unknown', 'N/A', 'N/A', 'db'))


def test_filters_work_on_hosts_services_and_counters(monkeypatch):
    server = make_server()
    assert len(poll(server, *ALERTS)) == 6

    set_filter(monkeypatch, 'duration', 'less', 5)
    assert poll(server, *ALERTS) == ['old', 'old-db', 'old-host', 'unknown']
    assert (server.down, server.warning) == (1, 3)

    set_filter(monkeypatch, 'attempt', 'less', 2)
    assert poll(server, *ALERTS) == ['old', 'old-host', 'unknown']

    # together with the filter for groups
    monkeypatch.setattr(conf, 're_groups_enabled', True)
    monkeypatch.setattr(conf, 're_groups_pattern', 'web')
    assert poll(server, *ALERTS) == ['old-host', 'unknown']


@pytest.mark.parametrize('server_type', ('Zabbix', 'ZabbixProblemBased', 'Dynatrace'))
def test_monitors_without_attempts_are_not_filtered_by_them(monkeypatch, server_type):
    set_filter(monkeypatch, 'attempt', 'less', 3)
    server = make_server(server_type=server_type)
    assert poll(server, ('up', 'problem', '0d 0h 1m 0s', '1/1', '')) == ['problem']


def test_settings_dialog_stores_the_filters(tmp_path):
    run('''
settings = dialogs.settings.integrations
conf.fullscreen_display = dialogs.settings.window.input_combobox_fullscreen_display.currentText()
assert conf.filter_duration_enabled is False and conf.filter_attempt_enabled is False
dialogs.settings.show_filters()
duration, attempt = settings.duration_filter, settings.attempt_filter
tab = dialogs.settings.window.tab_filters
assert dialogs.settings.window.tabs.currentWidget() is tab and tab.isAncestorOf(duration.enabled)
assert not duration.value.isEnabled() and not attempt.value.isEnabled()
duration.enabled.setChecked(True)
duration.operator.setCurrentIndex(duration.operator.findData('more'))
duration.value.setValue(2)
duration.unit.setCurrentIndex(duration.unit.findData('days'))
attempt.enabled.setChecked(True)
attempt.value.setValue(3)
assert duration.value.isEnabled() and attempt.value.isEnabled()
dialogs.settings.ok()
saved = open(conf.configfile).read()
for line in ('filter_duration_enabled = True', 'filter_duration_operator = more', 'filter_duration_value = 2',
             'filter_duration_unit = days', 'filter_attempt_enabled = True', 'filter_attempt_operator = less',
             'filter_attempt_value = 3'):
    assert line in saved, (line, saved)
# what was not saved is forgotten
dialogs.settings.show_filters()
duration.value.setValue(9)
dialogs.settings.cancel()
dialogs.settings.show_filters()
assert duration.value.value() == 2 and duration.operator.currentData() == 'more'
''', tmp_path)
