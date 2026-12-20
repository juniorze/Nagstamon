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
Nagios XI by its REST API (experimental, B-147) - only reads

Configuration in the server dialog:
- Monitor URL: address of Nagios XI, for example https://xi.example.com/nagiosxi
- Password: API key of a user who may only read, sent as parameter apikey as the API wants it; it never shows up in a
  message, a log or an export

Reads /api/v1/objects/hoststatus and /servicestatus. Both shapes of the answer known from Nagios XI are understood
(a list directly or inside "...statuslist"). A list with less rows than its recordcount is incomplete and no answer,
so a partial list never looks like fewer problems. Commands come after the reading is checked with a real XI: the
fields and the answer are read from the documentation of the API, not from an instance.
"""

import datetime
import sys

from Nagstamon.helpers import human_readable_duration_from_timestamp
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers.Generic import GenericServer

HOST_STATES = {'0': 'UP', '1': 'DOWN', '2': 'UNREACHABLE'}
SERVICE_STATES = {'0': 'OK', '1': 'WARNING', '2': 'CRITICAL', '3': 'UNKNOWN'}


class NagiosXIError(Exception):
    """
    the text is meant for the user and never contains the key
    """


def get_rows(data, kind):
    """
    rows of the answer, NagiosXIError if it is incomplete or an error
    """
    if not isinstance(data, dict):
        raise NagiosXIError('Nagios XI answered something unknown.')
    if data.get('error'):
        raise NagiosXIError(f'Nagios XI: {str(data["error"])[:100]}')
    inner = data.get(f'{kind}list', data)
    rows = inner.get(kind) if isinstance(inner, dict) else None
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        raise NagiosXIError(f'Nagios XI sent no {kind}.')
    told = str(inner.get('recordcount', len(rows)))
    if told.isdecimal() and int(told) > len(rows):
        raise NagiosXIError(f'The list of {kind} is incomplete: {len(rows)} of {told}.')
    return rows


def is_yes(value):
    return str(value).strip() not in ('', '0', 'None', 'false')


class NagiosXIServer(GenericServer):
    TYPE = 'Nagios XI'
    MENU_ACTIONS = ['Monitor']
    BROWSER_URLS = {'monitor': '$MONITOR$',
                    'hosts': '$MONITOR$/index.php',
                    'services': '$MONITOR$/index.php',
                    'history': '$MONITOR$/index.php'}

    def init_config(self):
        pass

    def read(self, kind):
        url = f"{self.monitor_url.rstrip('/')}/api/v1/objects/{kind}"
        try:
            response = self.session.get(url, params={'apikey': self.password}, timeout=self.timeout,
                                        allow_redirects=False)
        except Exception as error:
            # the text of the error contains the address with the key
            raise NagiosXIError(f'Nagios XI is not reachable: {type(error).__name__}') from None
        if response.status_code != 200:
            raise NagiosXIError(f'Nagios XI answered HTTP {response.status_code}')
        try:
            data = response.json()
        except Exception:
            raise NagiosXIError('Nagios XI did not answer with JSON.') from None
        return get_rows(data, kind)

    @staticmethod
    def fill(item, row, states):
        item.status = states.get(str(row.get('current_state', '')), 'UNKNOWN')
        item.status_information = str(row.get('output', ''))
        item.last_check = str(row.get('last_check', ''))
        item.attempt = f"{row.get('current_check_attempt', '')}/{row.get('max_check_attempts', '')}"
        item.status_type = 'hard' if str(row.get('state_type', '1')) == '1' else 'soft'
        item.acknowledged = is_yes(row.get('problem_has_been_acknowledged'))
        item.scheduled_downtime = is_yes(row.get('scheduled_downtime_depth'))
        item.flapping = is_yes(row.get('is_flapping'))
        item.notifications_disabled = str(row.get('notifications_enabled', '1')) == '0'
        item.passiveonly = str(row.get('active_checks_enabled', '1')) == '0'
        try:
            changed = datetime.datetime.strptime(str(row.get('last_state_change', '')), '%Y-%m-%d %H:%M:%S')
            item.duration = human_readable_duration_from_timestamp(int(changed.timestamp()))
        except ValueError:
            item.duration = ''

    def _get_status(self):
        self.new_hosts = dict()
        self.init_http()
        try:
            hosts, services = self.read('hoststatus'), self.read('servicestatus')
        except NagiosXIError as error:
            return Result(result='ERROR', error=str(error))
        except Exception:
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error.replace(str(self.password), '***') if self.password else error)
        for row in hosts:
            name = str(row.get('host_name', '')).strip()
            if not name:
                continue
            host = GenericHost()
            host.name, host.server = name, self.name
            self.fill(host, row, HOST_STATES)
            self.new_hosts[name] = host
        for row in services:
            state = SERVICE_STATES.get(str(row.get('current_state', '')), 'UNKNOWN')
            name = str(row.get('service_description') or row.get('name') or '').strip()
            host_name = str(row.get('host_name', '')).strip()
            if state == 'OK' or not name or not host_name:
                continue
            if host_name not in self.new_hosts:
                host = GenericHost()
                host.name, host.server, host.status = host_name, self.name, 'UP'
                self.new_hosts[host_name] = host
            service = GenericService()
            service.host, service.name, service.server = host_name, name, self.name
            self.fill(service, row, SERVICE_STATES)
            self.new_hosts[host_name].services[name] = service
        # hosts which are UP and have no problem are not shown
        self.new_hosts = {name: host for name, host in self.new_hosts.items()
                          if host.status != 'UP' or host.services}
        return Result()
