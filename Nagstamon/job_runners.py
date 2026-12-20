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
Jobs of Rundeck and AWX, started by an approved step of a runbook

- only jobs on the allowed list of the settings, e.g. "rundeck:<uuid>, awx:<id of the job template>"
- options are the runbook parameters and the alert, checked by the runbook before
- a start is sent once: if its answer is lost the job may run, so it is told as unknown and never sent again
- states are told in our words: running, succeeded, failed, canceled or unknown, never guessed

No GUI imports here.
"""

import json
import re

import requests

RUNDECK_API = 41
TIMEOUT = 20
SYSTEMS = ('rundeck', 'awx')
JOB_ID = re.compile(r'[A-Za-z0-9._-]{1,80}')
STATES = {'running': 'running', 'scheduled': 'running', 'new': 'running', 'pending': 'running', 'waiting': 'running',
          'succeeded': 'succeeded', 'successful': 'succeeded',
          'failed': 'failed', 'timedout': 'failed', 'failed-with-retry': 'failed', 'error': 'failed',
          'aborted': 'canceled', 'canceled': 'canceled'}


class JobError(Exception):
    """
    the text is meant for the user, maybe_started tells whether the job could run nevertheless
    """
    def __init__(self, text, maybe_started=False):
        super().__init__(text)
        self.maybe_started = maybe_started


def parse_allowed(text):
    allowed = set()
    for part in str(text or '').split(','):
        system, _, job = part.strip().partition(':')
        if system.strip().lower() in SYSTEMS and JOB_ID.fullmatch(job.strip()):
            allowed.add((system.strip().lower(), job.strip()))
    return allowed


def send_request(method, url, headers, body=None):
    """
    the one way out: no redirects, no proxy of the environment, certificates checked
    """
    with requests.Session() as session:
        session.trust_env = False
        response = session.request(method, url, headers=headers, data=body, timeout=TIMEOUT, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer if isinstance(answer, dict) else {}


def get_access(system, systems):
    url, token = systems.get(system, ('', ''))
    if not str(url).strip() or not token:
        raise JobError(f'{system} is not set up in the settings.')
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if system == 'rundeck':
        headers['X-Rundeck-Auth-Token'] = token
        return f'{url.rstrip("/")}/api/{RUNDECK_API}', headers
    headers['Authorization'] = f'Bearer {token}'
    return f'{url.rstrip("/")}/api/v2', headers


def launch(system, job, options, systems, send=None):
    """
    returns the id of the execution
    """
    send = send or send_request
    base, headers = get_access(system, systems)
    if system == 'rundeck':
        url, body = f'{base}/job/{job}/run', {'options': options}
    else:
        url, body = f'{base}/job_templates/{job}/launch/', {'extra_vars': json.dumps(options)}
    try:
        status, answer = send('POST', url, headers, json.dumps(body))
    except (requests.exceptions.ConnectTimeout, requests.exceptions.SSLError, requests.exceptions.InvalidURL) as error:
        raise JobError(f'{system} was not reached, the job was not started: {type(error).__name__}.') from error
    except Exception as error:
        raise JobError(f'The answer of {system} was lost ({type(error).__name__}), the job may run. Look in '
                       f'{system}, it is not started again.', maybe_started=True) from error
    if 400 <= status < 500:
        raise JobError(f'{system} refused the job: HTTP {status}.')
    identifier = answer.get('id') if system == 'rundeck' else answer.get('job') or answer.get('id')
    if status >= 300 or identifier in (None, ''):
        raise JobError(f'{system} answered HTTP {status} without an execution, the job may run. Look in {system}, '
                       'it is not started again.', maybe_started=True)
    return str(identifier)


def state(system, execution, systems, send=None):
    send = send or send_request
    try:
        base, headers = get_access(system, systems)
        url = f'{base}/execution/{execution}' if system == 'rundeck' else f'{base}/jobs/{execution}/'
        status, answer = send('GET', url, headers)
    except Exception:
        return 'unknown'
    if status != 200:
        return 'unknown'
    return STATES.get(str(answer.get('status', '')).lower(), 'unknown')


def cancel(system, execution, systems, send=None):
    """
    asks to stop it - canceled or unknown, what really happened is told by state() later
    """
    send = send or send_request
    try:
        base, headers = get_access(system, systems)
        if system == 'rundeck':
            status, answer = send('GET', f'{base}/execution/{execution}/abort', headers)
            done = status == 200 and answer.get('abort', {}).get('status') in ('aborted', 'pending')
        else:
            status, _ = send('POST', f'{base}/jobs/{execution}/cancel/', headers, '{}')
            done = status == 202
    except Exception:
        return 'unknown'
    return 'canceled' if done else 'unknown'


def get_systems(conf):
    return {'rundeck': (conf.rundeck_url, conf.rundeck_token), 'awx': (conf.awx_url, conf.awx_token)}
