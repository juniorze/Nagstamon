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
- actions reuse agent_api.run_action, need a confirmation button and land in agent_actions.log

Standard library only, no GUI imports: this module must stay importable without Qt.
"""

import json
import secrets
import threading
import time
import urllib.error
import urllib.request

from Nagstamon.agent_api import (ActionError,
                                 append_action_log,
                                 conf_defaults,
                                 run_action,
                                 snapshot)

API_URL = 'https://api.telegram.org/bot{token}/{method}'
POLL_TIMEOUT = 25
ALERT_INTERVAL = 10
MAX_LIST = 30
MAX_MESSAGE = 4000
PENDING_TTL = 300
FIRST_STATUS_GRACE = 60

HELP = ('Nagstamon\n'
        '/status - counts per server\n'
        '/problemas - numbered list of current problems\n'
        '/ack N [comment] - acknowledge problem N\n'
        '/recheck N - recheck problem N\n'
        '/downtime N minutes [comment] - schedule downtime for problem N\n'
        'N is the number from the last /problemas of this chat.')


class TelegramError(Exception):
    pass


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


class TelegramBot:
    def __init__(self, token, chat_ids, servers, config_dir, defaults, states,
                 alerts=True, commands=True, transport=None):
        self.token = token
        self.chat_ids = parse_chat_ids(chat_ids)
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
        # confirmation id -> (chat, request, created)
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
            raise TelegramError(f'Telegram answered HTTP {error.code}') from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise TelegramError(f'Telegram not reachable: {type(error).__name__}') from None
        if not data.get('ok'):
            raise TelegramError(str(data.get('description', 'Telegram error')))
        return data.get('result')

    def send(self, chat_id, text, buttons=None):
        payload = {'chat_id': chat_id, 'text': text[:MAX_MESSAGE], 'disable_web_page_preview': True}
        if buttons:
            payload['reply_markup'] = {'inline_keyboard': [[{'text': label, 'callback_data': data}
                                                            for label, data in buttons]]}
        return self.transport('sendMessage', payload)

    def broadcast(self, text):
        for chat_id in sorted(self.chat_ids):
            try:
                self.send(chat_id, text)
            except TelegramError:
                pass

    # --- commands -----------------------------------------------------------------------

    def allowed(self, chat_id):
        return str(chat_id) in self.chat_ids

    def handle_update(self, update):
        if 'callback_query' in update:
            self.handle_callback(update['callback_query'])
            return
        message = update.get('message') or {}
        chat_id = (message.get('chat') or {}).get('id')
        if chat_id is None or not self.allowed(chat_id) or not self.commands:
            return
        command, args = parse_command(message.get('text'))
        if command is None:
            return
        try:
            self.send(chat_id, self.answer(chat_id, command, args))
        except ActionError as error:
            self.send(chat_id, f'Error: {error}')

    def answer(self, chat_id, command, args):
        if command in ('start', 'help', 'ajuda'):
            return HELP
        if command == 'status':
            data = snapshot(self.servers)
            lines = []
            for server in data['servers']:
                counts = ', '.join(f'{state} {count}' for state, count in sorted(server['counts'].items())) or 'OK'
                error = f' - error: {server["error"]}' if server['error'] else ''
                lines.append(f'{server["name"]}: {counts}{error}')
            return '\n'.join(lines) or 'No enabled server.'
        if command in ('problemas', 'problems', 'list'):
            problems = snapshot(self.servers)['problems'][:MAX_LIST]
            self.lists[str(chat_id)] = problems
            if not problems:
                return 'No problems.'
            return '\n'.join(f'{number}. {describe(problem)}'
                             + (' [ack]' if problem['acknowledged'] else '')
                             + (' [downtime]' if problem['scheduled_downtime'] else '')
                             for number, problem in enumerate(problems, 1))
        if command in ('ack', 'recheck', 'downtime'):
            self.ask_confirmation(chat_id, self.build_request(chat_id, command, args))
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

    def ask_confirmation(self, chat_id, request):
        now = time.time()
        self.pending = {key: value for key, value in self.pending.items() if now - value[2] < PENDING_TTL}
        key = secrets.token_urlsafe(8)
        self.pending[key] = (str(chat_id), request, now)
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
        if chat_id is None or not self.allowed(chat_id) or not self.commands:
            return
        choice, _, key = str(query.get('data', '')).partition(':')
        entry = self.pending.pop(key, None)
        if entry is None or entry[0] != str(chat_id) or time.time() - entry[2] >= PENDING_TTL:
            self.send(chat_id, 'Expired, send the command again.')
            return
        request = entry[1]
        if choice != 'ok':
            self.send(chat_id, 'Cancelled.')
            return
        try:
            result = run_action(self.servers, request, self.defaults)
            append_action_log(self.config_dir, request, result=result, source=f'telegram:{chat_id}')
            self.send(chat_id, f'Done: {request["action"]} {request["host"]} {request["service"]}'.strip())
        except ActionError as error:
            append_action_log(self.config_dir, request, error=str(error), source=f'telegram:{chat_id}')
            self.send(chat_id, f'Error: {error}')
        except Exception as error:
            append_action_log(self.config_dir, request, error=repr(error), source=f'telegram:{chat_id}')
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
        for name, server in self.servers.items():
            # not every monitor type fills status_code, so a quiet minute also counts as first status
            if getattr(server, 'enabled', True) and not getattr(server, 'status_description', '') \
                    and (getattr(server, 'status_code', 0) or time.time() - self.started > FIRST_STATUS_GRACE):
                ready.add(name)
        for problem in snapshot(self.servers)['problems']:
            if problem['server'] not in ready:
                continue
            if problem['status'] not in self.states or problem['acknowledged'] or problem['scheduled_downtime']:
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
            self.broadcast('\n'.join(describe(problem) + f'\n  {problem["status_information"]}'
                                     for problem in fresh))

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
            except TelegramError:
                self.stop_event.wait(15)

    def alert_loop(self):
        while not self.stop_event.wait(ALERT_INTERVAL):
            try:
                self.check_alerts()
            except Exception:
                pass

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
    if not conf.telegram_enabled or not conf.telegram_bot_token or not parse_chat_ids(conf.telegram_chat_ids):
        return None
    current = TelegramBot(conf.telegram_bot_token, conf.telegram_chat_ids, servers, conf.configdir,
                          conf_defaults(conf), alert_states(conf),
                          alerts=conf.telegram_alerts, commands=conf.telegram_commands).start()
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
