# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
Telegram bot: alerts from Nagstamon to Telegram and commands from Telegram to Nagstamon

- long polling (getUpdates), so no open port and no public address is needed
- only chats listed in telegram_chat_ids are served, everything else is ignored
- alerts follow the notify_if_* state filters of the Nagstamon notifications
- telegram_user_ids optionally limits the commands to some users of these chats
- an action has to be confirmed by the same user who asked for it, the log tells who it was
- actions reuse agent_api.run_action, need a confirmation button and land in agent_actions.log

Standard library only, no GUI imports: this module must stay importable without Qt.
"""

import http.client
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid

from Nagstamon import triage
from Nagstamon.agent_api import (ActionError,
                                 RateLimiter,
                                 append_action_log,
                                 conf_defaults,
                                 run_action,
                                 snapshot)
from Nagstamon.deliveries import DeliveryError, get_deliveries
from Nagstamon.incidents import get_group_seconds, get_priority, is_storm, why_inhibited
from Nagstamon.oncall import get_oncall

API_URL = 'https://api.telegram.org/bot{token}/{method}'
POLL_TIMEOUT = 25
ALERT_INTERVAL = 10
MAX_LIST = 30
MAX_MESSAGE = 4000
PENDING_TTL = 300
# commands and buttons per chat and minute
MAX_COMMANDS = 20
FIRST_STATUS_GRACE = 60

HELP = ('Nagstamon\n'
        '/status - counts per server\n'
        '/problemas - numbered list of current problems\n'
        '/ack N [comment] - acknowledge problem N\n'
        '/recheck N - recheck problem N\n'
        '/downtime N minutes [comment] - schedule downtime for problem N\n'
        'N is the number from the last /problemas of this chat.')


# their messages do not wait for others
URGENT_STATES = ('DOWN', 'UNREACHABLE', 'DISASTER', 'CRITICAL', 'HIGH')


class TelegramError(Exception):
    def __init__(self, text, code=0, retry_after=0):
        super().__init__(text)
        self.code, self.retry_after = code, retry_after


def parse_chat_ids(text):
    return {part.strip() for part in str(text or '').replace(';', ',').split(',') if part.strip()}


def alert_states(conf):
    """
    states the Nagstamon notifications are configured for
    """
    return {key[len('notify_if_'):].upper() for key, value in conf.__dict__.items()
            if key.startswith('notify_if_') and value is True}


def problem_key(problem):
    return problem['server'], problem['host'], problem['service']


def describe(problem):
    target = problem['host'] + (f' / {problem["service"]}' if problem['service'] else '')
    return f'{problem["status"]} {target} ({problem["server"]})'


def parse_command(text):
    """
    '/ack 3 disk full' -> ('ack', ['3', 'disk', 'full']) - bot suffix like /ack@MyBot removed
    """
    parts = str(text or '').strip().split()
    if not parts or not parts[0].startswith('/'):
        return None, []
    return parts[0][1:].split('@')[0].lower(), parts[1:]


def describe_uncertain(server):
    """
    for servers which could not be asked, their problems are not up to date
    """
    return f'{server["state"]}, ' + (f'last valid data {server["last_success"]}' if server['last_success']
                                     else 'no data yet')


def get_telegram_targets(conf):
    """
    chats which get alerts
    """
    if conf.telegram_enabled and conf.telegram_alerts and conf.telegram_bot_token:
        return sorted(parse_chat_ids(conf.telegram_chat_ids))
    return []


class TelegramSender:
    """
    sends what is waiting in the queue, a group of alerts becomes one message which gets longer
    """
    edits, single = True, False

    def __init__(self, bot):
        self.bot = bot

    @staticmethod
    def join(entries, previous):
        return '\n'.join(([previous['text']] if previous else []) + [entry['payload']['text'] for entry in entries])

    def fit(self, entries, previous):
        """
        as many as a message can take - a single one which is too long gets cut
        """
        count = 0
        while count < len(entries) and len(self.join(entries[:count + 1], previous)) <= MAX_MESSAGE:
            count += 1
        return count if count or previous else 1

    def send(self, target, entries, previous):
        text = self.join(entries, previous)[:MAX_MESSAGE]
        try:
            if previous:
                try:
                    self.bot.transport('editMessageText', {'chat_id': target, 'message_id': previous['message_id'],
                                                           'text': text, 'disable_web_page_preview': True})
                    return {**previous, 'text': text}
                except TelegramError as error:
                    if error.code != 400:
                        raise
                    if 'not modified' in str(error):
                        # it was already done, only the answer got lost
                        return {**previous, 'text': text}
                    # deleted meanwhile
                    text = self.join(entries, None)[:MAX_MESSAGE]
            answer = self.bot.send(target, text)
        except TelegramError as error:
            raise DeliveryError(str(error), permanent=400 <= error.code < 500 and error.code != 429,
                                retry_after=error.retry_after) from None
        message_id = answer.get('message_id') if isinstance(answer, dict) else None
        return {'message_id': message_id, 'text': text} if message_id else None


class TelegramBot:
    def __init__(self, token, chat_ids, servers, config_dir, defaults, states,
                 alerts=True, commands=True, transport=None, user_ids='', conf=None):
        # decides about incidents, without it nothing is inhibited
        self.conf = conf
        self.token = token
        self.chat_ids = parse_chat_ids(chat_ids)
        # empty means everybody in the allowed chats
        self.user_ids = parse_chat_ids(user_ids)
        self.limiter = RateLimiter(MAX_COMMANDS, 60)
        # chats which were already told to slow down
        self.slowed_down = set()
        self.servers = servers
        self.config_dir = config_dir
        self.defaults = defaults
        self.states = set(states)
        self.alerts = alerts
        self.commands = commands
        # transport(method, payload) -> result, replaced in tests
        self.transport = transport or self._http
        self.offset = 0
        # last numbered list per chat
        self.lists = {}
        # confirmation id -> (chat, request, created, user)
        self.pending = {}
        # alerting: problems already seen, servers which delivered a first status
        self.known = set()
        self.baselined = set()
        self.stop_event = threading.Event()
        self.threads = []
        self.started = time.time()

    # --- Telegram API -------------------------------------------------------------------

    def _http(self, method, payload):
        request = urllib.request.Request(API_URL.format(token=self.token, method=method),
                                         data=json.dumps(payload).encode('utf-8'),
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=POLL_TIMEOUT + 10) as response:
                data = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            # never put the URL into messages - it contains the token
            raise TelegramError(f'Telegram answered HTTP {error.code}{self.read_reason(error)}', error.code,
                                self.read_wait(error)) from None
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
            raise TelegramError(f'Telegram not reachable: {type(error).__name__}') from None
        if not data.get('ok'):
            raise TelegramError(str(data.get('description', 'Telegram error')))
        return data.get('result')

    @staticmethod
    def read_answer(error):
        # kept because it can be read only once
        if not hasattr(error, 'answer'):
            try:
                error.answer = json.loads(error.read(65536).decode('utf-8'))
            except (OSError, ValueError):
                error.answer = {}
        return error.answer if isinstance(error.answer, dict) else {}

    def read_reason(self, error):
        reason = str(self.read_answer(error).get('description') or '')[:200]
        return f': {reason}' if reason else ''

    def read_wait(self, error):
        wait = (self.read_answer(error).get('parameters') or {}).get('retry_after', 0)
        return min(wait, 900) if type(wait) is int else 0

    def send(self, chat_id, text, buttons=None):
        payload = {'chat_id': chat_id, 'text': text[:MAX_MESSAGE], 'disable_web_page_preview': True}
        if buttons:
            payload['reply_markup'] = {'inline_keyboard': [[{'text': label, 'callback_data': data}
                                                            for label, data in buttons]]}
        return self.transport('sendMessage', payload)

    # --- commands -----------------------------------------------------------------------

    def allowed(self, chat_id):
        return str(chat_id) in self.chat_ids

    def may_command(self, chat_id, user_id):
        if not self.commands or not self.allowed(chat_id):
            return False
        return not self.user_ids or user_id in self.user_ids

    def too_many(self, chat_id):
        """
        commands above the limit are ignored, the chat is told only once
        """
        if self.limiter.allow(str(chat_id)):
            self.slowed_down.discard(str(chat_id))
            return False
        if str(chat_id) not in self.slowed_down:
            self.slowed_down.add(str(chat_id))
            self.send(chat_id, 'Too many commands, try again in a minute.')
        return True

    @staticmethod
    def user_of(message):
        user_id = (message.get('from') or {}).get('id')
        return '' if user_id is None else str(user_id)

    def handle_update(self, update):
        if 'callback_query' in update:
            self.handle_callback(update['callback_query'])
            return
        message = update.get('message') or {}
        chat_id = (message.get('chat') or {}).get('id')
        if chat_id is None or not self.may_command(chat_id, self.user_of(message)):
            return
        command, args = parse_command(message.get('text'))
        if command is None or self.too_many(chat_id):
            return
        try:
            self.send(chat_id, self.answer(chat_id, command, args, self.user_of(message)))
        except ActionError as error:
            self.send(chat_id, f'Error: {error}')

    def answer(self, chat_id, command, args, user_id=''):
        if command in ('start', 'help', 'ajuda'):
            return HELP
        if command == 'status':
            data = snapshot(self.servers)
            lines = []
            for server in data['servers']:
                counts = ', '.join(f'{state} {count}' for state, count in sorted(server['counts'].items()))
                if server['state'] == 'OK':
                    counts = counts or 'OK'
                else:
                    counts = describe_uncertain(server) + (f' - {counts}' if counts else '')
                error = f' - error: {server["error"]}' if server['error'] else ''
                lines.append(f'{server["name"]}: {counts}{error}')
            return '\n'.join(lines) or 'No enabled server.'
        if command in ('problemas', 'problems', 'list'):
            data = snapshot(self.servers)
            problems = data['problems'][:MAX_LIST]
            self.lists[str(chat_id)] = problems
            uncertain = [f'{server["name"]}: {describe_uncertain(server)}'
                         for server in data['servers'] if server['state'] != 'OK']
            if not problems:
                return '\n'.join(uncertain + ['No known problems.' if uncertain else 'No problems.'])
            return '\n'.join(uncertain + [f'{number}. {describe(problem)}'
                             + (' [ack]' if problem['acknowledged'] else '')
                             + (' [downtime]' if problem['scheduled_downtime'] else '')
                             for number, problem in enumerate(problems, 1)])
        if command in ('ack', 'recheck', 'downtime'):
            self.ask_confirmation(chat_id, self.build_request(chat_id, command, args), user_id)
            return 'Confirm or cancel above.'
        return HELP

    def build_request(self, chat_id, command, args):
        if not args or not args[0].isdecimal():
            raise ActionError('give the problem number from /problemas')
        problems = self.lists.get(str(chat_id), [])
        number = int(args[0])
        if not 1 <= number <= len(problems):
            raise ActionError('unknown number, send /problemas again')
        problem = problems[number - 1]
        request = {'server': problem['server'], 'host': problem['host'], 'service': problem['service']}
        if command == 'recheck':
            request['action'] = 'recheck'
        elif command == 'ack':
            request['action'] = 'acknowledge'
            if len(args) > 1:
                request['comment'] = ' '.join(args[1:])
        else:
            if len(args) < 2 or not args[1].isdecimal():
                raise ActionError('usage: /downtime N minutes [comment]')
            total = int(args[1])
            request.update({'action': 'downtime', 'hours': total // 60, 'minutes': total % 60})
            if len(args) > 2:
                request['comment'] = ' '.join(args[2:])
        return request

    def ask_confirmation(self, chat_id, request, user_id=''):
        now = time.time()
        self.pending = {key: value for key, value in self.pending.items() if now - value[2] < PENDING_TTL}
        key = secrets.token_urlsafe(8)
        self.pending[key] = (str(chat_id), request, now, user_id)
        target = request['host'] + (f' / {request["service"]}' if request['service'] else '')
        detail = ''
        if request['action'] == 'downtime':
            detail = f' for {request["hours"]}h{request["minutes"]:02d}m'
        self.send(chat_id, f'{request["action"]} {target} ({request["server"]}){detail}?',
                  buttons=[('Confirm', f'ok:{key}'), ('Cancel', f'no:{key}')])

    def handle_callback(self, query):
        chat_id = ((query.get('message') or {}).get('chat') or {}).get('id')
        try:
            self.transport('answerCallbackQuery', {'callback_query_id': query.get('id')})
        except TelegramError:
            pass
        user_id = self.user_of(query)
        if chat_id is None or not self.may_command(chat_id, user_id) or self.too_many(chat_id):
            return
        choice, _, key = str(query.get('data', '')).partition(':')
        entry = self.pending.get(key)
        if entry is not None and entry[0] == str(chat_id) and entry[3] != user_id:
            self.send(chat_id, 'Only the user who asked for it can confirm or cancel.')
            return
        # valid only once, whatever comes next
        self.pending.pop(key, None)
        if entry is None or entry[0] != str(chat_id) or time.time() - entry[2] >= PENDING_TTL:
            self.send(chat_id, 'Expired, send the command again.')
            return
        request = entry[1]
        source = f'telegram:{chat_id}' + (f':{user_id}' if user_id else '')
        if choice != 'ok':
            append_action_log(self.config_dir, request, outcome='cancelled', source=source)
            self.send(chat_id, 'Cancelled.')
            return
        try:
            result = run_action(self.servers, request, self.defaults, source=source, config_dir=self.config_dir)
            append_action_log(self.config_dir, request, result=result, source=source)
            target = f'{request["action"]} {request["host"]} {request["service"]}'.strip()
            self.send(chat_id, f'Done: {target}' if result['ok'] else f'Unknown result: {target} - {result["message"]}')
        except ActionError as error:
            append_action_log(self.config_dir, request, error=str(error), source=source)
            self.send(chat_id, f'Error: {error}')
        except Exception as error:
            append_action_log(self.config_dir, request, error=repr(error), source=source)
            self.send(chat_id, 'Action failed, see agent_actions.log')

    # --- alerts -------------------------------------------------------------------------

    def new_alerts(self):
        """
        problems which appeared since the last call - the first status of every server is
        only remembered, so starting Nagstamon does not flood the chat
        """
        fresh = []
        current = set()
        ready = set()
        for name, server in list(self.servers.items()):
            # not every monitor type fills status_code, so a quiet minute also counts as first status
            if getattr(server, 'enabled', True) and not getattr(server, 'status_description', '') \
                    and (getattr(server, 'status_code', 0) or time.time() - self.started > FIRST_STATUS_GRACE):
                ready.add(name)
        for problem in snapshot(self.servers)['problems']:
            if problem['server'] not in ready:
                continue
            if problem['status'] not in self.states or problem['acknowledged'] or \
                    problem['scheduled_downtime'] and not problem['escalated']:
                continue
            if self.conf and why_inhibited(self.conf, *problem_key(problem)):
                # it is new as soon as it does not wait for its cause anymore
                continue
            if self.conf and triage.suppresses(self.conf, 'notify', *problem_key(problem), problem['status'],
                                               duration=problem.get('duration', '')):
                continue
            key = problem_key(problem) + (problem['status'],)
            current.add(key)
            if problem['server'] in self.baselined and key not in self.known:
                fresh.append(problem)
        # servers in error keep their known problems, so recovering does not resend them
        self.known = {key for key in self.known if key[0] not in ready} | current
        self.baselined |= ready
        return fresh

    def check_alerts(self):
        fresh = self.new_alerts()
        if fresh:
            queue = get_deliveries(self.config_dir)
            storm = self.conf is not None and is_storm(self.conf)
            if self.conf is not None:
                queue.window = get_group_seconds(self.conf)
            # the queue tries again if Telegram is not reachable
            entries = [{'id': uuid.uuid4().hex, 'summary': describe(problem),
                        'urgent': get_priority(self.conf, *problem_key(problem), problem['status']) == 1 if storm
                        else problem['status'] in URGENT_STATES,
                        'payload': {'text': describe(problem) + f'\n  {problem["status_information"]}'}}
                       for problem in fresh]
            for chat_id in sorted(self.chat_ids):
                queue.add('telegram', chat_id, entries)

    # --- threads ------------------------------------------------------------------------

    def poll_loop(self):
        while not self.stop_event.is_set():
            try:
                updates = self.transport('getUpdates', {'offset': self.offset, 'timeout': POLL_TIMEOUT,
                                                        'allowed_updates': ['message', 'callback_query']})
                for update in updates or []:
                    if self.stop_event.is_set():
                        break
                    self.offset = max(self.offset, update.get('update_id', 0) + 1)
                    try:
                        self.handle_update(update)
                    except TelegramError:
                        pass
                    except Exception as error:
                        # one command which fails must not end all others
                        self.complain('a command', error)
            except TelegramError:
                self.stop_event.wait(15)
            except Exception as error:
                self.complain('getting commands', error)
                self.stop_event.wait(15)

    @staticmethod
    def complain(what, error):
        # only the type, the text could contain the token
        print(f'Telegram: {what} failed: {type(error).__name__}')

    def alert_loop(self):
        while not self.stop_event.wait(ALERT_INTERVAL):
            try:
                self.check_alerts()
            except Exception as error:
                self.complain('looking for alerts', error)

    def start(self):
        if self.commands:
            self.threads.append(threading.Thread(target=self.poll_loop, name='telegram-poll', daemon=True))
        if self.alerts:
            self.threads.append(threading.Thread(target=self.alert_loop, name='telegram-alerts', daemon=True))
        for thread in self.threads:
            thread.start()
        return self

    def stop(self):
        self.stop_event.set()


# the bot of the running Nagstamon, None while switched off
current = None


def stop_telegram():
    global current
    if current is not None:
        current.stop()
        current = None


def apply_telegram(conf=None, servers=None):
    """
    (re)start the bot following the settings - called at startup and after OK in settings
    """
    global current
    if current is not None:
        current.stop()
        current = None
    if conf is None:
        from Nagstamon.config import conf
    if servers is None:
        from Nagstamon.servers import servers
    queue = get_deliveries(conf.configdir)
    queue.end('telegram')
    usual = get_telegram_targets(conf)
    queue.drop_others('telegram', {*usual, *get_oncall(conf.configdir).get_chats()} if usual else ())
    if not conf.telegram_enabled or not conf.telegram_bot_token or not parse_chat_ids(conf.telegram_chat_ids):
        return None
    current = TelegramBot(conf.telegram_bot_token, conf.telegram_chat_ids, servers, conf.configdir,
                          conf_defaults(conf), alert_states(conf),
                          alerts=conf.telegram_alerts, commands=conf.telegram_commands,
                          user_ids=conf.telegram_user_ids, conf=conf).start()
    if conf.telegram_alerts:
        queue.valid_seconds = max(1, int(conf.delivery_minutes)) * 60
        queue.window = get_group_seconds(conf)
        queue.start('telegram', TelegramSender(current))
    return current


def send_test(token, chat_ids):
    """
    test message from the settings dialog - returns an error text or None
    """
    bot = TelegramBot(token, chat_ids, {}, '.', {}, ())
    if not bot.chat_ids:
        return 'no chat id'
    try:
        for chat_id in sorted(bot.chat_ids):
            bot.send(chat_id, 'Nagstamon: test message OK')
    except TelegramError as error:
        return str(error)
    return None
