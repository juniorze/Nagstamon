"""
alerts and events which other programs send, with a local sender
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import http.client
import json
import socket
import threading
from types import SimpleNamespace

import pytest

from Nagstamon import inbound as inbound_module
from Nagstamon.deploys import Deploys
from Nagstamon.inbound import Inbound, MAX_BODY, MIN_GAP, Refresher, Refused, REMEMBER, Store, TOLERANCE
from Nagstamon.objects import Result
from test_source_state import conf, make_server

NOW = 1_800_000_000
SECRET, OTHER, EVENTS = 'fictitious-secret-one', 'fictitious-secret-two', 'fictitious-secret-events'


def at(seconds):
    return datetime.fromtimestamp(NOW + seconds, timezone.utc).isoformat()


def alert(identifier='1', status='CRITICAL', **others):
    return {'id': identifier, 'host': 'h1', 'service': 'Backup', 'status': status, 'message': 'failed', **others}


def message(*alerts, number=[0], **others):  # noqa: B006 - counts the messages
    number[0] += 1
    return {'schema': 1, 'id': f'm{number[0]}', 'source': 'backup', 'alerts': list(alerts), **others}


class Fake:
    TYPE, enabled, failed_polls = 'External', True, 0

    def __init__(self, name, password='', kind='External'):
        self.name, self.password, self.TYPE, self.polls = name, password, kind, 0

    def get_retry_after(self):
        return 0

    def request_poll(self):
        self.polls += 1


class Lab:
    def __init__(self, folder):
        self.now, self.ticks = NOW, 0
        self.store = Store(folder, lambda: self.now)
        self.servers = {server.name: server for server in (
            Fake('backup', SECRET), Fake('jobs', OTHER), Fake('nagios', 'nagios-password-long', 'Nagios'))}
        self.timers = []
        self.refresher = Refresher(clock=lambda: self.ticks, timer=self.make_timer)
        self.inbound = Inbound(self.store, self.servers, lambda: EVENTS, lambda: self.now, self.refresher).start(0)

    def make_timer(self, wait, method, arguments):
        timer = SimpleNamespace(wait=wait, start=lambda: None, cancel=lambda: None, run=lambda: method(*arguments))
        self.timers.append(timer)
        return timer

    def send(self, data, secret=SECRET, path='/v1/alerts', timestamp=None, **headers):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        timestamp = str(self.now if timestamp is None else timestamp)
        signature = hmac.new(secret.encode(), timestamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
        connection = http.client.HTTPConnection('127.0.0.1', self.inbound.port, timeout=5)
        connection.request('POST', path, body, {
            'Content-Type': 'application/json', 'X-Nagstamon-Timestamp': timestamp,
            'X-Nagstamon-Signature': f'sha256={signature}', **headers})
        response = connection.getresponse()
        answer = json.loads(response.read())
        connection.close()
        return response.status, answer

    def open(self, source='backup'):
        return {entry['id']: entry['status'] for entry in self.store.get(source)[0] or ()}


@pytest.fixture
def lab(tmp_path):
    lab = Lab(tmp_path)
    yield lab
    lab.inbound.stop()


def test_alert_comes_changes_and_goes(lab):
    assert lab.send(message(alert())) == (200, {'ok': True, 'repeated': False, 'changed': 1})
    started = lab.store.get('backup')[0][0]['started']
    lab.now += 60
    assert lab.send(message(alert(status='WARNING')))[1]['changed'] == 1
    assert lab.open() == {'1': 'WARNING'} and lab.store.get('backup')[0][0]['started'] == started
    lab.send(message(alert(status='OK')))
    assert lab.open() == {}


def test_stored_before_it_is_confirmed(lab, tmp_path, monkeypatch):
    lab.send(message(alert()))
    assert Store(tmp_path).get('backup')[0][0]['id'] == '1'
    monkeypatch.setattr(inbound_module, 'write_file', lambda *args: (_ for _ in ()).throw(OSError('full')))
    second = message(alert('2'))
    assert lab.send(second)[0] == 500 and lab.open() == {'1': 'CRITICAL'}
    monkeypatch.undo()
    assert lab.send(second)[1]['changed'] == 1


def test_signature_and_time(lab):
    for arguments in ({'secret': 'x' * 20}, {'timestamp': NOW - TOLERANCE - 1}, {'timestamp': NOW + TOLERANCE + 1},
                      {'timestamp': ''}, {'X-Nagstamon-Signature': ''}, {'X-Nagstamon-Timestamp': str(NOW + 1)},
                      {'secret': EVENTS}, {'secret': 'nagios-password-long'}):
        assert lab.send(message(alert()), **arguments)[0] == 401, arguments
    assert lab.open() == {}


def test_weak_and_shared_secrets_are_never_valid(lab):
    lab.servers['backup'].password = 'password'
    assert lab.send(message(alert()), secret='password')[0] == 401
    lab.servers['backup'].password = OTHER
    assert lab.send(message(alert()), secret=OTHER)[0] == 401


def test_repetition_changes_nothing(lab, tmp_path):
    first = message(alert())
    lab.send(first)
    lab.now += 10
    lab.send(message(alert(status='OK')))
    assert lab.send(first) == (200, {'ok': True, 'repeated': True, 'changed': 0}) and lab.open() == {}
    assert lab.send({**first, 'alerts': []})[0] == 409
    # known after a restart too
    assert Store(tmp_path, lambda: lab.now).take(json.dumps(first).encode(), 'backup') is None


def test_late_messages_do_not_change_the_latest_state(lab):
    lab.send(message(alert(status='OK', time=at(0))))
    lab.send(message(alert(time=at(-60))))
    assert lab.open() == {}
    lab.send(message(alert(time=at(5))))
    lab.send(message(alert(status='WARNING', time=at(1))))
    assert lab.open() == {'1': 'CRITICAL'}
    lab.now += REMEMBER + 60
    lab.send(message(alert('2', status='OK')))
    assert set(lab.store.sources['backup']['alerts']) == {'1', '2'}


def test_full_list_ends_the_others(lab):
    lab.send(message(alert('1'), alert('2'), alert('3', time=at(100))))
    lab.send(message(alert('2'), full=True, time=at(50)))
    assert lab.open() == {'2': 'CRITICAL', '3': 'CRITICAL'}
    assert lab.send({key: value for key, value in message(full=True).items() if key != 'alerts'})[0] == 400


def test_sources_are_separated(lab):
    lab.send(message(alert()))
    assert lab.send(message(alert(), source='jobs'))[0] == 403
    lab.send(message(alert(status='WARNING'), source='jobs'), OTHER)
    assert lab.open() == {'1': 'CRITICAL'} and lab.open('jobs') == {'1': 'WARNING'}
    lab.store.keep(['jobs'])
    assert lab.store.get('backup')[0] is None and lab.open('jobs')


@pytest.mark.parametrize('wrong, text', (
    (b'{', 'no JSON'), (b'[]', 'object'), (message(schema=2), 'schema'), (message(schema=True), 'schema'),
    (message(colour=1), 'unknown fields: colour'), (message(id=''), '"id" is missing'), (message('x'), 'alert 1'),
    (message(alert(), alert()), 'another "id"'), (message(alert(status='BAD')), 'alert 1: "status"'),
    (message(alert(status='DOWN')), '"status"'), (message(alert(service='', status='CRITICAL')), '"status"'),
    (message(alert(host='')), '"host" is missing'), (message(alert(host='x' * 301)), 'up to 300'),
    (message(alert(time='2026-01-01T00:00:00')), 'has to look like'), (message(alert(time=at(1000))), 'future'),
    (message(alert(time=1)), 'has to look like'), (message(alert(url='javascript:x')), '"url"'),
    (message(alert(acknowledged='yes')), 'true or false'), (message(alert(tags='x')), '"tags"'),
    (message(next_within=1), 'next_within'), (message(alert(priority=1)), 'unknown fields: priority')))
def test_wrong_messages_are_told(lab, wrong, text):
    code, answer = lab.send(wrong)
    assert code == 400 and text in answer['error'], answer
    assert lab.store.get('backup')[0] is None


def test_only_local_programs(lab):
    for headers in ({'Origin': 'https://example.com'}, {'Host': 'example.com'}):
        assert lab.send(message(alert()), **headers)[0] == 403
    assert lab.send(message(alert()), **{'Content-Type': 'text/plain'})[0] == 415
    assert lab.send(message(alert()), path='/v1/action')[0] == 404
    assert lab.send(b' ' * (MAX_BODY + 1))[0] == 413
    assert lab.inbound.httpd.server_address[0] == '127.0.0.1'


def test_limits(lab):
    codes = [lab.send(message(), secret='y' * 20)[0] for _ in range(61)]
    assert codes[59] == 401 and codes[60] == 429
    # somebody without secret does not lock out the others
    assert lab.send(message(alert()))[0] == 200
    codes = [lab.send(message())[0] for _ in range(120)]
    assert codes[118] == 200 and codes[119] == 429


# --- events

def test_event_asks_once_for_many(lab):
    nagios, event = lab.servers['nagios'], {'schema': 1, 'monitor': 'nagios'}
    assert lab.send(event, EVENTS, '/v1/refresh') == (202, {'ok': True, 'planned': True}) and nagios.polls == 1
    lab.ticks = 1
    for _ in range(10):
        assert lab.send(event, EVENTS, '/v1/refresh')[0] == 202
    assert nagios.polls == 1 and [timer.wait for timer in lab.timers] == [MIN_GAP - 1]
    lab.ticks = MIN_GAP
    lab.timers[0].run()
    assert nagios.polls == 2 and lab.refresher.is_live('nagios')
    lab.ticks += 10000
    assert not lab.refresher.is_live('nagios')


def test_event_does_not_disturb_a_broken_monitor(lab):
    lab.servers['nagios'].failed_polls = 2
    assert lab.send({'schema': 1, 'monitor': 'nagios'}, EVENTS, '/v1/refresh')[1]['planned'] is False
    assert lab.servers['nagios'].polls == 0


def test_event_needs_its_own_secret(lab):
    event = {'schema': 1, 'monitor': 'nagios'}
    assert lab.send(event, SECRET, '/v1/refresh')[0] == 401
    assert lab.send({**event, 'monitor': 'x'}, EVENTS, '/v1/refresh')[0] == 404
    assert lab.send({**event, 'action': 'acknowledge'}, EVENTS, '/v1/refresh')[0] == 400
    lab.inbound.get_secret = lambda: ''
    assert lab.send(event, '', '/v1/refresh')[0] == 401


# --- deploys

DEPLOY = {'schema': 1, 'id': 'd1', 'source': 'ci', 'service': 'Shop', 'version': '1.2'}


def test_deploy_is_taken_once(lab, tmp_path):
    def send(**others):
        return lab.send({**DEPLOY, **others}, EVENTS, '/v1/deploys')
    assert send() == (200, {'ok': True, 'repeated': False}) and send() == (200, {'ok': True, 'repeated': True})
    assert send(version='2')[0] == 409 and send(source='other')[0] == 200
    # late ones are taken with their own time
    assert send(id='d2', time=at(-3600))[0] == 200
    assert send(id='d3', time=at(-100 * 86400))[0] == 400 and send(id='d4', service='')[0] == 400
    assert lab.send(DEPLOY, SECRET, '/v1/deploys')[0] == 401
    known = Deploys(tmp_path).entries
    assert [(entry['id'], entry['source'], entry['environment']) for entry in known] == [
        ('d2', 'ci', 'production'), ('d1', 'ci', 'production'), ('d1', 'other', 'production')]


def test_deploy_belongs_to_the_system_of_its_environment(tmp_path):
    from Nagstamon.catalog import Catalog, check
    catalog = Catalog(check({'schema': 1, 'systems': [
        {'id': 's', 'name': 'Shop', 'aliases': ['web-shop']}, {'id': 't', 'name': 'Shop', 'environment': 'test'}]}))
    deploys = Deploys(tmp_path, lambda: NOW)
    for number, (service, environment) in enumerate((('SHOP', 'production'), ('web-shop', 'Production'),
                                                     ('shop', 'test'), ('shop', 'stage'), ('crm', 'production'))):
        deploys.add({'id': str(number), 'source': 'ci', 'service': service, 'version': '1', 'environment': environment,
                     'time': NOW, 'url': '', 'digest': ''})
    assert [entry['id'] for entry, _ in deploys.of_systems(catalog, {'s'})] == ['0', '1']
    assert [entry['id'] for entry in deploys.unknown(catalog)] == ['3', '4']


# --- connector

@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    monkeypatch.setattr(conf, 'inbound_enabled', True)
    server = make_server(server_type='External')
    server.password = SECRET
    server.store = inbound_module.get_store(str(tmp_path))
    yield server
    conf.servers.pop('fake', None)


def tell(server, *alerts, **others):
    server.store.take(json.dumps(message(*alerts, source='fake', **others)).encode(), 'fake')
    return server.get_status()


def test_connector_shows_what_was_told(source):
    before = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    result = tell(source, alert(started=before, tags=['db'], acknowledged=True), alert('2', 'WARNING'),
                  alert('3', 'DOWN', service='', host='h2'))
    assert not result.error and source.source_state == 'OK'
    first = source.hosts['h1'].services['Backup']
    assert first.status == 'CRITICAL' and first.acknowledged and first.native_tags == ('external:db',)
    assert first.duration.startswith('1h') and source.hosts['h1'].services['Backup (2)'].status == 'WARNING'
    assert source.hosts['h2'].status == 'DOWN' and source.down == 1
    tell(source, full=True)
    assert source.hosts == {} and source.source_state == 'OK'


def test_silence_is_no_good_news(source, monkeypatch):
    assert 'yet' in source.get_status().error and source.source_state == 'ERROR'
    tell(source, alert(), next_within=60)
    source.store.clock = lambda: __import__('time').time() + 120
    assert 'promised' in source.get_status().error
    assert source.source_state == 'STALE' and 'Backup' in source.hosts['h1'].services
    monkeypatch.setattr(conf, 'inbound_enabled', False)
    assert 'switched off' in source.get_status().error
    monkeypatch.setattr(conf, 'inbound_enabled', True)
    source.password = 'password'
    assert 'characters' in source.get_status().error


def test_broken_file_is_put_aside(tmp_path):
    (tmp_path / 'inbound_alerts.json').write_text('{')
    store = Store(tmp_path)
    assert store.get('x')[0] is None and (tmp_path / 'inbound_alerts.broken').exists()


def test_settings_start_and_stop_it(tmp_path, monkeypatch):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    with socket.socket() as taken:
        taken.bind(('127.0.0.1', 0))
        taken.listen()
        monkeypatch.setattr(conf, 'inbound_port', taken.getsockname()[1])
        monkeypatch.setattr(conf, 'inbound_enabled', True)
        inbound_module.apply_inbound()
        assert inbound_module.current is None and 'can not be used' in inbound_module.problem
    inbound_module.apply_inbound()
    assert inbound_module.current.port == conf.inbound_port and not inbound_module.problem
    monkeypatch.setattr(conf, 'inbound_enabled', False)
    inbound_module.apply_inbound()
    assert inbound_module.current is None


def test_parallel_messages_are_all_kept(tmp_path):
    store = Store(tmp_path)
    bodies = [json.dumps(message(alert(str(number)))).encode() for number in range(30)]
    threads = [threading.Thread(target=store.take, args=(body, 'backup')) for body in bodies]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(Store(tmp_path).get('backup')[0]) == 30
    with pytest.raises(Refused):
        store.take(b'', 'backup')


def test_event_during_a_collection_is_not_lost():
    server = make_server()
    calls = []

    def collect():
        calls.append(1)
        if len(calls) == 1:
            server.request_poll()
        return Result()

    server._get_status = collect
    try:
        server.get_status()
        server.schedule_poll()
        assert server.poll_due()
        server.get_status()
        server.schedule_poll()
        assert not server.poll_due()
    finally:
        conf.servers.pop('fake', None)
