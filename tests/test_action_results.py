"""
what an action on a monitor really achieved, escalations during automatic downtime and GMUD limits
everything is answered by made-up monitors
"""
import json
from datetime import datetime, timedelta

from bs4 import BeautifulSoup
import pytest

from Nagstamon.agent_api import ActionError, append_action_log, run_action
from Nagstamon.automatic_downtime import (AutomaticDowntime,
                                          DowntimeRule,
                                          GmudRule,
                                          matching_alerts,
                                          save_gmud_rules)
from Nagstamon.config import conf
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.telegram_bot import TelegramBot
from test_agent_api import DEFAULTS
from test_source_state import make_server
from test_telegram_bot import Transport, callback, message

CONFIRMED = 'Your command request was successfully submitted to Nagios for processing.'
REFUSED = "<div class='errorMessage'>Sorry, but you are not authorized to commit the specified command.</div>"
NOW = datetime(2026, 12, 12, 23, 30)


@pytest.fixture(autouse=True)
def profile(monkeypatch, tmp_path):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    monkeypatch.setattr(conf, 'automatic_downtime_rule', '')
    monkeypatch.setattr(conf, 'gmud_downtime_rules', '[]')
    yield
    conf.servers.pop('fake', None)


def add_problem(server, name='Disk', status='WARNING', **settings):
    host = server.hosts.get('db01')
    if host is None:
        host = server.hosts['db01'] = GenericHost()
        host.name, host.server, host.status = 'db01', server.name, 'UP'
    item = GenericService()
    item.host, item.name, item.server, item.status = 'db01', name, server.name, status
    for key, value in settings.items():
        setattr(item, key, value)
    host.services[name] = item
    return item


def monitor(server_type='Nagios', answer=None):
    server = make_server(server_type=server_type)
    server.last_success = datetime.now()
    server.sent = []

    def fetch_url(url, giveback='obj', cgi_data=None, **kwargs):
        server.sent.append(cgi_data)
        return answer

    server.fetch_url = fetch_url
    server.get_start_end = lambda host: ('2026-12-12 23:30:00', '2026-12-13 01:30:00')
    add_problem(server)
    return server


def act(server, action='acknowledge', **extra):
    return run_action({'fake': server}, {'action': action, 'server': 'fake', 'host': 'db01', 'service': 'Disk',
                                         **extra}, DEFAULTS)


def transport_error(text):
    return Result(result='ERROR', error=text, status_code=-1)


def log(directory):
    return [json.loads(line) for line in (directory / 'agent_actions.log').read_text(encoding='utf-8').splitlines()]


# --- B-002 ------------------------------------------------------------------------------

@pytest.mark.parametrize('server_type, action', [('Zabbix', 'recheck'), ('ZabbixProblemBased', 'recheck'),
                                                 ('ZabbixProblemBased', 'acknowledge'),
                                                 ('ZabbixProblemBased', 'downtime'),
                                                 ('Dynatrace', 'recheck'), ('Dynatrace', 'downtime')])
def test_unsupported_action_is_refused(server_type, action):
    server = monitor(server_type)
    with pytest.raises(ActionError, match='not supported') as error:
        act(server, action)
    assert server.sent == [] and not error.value.sent


@pytest.mark.parametrize('action', ['acknowledge', 'downtime'])
def test_nagios_confirms(action):
    result = act(monitor(answer=Result(status_code=200, result=CONFIRMED)), action)
    assert result['ok'] is True and result['outcome'] == 'confirmed'


@pytest.mark.parametrize('answer, sent', [(Result(status_code=200, result=REFUSED), True),
                                          (Result(status_code=403, result='Forbidden'), True),
                                          (transport_error('ConnectionError: ... NewConnectionError ... refused'), False)])
def test_refused_command_is_a_failure(answer, sent):
    with pytest.raises(ActionError) as error:
        act(monitor(answer=answer))
    assert error.value.sent is sent


@pytest.mark.parametrize('answer', [transport_error('ReadTimeout: Read timed out.'),
                                    transport_error("ConnectionError: ('Connection aborted.', RemoteDisconnected())"),
                                    Result(status_code=504, result='Gateway Timeout'),
                                    Result(status_code=200, result='<html>something else</html>'), None])
def test_missing_confirmation_is_unknown(answer):
    result = act(monitor(answer=answer))
    assert result['ok'] is False and result['outcome'] == 'unknown' and 'before trying again' in result['message']


@pytest.mark.parametrize('action', ['acknowledge', 'downtime'])
@pytest.mark.parametrize('answer, outcome', [
    (Result(status_code=200, result={'jsonrpc': '2.0', 'result': {'eventids': ['1']}}), 'confirmed'),
    (Result(status_code=200, result={'jsonrpc': '2.0', 'error': {'data': 'No permissions'}}), 'failed'),
    (transport_error('ReadTimeout: Read timed out.'), 'unknown')])
def test_zabbix_results(action, answer, outcome):
    server = monitor('Zabbix', answer)
    server.session = server.create_session()
    server.auth_token, server.api_version = 'fictitious', '7.0'
    del server.get_start_end
    server.hosts['db01'].hostid = '7'
    for name, value in (('eventid', '1'), ('triggerid', '2'), ('allow_manual_close', True)):
        setattr(server.hosts['db01'].services['Disk'], name, value)
    if outcome == 'failed':
        with pytest.raises(ActionError, match='No permissions'):
            act(server, action)
    else:
        assert act(server, action)['outcome'] == outcome


def test_zabbix_without_event_is_a_failure():
    server = monitor('Zabbix')
    server.hosts['db01'].services['Disk'].eventid = -1
    with pytest.raises(ActionError):
        act(server)
    assert server.sent == []


def test_dynatrace_comment():
    server = monitor('Dynatrace', Result(status_code=201, result=''))
    with pytest.raises(ActionError):
        act(server)
    server.problem_ids = {('db01', 'Disk'): 'P-1'}
    assert act(server)['outcome'] == 'confirmed'


def test_recheck_of_passive_check_is_a_failure():
    server = monitor()
    server.hosts['db01'].services['Disk'].passiveonly = True
    with pytest.raises(ActionError, match='passive'):
        act(server, 'recheck')


def test_telegram_tells_and_logs_the_four_results(tmp_path):
    answers = {'Done': Result(status_code=200, result=CONFIRMED), 'Error': Result(status_code=200, result=REFUSED),
               'Unknown': transport_error('ReadTimeout: Read timed out.'), 'Cancelled': None}
    for text, answer in answers.items():
        server = monitor(answer=answer)
        server.published_items = {'hosts': {}, 'services': {'WARNING': [server.hosts['db01'].services['Disk']]}}
        transport = Transport()
        bot = TelegramBot('t', '111', {'fake': server}, tmp_path, DEFAULTS, {'CRITICAL'}, transport=transport)
        bot.handle_update(message('/problemas'))
        bot.handle_update(message('/ack 1'))
        buttons = [p for p in transport.sent() if 'reply_markup' in p][-1]['reply_markup']['inline_keyboard'][0]
        bot.handle_update(callback(buttons[text == 'Cancelled']['callback_data']))
        assert transport.sent()[-1]['text'].startswith(text)
    assert [entry['outcome'] for entry in log(tmp_path)] == ['confirmed', 'failed', 'unknown', 'cancelled']
    assert [entry['ok'] for entry in log(tmp_path)] == [True, False, None, None]


# --- B-021 ------------------------------------------------------------------------------

def use_gmud(monkeypatch, **settings):
    rule = GmudRule(**{'enabled': True, 'server': 'fake', 'number': 'GMUD-1', 'keywords': ('disk',),
                       'end': '2026-12-13T02:00:00', **settings})
    monkeypatch.setattr(conf, 'gmud_downtime_rules', save_gmud_rules((rule,)))
    return rule


def use_night_rule(monkeypatch):
    monkeypatch.setattr(conf, 'automatic_downtime_rule',
                        DowntimeRule(enabled=True, server='fake', services=('Disk',)).to_config())


@pytest.mark.parametrize('use_rule', [use_gmud, use_night_rule])
def test_command_never_sent_is_tried_again_only_three_times(monkeypatch, use_rule):
    use_rule(monkeypatch)
    server = monitor(answer=transport_error('NewConnectionError: refused'))
    engine = AutomaticDowntime()
    for _ in range(2):
        engine.process(server, conf, clock=lambda: NOW)
    # a restart does not start counting again
    engine = AutomaticDowntime()
    for _ in range(4):
        engine.process(server, conf, clock=lambda: NOW)
    assert len(server.sent) == 3


@pytest.mark.parametrize('use_rule', [use_gmud, use_night_rule])
def test_temporary_failure_does_not_lose_the_window(monkeypatch, use_rule):
    use_rule(monkeypatch)
    server = monitor(answer=Result(status_code=200, result=CONFIRMED))
    form = server.get_start_end
    server.get_start_end = lambda host: ('n/a', 'n/a')
    engine = AutomaticDowntime()
    engine.process(server, conf, clock=lambda: NOW)
    assert server.sent == []
    server.get_start_end = form
    for _ in range(3):
        engine.process(server, conf, clock=lambda: NOW)
    assert len(server.sent) == 1


@pytest.mark.parametrize('use_rule', [use_gmud, use_night_rule])
@pytest.mark.parametrize('answer', [transport_error('ReadTimeout: Read timed out.'),
                                    Result(status_code=200, result=REFUSED)])
def test_command_which_was_sent_is_never_repeated(monkeypatch, tmp_path, use_rule, answer):
    use_rule(monkeypatch)
    server = monitor(answer=answer)
    for engine in (AutomaticDowntime(), AutomaticDowntime()):
        for _ in range(2):
            engine.process(server, conf, clock=lambda: NOW)
    assert len(server.sent) == 1
    assert log(tmp_path)[-1]['outcome'] == ('failed' if 'errorMessage' in answer.result else 'unknown')


class ClockChange(datetime):
    """
    end of a window after the local clock was set forward one hour
    """
    def timestamp(self):
        return super().timestamp() - 3600


@pytest.mark.parametrize('monitor_now, expected', [
    # the monitor has the same local time, so the wall clock counts
    ('2026-12-12 23:30:05', '2026-12-13 06:00:05'),
    # the monitor lives somewhere else, only the elapsed time is known
    ('2026-12-13 02:30:00', '2026-12-13 08:00:00')])
def test_end_of_downtime_when_the_clock_changes(monitor_now, expected):
    server = monitor(answer=Result(status_code=200, result=CONFIRMED))
    server.get_start_end = lambda host: (monitor_now, monitor_now)
    run_action({'fake': server}, {'action': 'downtime', 'server': 'fake', 'host': 'db01', 'service': 'Disk'},
               DEFAULTS, downtime_deadline=ClockChange(2026, 12, 13, 6), clock=lambda: NOW)
    assert server.sent[-1]['end_time'] == expected


def test_preview_lists_what_a_gmud_would_reach():
    server = monitor()
    add_problem(server, 'DISK io', 'CRITICAL', scheduled_downtime=True)
    add_problem(server, 'Disk old', 'UNKNOWN')
    add_problem(server, 'CPU')
    rule = GmudRule(server='fake', keywords=('disk',))
    assert matching_alerts(rule, {'fake': server}) == [('db01', 'DISK io', 'CRITICAL'), ('db01', 'Disk', 'WARNING')]
    assert matching_alerts(GmudRule(server='other', keywords=('disk',)), {'fake': server}) == []
    assert matching_alerts(GmudRule(server='fake'), {'fake': server}) == []


# --- B-005 ------------------------------------------------------------------------------

def poll(server, status, engine_clock, **settings):
    """
    complete poll including filters and events
    """
    def collect():
        server.new_hosts = {}
        host = GenericHost()
        host.name, host.server, host.status = 'db01', server.name, 'UP'
        item = GenericService()
        item.host, item.name, item.server, item.status = 'db01', 'Disk', server.name, status
        item.attempt = '3/3'
        for key, value in settings.items():
            setattr(item, key, value)
        host.services['Disk'] = item
        server.new_hosts['db01'] = host
        return Result(status_code=200)

    server._get_status, server.init_http = collect, lambda: None
    server.automatic_downtime.clock = engine_clock
    server.get_status()
    return server.hosts['db01'].services['Disk']


def clock():
    return NOW


@pytest.fixture
def night(monkeypatch):
    use_night_rule(monkeypatch)
    monkeypatch.setattr(conf, 'filter_hosts_services_maintenance', True)
    return monitor(answer=Result(status_code=200, result=CONFIRMED))


def test_critical_during_automatic_downtime_is_shown_and_announced(night, tmp_path):
    bot = TelegramBot('t', '111', {'fake': night}, tmp_path, DEFAULTS, {'CRITICAL'}, transport=Transport())
    poll(night, 'WARNING', clock)
    assert len(night.sent) == 1
    assert not poll(night, 'WARNING', clock, scheduled_downtime=True).visible
    assert bot.new_alerts() == []
    item = poll(night, 'CRITICAL', clock, scheduled_downtime=True)
    assert item.visible and item.escalated
    assert night.critical == 1 and night.worst_status_diff == 'CRITICAL'
    assert night.events_notification == {item.get_hash(): True}
    alerts = bot.new_alerts()
    assert len(alerts) == 1 and alerts[0]['escalated'] is True
    assert bot.new_alerts() == []
    # nothing else is sent to the monitor
    assert len(night.sent) == 1


def test_escalation_is_known_after_a_restart_and_without_the_rule(night, monkeypatch):
    poll(night, 'WARNING', clock)
    monkeypatch.setattr(conf, 'automatic_downtime_rule', '')
    night.automatic_downtime = AutomaticDowntime()
    assert poll(night, 'CRITICAL', clock, scheduled_downtime=True).escalated


def test_end_of_window_ends_the_escalation(night):
    poll(night, 'WARNING', clock)
    later = NOW + timedelta(hours=7)
    assert not poll(night, 'CRITICAL', lambda: later, scheduled_downtime=True).visible


def test_other_downtimes_stay_silent(night, tmp_path, monkeypatch):
    # set by somebody else
    assert not poll(night, 'CRITICAL', clock, scheduled_downtime=True).visible
    # ours was refused, so the active one has another origin
    request = {'action': 'downtime', 'server': 'fake', 'host': 'db01', 'service': 'Disk',
               'window_end': '2026-12-13T06:00:00'}
    append_action_log(tmp_path, request, source='automatic_downtime', pending=True)
    append_action_log(tmp_path, request, error='refused', source='automatic_downtime')
    night.automatic_downtime = AutomaticDowntime()
    assert not poll(night, 'CRITICAL', clock, scheduled_downtime=True).visible


def test_critical_covered_by_gmud_stays_silent(night, monkeypatch):
    poll(night, 'WARNING', clock)
    use_gmud(monkeypatch)
    item = poll(night, 'CRITICAL', clock, scheduled_downtime=True)
    assert not item.visible and not item.escalated
    # the GMUD is over, the downtime of the night is not
    assert poll(night, 'CRITICAL', lambda: NOW + timedelta(hours=3), scheduled_downtime=True).escalated


def test_other_filters_still_count(night, monkeypatch):
    poll(night, 'WARNING', clock)
    monkeypatch.setattr(conf, 'filter_all_critical_services', True)
    assert not poll(night, 'CRITICAL', clock, scheduled_downtime=True).visible


def test_recheck_of_an_alert_which_just_recovered_is_sent():
    """
    the menu was still open when the refresh took the alert out of the list, the monitor knows the service all the same
    """
    server = make_server()
    page = BeautifulSoup('<input name="start_time" value="2026-12-12 23:30:00">', 'html.parser')
    sent = []

    def fetch_url(url, giveback='obj', cgi_data=None, **kwargs):
        if cgi_data:
            sent.append(dict(cgi_data))
        return Result(result=page if cgi_data is None else CONFIRMED, status_code=200)

    server.fetch_url = fetch_url
    add_problem(server, 'Other')
    for host in ('db01', 'gone'):
        server.set_recheck({'host': host, 'service': 'Disk'})
    assert [(command['host'], command['service'], command['cmd_typ']) for command in sent] == [('db01', 'Disk', '7'), ('gone', 'Disk', '7')]
    # checks which only the monitored side sends are still left alone
    add_problem(server, 'Passive', passiveonly=True)
    assert 'passive' in server.set_recheck({'host': 'db01', 'service': 'Passive'}).error
    assert len(sent) == 2
