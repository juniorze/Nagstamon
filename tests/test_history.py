"""
local history of alerts: life cycle, storage and timeline
"""

import sqlite3
import threading
import time

import pytest

from Nagstamon import history as module
from Nagstamon.history import DATABASE, History, HistoryError, describe, fingerprint
from Nagstamon.objects import GenericHost, GenericService

MINUTE, DAY = 60, 86400
DISK = ('a', 'disk', 'WARNING', 'disk is getting full')


class Clock:
    now = 1_000_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def history(tmp_path, clock):
    history = History(tmp_path, clock)
    yield history
    history.stop(time.monotonic() + 5)


def alerts(*items):
    """
    hosts as collected: (host, service, status, message and other attributes)
    """
    hosts = {}
    for host_name, service_name, status, message, *others in items:
        host = hosts.setdefault(host_name, GenericHost())
        host.name = host_name
        host.status = host.status or 'UP'
        item = host
        if service_name:
            item = host.services[service_name] = GenericService()
            item.name, item.host = service_name, host_name
        item.status, item.status_information = status, message
        for attributes in others:
            item.__dict__.update(attributes)
    return hosts


def observe(history, clock, *items, after=MINUTE, monitor='mon'):
    clock.now += after
    revised = history.observe(monitor, alerts(*items))
    assert history.flush(5)
    return revised


def kinds(history, host='a', service='disk', monitor='mon'):
    return [event['kind'] for event in history.timeline(monitor, host, service)[1]]


def test_life_cycle(history, clock):
    observe(history, clock)
    observe(history, clock, (*DISK, {'duration': '0d 0h 0m 30s'}))
    first = clock.now
    observe(history, clock, DISK)
    observe(history, clock, ('a', 'disk', 'CRITICAL', 'disk is full'))
    observe(history, clock, ('a', 'disk', 'CRITICAL', 'disk is full', {'acknowledged': True}))
    observe(history, clock, ('a', 'disk', 'CRITICAL', 'disk is full', {'scheduled_downtime': True}))
    observe(history, clock)
    incident, events = history.timeline('mon', 'a', 'disk')
    assert [event['kind'] for event in events] == ['opened', 'status', 'acknowledged', 'unacknowledged', 'downtime',
                                                   'resolved']
    opened, status = events[:2]
    # the time of the monitor and of the observation are different things
    assert (opened['observed'], opened['source_time'], opened['not_before']) == (first, first - 30, first - MINUTE)
    assert (status['previous'], status['status'], status['text']) == ('WARNING', 'CRITICAL', 'disk is full')
    assert (incident['started'], incident['ended'], incident['worst']) == (first, clock.now, 'CRITICAL')


def test_return_is_a_new_incident(history, clock):
    for _ in range(3):
        observe(history, clock, DISK)
        observe(history, clock)
    found, more = history.search()
    assert not more and len({incident['id'] for incident in found}) == 3


def test_repeated_and_late_observations_change_nothing(history, clock):
    observe(history, clock, DISK)
    before = history.search()
    observe(history, clock, DISK, after=0)
    history.observe('mon', {}, observed=clock.now - 10)
    history.flush(5)
    assert history.search() == before and kinds(history) == ['opened']


def test_corrected_clock_does_not_stop_the_history(history, clock):
    observe(history, clock, DISK)
    observe(history, clock, after=-DAY)
    assert kinds(history) == ['opened', 'resolved']


def test_restart_continues(history, clock, tmp_path):
    observe(history, clock, DISK)
    history.stop(time.monotonic() + 5)
    again = History(tmp_path, clock)
    observe(again, clock, DISK)
    assert kinds(again) == ['opened'] and len(again.search()[0]) == 1
    last = clock.now
    # recovered while Nagstamon was not running: nobody knows when
    observe(again, clock, after=DAY)
    event = again.timeline('mon', 'a', 'disk')[1][-1]
    assert event['kind'] == 'resolved' and event['not_before'] == last
    assert 'not observed in between' in describe(event)
    again.stop(time.monotonic() + 5)


def test_monitors_hosts_and_sites_are_separate(history, clock):
    observe(history, clock, DISK, ('a', '', 'DOWN', 'no ping'))
    observe(history, clock, monitor='other')
    assert kinds(history) == ['opened'] and kinds(history, service='') == ['opened']
    observe(history, clock, (*DISK, {'site': 'x'}))
    assert len([incident for incident in history.search()[0] if incident['service'] == 'disk']) == 2


def test_new_problem_of_the_monitor_is_told(history, clock):
    for number in '112':
        observe(history, clock, (*DISK, {'eventid': number}))
    assert kinds(history) == ['opened', 'replaced']


# --- revisions

@pytest.mark.parametrize('old, new, same', [
    ('load 1.5', 'load 12,75', True), ('97% used', '98% used', True), ('a  b', 'A b\n', True),
    ('12:30:01 timeout', '12:31:07 timeout', True), ('', '', True),
    ('timeout', 'connection refused', False), ('disk C: full', 'disk D: full', False), ('', 'text', False)])
def test_fingerprint(old, new, same):
    assert (fingerprint(old) == fingerprint(new)) is same


def test_revision_is_no_occurrence(history, clock):
    assert observe(history, clock, DISK) == []
    assert observe(history, clock, ('a', 'disk', 'WARNING', 'another disk is getting full')) == [('', 'a', 'disk')]
    incident, events = history.timeline('mon', 'a', 'disk')
    assert [event['kind'] for event in events] == ['opened', 'revision']
    assert events[1]['text'] == 'another disk is getting full' and incident['revisions'] == 1
    assert len(history.search()[0]) == 1


def test_changed_message_is_marked_for_a_while(history, clock, tmp_path):
    observe(history, clock, DISK)
    changed = ('a', 'disk', 'WARNING', 'really something else')

    def updated_at(where, after):
        clock.now += after
        hosts = alerts(changed)
        where.observe('mon', hosts)
        where.flush(5)
        return hosts['a'].services['disk'].updated_at

    first = clock.now + MINUTE
    assert updated_at(history, MINUTE) == first
    # also after a restart
    again = History(tmp_path, clock)
    assert updated_at(again, MINUTE) == first
    assert updated_at(again, module.UPDATED_SECONDS) == 0


def test_dynamic_message_makes_no_storm(history, clock):
    for number in range(60):
        observe(history, clock, ('a', 'disk', 'WARNING', f'{number} GB free, process {"abc"[number % 3]} is busy'))
    assert kinds(history).count('revision') == 2
    for number in range(80):
        word = ''.join(chr(97 + int(digit)) for digit in str(number))
        observe(history, clock, ('a', 'disk', 'WARNING', f'process {word} died'))
    assert kinds(history).count('revision') == module.MAX_REVISIONS


# --- actions

def test_actions_belong_to_the_current_incident(history, clock):
    history.record_action('mon', 'a', 'disk', 'acknowledge', 'ana', 'too early', 'sent')
    observe(history, clock, DISK)
    history.record_action('mon', 'a', 'disk', 'acknowledge', 'ana', 'on it, password=geheim', 'sent')
    history.flush(5)
    events = history.timeline('mon', 'a', 'disk')[1]
    assert [event['kind'] for event in events] == ['opened', 'action']
    assert 'on it' in events[1]['text'] and 'geheim' not in events[1]['text']
    assert 'Acknowledge by ana (sent)' in describe(events[1])


def test_audit_log_also_reaches_the_timeline(tmp_path, clock):
    from Nagstamon.agent_api import append_action_log
    history = module.get_history(tmp_path)
    history.clock = clock
    observe(history, clock, DISK)
    request = {'action': 'downtime', 'server': 'mon', 'host': 'a', 'service': 'disk', 'comment': 'GMUD'}
    append_action_log(tmp_path, request, source='telegram', pending=True)
    append_action_log(tmp_path, request, source='telegram', outcome='unknown')
    history.flush(5)
    events = history.timeline('mon', 'a', 'disk')[1]
    assert [(event['kind'], event['author'], event['outcome']) for event in events[1:]] == \
        [('action', 'telegram', 'unknown')]


def test_tickets_reach_the_timeline(tmp_path, clock):
    from Nagstamon.itsm import TicketRef
    from Nagstamon.ticket_links import TicketLinks, record
    history = module.get_history(tmp_path)
    history.clock = clock
    observe(history, clock, DISK)
    links = TicketLinks(tmp_path, clock, lambda *change: record(tmp_path, *change))
    ref = TicketRef('glpi', 'lab', '7')
    assert links.add(('mon', 'a', 'disk'), ref, 'https://lab/7', 'ana')
    assert not links.add(('mon', 'a', 'disk'), ref, 'https://lab/7', 'ana')
    # the first reading is no change, the same state is none either
    for fields in ({'state': 'new', 'assignee': ''}, {'state': 'new', 'assignee': 'bob'}, {'synced': 5},
                   {'state': 'resolved', 'assignee': 'bob'}):
        links.update(('mon', 'a', 'disk'), ref.key, **fields)
    links.update_all(ref.key, 'eva', state='closed', transitions=1)
    history.flush(5)
    events = history.timeline('mon', 'a', 'disk')[1][1:]
    assert [(event['previous'], event['author'], event['text']) for event in events] == [
        ('ticket', 'ana', '7 linked: https://lab/7'),
        ('ticket_state', '', '7: assigned to bob'),
        ('ticket_state', '', '7: new -> resolved'),
        ('ticket', 'eva', '7: resolved -> closed')]
    assert 'Ticket by ana' in describe(events[0]) and 'Ticket changed' in describe(events[1])
    # what the ticket system tells is nothing which the team did
    assert [row[:2] for row in history.actions(0, clock.now)] == [('ticket', 'ana'), ('ticket', 'eva')]
    links.update_all(ref.key, state='open')
    history.flush(5)
    assert [action for _, action, _ in history.last_actions(clock.now).values()] == ['ticket']


def test_broken_history_does_not_break_a_link(tmp_path, monkeypatch):
    from Nagstamon.itsm import TicketRef
    from Nagstamon.ticket_links import get_links
    monkeypatch.setattr(History, 'record_action', lambda *_: 1 / 0)
    assert get_links(tmp_path).add(('mon', 'a', 'disk'), TicketRef('glpi', 'lab', '7'), 'https://lab/7', 'ana')


@pytest.mark.parametrize('request_', [{'server': ['mon'], 'host': {}, 'service': 5}, {'server': None}, {}])
def test_malformed_action_is_only_logged(tmp_path, request_):
    from Nagstamon.agent_api import append_action_log
    append_action_log(tmp_path, request_, error='malformed')
    assert 'malformed' in (tmp_path / 'agent_actions.log').read_text(encoding='utf-8')


def test_broken_history_does_not_break_an_action(tmp_path, monkeypatch):
    from Nagstamon.agent_api import append_action_log
    monkeypatch.setattr(History, 'record_action', lambda *_: 1 / 0)
    append_action_log(tmp_path, {'action': 'recheck', 'server': 'mon', 'host': 'a'})


# --- storage

def test_no_secrets_and_no_endless_text(history, clock, tmp_path):
    observe(history, clock, ('a', 'disk', 'WARNING', 'login failed password=geheim ' + 'x' * 100_000))
    incident = history.timeline('mon', 'a', 'disk')[0]
    assert 'geheim' not in incident['message'] and len(incident['message']) <= module.MAX_TEXT
    assert not any(b'geheim' in path.read_bytes() for path in tmp_path.glob(f'{DATABASE}*'))


def test_retention(history, clock):
    old = ('b', 'old', 'WARNING', 'still there')
    observe(history, clock, DISK, old)
    observe(history, clock, old)
    observe(history, clock, old, after=89 * DAY)
    history.prune(90, 100)
    assert len(history.search()[0]) == 2
    observe(history, clock, old, after=2 * DAY)
    history.prune(90, 100)
    # an existing one is never forgotten
    assert [incident['service'] for incident in history.search()[0]] == ['old']
    assert kinds(history, 'b', 'old') == ['opened']


def test_removed_monitor_is_forgotten(history, clock):
    observe(history, clock, DISK)
    observe(history, clock, monitor='other', after=91 * DAY)
    history.prune(90, 100)
    assert history.search()[0] == []


def test_size_limit_removes_the_oldest(history, clock):
    text = 'some words about it ' * 150
    for number in range(60):
        observe(history, clock, *((f'h{item}', f's{number}', 'WARNING', text) for item in range(20)))
    assert history.size() > 2 * 1024 * 1024
    newest = history.search(limit=1)[0][0]['id']
    history.prune(3650, 2)
    assert history.size() <= 2 * 1024 * 1024
    assert history.search(limit=1)[0][0]['id'] == newest


@pytest.mark.parametrize('content', [b'this is no database at all ' * 200, b'SQLite format 3\0' + b'\x99' * 5000])
def test_broken_file_is_put_aside(tmp_path, clock, content):
    (tmp_path / DATABASE).write_bytes(content)
    history = History(tmp_path, clock)
    observe(history, clock, DISK)
    assert kinds(history) == ['opened']
    aside = [path for path in tmp_path.iterdir() if 'broken' in path.name]
    assert len(aside) == 1 and aside[0].read_bytes() == content and 'broken' in history.problem


def test_empty_file_is_fine(tmp_path, clock):
    (tmp_path / DATABASE).write_bytes(b'')
    history = History(tmp_path, clock)
    observe(history, clock, DISK)
    assert kinds(history) == ['opened'] and not history.problem


def test_newer_version_stays_untouched(tmp_path, clock):
    db = sqlite3.connect(tmp_path / DATABASE)
    db.execute('PRAGMA user_version = 99')
    db.close()
    content = (tmp_path / DATABASE).read_bytes()
    history = History(tmp_path, clock)
    observe(history, clock, DISK)
    assert 'newer' in history.problem and (tmp_path / DATABASE).read_bytes() == content


def test_migration_keeps_data_and_a_copy(history, clock, tmp_path, monkeypatch):
    observe(history, clock, DISK)
    history.stop(time.monotonic() + 5)
    monkeypatch.setattr(module, 'MIGRATIONS', module.MIGRATIONS + ('ALTER TABLE incidents ADD COLUMN extra TEXT',))
    again = History(tmp_path, clock)
    assert kinds(again) == ['opened']
    assert [path for path in tmp_path.iterdir() if f'before-{len(module.MIGRATIONS)}' in path.name]


def test_failed_write_is_caught_up(history, clock, monkeypatch):
    def full(job):
        raise sqlite3.OperationalError('database or disk is full')

    observe(history, clock, DISK)
    with monkeypatch.context() as patch:
        patch.setattr(history, 'write', full)
        observe(history, clock, DISK, ('b', 'cpu', 'WARNING', 'busy'))
        observe(history, clock)
        assert 'full' in history.problem
    # nothing was stored, so the next one tells the difference to what is known
    observe(history, clock, ('b', 'cpu', 'WARNING', 'busy'))
    assert kinds(history) == ['opened', 'resolved'] and kinds(history, 'b', 'cpu') == ['opened']
    assert not history.problem


def test_slow_storage_does_not_slow_down_the_collection(history, clock, monkeypatch):
    observe(history, clock, DISK)
    released = threading.Event()
    write = history.write
    monkeypatch.setattr(history, 'write', lambda job: (released.wait(20), write(job)))
    started = time.monotonic()
    for number in range(module.QUEUE_SIZE * 2):
        clock.now += MINUTE
        history.observe('mon', alerts(('a', 'disk', 'WARNING' if number % 2 else 'CRITICAL', 'text')))
    assert time.monotonic() - started < 3 and history.problem
    released.set()
    assert history.flush(10)
    # works again
    observe(history, clock)
    assert kinds(history)[-1] == 'resolved' and not history.problem


def test_network_folder_is_refused(clock):
    history = History(r'\\server\share\folder', clock)
    history.observe('mon', alerts(DISK))
    assert 'network' in history.problem


def test_backup_and_restore(history, clock, tmp_path):
    observe(history, clock, DISK)
    copy = tmp_path / 'copy.sqlite3'
    history.backup(copy)
    observe(history, clock)
    observe(history, clock, ('b', 'cpu', 'WARNING', 'busy'))
    history.restore(copy)
    assert kinds(history) == ['opened'] and history.timeline('mon', 'b', 'cpu') == (None, [])
    observe(history, clock, ('b', 'cpu', 'WARNING', 'busy'))
    assert kinds(history) == ['opened', 'resolved'] and kinds(history, 'b', 'cpu') == ['opened']


@pytest.mark.parametrize('content', [b'', b'nonsense' * 500, None])
def test_restore_of_something_else_is_refused(history, clock, tmp_path, content):
    observe(history, clock, DISK)
    other = tmp_path / 'other.sqlite3'
    if content is None:
        db = sqlite3.connect(other)
        db.execute('CREATE TABLE something (text TEXT)')
        db.close()
    else:
        other.write_bytes(content)
    with pytest.raises(HistoryError):
        history.restore(other)
    assert kinds(history) == ['opened']


def test_clear(history, clock):
    observe(history, clock, DISK)
    history.clear()
    assert history.search() == ([], False)
    observe(history, clock, DISK)
    assert kinds(history) == ['opened']


def test_switched_off_and_on(history, clock):
    observe(history, clock, DISK)
    history.pause()
    observe(history, clock, after=DAY)
    assert kinds(history) == ['opened', 'resolved']


# --- search

def test_search_pages(history, clock):
    for number in range(25):
        observe(history, clock, (f'srv{number:02}', 'Memória', 'WARNING', f'100% of {number}'), after=DAY)
    found, more = history.search(limit=10)
    assert [incident['host'] for incident in found] == [f'srv{number}' for number in range(24, 14, -1)] and more
    second, more = history.search(limit=10, before=found[-1])
    assert second[0]['host'] == 'srv14' and more
    third, more = history.search(limit=10, before=second[-1])
    assert len(third) == 5 and not more
    assert len(history.search('memoria SRV07')[0]) == 1
    assert len(history.search('100%')[0]) == 25 and history.search('%_%')[0] == []
    assert len(history.search(since=clock.now - 2.5 * DAY)[0]) == 4
    assert history.search(monitor='other')[0] == []
    assert len(history.search(alert=('srv07', 'Memória'))[0]) == 1 and history.search(alert=('srv0', 'Memória'))[0] == []


def test_search_finds_earlier_messages(history, clock):
    observe(history, clock, DISK)
    observe(history, clock, ('a', 'disk', 'WARNING', 'quite different'))
    assert len(history.search('getting full')[0]) == 1


def test_thousands_of_alerts(history, clock):
    many = [(f'h{number}', 's', 'WARNING', 'some longer text ' * 20) for number in range(5000)]
    clock.now += MINUTE
    started = time.monotonic()
    history.observe('mon', alerts(*many))
    assert time.monotonic() - started < 3
    assert history.flush(60)
    clock.now += MINUTE
    hosts = alerts(*many)
    started = time.monotonic()
    history.observe('mon', hosts)
    assert time.monotonic() - started < 0.5


# --- collection

@pytest.fixture
def server(tmp_path, monkeypatch):
    from test_source_state import make_server
    from Nagstamon.config import conf
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield make_server()
    conf.servers.pop('fake', None)
    module.stop_histories(time.monotonic() + 5)


def poll(server, *items, failure=None):
    from Nagstamon.objects import Result

    def collect():
        if failure:
            return Result(error=failure, status_code=500)
        server.new_hosts = alerts(*items)
        return Result()
    server._get_status, server.init_http = collect, lambda: None
    server.get_status()
    history = module.get_history(server_folder())
    history.flush(5)
    return history


def server_folder():
    from Nagstamon.config import conf
    return conf.configdir


def test_failed_collection_resolves_nothing(server):
    poll(server, DISK)
    for _ in range(3):
        history = poll(server, failure='timeout')
    assert kinds(history, monitor='fake') == ['opened']
    poll(server, DISK)
    assert kinds(history, monitor='fake') == ['opened']
    poll(server)
    assert kinds(history, monitor='fake') == ['opened', 'resolved']


def test_filters_do_not_resolve(server, monkeypatch):
    from Nagstamon.config import conf
    poll(server, DISK)
    monkeypatch.setattr(conf, 'filter_all_warning_services', True)
    assert kinds(poll(server, DISK), monitor='fake') == ['opened']


def test_switched_off(server, monkeypatch):
    from Nagstamon.config import conf
    monkeypatch.setattr(conf, 'history_enabled', False)
    history = poll(server, DISK)
    history.record_action('fake', 'a', 'disk', 'recheck')
    assert not history.path.exists()


def test_broken_history_does_not_break_the_collection(server, monkeypatch):
    monkeypatch.setattr(History, 'observe', lambda *_: 1 / 0)
    poll(server, DISK)
    assert server.warning == 1 and server.source_state == 'OK'


@pytest.mark.parametrize('wanted', [False, True])
def test_notification_about_a_changed_message(server, monkeypatch, wanted):
    from Nagstamon.config import conf
    monkeypatch.setattr(conf, 'notify_message_change', wanted)
    monkeypatch.setattr(conf, 'highlight_new_events', True)
    poll(server, DISK)
    event = server.hosts['a'].services['disk'].get_hash()
    server.events_history[event] = server.events_notification[event] = False
    poll(server, ('a', 'disk', 'WARNING', 'disk is getting full'))
    assert server.worst_status_diff == 'UP'
    poll(server, ('a', 'disk', 'WARNING', 'the disk is broken'))
    assert server.worst_status_diff == ('WARNING' if wanted else 'UP')
    assert server.events_history[event] is server.events_notification[event] is wanted
    assert server.hosts['a'].services['disk'].updated_at
    # hidden ones stay silent
    server.events_history[event] = False
    monkeypatch.setattr(conf, 'filter_all_warning_services', True)
    poll(server, ('a', 'disk', 'WARNING', 'it burns'))
    assert server.worst_status_diff == 'UP'


def test_history_is_written_when_closing(server):
    from Nagstamon.shutdown import stop_services
    from Nagstamon.config import conf
    poll(server, DISK)
    history = module.get_history(conf.configdir)
    from Nagstamon import agent_api
    try:
        stop_services(time.monotonic() + 5)
    finally:
        agent_api.shutting_down.clear()
    assert history.stopped and not history.thread.is_alive()
