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
Local API for AI agents (Claude Code, Codex, Antigravity...) via nagstamon_mcp.py

- listens on 127.0.0.1 only, on a random free port
- every request needs the bearer token written with the port to <configdir>/agent_api.json,
  so only processes of the same user who can read the config folder get in
- reuses the already authenticated monitor sessions of the running Nagstamon - the MCP side
  never sees any credential
- a second token in <configdir>/agent_api_read.json never allows more than reading
- api_contract.py tells what is asked and answered, and what clients can rely on
- the setting agent_api_access decides if agents may only read or act on the monitors too
- every action needs a new X-Request-Id, so a repeated request is never executed twice
- requests of websites are refused (Origin, Host and Content-Type are checked)
- every action is appended as JSON line to <configdir>/agent_actions.log

No GUI imports here: this module must stay importable without Qt.
"""

import base64
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from time import monotonic
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from Nagstamon.api_contract import API_VERSION, CODES, CONTRACT, DEPRECATED, MAX_PAGE
from Nagstamon.event_stream import EventLog, format_event, HEARTBEAT_SECONDS, Streams
from Nagstamon.health import iso, stalled
from Nagstamon import integration_health
from Nagstamon.helpers import detect_monitor_date_format, downtime_end_time
from Nagstamon.log_sanitizer import print_exc, sanitize
from Nagstamon.objects import Result

API_FILE = 'agent_api.json'
READ_FILE = 'agent_api_read.json'
ACTIONS_LOG = 'agent_actions.log'

# worst first
SEVERITY_ORDER = ['DISASTER', 'CRITICAL', 'DOWN', 'UNREACHABLE', 'HIGH', 'AVERAGE',
                  'WARNING', 'UNKNOWN', 'INFORMATION']

ACTIONS = ('acknowledge', 'downtime', 'recheck')
MAX_DOWNTIME_HOURS = 8760
# a monitor whose clock differs less than that is in the same time zone
SAME_LOCAL_TIME = timedelta(minutes=15)
MAX_BODY_BYTES = 64 * 1024
MAX_NAME = 1000
MAX_COMMENT = 1000
REQUEST_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
# requests per minute
MAX_READS = 300
MAX_ACTIONS = 60

# what an agent may do
ACCESS = ('read', 'actions')


def valid_access(access):
    """
    everything unknown only allows to read
    """
    return access if access in ACCESS else 'read'


class RateLimiter:
    """
    allow only a number of events per key within the last seconds
    """

    def __init__(self, limit, seconds, clock=time.monotonic):
        self.limit, self.seconds, self.clock = limit, seconds, clock
        self.events = {}
        self.lock = threading.Lock()

    def allow(self, key=''):
        with self.lock:
            now = self.clock()
            events = self.events.setdefault(key, deque())
            while events and now - events[0] >= self.seconds:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(now)
            return True


def severity_rank(state):
    try:
        return SEVERITY_ORDER.index(state)
    except ValueError:
        return len(SEVERITY_ORDER)


def source_state(server):
    """
    anything but OK means that the problems of this server are not up to date
    """
    return getattr(server, 'source_state', 'OK')


def format_time(moment):
    return moment.astimezone().strftime('%Y-%m-%dT%H:%M:%S%z') if moment else None


def item_to_dict(server_name, item):
    if item.is_host():
        host, service = item.name, ''
    else:
        host, service = item.host, item.name
    return {'server': server_name,
            'host': host,
            'service': service,
            'status': item.status,
            'status_information': item.status_information,
            'duration': item.duration,
            'last_check': item.last_check,
            'attempt': item.attempt,
            'acknowledged': bool(item.acknowledged),
            'scheduled_downtime': bool(item.scheduled_downtime),
            # became critical while the automatic downtime keeps the monitor silent
            'escalated': bool(getattr(item, 'escalated', False)),
            'flapping': bool(item.flapping)}


def snapshot(servers):
    """
    current problems of all enabled servers, filters of Nagstamon applied, worst first
    """
    result = {'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
              'servers': [],
              'problems': []}
    for name, server in list(servers.items()):
        if not getattr(server, 'enabled', True):
            continue
        problems = []
        # not the ones of a collection which is going on just now
        published = getattr(server, 'published_items', server.nagitems_filtered)
        for category in ('hosts', 'services'):
            for items in published[category].values() if published else ():
                problems.extend(item_to_dict(name, item) for item in items)
        counts = {}
        for problem in problems:
            counts[problem['status']] = counts.get(problem['status'], 0) + 1
        result['servers'].append({'name': name,
                                  'type': getattr(server, 'TYPE', ''),
                                  'state': source_state(server) if published else 'UNKNOWN',
                                  'last_success': format_time(getattr(server, 'last_success', None)),
                                  'error': str(getattr(server, 'status_description', '') or ''),
                                  'counts': counts})
        result['problems'].extend(problems)
    result['problems'].sort(key=get_order)
    return result


# what Grafana and other dashboards read, see grafana_table() - only grows, a change of meaning is a new number
GRAFANA_SCHEMA = 1
DASHBOARD_PATHS = ('/v1', '/v1/grafana')
MIN_DASHBOARD_TOKEN = 32
CRITICAL_STATES = ('DISASTER', 'CRITICAL', 'DOWN', 'UNREACHABLE', 'HIGH')
WARNING_STATES = ('AVERAGE', 'WARNING')


def grafana_table(servers):
    """
    one flat row per monitor, as table panels want it - old data is never current, and the reason is told
    """
    status = snapshot(servers)
    now = datetime.now()
    rows = []
    for entry in status['servers']:
        server = servers[entry['name']]
        last = getattr(server, 'last_success', None)
        problems = [problem for problem in status['problems'] if problem['server'] == entry['name']]
        states = [problem['status'] for problem in problems]
        rows.append({'monitor': entry['name'], 'type': entry['type'], 'state': entry['state'],
                     'current': entry['state'] == 'OK',
                     'age_seconds': max(0, int((now - last).total_seconds())) if last else None,
                     'error': entry['error'], 'problems': len(problems),
                     'critical': sum(state in CRITICAL_STATES for state in states),
                     'warning': sum(state in WARNING_STATES for state in states),
                     'worst': min(states, key=severity_rank) if states else ''})
    return {'schema_version': GRAFANA_SCHEMA, 'generated_at': status['generated_at'], 'rows': rows}


def get_order(problem):
    return severity_rank(problem['status']), problem['server'], problem['host'], problem['service']


def get_page(problems, query):
    """
    (problems of one page, cursor of the next one or None)
    a cursor tells the place of the last problem, so others may come and go meanwhile without moving the pages
    """
    if 'limit' not in query and 'cursor' not in query:
        return problems, None
    text = query.get('limit', str(MAX_PAGE))
    if not (text.isascii() and text.isdecimal() and 1 <= int(text[:9]) <= MAX_PAGE):
        raise ActionError(f'limit must be a whole number between 1 and {MAX_PAGE}')
    # some monitors have several problems with the same name
    places, before = [], None
    for problem in problems:
        order = get_order(problem)
        before = (*order, before[-1] + 1 if before and before[:-1] == order else 0)
        places.append(before)
    begin = 0
    if 'cursor' in query:
        try:
            last = json.loads(base64.urlsafe_b64decode(query['cursor'].encode('ascii')))
            if not isinstance(last, list) or [type(value) for value in last] != [int, str, str, str, int]:
                raise ValueError
        except (ValueError, RecursionError):
            raise ActionError('cursor is not valid, begin again without it') from None
        begin = next((number for number, place in enumerate(places) if place > tuple(last)), len(places))
    end = begin + int(text)
    cursor = base64.urlsafe_b64encode(json.dumps(places[end - 1]).encode()).decode() if end < len(places) else None
    return problems[begin:end], cursor


def list_problems(servers, query):
    current = snapshot(servers)
    data = current['problems']
    uncertain = [{key: s[key] for key in ('name', 'state', 'last_success')}
                 for s in current['servers'] if s['state'] != 'OK']
    if 'server' in query:
        data = [p for p in data if p['server'] == query['server']]
        uncertain = [s for s in uncertain if s['name'] == query['server']]
    if 'min_severity' in query:
        limit = severity_rank(query['min_severity'].upper())
        if limit == len(SEVERITY_ORDER):
            raise ActionError(f'min_severity must be one of {", ".join(SEVERITY_ORDER)}')
        data = [p for p in data if severity_rank(p['status']) <= limit]
    handled = query.get('include_handled', 'true')
    if handled not in ('true', 'false'):
        raise ActionError('include_handled must be true or false')
    if handled == 'false':
        data = [p for p in data if not (p['acknowledged'] or p['scheduled_downtime'])]
    page, cursor = get_page(data, query)
    return {'generated_at': current['generated_at'], 'total': len(data), 'problems': page,
            'uncertain_servers': uncertain, 'next_cursor': cursor}


def find_services(host, service):
    """
    (name, service) of everything on host which is listed with the same name as this one
    some monitors know them by an id instead of the name, so this one may be either of them
    """
    names = {key: getattr(item, 'name', '') or key for key, item in host.services.items()}
    name = names.get(service, service)
    return [(listed, host.services[key]) for key, listed in names.items() if listed == name]


class ActionError(Exception):
    """
    the action was not executed - sent tells if the monitor got a command at all
    """
    def __init__(self, message, sent=False):
        super().__init__(message)
        self.sent = sent


# failures of the connection which happen before anything could be sent
NOT_SENT = ('NewConnectionError', 'NameResolutionError', 'ConnectTimeout', 'SSLError')
UNKNOWN_MESSAGE = 'the monitor did not confirm the command, check its state there before trying again'


def action_outcome(server, response):
    """
    'confirmed' or 'unknown', anything certainly not executed raises an ActionError
    """
    if response is None:
        return 'unknown'
    if server.action_confirmed(response):
        return 'confirmed'
    code, error = response.status_code, sanitize(str(response.error)).strip()
    if code == -1:
        if any(text in error for text in NOT_SENT):
            raise ActionError(f'the monitor could not be reached: {error}')
        return 'unknown'
    if code == 0 and error:
        # the connector already knew that this is not possible
        raise ActionError(error)
    refusal = server.action_refused(response) or (f'HTTP status code {code}' if 400 <= code < 500 else '')
    if refusal:
        raise ActionError(f'the monitor did not confirm the command: {sanitize(refusal)}', sent=True)
    return 'unknown'


def validate_request(request):
    """
    refuse everything which has not the expected type instead of guessing what was meant
    """
    for key, limit in (('action', MAX_NAME), ('server', MAX_NAME), ('host', MAX_NAME), ('service', MAX_NAME),
                       ('comment', MAX_COMMENT)):
        value = request.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            raise ActionError(f'{key} must be a text of at most {limit} characters')
    for key in ('sticky', 'notify', 'persistent', 'fixed'):
        if key in request and not isinstance(request[key], bool):
            raise ActionError(f'{key} must be true or false')
    for key in ('hours', 'minutes'):
        if isinstance(request.get(key), (bool, float)):
            raise ActionError('hours and minutes must be integers')
    if request.get('comment'):
        request = dict(request, comment=re.sub(r'[\x00-\x1f]', ' ', request['comment']))
    return request


# commands whose answer got lost: (server, action, host, service) -> what is needed to check them
# nothing is sent again for them until a refresh of the monitor tells what happened
unconfirmed = {}
_unconfirmed_lock = threading.Lock()
# one command after the other for the same target
_target_locks = {}
# a monitor may need a moment to show a command, polls after it which must not see it before not applied
NOT_APPLIED_POLLS = 2
PENDING_MESSAGE = ('the result of the same command sent before is unknown, it is checked at the next refresh '
                   'of the monitor - see agent_actions.log')
# what shows that the command was executed
APPLIED = {'acknowledge': 'acknowledged', 'downtime': 'scheduled_downtime'}

# set when Nagstamon is closed - no new command is sent then, running ones may finish
shutting_down = threading.Event()
_running_actions = 0
_running_lock = threading.Condition()


def begin_shutdown(deadline):
    """
    refuse new commands and wait until deadline (time.monotonic()) for running ones
    """
    shutting_down.set()
    with _running_lock:
        _running_lock.wait_for(lambda: _running_actions == 0, max(deadline - time.monotonic(), 0))


def target_key(request):
    return (str(request.get('server', '')), str(request.get('action', '')), str(request.get('host', '')),
            str(request.get('service', '') or ''))


def run_action(servers, request, defaults, *, downtime_deadline=None, clock=datetime.now, source='mcp',
               config_dir=None):
    """
    execute one action on a monitor - request comes from the agent, defaults from conf
    a command whose answer got lost is never sent again before a refresh tells what happened
    """
    global _running_actions
    if shutting_down.is_set():
        raise ActionError('Nagstamon is closing, no command is sent any more')
    key = target_key(request)
    with _unconfirmed_lock:
        lock = _target_locks.setdefault(key[:1] + key[2:], threading.Lock())
    with _running_lock:
        _running_actions += 1
    try:
        with lock:
            if key in unconfirmed:
                raise ActionError(PENDING_MESSAGE)
            sent_at = monotonic()
            result = execute_action(servers, request, defaults, downtime_deadline=downtime_deadline, clock=clock)
            if result['outcome'] == 'unknown' and key[1] in APPLIED:
                with _unconfirmed_lock:
                    unconfirmed[key] = {'request': dict(request), 'source': source, 'config_dir': config_dir,
                                        'sent_at': sent_at, 'polls': 0}
            return result
    finally:
        with _running_lock:
            _running_actions -= 1
            _running_lock.notify_all()


def execute_action(servers, request, defaults, *, downtime_deadline=None, clock=datetime.now):
    request = validate_request(request)
    action = request.get('action')
    if action not in ACTIONS:
        raise ActionError(f'unknown action, use one of {", ".join(ACTIONS)}')
    server = servers.get(request.get('server', ''))
    if server is None or not getattr(server, 'enabled', True):
        raise ActionError('unknown or disabled server')
    if action.capitalize() not in server.MENU_ACTIONS:
        raise ActionError(f'{action} is not supported by monitors of the type {server.TYPE}')
    state = source_state(server)
    if state != 'OK':
        raise ActionError(f'state of this server is uncertain ({state}), no action possible until it answers again')
    host = str(request.get('host', ''))
    service = str(request.get('service', '') or '')
    if host not in server.hosts:
        raise ActionError('host is not among the current problems of this server')
    if service:
        items = find_services(server.hosts[host], service)
        if not items:
            raise ActionError('service is not among the current problems of this host')
        if len(items) > 1:
            raise ActionError('more than one problem of this host has this name, use the monitor itself')
        service = items[0][0]

    author = server.username or 'nagstamon'
    if action == 'recheck':
        send, info = server.set_recheck, {'host': host, 'service': service}
    elif action == 'acknowledge':
        send = server.set_acknowledge
        info = {'host': host,
                'service': service,
                'author': author,
                'comment': str(request.get('comment') or defaults['acknowledge_comment']),
                'sticky': bool(request.get('sticky', defaults['acknowledge_sticky'])),
                'notify': bool(request.get('notify', defaults['acknowledge_notify'])),
                'persistent': bool(request.get('persistent', defaults['acknowledge_persistent'])),
                'acknowledge_all_services': False,
                'all_services': []}
    else:
        if downtime_deadline is None:
            try:
                hours = int(request.get('hours', defaults['downtime_hours']))
                minutes = int(request.get('minutes', defaults['downtime_minutes']))
            except (TypeError, ValueError):
                raise ActionError('hours and minutes must be integers')
            if not (0 <= hours <= MAX_DOWNTIME_HOURS and 0 <= minutes <= 59) or hours == minutes == 0:
                raise ActionError(f'duration must be between 1 minute and {MAX_DOWNTIME_HOURS} hours')
        start, end = server.get_start_end(host)
        date_format = detect_monitor_date_format(start, end)
        if downtime_deadline is not None:
            if not date_format:
                raise ActionError('could not determine the monitor downtime date format')
            now = clock().replace(microsecond=0)
            seconds = int(downtime_deadline.timestamp()) - int(now.timestamp())
            if seconds <= 0:
                raise ActionError('automatic downtime window has ended')
            monitor_now = datetime.strptime(start.strip(), date_format)
            if abs(monitor_now - now) < SAME_LOCAL_TIME:
                # the wall clock counts, even if it is changed to or from daylight saving time meanwhile
                end = (downtime_deadline + (monitor_now - now)).strftime(date_format)
            else:
                # Preserve the deadline even when the CGI reports a different local time zone.
                end = (monitor_now + timedelta(seconds=seconds)).strftime(date_format)
            hours, minutes = divmod((seconds + 59) // 60, 60)
        elif date_format:
            end = downtime_end_time(start, hours, minutes, date_format)
        send = server.set_downtime
        info = {'host': host,
                'service': service,
                'author': author,
                'comment': str(request.get('comment') or defaults['downtime_comment']),
                'fixed': bool(request.get('fixed', defaults['downtime_fixed'])),
                'start_time': start,
                'end_time': end,
                'hours': hours,
                'minutes': minutes}
    try:
        response = send(info)
    except Exception as error:
        # some connectors wrap the answer of the monitor into an exception
        response = getattr(error, 'result', None)
        if not isinstance(response, Result):
            raise
    outcome = action_outcome(server, response)
    result = {'ok': outcome == 'confirmed', 'outcome': outcome, 'action': action, 'server': server.get_name(),
              'host': host, 'service': service}
    if outcome == 'unknown':
        result['message'] = UNKNOWN_MESSAGE
    return result


def reconcile(server, poll_started):
    """
    called after a successful refresh of server - tells and logs what became of commands whose answer got lost
    only a refresh started after the command counts
    """
    with _unconfirmed_lock:
        waiting = [(key, entry) for key, entry in unconfirmed.items() if key[0] == server.name]
    for key, entry in waiting:
        if poll_started is None or poll_started <= entry['sent_at']:
            continue
        _, action, host, service = key
        item = server.hosts.get(host)
        if item is not None and service:
            item = next((found for _, found in find_services(item, service)), None)
        if item is None:
            outcome = 'unverifiable'
        elif getattr(item, APPLIED[action], False):
            outcome = 'confirmed_later'
        else:
            entry['polls'] += 1
            if entry['polls'] < NOT_APPLIED_POLLS:
                continue
            outcome = 'not_applied'
        with _unconfirmed_lock:
            unconfirmed.pop(key, None)
        config_dir = entry['config_dir']
        if config_dir is None:
            from Nagstamon.config import conf
            config_dir = conf.configdir
        try:
            append_action_log(config_dir, entry['request'], source=entry['source'], outcome=outcome)
        except OSError:
            pass


def conf_defaults(conf):
    return {'acknowledge_comment': conf.defaults_acknowledge_comment,
            'acknowledge_sticky': conf.defaults_acknowledge_sticky,
            'acknowledge_notify': conf.defaults_acknowledge_send_notification,
            'acknowledge_persistent': conf.defaults_acknowledge_persistent_comment,
            'downtime_hours': conf.defaults_downtime_duration_hours,
            'downtime_minutes': conf.defaults_downtime_duration_minutes,
            'downtime_comment': conf.defaults_downtime_comment,
            'downtime_fixed': conf.defaults_downtime_type_fixed}


_log_lock = threading.Lock()


def append_action_log(config_dir, request, result=None, error=None, source='mcp', *, pending=False,
                      outcome=None, sent=None):
    """
    append a submission attempt or outcome to the shared action audit log
    ok is only true or false if it is certain, see outcome: confirmed, failed, unknown or cancelled
    """
    if not pending:
        outcome = outcome or ('failed' if error else (result or {}).get('outcome', 'confirmed'))
    entry = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
             'source': source,
             'request': {k: request.get(k) for k in ('action', 'server', 'host', 'service', 'hours',
                                                      'minutes', 'window_end', 'comment') if k in request},
             'ok': {'confirmed': True, 'confirmed_later': True, 'failed': False, 'not_applied': False}.get(outcome)}
    if outcome:
        entry['outcome'] = outcome
    if sent is not None:
        entry['sent'] = sent
    if error:
        entry['error'] = error
    with _log_lock:
        with open(Path(config_dir) / ACTIONS_LOG, 'a', encoding='utf-8') as log:
            log.write(json.dumps(sanitize(entry), ensure_ascii=False) + '\n')
    if not pending:
        # the timeline of the alert tells it too
        from Nagstamon.history import get_history
        try:
            get_history(config_dir).record_action(request.get('server'), request.get('host'),
                                                  request.get('service') or '', request.get('action'), source,
                                                  request.get('comment'), outcome)
        except Exception:
            # the command has been sent or refused already, whatever happens here
            print_exc()


class AgentApi:
    def __init__(self, servers, config_dir, defaults, version='', access='actions', mode='desktop', port=0,
                 dashboard_token=''):
        self.servers = servers
        self.config_dir = Path(config_dir)
        self.defaults = defaults
        self.version = version
        self.access = access
        self.mode = mode
        self.started = monotonic()
        self.token = secrets.token_urlsafe(32)
        self.read_token = secrets.token_urlsafe(32)
        # B-124 a fixed port and a token of its own for dashboards, which only read /v1/grafana
        self.fixed_port = int(port or 0)
        self.dashboard_token = self.check_dashboard_token(dashboard_token)
        self.httpd = None
        self.read_limit = RateLimiter(MAX_READS, 60)
        self.action_limit = RateLimiter(MAX_ACTIONS, 60)
        # ids of actions already accepted, only valid together with the token
        self.request_ids = set()
        self.request_ids_lock = threading.Lock()
        # B-154 numbered events for streams, filled by the streams themselves at most once a second
        self.events = EventLog()
        self.streams = Streams()
        self.event_seconds = 1.0
        self.events_read = 0.0
        self.events_lock = threading.Lock()
        self.stopped = threading.Event()

    @staticmethod
    def check_dashboard_token(token):
        return str(token) if len(str(token or '')) >= MIN_DASHBOARD_TOKEN else ''

    @property
    def port(self):
        return self.httpd.server_address[1] if self.httpd else None

    @property
    def api_file(self):
        return self.config_dir / API_FILE

    def get_health(self):
        entries = [{'name': name, 'state': source_state(server),
                    'last_attempt': iso(getattr(server, 'last_attempt', None)),
                    'last_success': iso(getattr(server, 'last_success', None)), 'stalled': stalled(server)}
                   for name, server in list(self.servers.items()) if getattr(server, 'enabled', True)]
        fine = all(entry['state'] == 'OK' and not entry['stalled'] for entry in entries)
        return {'status': 'ok' if fine else 'degraded', 'mode': self.mode, 'version': self.version,
                'generated_at': format_time(datetime.now()), 'uptime_seconds': int(monotonic() - self.started),
                'servers': entries, 'integrations': integration_health.tracker.snapshot()}

    def update_events(self):
        """
        the current status, after telling the event log what changed - shared by all streams
        """
        with self.events_lock:
            if monotonic() - self.events_read >= self.event_seconds or not self.events.last:
                self.events_status = snapshot(self.servers)
                self.events.observe(self.events_status)
                self.events_read = monotonic()
            return self.events_status

    def describe(self, may_act):
        return {'api_version': API_VERSION, 'version': self.version,
                'access': valid_access(self.access) if may_act else 'read',
                'limits': {'reads_per_minute': MAX_READS, 'actions_per_minute': MAX_ACTIONS, 'page': MAX_PAGE},
                'deprecated': DEPRECATED, 'contract': '/v1/openapi.json'}

    def read(self, path, query, may_act):
        """
        None if there is nothing like that
        """
        if path == '/v1':
            return self.describe(may_act)
        if path == '/v1/health':
            return self.get_health()
        if path == '/v1/status':
            return snapshot(self.servers)
        if path == '/v1/problems':
            return list_problems(self.servers, query)
        if path == '/v1/grafana':
            return grafana_table(self.servers)
        if path == '/v1/openapi.json':
            return CONTRACT
        return None

    def start(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            # seconds, for clients which do not send what they announce
            timeout = 30

            def log_message(self, *args):
                pass

            def reply(self, code, payload):
                if 'error' in payload and code in CODES:
                    payload = {**payload, 'code': CODES[code]}
                body = json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('X-Nagstamon-Api-Version', API_VERSION)
                if code == 429:
                    self.send_header('Retry-After', '60')
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(body)

            def send_error(self, code, message=None, explain=None):
                # what is wrong with HTTP itself, or a method nobody offers
                code = 405 if code == 501 else code if code in CODES else 400
                self.close_connection = True
                self.reply(code, {'error': 'method not allowed' if code == 405 else 'invalid request'})

            def authorized(self):
                # browsers send an Origin, and a website pointing to 127.0.0.1 is revealed by its Host
                if 'Origin' in self.headers or \
                        self.headers.get('Host') not in (f'127.0.0.1:{api.port}', f'localhost:{api.port}'):
                    self.reply(403, {'error': 'only local programs may use this API'})
                    return False
                header = self.headers.get('Authorization', '')
                given = header[7:].encode('utf-8', 'replace') if header.startswith('Bearer ') else b''
                self.may_act = hmac.compare_digest(given, api.token.encode())
                self.dashboard_only = False
                if self.may_act or hmac.compare_digest(given, api.read_token.encode()):
                    return True
                if api.dashboard_token and hmac.compare_digest(given, api.dashboard_token.encode()):
                    self.dashboard_only = True
                    return True
                self.reply(401, {'error': 'unauthorized'})
                return False

            def read_body(self):
                length = self.headers.get('Content-Length', '0')
                if not length.isdecimal():
                    raise ActionError('invalid length')
                body = self.rfile.read(min(int(length), MAX_BODY_BYTES))
                if int(length) > MAX_BODY_BYTES:
                    # throw away some more, so a client slightly above the limit gets the answer
                    self.rfile.read(min(int(length) - MAX_BODY_BYTES, MAX_BODY_BYTES))
                    raise ActionError('request too large')
                return body

            def do_GET(self):
                if not self.authorized():
                    return
                # programs which only read do not use up what the others need
                if not api.read_limit.allow(self.may_act):
                    self.reply(429, {'error': 'too many requests, try again later'})
                    return
                url = urlparse(self.path)
                if self.dashboard_only and url.path not in DASHBOARD_PATHS:
                    self.reply(403, {'error': 'this token is only for /v1/grafana'})
                    return
                if url.path == '/v1/events':
                    self.stream(url)
                    return
                if url.path == '/v1/action':
                    self.reply(405, {'error': 'use POST'})
                    return
                query = {key: values[0] for key, values in parse_qs(url.query, keep_blank_values=True).items()}
                try:
                    data = api.read(url.path, query, self.may_act)
                except ActionError as error:
                    self.reply(400, {'error': str(error)})
                except Exception:
                    print_exc()
                    self.reply(500, {'error': 'reading failed'})
                else:
                    if data is None:
                        self.reply(404, {'error': 'not found, this version offers /v1'})
                    else:
                        self.reply(200, data)

            def stream(self, url):
                """
                Server-Sent Events until the client leaves, the API stops or the client is too slow to read
                """
                if not api.streams.enter():
                    self.reply(503, {'error': 'too many streams, try again later'})
                    return
                given = self.headers.get('Authorization', '')
                try:
                    query = parse_qs(url.query)
                    last = self.headers.get('Last-Event-ID') or (query.get('last_event_id') or [''])[0]
                    last = int(last) if last.isdecimal() else None
                    # a client which does not read in time is dropped, its own thread waits, nobody else
                    self.connection.settimeout(10)
                    self.close_connection = True
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
                    self.send_header('Cache-Control', 'no-cache')
                    self.send_header('X-Nagstamon-Api-Version', API_VERSION)
                    self.end_headers()
                    quiet = monotonic()
                    while not api.stopped.is_set() and given == self.headers.get('Authorization', '') and \
                            (hmac.compare_digest(given[7:].encode(), api.token.encode()) or
                             hmac.compare_digest(given[7:].encode(), api.read_token.encode())):
                        status = api.update_events()
                        events = api.events.since(last)
                        if events is None:
                            events = [api.events.make_snapshot(status)]
                        for event in events:
                            self.wfile.write(format_event(event).encode('utf-8'))
                            last = event['id']
                        if events:
                            quiet = monotonic()
                        elif monotonic() - quiet >= HEARTBEAT_SECONDS:
                            self.wfile.write(format_event(None).encode('utf-8'))
                            quiet = monotonic()
                        self.wfile.flush()
                        api.stopped.wait(api.event_seconds)
                except OSError:
                    pass
                finally:
                    api.streams.leave()

            def do_POST(self):
                # read first, otherwise the connection might be reset before the client got the answer
                try:
                    body, body_error = self.read_body(), None
                except ActionError as error:
                    body, body_error = b'', error
                if not self.authorized():
                    return
                if self.dashboard_only:
                    self.reply(403, {'error': 'this token is only for /v1/grafana'})
                    return
                path = urlparse(self.path).path
                if path != '/v1/action':
                    if path in CONTRACT['paths']:
                        self.reply(405, {'error': 'use GET'})
                    else:
                        self.reply(404, {'error': 'not found, this version offers /v1'})
                    return
                if self.headers.get_content_type() != 'application/json':
                    self.reply(415, {'error': 'Content-Type must be application/json'})
                    return
                request = {}
                try:
                    if body_error:
                        raise body_error
                    if not api.action_limit.allow(self.may_act):
                        self.reply(429, {'error': 'too many actions, try again later'})
                        return
                    data = json.loads(body or b'{}')
                    if not isinstance(data, dict):
                        raise ActionError('request must be a JSON object')
                    request = data
                    if not self.may_act:
                        self.refuse(403, request, 'this token is only for reading')
                        return
                    if valid_access(api.access) != 'actions':
                        self.refuse(403, request, 'access is read only - the user can change that in '
                                                  'Settings, Integrations')
                        return
                    request_id = self.headers.get('X-Request-Id', '')
                    if not REQUEST_ID.fullmatch(request_id):
                        raise ActionError('X-Request-Id is missing or invalid, restart the MCP client')
                    if not api.is_new(request_id):
                        self.refuse(409, request, 'this request was already accepted')
                        return
                    result = run_action(api.servers, request, api.defaults, source='mcp', config_dir=api.config_dir)
                    api.log_action(request, result=result)
                    self.reply(200, result)
                except (ActionError, ValueError) as error:
                    self.refuse(400, request, str(error))
                except Exception as error:
                    api.log_action(request, error=repr(error))
                    self.reply(500, {'error': 'action failed, see agent_actions.log'})

            def refuse(self, code, request, error):
                api.log_action(request, error=error)
                self.reply(code, {'error': error})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', self.fixed_port), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, name='agent-api', daemon=True).start()
        self.write_api_file()
        return self

    def write_api_file(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        for path, token in self.get_files():
            self.write_private(path, {'url': f'http://127.0.0.1:{self.httpd.server_address[1]}',
                                      'token': token,
                                      'pid': os.getpid(),
                                      'version': self.version})

    def get_files(self):
        return (self.api_file, self.token), (self.config_dir / READ_FILE, self.read_token)

    @staticmethod
    def write_private(path, data):
        temporary = path.with_suffix('.tmp')
        # private from the beginning - on Windows the user profile already cares for that
        temporary.unlink(missing_ok=True)
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as file:
            file.write(json.dumps(data))
        os.replace(temporary, path)

    def is_new(self, request_id):
        with self.request_ids_lock:
            if request_id in self.request_ids:
                return False
            self.request_ids.add(request_id)
            return True

    def log_action(self, request, result=None, error=None):
        append_action_log(self.config_dir, request, result=result, error=error, source='mcp')

    def stop(self):
        # streams end with the API, their tokens are gone with it
        self.stopped.set()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
        for path, token in self.get_files():
            try:
                if json.loads(path.read_text(encoding='utf-8')).get('token') == token:
                    path.unlink()
            except (OSError, ValueError):
                pass


# the API of the running Nagstamon, None while switched off
current = None


def start_agent_api(mode='desktop'):
    """
    start the API for the running Nagstamon - called from nagstamon.py and from settings
    """
    global current
    from Nagstamon.config import AppInfo, conf
    if current is not None and (current.fixed_port != int(conf.agent_api_port or 0) or
                                current.dashboard_token != AgentApi.check_dashboard_token(conf.dashboard_token)):
        # a new port or token for dashboards needs a new start, the tokens of the agents change with it
        stop_agent_api()
    if current is None:
        from Nagstamon.servers import servers
        current = AgentApi(servers, conf.configdir, conf_defaults(conf), AppInfo.VERSION,
                           access=conf.agent_api_access, mode=mode, port=conf.agent_api_port,
                           dashboard_token=conf.dashboard_token).start()
    current.access = conf.agent_api_access
    return current


def stop_agent_api():
    global current
    if current is not None:
        current.stop()
        current = None


def apply_agent_api(enabled, mode='desktop'):
    """
    follow the setting without restart
    """
    if enabled:
        start_agent_api(mode)
    else:
        stop_agent_api()


MCP_CLIENTS = ('Claude Code', 'Codex', 'Antigravity', 'Other')


def mcp_server_command(config_dir=None, default_config_dir=None):
    """
    command + arguments starting the MCP server for THIS installation - the exe serves MCP
    itself via --mcp, running from source needs the Python in use and nagstamon_mcp.py
    """
    if getattr(sys, 'frozen', False):
        command, args = sys.executable, ['--mcp']
    else:
        command = sys.executable
        # pythonw.exe has no stdio, the MCP client needs python.exe
        head, tail = os.path.split(command)
        if tail.lower() == 'pythonw.exe':
            command = os.path.join(head, 'python.exe')
        args = [str(Path(__file__).resolve().parent.parent / 'nagstamon_mcp.py')]
    if config_dir and default_config_dir and \
            os.path.normcase(os.path.abspath(config_dir)) != os.path.normcase(os.path.abspath(default_config_dir)):
        args += ['--config-dir', str(config_dir)]
    return command, args


def mcp_client_config(client, command, args):
    """
    ready to paste text connecting the given MCP client to this installation
    """
    def quote(value):
        return f'"{value}"' if ' ' in value else value

    if client == 'Claude Code':
        return ' '.join(['claude mcp add nagstamon --scope user --', quote(command)] + [quote(a) for a in args])
    if client == 'Codex':
        return '[mcp_servers.nagstamon]\n' \
               f'command = {json.dumps(command)}\n' \
               f'args = {json.dumps(args)}\n'
    # Antigravity and most other clients use the mcpServers JSON layout
    return json.dumps({'mcpServers': {'nagstamon': {'command': command, 'args': args}}}, indent=2)
