import json
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode

import pytest

from Nagstamon.automatic_downtime import AutomaticDowntime, DowntimeRule, GmudRule, load_gmud_rules, save_gmud_rules
from Nagstamon.agent_api import append_action_log
from Nagstamon.config import Server, conf
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import create_server


@pytest.fixture
def setup(tmp_path, monkeypatch):
    rule = DowntimeRule(enabled=True, server='nagios-test', services=('Device deliveries',))
    monkeypatch.setattr(conf, 'automatic_downtime_rule', rule.to_config())
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    settings = Server()
    settings.name = rule.server
    settings.type = 'Nagios'
    settings.enabled = True
    settings.monitor_cgi_url = 'http://localhost/nagios/cgi-bin'
    server = create_server(settings)
    server.get_start_end = lambda host: ('2026-12-12 23:30:00', '2026-12-13 01:30:00')
    server.hosts = {'lab-host': SimpleNamespace(services={})}
    # the rules only run after a successful poll
    server.last_success = datetime(2026, 12, 12, 21)
    calls = []

    def fake_fetch(url, giveback='obj', cgi_data=None):
        calls.append(dict(cgi_data))
        return Result(status_code=200, result='Command successfully submitted to Nagios')

    server.fetch_url = fake_fetch
    return server, rule, calls, tmp_path


def service(status, *, acknowledged=False, scheduled_downtime=False):
    return SimpleNamespace(status=status, acknowledged=acknowledged, scheduled_downtime=scheduled_downtime)


@pytest.mark.parametrize('hour,minute,expected', [(21, 59, False), (22, 0, True), (0, 0, True),
                                                (5, 59, True), (6, 0, False)])
def test_window_crosses_midnight(hour, minute, expected):
    rule = DowntimeRule()
    assert rule.in_window(datetime(2026, 12, 12, hour, minute)) is expected
    assert DowntimeRule.from_config(rule.to_config()) == rule


@pytest.mark.parametrize('start,end,now,deadline', [
    ('22:00', '06:00', datetime(2026, 12, 12, 23, 30), datetime(2026, 12, 13, 6)),
    ('22:00', '06:00', datetime(2026, 12, 13, 5, 59, 45), datetime(2026, 12, 13, 6)),
    ('08:00', '18:00', datetime(2026, 12, 12, 10), datetime(2026, 12, 12, 18)),
    ('22:00', '06:00', datetime(2026, 12, 13, 6), None),
])
def test_end_of_window(start, end, now, deadline):
    assert DowntimeRule(start=start, end=end).window_end(now) == deadline


def test_previous_profile_duration_is_ignored():
    rule = DowntimeRule(enabled=True, server='nagios-test', services=('Device deliveries',))
    legacy = dict(json.loads(rule.to_config()), minutes=120)
    restored = DowntimeRule.from_config(json.dumps(legacy))
    assert restored == rule
    assert 'minutes' not in json.loads(restored.to_config())


def test_new_warning_only_schedules_fixed_service_downtime_once(setup):
    server, _, calls, directory = setup
    engine = AutomaticDowntime()

    def poll():
        engine.process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))

    items = server.hosts['lab-host'].services
    items['Device deliveries'] = service('CRITICAL')
    items['Device deliveries backup'] = service('WARNING')
    poll()
    assert not calls
    items['Device deliveries'].status = 'WARNING'
    poll()
    poll()
    assert len(calls) == 1
    assert calls[0]['cmd_typ'] == '56'
    assert calls[0]['host'] == 'lab-host'
    assert calls[0]['service'] == 'Device deliveries'
    assert parse_qs(urlencode(calls[0]))['fixed'] == ['1']
    assert calls[0]['end_time'] == '2026-12-13 06:00:00'
    assert calls[0]['com_data'] == 'Alertas comuns no turno noturno ou fins de semana, motivo: baixa movimentação.'

    items['Device deliveries'].status = 'OK'
    poll()
    items['Device deliveries'].status = 'WARNING'
    poll()
    assert len(calls) == 2
    entries = [json.loads(line) for line in (directory / 'agent_actions.log').read_text(encoding='utf-8').splitlines()]
    assert all(entry['source'] == 'automatic_downtime' for entry in entries)
    assert [entry['ok'] for entry in entries] == [None, True, None, True]
    assert entries[0]['request']['window_end'] == '2026-12-13T06:00:00'


def test_open_warnings_are_checked_when_window_opens(setup):
    server, _, calls, _ = setup
    engine = AutomaticDowntime()
    items = server.hosts['lab-host'].services

    def poll(hour):
        engine.process(server, conf, clock=lambda: datetime(2026, 12, 12, hour))

    items['Device deliveries'] = service('WARNING')
    poll(21)
    assert not calls
    poll(22)  # Warning started before the window opened.
    poll(23)
    assert len(calls) == 1


def test_warning_already_in_downtime_is_skipped(setup):
    server, _, calls, _ = setup
    server.hosts['lab-host'].services['Device deliveries'] = service('WARNING', scheduled_downtime=True)
    AutomaticDowntime().process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))
    assert not calls


def test_acknowledged_warning_is_eligible_for_downtime(setup):
    server, _, calls, _ = setup
    warning = service('WARNING', acknowledged=True)
    server.hosts['lab-host'].services['Device deliveries'] = warning
    AutomaticDowntime().process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))
    assert [call['service'] for call in calls] == ['Device deliveries']
    assert warning.acknowledged


def test_saved_rule_applies_to_open_warnings_without_resubmitting_after_reload(setup, monkeypatch):
    server, rule, calls, _ = setup
    engine = AutomaticDowntime()
    items = server.hosts['lab-host'].services
    items['Device deliveries'] = service('WARNING')
    items['Device heartbeat'] = service('WARNING')

    def clock():
        return datetime(2026, 12, 12, 23, 30)

    monkeypatch.setattr(conf, 'automatic_downtime_rule', replace(rule, enabled=False).to_config())
    engine.process(server, conf, clock=clock)
    assert not calls
    monkeypatch.setattr(conf, 'automatic_downtime_rule', rule.to_config())
    engine.process(server, conf, clock=clock)
    assert [call['service'] for call in calls] == ['Device deliveries']

    updated = replace(rule, services=('Device deliveries', 'Device heartbeat'))
    monkeypatch.setattr(conf, 'automatic_downtime_rule', updated.to_config())
    engine.process(server, conf, clock=clock)
    AutomaticDowntime().process(server, conf, clock=clock)
    assert [call['service'] for call in calls] == ['Device deliveries', 'Device heartbeat']


def test_restart_does_not_repeat_attempt_without_a_monitor_reply(setup):
    server, _, calls, directory = setup
    server.hosts['lab-host'].services['Device deliveries'] = service('WARNING')
    request = {'action': 'downtime', 'server': server.name, 'host': 'lab-host', 'service': 'Device deliveries',
               'window_end': '2026-12-13T06:00:00'}
    append_action_log(directory, request, source='automatic_downtime', pending=True)
    AutomaticDowntime().process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))
    assert not calls


def test_poll_routes_warning_to_automatic_downtime(setup, monkeypatch):
    server, _, calls, _ = setup
    server.init_http = lambda: None
    original_process = server.automatic_downtime.process
    monkeypatch.setattr(server.automatic_downtime, 'process',
                        lambda server, config: original_process(server, config,
                                                                clock=lambda: datetime(2026, 12, 12, 23)))

    def collect():
        server.new_hosts = {'lab-host': host}
        return Result()

    host = GenericHost()
    host.server = server.name
    host.name, host.status = 'lab-host', 'UP'
    item = GenericService()
    item.server, item.host, item.name, item.status = server.name, host.name, 'Device deliveries', 'OK'
    host.services[item.name] = item
    server._get_status = collect
    server.get_status()
    item.status = 'WARNING'
    server.get_status()
    assert len(calls) == 1


def test_http_ok_without_nagios_confirmation_is_logged_as_failure(setup):
    server, _, _, directory = setup
    engine = AutomaticDowntime()
    attempts = []

    def denied(info):
        attempts.append(info)
        return Result(status_code=200, result='Not authorized')

    server.set_downtime = denied
    for state in ('OK', 'WARNING', 'WARNING'):
        server.hosts['lab-host'].services['Device deliveries'] = service(state)
        engine.process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))
    assert len(attempts) == 1
    entry = json.loads((directory / 'agent_actions.log').read_text(encoding='utf-8').splitlines()[-1])
    assert entry['ok'] is False
    assert 'did not confirm' in entry['error']


@pytest.mark.parametrize('fetch_finished,expected_end', [
    (datetime(2026, 12, 13, 5, 59, 45), '2026-12-13 06:00:00'),
    (datetime(2026, 12, 13, 6), None),
])
def test_downtime_near_window_end(setup, fetch_finished, expected_end):
    server, _, calls, directory = setup
    engine = AutomaticDowntime()
    warning_at = datetime(2026, 12, 13, 5, 59, 45)
    engine.process(server, conf, clock=lambda: warning_at)
    server.get_start_end = lambda host: ('2026-12-13 05:59:45', '2026-12-13 07:59:45')
    server.hosts['lab-host'].services['Device deliveries'] = service('WARNING')
    times = iter((warning_at, warning_at, fetch_finished))
    engine.process(server, conf, clock=lambda: next(times))
    if expected_end is None:
        assert not calls
        entry = json.loads((directory / 'agent_actions.log').read_text(encoding='utf-8').splitlines()[-1])
        assert entry['error'] == 'automatic downtime window has ended'
    else:
        assert calls[0]['end_time'] == expected_end


def test_only_three_gmud_slots_are_saved_and_loaded():
    rules = tuple(GmudRule(enabled=True, server='example', number=str(number), keywords=(f'keyword {number} 🚦',),
                           end='2026-12-12T09:37:02') for number in range(4))
    saved = save_gmud_rules(rules)
    assert saved.isascii()
    assert load_gmud_rules(saved) == rules[:3]
    raw = json.loads(saved)
    raw.append(dict(raw[-1], number='extra'))
    assert load_gmud_rules(json.dumps(raw)) == rules[:3]


def test_gmud_matches_warning_and_critical_by_service_name_until_exact_deadline(setup, monkeypatch):
    server, nightly, calls, directory = setup
    monkeypatch.setattr(conf, 'automatic_downtime_rule', replace(nightly, enabled=False).to_config())
    rules = (GmudRule(enabled=True, server=server.name, number='GMUD-42', keywords=('DELIVERY', 'heartbeat'),
                      end='2026-12-12T09:37:02'),)
    monkeypatch.setattr(conf, 'gmud_downtime_rules', save_gmud_rules(rules))
    server.get_start_end = lambda host: ('2026-12-12 08:00:00', '2026-12-12 10:00:00')
    items = server.hosts['lab-host'].services
    items['Device Delivery latency'] = service('CRITICAL')
    items['Device heartbeat'] = service('WARNING', acknowledged=True)
    items['Heartbeat already handled'] = service('CRITICAL', scheduled_downtime=True)
    items['Batch Delivery metrics'] = service('UNKNOWN')
    items['Unrelated service'] = service('WARNING')
    items['Unrelated service'].status_information = 'contains heartbeat in the output only'

    def clock():
        return datetime(2026, 12, 12, 8)

    engine = AutomaticDowntime()
    engine.process(server, conf, clock=clock)
    engine.process(server, conf, clock=clock)
    AutomaticDowntime().process(server, conf, clock=clock)
    assert [call['service'] for call in calls] == ['Device Delivery latency', 'Device heartbeat']
    assert all(call['end_time'] == '2026-12-12 09:37:02' and call['com_data'] == 'GMUD-42' for call in calls)
    assert all(parse_qs(urlencode(call))['fixed'] == ['1'] for call in calls)
    audit = [json.loads(line) for line in (directory / 'agent_actions.log').read_text(encoding='utf-8').splitlines()]
    assert all(entry['source'] == 'gmud_downtime' and entry['request']['comment'] == 'GMUD-42' for entry in audit)

    items['Heartbeat after expiry'] = service('WARNING')
    engine.process(server, conf, clock=lambda: datetime(2026, 12, 12, 9, 37, 2))
    assert len(calls) == 2


def test_longest_matching_gmud_takes_precedence_over_other_gmuds_and_night_rule(setup, monkeypatch):
    server, _, calls, _ = setup
    base = GmudRule(enabled=True, server=server.name, number='GMUD-1', keywords=('deliveries',),
                    end='2026-12-13T01:00:00')
    rules = (base,
             replace(base, number='GMUD-2', end='2026-12-13T05:45:12'),
             replace(base, number='GMUD-3', server='another-monitor', end='2026-12-13T09:30:00'))
    monkeypatch.setattr(conf, 'gmud_downtime_rules', save_gmud_rules(rules))
    server.hosts['lab-host'].services['Device deliveries'] = service('WARNING')
    AutomaticDowntime().process(server, conf, clock=lambda: datetime(2026, 12, 12, 23, 30))
    assert [(call['com_data'], call['end_time']) for call in calls] == [('GMUD-2', '2026-12-13 05:45:12')]
