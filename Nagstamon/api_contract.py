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
Contract of the local API, see agent_api.py - docs/openapi.json is the same as a file, made by

    python -m Nagstamon.api_contract

- what /v1 answers only grows: fields, parameters and paths may be added, so clients have to ignore unknown ones
- nothing is removed or changes its meaning in /v1, that would be /v2, and both would run beside each other
- what is going to vanish is listed in "deprecated" of GET /v1 for at least two releases and 6 months

No GUI imports here: this module must stay importable without Qt.
"""

import json

API_VERSION = '1.3'
# an entry looks like {'what': 'GET /v1/example', 'since': '1.2', 'instead': 'GET /v1/other'}
DEPRECATED = []
MAX_PAGE = 1000


def make_object(properties, optional=()):
    return {'type': 'object', 'properties': properties,
            'required': [name for name in properties if name not in optional]}


def make_list(items):
    return {'type': 'array', 'items': items}


def refer(name):
    return {'$ref': f'#/components/schemas/{name}'}


TEXT, FLAG, COUNT = {'type': 'string'}, {'type': 'boolean'}, {'type': 'integer', 'minimum': 0}
TIME = {'type': ['string', 'null'], 'description': 'ISO 8601 with time zone, null if it never happened'}

SCHEMAS = {
    'Problem': make_object({
        'server': TEXT, 'host': TEXT, 'service': {**TEXT, 'description': 'empty for the host itself'},
        'status': TEXT, 'status_information': TEXT, 'duration': TEXT, 'last_check': TEXT, 'attempt': TEXT,
        'acknowledged': FLAG, 'scheduled_downtime': FLAG, 'escalated': FLAG, 'flapping': FLAG}),
    'Server': make_object({
        'name': TEXT, 'type': TEXT,
        'state': {**TEXT, 'description': 'OK, STALE, ERROR, AUTH ERROR or UNKNOWN. '
                                           'Anything but OK means that the problems are not up to date'},
        'last_success': TIME, 'error': TEXT,
        'counts': {'type': 'object', 'additionalProperties': COUNT}}),
    'UncertainServer': make_object({'name': TEXT, 'state': TEXT, 'last_success': TIME}),
    'Status': make_object({'generated_at': TEXT, 'servers': make_list(refer('Server')),
                           'problems': make_list(refer('Problem'))}),
    'Problems': make_object({
        'generated_at': TEXT, 'total': {**COUNT, 'description': 'of all pages'},
        'problems': make_list(refer('Problem')), 'uncertain_servers': make_list(refer('UncertainServer')),
        'next_cursor': {'type': ['string', 'null'], 'description': 'null on the last page'}}),
    'Health': make_object({
        'status': {'enum': ['ok', 'degraded'], 'description': 'degraded if any monitor is not OK or stuck'},
        'mode': {'enum': ['desktop', 'headless']}, 'version': TEXT, 'generated_at': TEXT, 'uptime_seconds': COUNT,
        'servers': make_list(make_object({'name': TEXT, 'state': TEXT, 'last_attempt': TIME, 'last_success': TIME,
                                          'stalled': FLAG})),
        'integrations': make_list(make_object({
            'name': TEXT, 'kind': {'enum': ['itsm', 'channel', 'storage', 'service']},
            'state': {'enum': ['ok', 'failing', 'unknown', 'off'],
                      'description': 'off is switched off, never a failure. Not part of status'},
            'last_attempt': TIME, 'last_success': TIME,
            'age_seconds': {'type': ['integer', 'null'], 'minimum': 0}, 'latency_ms': {'type': ['integer', 'null']},
            'error': {**TEXT, 'description': 'sanitized, empty if fine'}}))}, ('integrations',)),
    'About': make_object({
        'api_version': TEXT, 'version': TEXT, 'access': {'enum': ['read', 'actions'],
                                                         'description': 'what this token may do now'},
        'limits': make_object({'reads_per_minute': COUNT, 'actions_per_minute': COUNT, 'page': COUNT}),
        'deprecated': make_list(make_object({'what': TEXT, 'since': TEXT, 'instead': TEXT})), 'contract': TEXT}),
    'Action': make_object({
        'action': {'enum': ['acknowledge', 'downtime', 'recheck']}, 'server': TEXT, 'host': TEXT,
        'service': {**TEXT, 'description': 'missing or empty for the host itself'},
        'comment': {**TEXT, 'maxLength': 1000}, 'sticky': FLAG, 'notify': FLAG, 'persistent': FLAG, 'fixed': FLAG,
        'hours': {'type': 'integer', 'minimum': 0, 'maximum': 8760},
        'minutes': {'type': 'integer', 'minimum': 0, 'maximum': 59}},
        ('service', 'comment', 'sticky', 'notify', 'persistent', 'fixed', 'hours', 'minutes')),
    'Result': make_object({
        'ok': {**FLAG, 'description': 'only true if the monitor confirmed it'},
        'outcome': {'enum': ['confirmed', 'unknown']}, 'action': TEXT, 'server': TEXT, 'host': TEXT, 'service': TEXT,
        'message': TEXT}, ('message',)),
    'Error': make_object({'error': {**TEXT, 'description': 'for humans, may change'},
                          'code': {'enum': ['bad_request', 'unauthorized', 'forbidden', 'not_found',
                                            'method_not_allowed', 'conflict', 'unsupported_media_type',
                                            'too_many_requests', 'internal_error', 'unavailable']}}),
    'Grafana': make_object({
        'schema_version': {**COUNT, 'description': 'changes only when a field changes its meaning'},
        'generated_at': TEXT,
        'rows': make_list(make_object({
            'monitor': TEXT, 'type': TEXT, 'state': TEXT,
            'current': {**FLAG, 'description': 'false means that the numbers of this row are old'},
            'age_seconds': {'type': ['integer', 'null'], 'minimum': 0,
                            'description': 'since the last valid collection, null if there was none'},
            'error': TEXT, 'problems': COUNT, 'critical': COUNT, 'warning': COUNT,
            'worst': {**TEXT, 'description': 'empty without problems'}}))})}

CODES = {400: 'bad_request', 401: 'unauthorized', 403: 'forbidden', 404: 'not_found', 405: 'method_not_allowed',
         409: 'conflict', 415: 'unsupported_media_type', 429: 'too_many_requests', 500: 'internal_error',
         503: 'unavailable'}


def answer(name):
    return {'description': name, 'content': {'application/json': {'schema': refer(name)}}}


def make_read(summary, name, parameters=()):
    return {'get': {'summary': summary, 'parameters': list(parameters),
                    'responses': {'200': answer(name), 'default': answer('Error')}}}


def make_parameter(name, schema, description, where='query', required=False):
    return {'name': name, 'in': where, 'required': required, 'schema': schema, 'description': description}


PATHS = {
    '/v1': make_read('Version, access, limits and what is deprecated', 'About'),
    '/v1/health': make_read('Is Nagstamon running and collecting', 'Health'),
    '/v1/status': make_read('All monitors with all of their problems', 'Status'),
    '/v1/problems': make_read('Problems, worst first', 'Problems', (
        make_parameter('server', TEXT, 'only of this monitor'),
        make_parameter('min_severity', TEXT, 'only this status and worse, for example CRITICAL'),
        make_parameter('include_handled', {'enum': ['true', 'false']},
                       'false leaves out acknowledged ones and those in a downtime'),
        make_parameter('limit', {'type': 'integer', 'minimum': 1, 'maximum': MAX_PAGE},
                       'problems of one page, everything if missing'),
        make_parameter('cursor', TEXT, 'next_cursor of the page before, with the same other parameters'))),
    '/v1/grafana': make_read('One row per monitor for dashboards like Grafana, with the age of the data', 'Grafana'),
    '/v1/events': {'get': {
        'summary': 'What changed, as Server-Sent Events: a snapshot first, then numbered problem.new, '
                   'problem.changed, problem.gone and source.changed, with a heartbeat comment every 15 seconds',
        'parameters': [make_parameter('Last-Event-ID', TEXT, 'number of the last event seen; what is missed comes, '
                                                             'or a new snapshot when it is gone', 'header'),
                       make_parameter('last_event_id', TEXT, 'the same, for clients which can not send the header')],
        'responses': {'200': {'description': 'Stream of events',
                              'content': {'text/event-stream': {'schema': {'type': 'string'}}}},
                      'default': answer('Error')}}},
    '/v1/openapi.json': {'get': {'summary': 'This contract', 'responses': {
        '200': {'description': 'OpenAPI', 'content': {'application/json': {'schema': {'type': 'object'}}}},
        'default': answer('Error')}}},
    '/v1/action': {'post': {
        'summary': 'Do something on a monitor, only with the token for actions',
        'parameters': [make_parameter('X-Request-Id', {**TEXT, 'pattern': '^[A-Za-z0-9_-]{1,64}$'},
                                      'new for every action, each one is only executed once', 'header', True)],
        'requestBody': {'required': True, 'content': {'application/json': {'schema': refer('Action')}}},
        'responses': {'200': answer('Result'), 'default': answer('Error')}}}}

CONTRACT = {'openapi': '3.1.0',
            'info': {'title': 'Nagstamon local API', 'version': API_VERSION,
                     'description': 'Only on 127.0.0.1. URL and token are in agent_api_read.json (read only) and '
                                    'agent_api.json of the config folder, both are new at every start.',
                     'license': {'name': 'GPL-2.0-or-later', 'identifier': 'GPL-2.0-or-later'}},
            'servers': [{'url': 'http://127.0.0.1:{port}', 'variables': {'port': {'default': '0'}}}],
            'security': [{'token': []}],
            'paths': PATHS,
            'components': {'securitySchemes': {'token': {'type': 'http', 'scheme': 'bearer'}}, 'schemas': SCHEMAS}}


def write(path):
    with open(path, 'w', encoding='utf-8', newline='\n') as file:
        file.write(json.dumps(CONTRACT, indent=1, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    write('docs/openapi.json')
