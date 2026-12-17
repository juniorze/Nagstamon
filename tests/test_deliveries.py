"""
the queue of notifications, the webhook and reminders - the only server is one of these tests on this computer
"""

import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import time
from types import SimpleNamespace

import pytest

from Nagstamon.deliveries import Deliveries, DeliveryError, MAX_ATTEMPTS, MAX_WAITING
from Nagstamon.notifier import apply_webhook, load_reminders, observe, save_reminders
from Nagstamon.telegram_bot import TelegramBot, TelegramError, TelegramSender
from Nagstamon.webhook import find_problem, send_test, WebhookSender


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Sender:
    edits, single = False, False

    def __init__(self):
        self.sent, self.error = [], None

    def fit(self, entries, previous):
        return len(entries)

    def send(self, target, entries, previous):
        if self.error:
            raise self.error
        self.sent.append([entry['id'] for entry in entries])
        self.previous = previous
        return {'message': len(self.sent)}


def entry(name, urgent=False, **payload):
    return {'id': name, 'summary': f'about {name}', 'urgent': urgent, 'payload': payload}


@pytest.fixture
def queue(tmp_path):
    return make(tmp_path)


def make(tmp_path):
    clock, sender = Clock(), Sender()
    queue = Deliveries(tmp_path, clock)
    queue.senders['x'] = sender
    queue.clock_, queue.sender = clock, sender
    return queue


def states(queue):
    return {row['id']: row['state'] for row in queue.latest()}


# --- queue

def test_restart_keeps_what_is_waiting_and_sends_it_once(queue, tmp_path):
    queue.sender.error = DeliveryError('down')
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    assert states(queue) == {'a': 'waiting'}
    queue.stop(time.monotonic() + 1)

    again = make(tmp_path)
    again.deliver('x')
    again.deliver('x')
    assert again.sender.sent == [['a']] and states(again) == {'a': 'sent'}
    # the same once more
    again.add('x', 'one', [entry('a')])
    again.deliver('x')
    assert again.sender.sent == [['a']]


def test_old_ones_are_not_sent(queue):
    queue.valid_seconds = 60
    queue.add('x', 'one', [entry('a')])
    queue.persist()
    queue.clock_.now += 61
    queue.deliver('x')
    assert queue.sender.sent == [] and states(queue) == {'a': 'expired'}


def test_waits_longer_after_every_failure_and_gives_up(queue):
    queue.valid_seconds = 10 ** 6
    queue.sender.error = DeliveryError('down')
    queue.add('x', 'one', [entry('a')])
    waits = []
    for _ in range(MAX_ATTEMPTS):
        queue.deliver('x')
        begin = queue.clock_.now
        if states(queue)['a'] == 'failed':
            break
        before = queue.latest()[0]['attempts']
        while queue.latest()[0]['attempts'] == before and states(queue)['a'] == 'waiting':
            queue.clock_.now += 1
            queue.deliver('x')
        waits.append(queue.clock_.now - begin)
    assert waits[0] >= 5 and waits == sorted(waits) and waits[-1] > waits[0]
    row = queue.latest()[0]
    assert row['state'] == 'failed' and row['attempts'] == MAX_ATTEMPTS and row['error'] == 'down'
    # by hand
    queue.sender.error = None
    queue.retry([row['number']])
    queue.deliver('x')
    assert states(queue) == {'a': 'sent'}


def test_refused_is_not_repeated(queue):
    queue.sender.error = DeliveryError('HTTP 400', permanent=True)
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    assert states(queue) == {'a': 'failed'}


def test_server_tells_when_to_come_back(queue):
    queue.sender.error = DeliveryError('HTTP 429', retry_after=300)
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    queue.sender.error = None
    queue.clock_.now += 299
    queue.deliver('x')
    assert queue.sender.sent == []
    queue.clock_.now += 2
    queue.deliver('x')
    assert queue.sender.sent == [['a']]


def test_one_target_does_not_stop_the_other(queue):
    queue.sender.send = lambda target, entries, previous: (_ for _ in ()).throw(DeliveryError('down')) \
        if target == 'one' else queue.sender.sent.append(target)
    queue.add('x', 'one', [entry('a')])
    queue.add('x', 'two', [entry('a')])
    queue.deliver('x')
    assert queue.sender.sent == ['two']


def test_queue_has_a_limit(queue):
    queue.add('x', 'one', [entry('first', urgent=True)] + [entry(f'{number}') for number in range(MAX_WAITING)])
    queue.persist()
    waiting = [row for row in queue.latest(MAX_WAITING + 5) if row['state'] == 'waiting']
    assert len(waiting) == MAX_WAITING and 'first' in [row['id'] for row in waiting]
    assert [row['id'] for row in queue.latest(MAX_WAITING + 5) if row['state'] == 'failed'] == ['0']


def test_burst_becomes_groups_and_critical_does_not_wait(queue):
    queue.window = 60
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    for name in 'bc':
        queue.add('x', 'one', [entry(name)])
        queue.deliver('x')
    assert queue.sender.sent == [['a']]
    queue.add('x', 'one', [entry('d', urgent=True)])
    queue.deliver('x')
    assert queue.sender.sent == [['a'], ['b', 'c', 'd']]
    queue.add('x', 'one', [entry('e')])
    queue.deliver('x')
    assert len(queue.sender.sent) == 2
    queue.clock_.now += 61
    queue.deliver('x')
    assert queue.sender.sent[-1] == ['e']


def test_message_is_extended_where_that_is_possible(queue):
    queue.window, queue.sender.edits = 60, True
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    queue.add('x', 'one', [entry('b')])
    queue.deliver('x')
    assert queue.sender.sent == [['a'], ['b']] and queue.sender.previous == {'message': 1}
    queue.add('x', 'one', [entry('c', urgent=True)])
    queue.deliver('x')
    assert queue.sender.previous is None


def test_another_destination_gets_nothing_of_the_old_one(queue):
    queue.add('x', 'one', [entry('a')])
    queue.drop_others('x', {'two'})
    queue.deliver('x')
    assert queue.sender.sent == [] and states(queue) == {'a': 'failed'}


def test_credentials_are_not_stored(queue, tmp_path):
    queue.add('x', 'one', [entry('a', text='login failed password=geheim123')], ('m', {'text': 'password=geheim123'}))
    queue.persist()
    queue.stop(time.monotonic() + 1)
    assert all(b'geheim123' not in path.read_bytes() for path in tmp_path.iterdir())


def test_broken_database_does_not_stop_notifications(tmp_path):
    (tmp_path / 'deliveries.sqlite3').write_bytes(b'nonsense' * 1000)
    queue = make(tmp_path)
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    assert queue.sender.sent == [['a']]
    assert (tmp_path / 'deliveries.broken.sqlite3').exists()


def test_without_disk_they_are_sent_nevertheless(tmp_path):
    (tmp_path / 'deliveries.sqlite3').mkdir()
    queue = make(tmp_path)
    queue.add('x', 'one', [entry('a')])
    queue.deliver('x')
    assert queue.sender.sent == [['a']] and queue.problem


def test_a_slow_destination_does_not_hold_up_anybody(tmp_path):
    release, sender = threading.Event(), Sender()
    sender.send = lambda *_: release.wait(10)
    queue = Deliveries(tmp_path)
    queue.start('x', sender)
    queue.add('x', 'one', [entry('a')])
    begin = time.monotonic()
    time.sleep(0.2)
    queue.add('x', 'one', [entry('b')])
    queue.stop(time.monotonic() + 0.5)
    assert time.monotonic() - begin < 3
    # what could not be sent is there next time
    assert states(Deliveries(tmp_path)) == {'a': 'waiting', 'b': 'waiting'}
    release.set()


def test_no_file_as_long_as_nothing_is_sent(tmp_path):
    apply_webhook(settings(tmp_path, webhook_enabled=False), Deliveries(tmp_path))
    observe('m', {}, settings(tmp_path, webhook_enabled=False))
    assert list(tmp_path.iterdir()) == []


# --- what is told about a collection

class Item:
    site, eventid, duration = '', '', '1m'
    escalated = False

    def __init__(self, host, service, status, **others):
        self.host, self.name, self.status = host, service or host, status
        self.status_information, self.acknowledged, self.scheduled_downtime, self.visible = 'text', False, False, True
        self.services = {}
        self.is_host = lambda: not service
        self.__dict__.update(others)

    def get_host_name(self):
        return self.host

    def get_service_name(self):
        return self.name


def settings(tmp_path, **others):
    return SimpleNamespace(**{
        'configdir': str(tmp_path), 'webhook_enabled': True, 'webhook_url': 'https://example.test/hook',
        'webhook_details': True, 'telegram_enabled': False, 'telegram_alerts': True, 'telegram_chat_ids': '',
        'telegram_bot_token': '', 'reminder_rules': '', 'priority_rules': '', 'delivery_minutes': 60,
        'notify_group_seconds': 0, 'notify_if_critical': True, 'notify_if_warning': False,
        'notify_if_unknown': True, 'incidents_enabled': False, 'incident_minutes': 15, 'storm_alerts': 0,
        'inhibit_enabled': False, 'gmud_downtime_rules': '[]', **others})


@pytest.fixture
def collect(tmp_path):
    queue = make(tmp_path)
    queue.senders.clear()
    conf = settings(tmp_path)

    def go(*items, after=10, **changes):
        conf.__dict__.update(changes)
        queue.clock_.now += after
        before = {row['number'] for row in queue.latest(1000)}
        observe('m', {number: item for number, item in enumerate(items)}, conf, queue)
        queue.persist()
        return [row['payload'] for row in reversed(queue.latest(1000)) if row['number'] not in before]
    go.queue, go.conf = queue, conf
    return go


def kinds(events):
    return [event['event'] for event in events]


def test_transitions(collect):
    bad = Item('h', 'disk', 'CRITICAL')
    # what is there already is no news
    assert collect(Item('old', '', 'CRITICAL')) == []
    old = Item('old', '', 'CRITICAL')
    opened = collect(old, bad)
    assert kinds(opened) == ['opened']
    assert {key: opened[0][key] for key in ('monitor', 'host', 'service', 'status', 'text', 'priority')} == {
        'monitor': 'm', 'host': 'h', 'service': 'disk', 'status': 'CRITICAL', 'text': 'text', 'priority': 'P2'}
    assert collect(old, bad) == []
    bad.acknowledged = True
    assert kinds(collect(old, bad)) == ['acknowledged']
    bad.status = 'UNKNOWN'
    changed = collect(old, bad)
    assert kinds(changed) == ['status'] and changed[0]['previous'] == 'CRITICAL'
    ended = collect(old)
    assert kinds(ended) == ['resolved'] and ended[0]['alert'] == opened[0]['alert']
    assert len({event['id'] for event in opened + changed + ended}) == 3


def test_only_what_the_user_wants_to_know(collect):
    collect()
    warning, hidden = Item('w', 'x', 'WARNING'), Item('h', 'x', 'CRITICAL', visible=False)
    assert collect(warning, hidden) == []
    # it became worse, the other one is shown now
    warning.status, hidden.visible = 'CRITICAL', True
    assert kinds(collect(warning, hidden)) == ['opened', 'opened']
    # hiding is no recovery
    hidden.visible = False
    assert collect(warning, hidden) == []
    assert kinds(collect(warning)) == ['resolved']
    warning.acknowledged = True
    assert collect(warning, webhook_details=False) == []


def test_restart_knows_what_was_told(collect, tmp_path):
    bad = Item('h', 'disk', 'CRITICAL')
    collect()
    alert = collect(bad)[0]['alert']
    collect.queue.stop(time.monotonic() + 1)
    again = make(tmp_path)
    again.clock_.now = 5000
    observe('m', {}, collect.conf, again)
    again.persist()
    last = again.latest()[0]['payload']
    assert (last['event'], last['alert']) == ('resolved', alert)


def test_switched_off_nothing_is_remembered(collect):
    collect()
    collect.conf.webhook_enabled = False
    apply_webhook(collect.conf, collect.queue)
    assert collect(Item('h', '', 'CRITICAL')) == []
    assert collect(Item('h', '', 'CRITICAL'), webhook_enabled=True) == []


def test_reminders_end_with_the_limit_and_the_acknowledgement(collect):
    rules = save_reminders({2: {'minutes': 10, 'times': 2}})
    assert load_reminders(rules) == {2: {'minutes': 10, 'times': 2}}
    assert load_reminders('nonsense') == load_reminders('{"2": {"minutes": -5}}') == {}
    bad, other = Item('h', 'disk', 'CRITICAL'), Item('h', 'other', 'UNKNOWN')
    collect(reminder_rules=rules)
    assert len(collect(bad, other)) == 2
    assert collect(bad, after=300) != []
    first = collect(bad, after=300)
    assert kinds(first) == ['reminder'] and (first[0]['reminder'], first[0]['reminders']) == (1, 2)
    assert kinds(collect(bad, after=600)) == ['reminder']
    assert collect(bad, after=6000) == []
    # somebody cares, and then not anymore
    bad.acknowledged = True
    assert kinds(collect(bad)) == ['acknowledged']
    assert collect(bad, after=6000) == []
    bad.acknowledged = False
    assert kinds(collect(bad)) == ['unacknowledged']
    assert kinds(collect(bad, after=600)) == ['reminder']
    bad.scheduled_downtime = True
    assert kinds(collect(bad, after=600)) == ['downtime']
    assert kinds(collect(after=6000)) == ['resolved']
    assert collect(after=6000) == []


def test_reminders_by_telegram(collect):
    changes = {'webhook_enabled': False, 'telegram_enabled': True, 'telegram_bot_token': 't',
               'telegram_chat_ids': '5, 6', 'reminder_rules': save_reminders({2: {'minutes': 1, 'times': 3}})}
    bad = Item('h', 'disk', 'CRITICAL')
    collect(**changes)
    # the first message is the one of the bot itself
    assert collect(bad) == []
    texts = [payload['text'] for payload in collect(bad, after=60)]
    assert len(texts) == 2 and texts[0].startswith('Reminder 1 of 3: CRITICAL h / disk (m)')


# --- webhook

@pytest.fixture
def receiver():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            self.server.requests.append((self.headers, body))
            status, headers = self.server.answers.pop(0) if self.server.answers else (200, {})
            time.sleep(self.server.delay)
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def log_message(self, *_):
            pass
    server = HTTPServer(('127.0.0.1', 0), Handler)
    server.requests, server.answers, server.delay = [], [], 0
    server.url = f'http://127.0.0.1:{server.server_port}/hook?sig=geheim'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def events(*names):
    return [entry(name, id=name, event='opened') for name in names]


def test_webhook_is_signed(receiver):
    sender = WebhookSender(receiver.url, 'key')
    sender.send(sender.target, events('a', 'b'), None)
    headers, body = receiver.requests[0]
    message = json.loads(body)
    assert message['schema'] == 1 and [event['id'] for event in message['events']] == ['a', 'b']
    expected = hmac.new(b'key', headers['X-Nagstamon-Timestamp'].encode() + b'.' + body, hashlib.sha256).hexdigest()
    assert headers['X-Nagstamon-Signature'] == f'sha256={expected}'
    assert headers['X-Nagstamon-Id'] == message['id'] and abs(int(headers['X-Nagstamon-Timestamp']) - time.time()) < 5
    # the same attempt again has the same id
    sender.send(sender.target, events('a', 'b'), None)
    assert receiver.requests[1][0]['X-Nagstamon-Id'] == message['id']
    WebhookSender(receiver.url, '').send('', events('a'), None)
    assert 'X-Nagstamon-Signature' not in receiver.requests[2][0]


@pytest.mark.parametrize('status, headers, permanent, wait', (
    (400, {}, True, 0), (401, {}, True, 0), (302, {'Location': 'https://example.test'}, True, 0),
    (429, {'Retry-After': '30'}, False, 30), (500, {}, False, 0), (408, {}, False, 0)))
def test_webhook_errors(receiver, status, headers, permanent, wait):
    receiver.answers.append((status, headers))
    with pytest.raises(DeliveryError) as caught:
        WebhookSender(receiver.url, 'key').send('', events('a'), None)
    assert (caught.value.permanent, caught.value.retry_after) == (permanent, wait)
    assert 'geheim' not in str(caught.value) and len(receiver.requests) == 1


def test_webhook_slow_or_gone(receiver):
    receiver.delay = 0.6
    with pytest.raises(DeliveryError) as caught:
        WebhookSender(receiver.url, '', timeout=0.2).send('', events('a'), None)
    assert not caught.value.permanent and 'geheim' not in str(caught.value)
    with pytest.raises(DeliveryError):
        WebhookSender('http://127.0.0.1:9/?sig=geheim', '').send('', events('a'), None)


def test_webhook_address():
    for good in ('https://example.test/x?y=1', 'http://localhost:5678/hook', 'http://127.0.0.1/x', 'http://[::1]/x'):
        assert find_problem(good) == ''
    for bad in ('', 'example.test', 'http://example.test/x', 'ftp://example.test', 'https://', 'https://u:p@example.test',
                'http://localhost.example.test', 'https://example.test:port', 'https://exa mple.test'):
        assert find_problem(bad), bad


def test_webhook_test_message(receiver):
    assert send_test(receiver.url, 'key') is None
    assert json.loads(receiver.requests[0][1])['events'][0]['event'] == 'test'
    receiver.answers.append((404, {}))
    assert '404' in send_test(receiver.url, 'key')


def test_webhook_delivers_after_a_restart(receiver, tmp_path):
    receiver.answers.append((503, {}))
    for _ in range(2):
        queue = Deliveries(tmp_path)
        queue.senders['webhook'] = sender = WebhookSender(receiver.url, 'key')
        queue.add('webhook', sender.target, events('a'))
        queue.deliver('webhook')
        queue.stop(time.monotonic() + 1)
    assert [json.loads(body)['events'][0]['id'] for _, body in receiver.requests] == ['a', 'a']
    assert states(Deliveries(tmp_path)) == {'a': 'sent'}


# --- Telegram

class Telegram:
    def __init__(self):
        self.calls, self.errors = [], []

    def __call__(self, method, payload):
        self.calls.append((method, payload))
        if self.errors:
            raise self.errors.pop(0)
        return {'message_id': len(self.calls)}


@pytest.fixture
def telegram(tmp_path):
    transport = Telegram()
    bot = TelegramBot('t', '5', {}, tmp_path, {}, ('CRITICAL',), transport=transport)
    return SimpleNamespace(sender=TelegramSender(bot), transport=transport, bot=bot)


def texts(*names):
    return [entry(name, text=name) for name in names]


def test_telegram_message_is_extended(telegram):
    first = telegram.sender.send('5', texts('a', 'b'), None)
    second = telegram.sender.send('5', texts('c'), first)
    assert [call[0] for call in telegram.transport.calls] == ['sendMessage', 'editMessageText']
    assert telegram.transport.calls[1][1]['text'] == 'a\nb\nc' and telegram.transport.calls[1][1]['message_id'] == 1
    # somebody deleted it
    telegram.transport.errors = [TelegramError('Bad Request', code=400)]
    telegram.sender.send('5', texts('d'), second)
    assert telegram.transport.calls[-1][0] == 'sendMessage' and telegram.transport.calls[-1][1]['text'] == 'd'


def test_telegram_message_is_never_cut_silently(telegram):
    many = texts(*('x' * 1500 for _ in range(5)))
    assert telegram.sender.fit(many, None) == 2
    assert telegram.sender.fit(many, {'message_id': 1, 'text': 'y' * 3000}) == 0
    assert telegram.sender.fit(texts('z' * 9000), None) == 1


@pytest.mark.parametrize('error, permanent, wait', (
    (TelegramError('x', code=403), True, 0), (TelegramError('x', code=429, retry_after=7), False, 7),
    (TelegramError('x'), False, 0), (TelegramError('x', code=502), False, 0)))
def test_telegram_errors(telegram, error, permanent, wait):
    telegram.transport.errors = [error]
    with pytest.raises(DeliveryError) as caught:
        telegram.sender.send('5', texts('a'), None)
    assert (caught.value.permanent, caught.value.retry_after) == (permanent, wait)


def test_telegram_alerts_take_the_queue(telegram, tmp_path, monkeypatch):
    queue = make(tmp_path)
    monkeypatch.setattr('Nagstamon.telegram_bot.get_deliveries', lambda folder: queue)
    problem = {'server': 'm', 'host': 'h', 'service': 's', 'status': 'CRITICAL', 'status_information': 'bad'}
    monkeypatch.setattr(telegram.bot, 'new_alerts', lambda: [problem, {**problem, 'status': 'WARNING'}])
    telegram.bot.check_alerts()
    queue.persist()
    rows = queue.latest()
    assert [(row['channel'], row['target'], row['urgent']) for row in rows] == [('telegram', '5', 0), ('telegram', '5', 1)]
    assert rows[1]['payload']['text'] == 'CRITICAL h / s (m)\n  bad' and telegram.transport.calls == []
