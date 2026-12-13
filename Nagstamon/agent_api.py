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
- every action is appended as JSON line to <configdir>/agent_actions.log

No GUI imports here: this module must stay importable without Qt.
"""

import hmac
import json
import os
import secrets
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from Nagstamon.helpers import detect_monitor_date_format, downtime_end_time

API_FILE = 'agent_api.json'
ACTIONS_LOG = 'agent_actions.log'

# worst first
SEVERITY_ORDER = ['DISASTER', 'CRITICAL', 'DOWN', 'UNREACHABLE', 'HIGH', 'AVERAGE',
                  'WARNING', 'UNKNOWN', 'INFORMATION']

ACTIONS = ('acknowledge', 'downtime', 'recheck')
MAX_DOWNTIME_HOURS = 8760
MAX_BODY_BYTES = 64 * 1024


def severity_rank(state):
    try:
        return SEVERITY_ORDER.index(state)
    except ValueError:
        return len(SEVERITY_ORDER)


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
            'flapping': bool(item.flapping)}


def snapshot(servers):
    """
    current problems of all enabled servers, filters of Nagstamon applied, worst first
    """
    result = {'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
              'servers': [],
              'problems': []}
    for name, server in servers.items():
        if not getattr(server, 'enabled', True):
            continue
        problems = []
        for category in ('hosts', 'services'):
            for items in server.nagitems_filtered[category].values():
                problems.extend(item_to_dict(name, item) for item in items)
        counts = {}
        for problem in problems:
            counts[problem['status']] = counts.get(problem['status'], 0) + 1
        result['servers'].append({'name': name,
                                  'type': getattr(server, 'TYPE', ''),
                                  'error': str(getattr(server, 'status_description', '') or ''),
                                  'counts': counts})
        result['problems'].extend(problems)
    result['problems'].sort(key=lambda p: (severity_rank(p['status']), p['server'], p['host'], p['service']))
    return result


class ActionError(Exception):
    pass


def run_action(servers, request, defaults, *, downtime_deadline=None, clock=datetime.now):
    """
    execute one action on a monitor - request comes from the agent, defaults from conf
    """
    action = request.get('action')
    if action not in ACTIONS:
        raise ActionError(f'unknown action, use one of {", ".join(ACTIONS)}')
    server = servers.get(request.get('server', ''))
    if server is None or not getattr(server, 'enabled', True):
        raise ActionError('unknown or disabled server')
    host = str(request.get('host', ''))
    service = str(request.get('service', '') or '')
    if host not in server.hosts:
        raise ActionError('host is not among the current problems of this server')
    if service and service not in server.hosts[host].services:
        raise ActionError('service is not among the current problems of this host')

    author = server.username or 'nagstamon'
    if action == 'recheck':
        server.set_recheck({'host': host, 'service': service})
    elif action == 'acknowledge':
        server.set_acknowledge({'host': host,
                                'service': service,
                                'author': author,
                                'comment': str(request.get('comment') or defaults['acknowledge_comment']),
                                'sticky': bool(request.get('sticky', defaults['acknowledge_sticky'])),
                                'notify': bool(request.get('notify', defaults['acknowledge_notify'])),
                                'persistent': bool(request.get('persistent', defaults['acknowledge_persistent'])),
                                'acknowledge_all_services': False,
                                'all_services': []})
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
            seconds = int(downtime_deadline.timestamp()) - int(clock().timestamp())
            if seconds <= 0:
                raise ActionError('automatic downtime window has ended')
            # Preserve the deadline even when the CGI reports a different local time zone.
            end = (datetime.strptime(start.strip(), date_format) + timedelta(seconds=seconds)).strftime(date_format)
            hours, minutes = divmod((seconds + 59) // 60, 60)
        elif date_format:
            end = downtime_end_time(start, hours, minutes, date_format)
        response = server.set_downtime({'host': host,
                             'service': service,
                             'author': author,
                             'comment': str(request.get('comment') or defaults['downtime_comment']),
                             'fixed': bool(request.get('fixed', defaults['downtime_fixed'])),
                             'start_time': start,
                             'end_time': end,
                             'hours': hours,
                             'minutes': minutes})
        if downtime_deadline is not None and (
                response is None or response.error or not 200 <= response.status_code < 300 or
                'successfully submitted to Nagios' not in response.result):
            raise ActionError('Nagios did not confirm submission of the downtime command')
    return {'ok': True, 'action': action, 'server': server.get_name(), 'host': host, 'service': service}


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


def append_action_log(config_dir, request, result=None, error=None, source='mcp', *, pending=False):
    """
    append a submission attempt or outcome to the shared action audit log
    """
    entry = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
             'source': source,
             'request': {k: request.get(k) for k in ('action', 'server', 'host', 'service', 'hours',
                                                      'minutes', 'window_end', 'comment') if k in request},
             'ok': None if pending else error is None}
    if error:
        entry['error'] = error
    with _log_lock:
        with open(Path(config_dir) / ACTIONS_LOG, 'a', encoding='utf-8') as log:
            log.write(json.dumps(entry, ensure_ascii=False) + '\n')


class AgentApi:
    def __init__(self, servers, config_dir, defaults, version=''):
        self.servers = servers
        self.config_dir = Path(config_dir)
        self.defaults = defaults
        self.version = version
        self.token = secrets.token_urlsafe(32)
        self.httpd = None

    @property
    def port(self):
        return self.httpd.server_address[1] if self.httpd else None

    @property
    def api_file(self):
        return self.config_dir / API_FILE

    def start(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, payload):
                body = json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def authorized(self):
                header = self.headers.get('Authorization', '')
                if header.startswith('Bearer ') and hmac.compare_digest(header[7:], api.token):
                    return True
                self.reply(401, {'error': 'unauthorized'})
                return False

            def do_GET(self):
                if not self.authorized():
                    return
                url = urlparse(self.path)
                if url.path == '/v1/status':
                    self.reply(200, snapshot(api.servers))
                elif url.path == '/v1/problems':
                    query = parse_qs(url.query)
                    data = snapshot(api.servers)['problems']
                    if 'server' in query:
                        data = [p for p in data if p['server'] == query['server'][0]]
                    if 'min_severity' in query:
                        limit = severity_rank(query['min_severity'][0].upper())
                        data = [p for p in data if severity_rank(p['status']) <= limit]
                    self.reply(200, {'problems': data})
                else:
                    self.reply(404, {'error': 'not found'})

            def do_POST(self):
                if not self.authorized():
                    return
                if urlparse(self.path).path != '/v1/action':
                    self.reply(404, {'error': 'not found'})
                    return
                try:
                    length = int(self.headers.get('Content-Length', 0))
                    if length > MAX_BODY_BYTES:
                        raise ActionError('request too large')
                    request = json.loads(self.rfile.read(length) or b'{}')
                    if not isinstance(request, dict):
                        raise ActionError('request must be a JSON object')
                    result = run_action(api.servers, request, api.defaults)
                    api.log_action(request, result=result)
                    self.reply(200, result)
                except (ActionError, ValueError) as error:
                    api.log_action(locals().get('request', {}), error=str(error))
                    self.reply(400, {'error': str(error)})
                except Exception as error:
                    api.log_action(locals().get('request', {}), error=repr(error))
                    self.reply(500, {'error': 'action failed, see agent_actions.log'})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, name='agent-api', daemon=True).start()
        self.write_api_file()
        return self

    def write_api_file(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        data = {'url': f'http://127.0.0.1:{self.httpd.server_address[1]}',
                'token': self.token,
                'pid': os.getpid(),
                'version': self.version}
        temporary = self.api_file.with_suffix('.tmp')
        temporary.write_text(json.dumps(data), encoding='utf-8')
        if os.name != 'nt':
            os.chmod(temporary, 0o600)
        os.replace(temporary, self.api_file)

    def log_action(self, request, result=None, error=None):
        append_action_log(self.config_dir, request, result=result, error=error, source='mcp')

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
        try:
            data = json.loads(self.api_file.read_text(encoding='utf-8'))
            if data.get('token') == self.token:
                self.api_file.unlink()
        except (OSError, ValueError):
            pass


# the API of the running Nagstamon, None while switched off
current = None


def start_agent_api():
    """
    start the API for the running Nagstamon - called from nagstamon.py and from settings
    """
    global current
    if current is None:
        from Nagstamon.config import AppInfo, conf
        from Nagstamon.servers import servers
        current = AgentApi(servers, conf.configdir, conf_defaults(conf), AppInfo.VERSION).start()
    return current


def stop_agent_api():
    global current
    if current is not None:
        current.stop()
        current = None


def apply_agent_api(enabled):
    """
    follow the setting without restart
    """
    if enabled:
        start_agent_api()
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
