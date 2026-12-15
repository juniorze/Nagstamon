#!/usr/bin/env python3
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
MCP server (stdio) connecting AI agents - Claude Code, Codex, Antigravity or any other MCP
client - to a running Nagstamon.

Standard library only and no Nagstamon imports, so it starts fast and never touches the
Nagstamon configuration. It reads <config dir>/agent_api.json, written by the running
Nagstamon, and forwards every tool call to its local API.

Config dir: --config-dir PATH, else environment NAGSTAMON_CONFIG_DIR, else ~/.nagstamon

    python nagstamon_mcp.py [--config-dir PATH]
"""

import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SERVER_NAME = 'nagstamon'
SERVER_VERSION = '1.0.0'
PROTOCOL_VERSION = '2025-06-18'
SEVERITIES = ['DISASTER', 'CRITICAL', 'DOWN', 'UNREACHABLE', 'HIGH', 'AVERAGE', 'WARNING', 'UNKNOWN',
              'INFORMATION']
TIMEOUT_SECONDS = 60

TARGET = {'server': {'type': 'string', 'description': 'Monitor server name as configured in Nagstamon'},
          'host': {'type': 'string', 'description': 'Host name exactly as listed by list_problems'},
          'service': {'type': 'string', 'description': 'Service name; empty or omitted for the host itself'}}

TOOLS = [
    {'name': 'get_status',
     'title': 'Monitoring overview',
     'description': 'Overview of all monitor servers in the running Nagstamon: problem counts per status '
                    'and connection errors. If the state of a server is not OK, its problems are outdated or '
                    'unknown and last_success tells the time of the last valid data.',
     'inputSchema': {'type': 'object', 'properties': {}},
     'annotations': {'readOnlyHint': True, 'openWorldHint': False}},
    {'name': 'list_problems',
     'title': 'List current problems',
     'description': 'Current host and service problems, worst first, with Nagstamon filters applied. '
                    'Each entry has server, host, service, status, status_information, duration, last_check, '
                    'attempt, acknowledged, scheduled_downtime and flapping. Servers in uncertain_servers could not '
                    'be asked, so an empty list does not mean that they are OK.',
     'inputSchema': {'type': 'object',
                     'properties': {'server': TARGET['server'],
                                    'min_severity': {'type': 'string', 'enum': SEVERITIES,
                                                     'description': 'Only this severity and worse, '
                                                                    'e.g. CRITICAL'},
                                    'include_handled': {'type': 'boolean', 'default': True,
                                                        'description': 'Include acknowledged problems and '
                                                                       'problems in downtime'}}},
     'annotations': {'readOnlyHint': True, 'openWorldHint': False}},
    {'name': 'acknowledge',
     'title': 'Acknowledge a problem',
     'description': 'Acknowledge a host or service problem on the monitor. Changes monitoring state.',
     'inputSchema': {'type': 'object',
                     'properties': dict(TARGET, comment={'type': 'string'},
                                        sticky={'type': 'boolean'}, notify={'type': 'boolean'},
                                        persistent={'type': 'boolean'}),
                     'required': ['server', 'host']},
     'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True}},
    {'name': 'schedule_downtime',
     'title': 'Schedule downtime',
     'description': 'Schedule a downtime for a host or service starting now. Suppresses alerts for its '
                    'duration. Changes monitoring state.',
     'inputSchema': {'type': 'object',
                     'properties': dict(TARGET,
                                        hours={'type': 'integer', 'minimum': 0, 'maximum': 8760},
                                        minutes={'type': 'integer', 'minimum': 0, 'maximum': 59},
                                        comment={'type': 'string'},
                                        fixed={'type': 'boolean', 'description': 'Fixed (default) or flexible'}),
                     'required': ['server', 'host', 'hours']},
     'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': False}},
    {'name': 'recheck',
     'title': 'Force recheck',
     'description': 'Ask the monitor to run the check of a host or service again now.',
     'inputSchema': {'type': 'object', 'properties': dict(TARGET), 'required': ['server', 'host']},
     'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True}},
]

ACTION_OF_TOOL = {'acknowledge': 'acknowledge', 'schedule_downtime': 'downtime', 'recheck': 'recheck'}


class NagstamonUnavailable(Exception):
    pass


def config_dir(argv):
    if '--config-dir' in argv:
        index = argv.index('--config-dir')
        if index + 1 < len(argv):
            return Path(argv[index + 1])
    if os.environ.get('NAGSTAMON_CONFIG_DIR'):
        return Path(os.environ['NAGSTAMON_CONFIG_DIR'])
    return Path.home() / '.nagstamon'


def call_api(directory, method, path, payload=None):
    try:
        info = json.loads((directory / 'agent_api.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise NagstamonUnavailable(f'Nagstamon is not running for config dir {directory} '
                                   f'(no agent_api.json). Start Nagstamon and try again.')
    request = urllib.request.Request(info['url'] + path, method=method,
                                     data=None if payload is None else json.dumps(payload).encode('utf-8'),
                                     headers={'Authorization': f'Bearer {info["token"]}',
                                              'Content-Type': 'application/json',
                                              # Nagstamon accepts every action only once
                                              'X-Request-Id': secrets.token_hex(16)})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read()).get('error', str(error))
        except ValueError:
            message = str(error)
        raise ValueError(message)
    except (urllib.error.URLError, OSError):
        raise NagstamonUnavailable('Nagstamon is not reachable - it was probably closed. '
                                   'Start Nagstamon and try again.')


def call_tool(directory, name, arguments):
    if name == 'get_status':
        data = call_api(directory, 'GET', '/v1/status')
        return {'generated_at': data['generated_at'], 'servers': data['servers'],
                'total_problems': len(data['problems'])}
    if name == 'list_problems':
        query = []
        if arguments.get('server'):
            query.append('server=' + urllib.parse.quote(arguments['server']))
        if arguments.get('min_severity'):
            query.append('min_severity=' + urllib.parse.quote(arguments['min_severity']))
        data = call_api(directory, 'GET', '/v1/problems' + ('?' + '&'.join(query) if query else ''))
        problems = data['problems']
        if arguments.get('include_handled', True) is False:
            problems = [p for p in problems if not (p['acknowledged'] or p['scheduled_downtime'])]
        return {'count': len(problems), 'problems': problems,
                'uncertain_servers': data.get('uncertain_servers', [])}
    if name in ACTION_OF_TOOL:
        payload = {k: v for k, v in arguments.items()
                   if k in ('server', 'host', 'service', 'comment', 'sticky', 'notify', 'persistent',
                            'hours', 'minutes', 'fixed')}
        payload['action'] = ACTION_OF_TOOL[name]
        return call_api(directory, 'POST', '/v1/action', payload)
    raise KeyError(name)


def handle(directory, message):
    """
    one JSON-RPC message in, one response out (None for notifications)
    """
    method = message.get('method')
    request_id = message.get('id')
    if request_id is None:
        return None

    def result(value):
        return {'jsonrpc': '2.0', 'id': request_id, 'result': value}

    if method == 'initialize':
        client_version = (message.get('params') or {}).get('protocolVersion') or PROTOCOL_VERSION
        return result({'protocolVersion': client_version,
                       'capabilities': {'tools': {'listChanged': False}},
                       'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION},
                       'instructions': 'Live monitoring problems from the user\'s running Nagstamon '
                                       '(Nagios/Zabbix). Use list_problems before acting; actions change '
                                       'the real monitor state.'})
    if method == 'ping':
        return result({})
    if method == 'tools/list':
        return result({'tools': TOOLS})
    if method == 'tools/call':
        params = message.get('params') or {}
        name = params.get('name')
        if name not in {tool['name'] for tool in TOOLS}:
            return {'jsonrpc': '2.0', 'id': request_id,
                    'error': {'code': -32602, 'message': f'unknown tool: {name}'}}
        try:
            data = call_tool(directory, name, params.get('arguments') or {})
            return result({'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}],
                           'structuredContent': data,
                           'isError': False})
        except (NagstamonUnavailable, ValueError) as error:
            return result({'content': [{'type': 'text', 'text': str(error)}], 'isError': True})
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': -32601, 'message': f'method not found: {method}'}}


def main(argv=None):
    directory = config_dir(sys.argv[1:] if argv is None else argv)
    # a windowed exe has sys.stdin/sys.stdout = None, but the pipes of the MCP client are fd 0 and 1
    stdin = open(sys.stdin.fileno() if sys.stdin else 0, 'r', encoding='utf-8', closefd=False)
    stdout = open(sys.stdout.fileno() if sys.stdout else 1, 'w', encoding='utf-8', closefd=False, newline='\n')
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'parse error'}}
        else:
            response = handle(directory, message) if isinstance(message, dict) else None
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
            stdout.flush()


if __name__ == '__main__':
    main()
