"""
Telegram bot with a fake transport - no network, no GUI, no real configuration folder
"""

import http.client
import json

import pytest

from Nagstamon import telegram_bot
from Nagstamon.telegram_bot import TelegramBot, alert_states, parse_chat_ids, parse_command
from test_agent_api import DEFAULTS, FakeServer, Item


class Transport:
    def __init__(self):
        self.calls = []

    def __call__(self, method, payload):
        self.calls.append((method, payload))
        return True

    def sent(self):
        return [p for m, p in self.calls if m == 'sendMessage']


@pytest.fixture
def bot(tmp_path):
    server = FakeServer('nagios1')
    server.status_code = 200
    transport = Transport()
    instance = TelegramBot('t', '111, -222', {'nagios1': server}, tmp_path, DEFAULTS,
                           {'DOWN', 'CRITICAL'}, transport=transport)
    return instance, server, transport, tmp_path


def message(text, chat=111):
    return {'update_id': 1, 'message': {'chat': {'id': chat}, 'text': text}}


def callback(data, chat=111):
    return {'update_id': 2, 'callback_query': {'id': 'q', 'data': data, 'message': {'chat': {'id': chat}}}}


def test_parse_helpers():
    assert parse_chat_ids(' 1, -2;3,,') == {'1', '-2', '3'}
    assert parse_chat_ids(-100) == {'-100'}
    assert parse_command('/ack@MyBot 3 disk full') == ('ack', ['3', 'disk', 'full'])
    assert parse_command('hello') == (None, [])


def test_alert_states_follow_notification_filters():
    class Conf:
        pass
    conf = Conf()
    conf.__dict__.update({'notify_if_down': True, 'notify_if_warning': False, 'notify_if_critical': True})
    assert alert_states(conf) == {'DOWN', 'CRITICAL'}


def test_unknown_chat_is_ignored(bot):
    instance, _, transport, _ = bot
    instance.handle_update(message('/status', chat=999))
    assert transport.calls == []


def test_status_and_list(bot):
    instance, _, transport, _ = bot
    instance.handle_update(message('/status'))
    assert 'nagios1' in transport.sent()[-1]['text']
    instance.handle_update(message('/problemas'))
    text = transport.sent()[-1]['text']
    assert text.startswith('1. CRITICAL web02 / HTTP') and '[ack]' in text


def test_action_needs_confirmation_and_is_logged(bot):
    instance, server, transport, tmp_path = bot
    instance.handle_update(message('/problemas'))
    instance.handle_update(message('/downtime 1 90 maintenance'))
    assert server.calls == []
    keyboard = transport.sent()[-2]['reply_markup']['inline_keyboard'][0]
    confirm = keyboard[0]['callback_data']
    # another chat cannot confirm
    instance.handle_update(callback(confirm, chat=-222))
    assert server.calls == []
    instance.handle_update(message('/downtime 1 90 maintenance'))
    confirm = transport.sent()[-2]['reply_markup']['inline_keyboard'][0][0]['callback_data']
    instance.handle_update(callback(confirm))
    action, info = server.calls[0]
    assert action == 'downtime' and info['hours'] == 1 and info['minutes'] == 30
    assert info['comment'] == 'maintenance'
    entry = json.loads((tmp_path / 'agent_actions.log').read_text(encoding='utf-8').splitlines()[-1])
    assert entry['ok'] and entry['source'] == 'telegram:111'


def test_cancel_does_nothing(bot):
    instance, server, transport, _ = bot
    instance.handle_update(message('/problemas'))
    instance.handle_update(message('/recheck 1'))
    cancel = transport.sent()[-2]['reply_markup']['inline_keyboard'][0][1]['callback_data']
    instance.handle_update(callback(cancel))
    assert server.calls == [] and transport.sent()[-1]['text'] == 'Cancelled.'


def test_bad_number(bot):
    instance, server, transport, _ = bot
    instance.handle_update(message('/ack 1'))
    assert transport.sent()[-1]['text'].startswith('Error:')
    assert server.calls == []


def test_commands_switched_off(bot):
    instance, _, transport, _ = bot
    instance.commands = False
    instance.handle_update(message('/status'))
    assert transport.calls == []


def test_alerts_baseline_then_only_new(bot):
    instance, server, transport, _ = bot
    # first status: remembered, not sent
    assert instance.new_alerts() == []
    server.nagitems_filtered['services']['CRITICAL'].append(Item('app03', 'Disk', 'CRITICAL'))
    fresh = instance.new_alerts()
    assert [(p['host'], p['service']) for p in fresh] == [('app03', 'Disk')]
    # same problem again is not repeated, WARNING is filtered, acknowledged is skipped
    assert instance.new_alerts() == []
    instance.check_alerts()
    assert transport.sent() == []


def test_no_alerts_while_server_in_error(bot):
    instance, server, _, _ = bot
    instance.new_alerts()
    server.status_description = 'connection refused'
    server.nagitems_filtered['hosts']['DOWN'].append(Item('db09', '', 'DOWN'))
    assert instance.new_alerts() == []


def test_apply_telegram_needs_token_and_chats(tmp_path):
    class Conf:
        configdir = tmp_path
        telegram_enabled = True
        telegram_alerts = True
        telegram_bot_token = ''
        telegram_chat_ids = '1'
    assert telegram_bot.apply_telegram(Conf(), {}) is None


def test_cut_answer_is_a_telegram_error(bot, monkeypatch):
    class Cut:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            raise http.client.IncompleteRead(b'{')
    monkeypatch.setattr(telegram_bot.urllib.request, 'urlopen', lambda *_, **__: Cut())
    with pytest.raises(telegram_bot.TelegramError, match='IncompleteRead'):
        bot[0]._http('getUpdates', {})


def test_commands_survive_every_error(bot, monkeypatch, capsys):
    instance, _, _, _ = bot
    answers = [RuntimeError('secret detail'), [message('/status')], [dict(message('/status'), update_id=5)]]
    handled = []

    def transport(method, payload):
        if not answers:
            instance.stop_event.set()
            return []
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def handle(update):
        handled.append(update['update_id'])
        if len(handled) == 1:
            raise OSError('log file')
    instance.transport = transport
    monkeypatch.setattr(instance, 'handle_update', handle)
    monkeypatch.setattr(instance.stop_event, 'wait', lambda seconds: None)
    instance.poll_loop()
    assert handled == [1, 5]
    printed = capsys.readouterr().out
    assert 'RuntimeError' in printed and 'OSError' in printed and 'secret detail' not in printed
