"""
status.json and events.jsonl - what other programs may rely on
"""

import json
import os
import time

import pytest

from Nagstamon import status_files
from Nagstamon.config import conf
from Nagstamon.objects import GenericHost, GenericService
from Nagstamon.status_files import StatusFiles
from test_source_state import make_server, poll


def hosts(*alerts):
    found = {}
    for name, service, status, *others in alerts:
        host = found.setdefault(name, GenericHost())
        host.name, host.status = name, 'UP'
        entry = GenericService()
        entry.host, entry.name, entry.status = name, service, status
        entry.status_information, entry.duration = others[0] if others else 'text', '0d 0h 5m 0s'
        host.services[service] = entry
    return found


DISK, CPU = ('db01', 'Disk', 'CRITICAL'), ('db01', 'CPU', 'WARNING')


@pytest.fixture
def files(tmp_path):
    made = []

    def make(**settings):
        entry = StatusFiles(tmp_path, **settings)
        made.append(entry)
        return entry
    yield make
    for entry in made:
        entry.stop(time.monotonic() + 5)


def status(folder):
    return json.loads((folder / 'status.json').read_text(encoding='utf-8'))


def events(folder, name='events.jsonl'):
    return [json.loads(line) for line in (folder / name).read_text(encoding='utf-8').splitlines()]


def collected(entry, *alerts, name='srv'):
    entry.observe(name, 'Nagios', hosts(*alerts))
    assert entry.flush(5)


def test_state_and_transitions(files, tmp_path):
    entry = files()
    collected(entry)
    collected(entry, DISK, CPU)
    collected(entry, (*DISK[:2], 'WARNING'))
    content = status(tmp_path)
    assert content['schema'] == status_files.SCHEMA and content['running'] is True
    monitor, = content['monitors']
    assert (monitor['name'], monitor['state'], monitor['error']) == ('srv', 'OK', '')
    alert, = monitor['alerts']
    assert (alert['host'], alert['service'], alert['status']) == ('db01', 'Disk', 'WARNING')
    lines = events(tmp_path)
    assert [(line['event'], line['service'], line['status'], line['previous']) for line in lines] == [
        ('opened', 'Disk', 'CRITICAL', ''), ('opened', 'CPU', 'WARNING', ''),
        ('status', 'Disk', 'WARNING', 'CRITICAL'), ('resolved', 'CPU', 'WARNING', '')]
    assert [line['cursor'] for line in lines] == [1, 2, 3, 4] and content['cursor'] == 4
    assert lines[0]['alert'] == lines[2]['alert'] == alert['id'] != lines[1]['alert']
    assert len({line['id'] for line in lines}) == 4


def test_failed_collection_never_looks_ok(files, tmp_path):
    entry = files()
    collected(entry, DISK)
    for _ in range(3):
        entry.fail('srv', 'Nagios', 'STALE', 'Connection refused password=geheim123')
    entry.fail('never', 'Zabbix', 'ERROR', 'timeout')
    assert entry.flush(5)
    broken, never = sorted(status(tmp_path)['monitors'], key=lambda monitor: monitor['name'], reverse=True)
    assert broken['state'] == 'STALE' and 'Connection refused' in broken['error'] and len(broken['alerts']) == 1
    assert broken['last_success'] < broken['last_attempt']
    assert never['state'] == 'ERROR' and never['alerts'] is None and never['last_success'] is None
    assert 'geheim123' not in (tmp_path / 'status.json').read_text() + (tmp_path / 'events.jsonl').read_text()
    # nothing is resolved by it, and it is told once
    assert [line['event'] for line in events(tmp_path)] == ['opened', 'collection_failed', 'collection_failed']
    collected(entry, DISK)
    assert events(tmp_path)[-1]['event'] == 'collection_ok' and len(events(tmp_path)) == 4


def test_restart_goes_on_where_it_was(files, tmp_path):
    entry = files()
    collected(entry, DISK, CPU)
    entry.stop(time.monotonic() + 5)
    assert status(tmp_path)['running'] is False
    known = {alert['service']: alert['id'] for alert in status(tmp_path)['monitors'][0]['alerts']}
    collected(files(), DISK)
    assert [(line['cursor'], line['event'], line['service']) for line in events(tmp_path)] == [
        (1, 'opened', 'Disk'), (2, 'opened', 'CPU'), (3, 'resolved', 'CPU')]
    assert status(tmp_path)['monitors'][0]['alerts'][0]['id'] == known['Disk']


@pytest.mark.parametrize('content', ('', '{', '[]', '{"schema": 99, "cursor": 7, "monitors": []}', '{"schema": 1}',
                                     '{"schema": 1, "cursor": "x", "monitors": [1, {"name": 2}]}'))
def test_unusable_files_are_survived(files, tmp_path, content):
    (tmp_path / 'status.json').write_text(content)
    (tmp_path / 'events.jsonl').write_text('{"cursor": 41, "event": "opened"}\n{"cursor": 42, "ev')
    collected(files(), DISK)
    lines = (tmp_path / 'events.jsonl').read_text().splitlines()
    # the broken line stays alone
    assert json.loads(lines[-1])['cursor'] > 41 and lines[-2].endswith('"ev')


def test_old_events_are_thrown_away(files, tmp_path):
    entry = files(max_bytes=2000, keep=3)
    for number in range(60):
        collected(entry, *([DISK] if number % 2 else []))
    found = sorted(path.name for path in tmp_path.glob('events*'))
    assert found == ['events.1.jsonl', 'events.2.jsonl', 'events.jsonl']
    assert all((tmp_path / name).stat().st_size <= 2000 for name in found)
    cursors = [line['cursor'] for name in ('events.2.jsonl', 'events.1.jsonl', 'events.jsonl')
               for line in events(tmp_path, name)]
    assert cursors == list(range(cursors[0], 60))


def test_full_disk_loses_nothing_and_tells_it(files, tmp_path, monkeypatch):
    entry = files()
    collected(entry, DISK)
    written = status_files.append
    monkeypatch.setattr(status_files, 'append', lambda *_: (_ for _ in ()).throw(OSError(28, 'No space left')))
    entry.observe('srv', 'Nagios', hosts())
    assert not entry.flush(1) and 'No space left' in entry.problem
    # the state never gets ahead of the events
    assert status(tmp_path)['cursor'] == 1
    monkeypatch.setattr(status_files, 'append', written)
    collected(entry)
    assert [line['event'] for line in events(tmp_path)] == ['opened', 'resolved'] and entry.problem == ''


def test_partly_written_events_are_taken_back(tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_bytes(b'{"cursor": 1}\n')

    class Broken:
        def encode(self, *_):
            raise OSError('disk full')
    with pytest.raises(OSError):
        status_files.append(path, ['{"cursor": 2}\n', Broken()])
    assert path.read_bytes() == b'{"cursor": 1}\n'


def test_waiting_events_are_limited(files, monkeypatch):
    monkeypatch.setattr(status_files, 'MAX_WAITING', 5)
    monkeypatch.setattr(status_files, 'append', lambda *_: (_ for _ in ()).throw(OSError('full')))
    entry = files()
    for number in range(20):
        entry.observe('srv', 'Nagios', hosts(*([DISK] if number % 2 else [])))
    assert len(entry.waiting) == 5


def test_status_is_replaced_at_once(files, tmp_path):
    entry = files()
    collected(entry, DISK)
    # somebody reads it without letting others replace it
    with open(tmp_path / 'status.json', encoding='utf-8') as reader:
        entry.observe('srv', 'Nagios', hosts(DISK, CPU))
        entry.flush(0.5)
        assert len(json.load(reader)['monitors'][0]['alerts']) == 1
    assert entry.flush(5) and len(status(tmp_path)['monitors'][0]['alerts']) == 2
    assert [path.name for path in tmp_path.iterdir()] and not list(tmp_path.glob('*.tmp*'))


def test_gone_monitors_are_left_out(files, tmp_path):
    entry = files()
    collected(entry, DISK)
    collected(entry, DISK, name='other')
    entry.keep_only({'other'})
    assert entry.flush(5)
    assert [monitor['name'] for monitor in status(tmp_path)['monitors']] == ['other']


# --- together with the collection

@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield make_server()
    conf.servers.pop('fake', None)
    status_files.stop_status_files(time.monotonic() + 5)


def test_nothing_is_written_by_default(server, tmp_path):
    assert conf.status_files_enabled is False
    poll(server)
    assert not (tmp_path / 'status.json').exists() and not (tmp_path / 'events.jsonl').exists()


def test_collections_are_written(server, tmp_path, monkeypatch):
    monkeypatch.setattr(conf, 'status_files_enabled', True)
    poll(server)
    files = status_files.get_status_files(conf.configdir)
    assert files.flush(5)
    monitor, = status(tmp_path)['monitors']
    assert monitor['state'] == 'OK' and monitor['alerts']
    from Nagstamon.objects import Result
    poll(server, Result(result='ERROR', error='refused'))
    assert files.flush(5) and status(tmp_path)['monitors'][0]['state'] == 'STALE'
    # switched off, nobody should take the old state for the current one
    monkeypatch.setattr(conf, 'status_files_enabled', False)
    poll(server)
    assert files.flush(5) and status(tmp_path)['running'] is False


def test_broken_files_do_not_disturb_the_collection(server, monkeypatch):
    monkeypatch.setattr(conf, 'status_files_enabled', True)
    monkeypatch.setattr(status_files.StatusFiles, 'observe', lambda *_: 1 / 0)
    poll(server)
    assert server.source_state == 'OK' and server.hosts


def test_many_alerts_do_not_slow_down_the_collection(files):
    entry = files()
    many = hosts(*((f'host{number}', f'service{number % 7}', 'WARNING', 'text ' * 40) for number in range(5000)))
    started = time.perf_counter()
    entry.observe('srv', 'Nagios', many)
    assert time.perf_counter() - started < 2
    assert entry.flush(20) and os.path.getsize(entry.status_path) > 1000
