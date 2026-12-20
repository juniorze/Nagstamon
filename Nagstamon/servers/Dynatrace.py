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
Dynatrace connector (experimental) based on the Problems API v2.

Configuration in the server dialog:
- Monitor URL: environment URL, for example https://<environment-id>.live.dynatrace.com
  or https://<activegate>:9999/e/<environment-id> for Managed/ActiveGate
- Password: access token with scope problems.read (and problems.write for acknowledge,
  which adds a comment to the problem)
- Authentication 'bearer' sends the token as platform token ("Bearer"), every other
  choice sends it as classic access token ("Api-Token")

Each open problem becomes one service per affected entity. Availability problems of an
entity of type HOST mark that host DOWN.
"""

import datetime
import json
import sys
import urllib.parse

import requests

from Nagstamon.config import conf
from Nagstamon.helpers import (human_readable_duration_from_timestamp,
                               webbrowser_open)
from Nagstamon.objects import (GenericHost,
                               GenericService,
                               Result)
from Nagstamon.servers.Generic import GenericServer

# Dynatrace severityLevel -> Nagstamon state
SEVERITY_TO_STATE = {'AVAILABILITY': 'CRITICAL',
                     'ERROR': 'CRITICAL',
                     'MONITORING_UNAVAILABLE': 'UNKNOWN',
                     'PERFORMANCE': 'WARNING',
                     'RESOURCE_CONTENTION': 'WARNING',
                     'CUSTOM_ALERT': 'WARNING',
                     'INFO': 'INFORMATION'}

# maximum page size allowed by GET /api/v2/problems
PAGE_SIZE = 500

# open problems which started long ago must still be listed, so look back far enough
LOOKBACK = 'now-30d'

# safety net against endless pagination
MAX_PAGES = 20


class DynatraceApiTokenAuth(requests.auth.AuthBase):
    """
    classic Dynatrace access token: 'Authorization: Api-Token <token>'
    """

    def __init__(self, token):
        self.token = token

    def __call__(self, request):
        request.headers['Authorization'] = f'Api-Token {self.token}'
        return request


class DynatraceServer(GenericServer):
    """
    Dynatrace environment, read via Problems API v2
    """

    TYPE = 'Dynatrace'
    HAS_ATTEMPTS = False

    # Dynatrace has no recheck, downtime or submit check result for problems
    MENU_ACTIONS = ['Monitor', 'Acknowledge']

    BROWSER_URLS = {'monitor': '$MONITOR$',
                    'hosts': '$MONITOR$/#problems',
                    'services': '$MONITOR$/#problems',
                    'history': '$MONITOR$/#problems'}

    def __init__(self, **kwds):
        GenericServer.__init__(self, **kwds)
        # problem id per (host, service) for acknowledging and opening problems
        self.problem_ids = dict()

    def init_config(self):
        """
        nothing CGI-like to prepare
        """
        pass

    def api_url(self, path):
        return f"{self.monitor_url.rstrip('/')}/api/v2/{path}"

    def create_session(self):
        session = GenericServer.create_session(self)
        if self.authentication != 'bearer':
            session.auth = DynatraceApiTokenAuth(self.password)
        return session

    def _get_status(self):
        """
        read all open problems and turn them into hosts and services
        """
        self.new_hosts = dict()
        problem_ids = dict()

        query = urllib.parse.urlencode({'problemSelector': 'status("open")',
                                        'pageSize': PAGE_SIZE,
                                        'from': LOOKBACK})
        url = self.api_url(f'problems?{query}')
        problems = []
        try:
            for _ in range(MAX_PAGES):
                result = self.fetch_url(url, giveback='raw')
                errors_occured = self.check_for_error(result.result, result.error, result.status_code)
                if errors_occured is not None:
                    return errors_occured
                if result.status_code >= 400:
                    return Result(result='ERROR',
                                  error=f'Dynatrace API HTTP {result.status_code}',
                                  status_code=result.status_code)
                data = json.loads(result.result)
                # an answer without problems is not the same as an answer with an empty list
                problems.extend(data['problems'])
                next_page_key = data.get('nextPageKey')
                if not next_page_key:
                    break
                # follow-up pages take only the cursor
                url = self.api_url('problems?' + urllib.parse.urlencode({'nextPageKey': next_page_key}))
        except Exception:
            self.isChecking = False
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)

        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        for problem in problems:
            if problem.get('status') != 'OPEN':
                continue
            severity = problem.get('severityLevel', '')
            state = SEVERITY_TO_STATE.get(severity, 'UNKNOWN')
            title = problem.get('title') or problem.get('displayId', 'Dynatrace problem')
            display_id = problem.get('displayId', '')
            start_time = problem.get('startTime', 0)
            duration = human_readable_duration_from_timestamp(int(start_time / 1000)) if start_time else ''
            zones = ', '.join(z.get('name', '') for z in problem.get('managementZones', []) if z.get('name'))
            status_information = f"{display_id} {title} [{severity}/{problem.get('impactLevel', '')}]"
            if zones:
                status_information += f' MZ: {zones}'

            entities = problem.get('affectedEntities') or []
            if not entities and problem.get('rootCauseEntity'):
                entities = [problem['rootCauseEntity']]
            if not entities:
                entities = [{'name': display_id or 'Dynatrace', 'entityId': {'type': ''}}]

            for entity in entities:
                host_name = entity.get('name') or entity.get('entityId', {}).get('id') or 'Dynatrace'
                entity_type = entity.get('entityId', {}).get('type', '')

                if host_name not in self.new_hosts:
                    host = GenericHost()
                    host.name = host_name
                    host.server = self.name
                    host.status = 'UP'
                    host.status_type = 'hard'
                    self.new_hosts[host_name] = host
                host = self.new_hosts[host_name]

                # an availability problem of a host entity is the Dynatrace way of saying DOWN
                if entity_type == 'HOST' and severity == 'AVAILABILITY':
                    host.status = 'DOWN'
                    host.status_information = status_information
                    host.duration = duration
                    host.last_check = now
                    host.attempt = '1/1'
                    problem_ids[(host_name, '')] = problem.get('problemId', '')

                service = GenericService()
                service.host = host_name
                service.name = title
                service.server = self.name
                service.status = state
                service.status_type = 'hard'
                service.status_information = status_information
                service.duration = duration
                service.last_check = now
                service.attempt = '1/1'
                host.services[title] = service
                problem_ids[(host_name, title)] = problem.get('problemId', '')

        self.problem_ids = problem_ids
        return Result()

    def _set_acknowledge(self, host, service, author, comment, sticky, notify, persistent, all_services=None):
        """
        Dynatrace has no acknowledgement - add a comment to the problem instead
        (needs token scope problems.write)
        """
        problem_id = self.problem_ids.get((host, service)) or self.problem_ids.get((host, ''))
        if not problem_id:
            return Result(result='ERROR', error='this problem is unknown to Dynatrace')
        body = json.dumps({'message': f'{comment} ({author})', 'context': 'Nagstamon'})
        return self.fetch_url(self.api_url(f'problems/{urllib.parse.quote(problem_id)}/comments'),
                              giveback='raw',
                              cgi_data=body,
                              headers={'Content-Type': 'application/json'})

    def close_problem(self, host, service, message, author):
        """
        ends the problem in Dynatrace for everybody - only after the user confirmed it, needs problems.write
        the answer is a text for the user, nothing is raised
        """
        if not str(message or '').strip():
            return 'A message is needed: Dynatrace keeps it as the comment of the closing.'
        problem_id = self.problem_ids.get((host, service)) or self.problem_ids.get((host, ''))
        if not problem_id:
            return 'This problem is unknown to Dynatrace.'
        answer = self.fetch_url(self.api_url(f'problems/{urllib.parse.quote(problem_id)}/close'), giveback='raw',
                                cgi_data=json.dumps({'message': f'{message.strip()} ({author})'}),
                                headers={'Content-Type': 'application/json'})
        if answer.status_code == 204:
            return 'The problem was already closed in Dynatrace, nothing was changed.'
        if not answer.error and answer.status_code == 200:
            return 'Closed in Dynatrace.'
        hint = ' The token needs the scope problems.write.' if answer.status_code in (401, 403) else ''
        return f'Dynatrace did not close it: {answer.error or answer.status_code}.{hint}'

    def action_confirmed(self, response):
        return not response.error and 200 <= response.status_code < 300

    def _set_recheck(self, host, service):
        """
        not supported by Dynatrace
        """
        pass

    def open_monitor(self, host, service=''):
        problem_id = self.problem_ids.get((host, service)) or self.problem_ids.get((host, ''))
        if problem_id:
            url = f"{self.monitor_url.rstrip('/')}/#problems/problemdetails;pid={urllib.parse.quote(problem_id)}"
        else:
            url = f"{self.monitor_url.rstrip('/')}/#problems"
        if conf.debug_mode:
            self.debug(server=self.get_name(), host=host, service=service, debug='Open problem ' + url)
        webbrowser_open(url)
