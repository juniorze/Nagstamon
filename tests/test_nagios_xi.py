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
B-147 Nagios XI by its REST API, only read: the key never shows up, a partial list is no list
"""

import pytest
import requests

from test_source_state import conf, make_server

HOSTS = {'recordcount': 2, 'hoststatus': [
    {'host_name': 'web1', 'current_state': '1', 'output': 'PING CRITICAL', 'last_check': '2026-12-20 10:00:00',
     'last_state_change': '2026-12-20 09:00:00', 'problem_has_been_acknowledged': '0',
     'scheduled_downtime_depth': '0', 'is_flapping': '0', 'current_check_attempt': '3', 'max_check_attempts': '3',
     'state_type': '1', 'notifications_enabled': '1', 'passive_checks_enabled': '1', 'active_checks_enabled': '1'},
    {'host_name': 'db1', 'current_state': '0', 'output': 'OK', 'last_check': '2026-12-20 10:00:00',
     'last_state_change': '2026-12-19 09:00:00', 'problem_has_been_acknowledged': '0',
     'scheduled_downtime_depth': '0', 'is_flapping': '0', 'current_check_attempt': '1', 'max_check_attempts': '3',
     'state_type': '1'}]}
SERVICES = {'servicestatuslist': {'recordcount': '2', 'servicestatus': [
    {'host_name': 'db1', 'service_description': 'Disk', 'current_state': '2', 'output': 'DISK CRITICAL',
     'last_check': '2026-12-20 10:00:00', 'last_state_change': '2026-12-20 08:00:00',
     'problem_has_been_acknowledged': '1', 'scheduled_downtime_depth': '0', 'is_flapping': '0',
     'current_check_attempt': '1', 'max_check_attempts': '4', 'state_type': '0'},
    {'host_name': 'db1', 'service_description': 'Load', 'current_state': '0', 'output': 'OK',
     'last_check': '2026-12-20 10:00:00', 'last_state_change': '2026-12-20 08:00:00',
     'problem_has_been_acknowledged': '0', 'scheduled_downtime_depth': '0', 'is_flapping': '0',
     'current_check_attempt': '1', 'max_check_attempts': '4', 'state_type': '1'}]}}


class Answer:
    def __init__(self, status, data):
        self.status_code, self.data, self.text = status, data, ''

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


@pytest.fixture
def xi(monkeypatch):
    server = make_server('https://xi.example/nagiosxi', 'Nagios XI')
    server.password = 'SECRETKEY'
    asked = []
    answers = {'hoststatus': Answer(200, HOSTS), 'servicestatus': Answer(200, SERVICES)}

    class Session:
        def get(self, url, params=None, timeout=None, allow_redirects=True):
            asked.append((url, params))
            answer = answers[url.rsplit('/', 1)[1]]
            if isinstance(answer, Exception):
                raise answer
            return answer
    server.session = Session()
    server.init_http = lambda: False
    yield server, asked, answers
    conf.servers.pop('fake', None)


def test_problems_become_hosts_and_services(xi):
    server, asked, _ = xi
    assert server._get_status().error == ''
    assert asked[0] == ('https://xi.example/nagiosxi/api/v1/objects/hoststatus', {'apikey': 'SECRETKEY'})
    web = server.new_hosts['web1']
    assert (web.status, web.status_information, web.attempt) == ('DOWN', 'PING CRITICAL', '3/3')
    disk = server.new_hosts['db1'].services['Disk']
    assert (disk.status, disk.acknowledged, disk.status_type, disk.attempt) == ('CRITICAL', True, 'soft', '1/4')
    assert server.new_hosts['db1'].status == 'UP' and 'Load' not in server.new_hosts['db1'].services


@pytest.mark.parametrize('trouble', [requests.exceptions.ConnectionError('https://xi.example/?apikey=SECRETKEY'),
                                     Answer(401, {'error': 'Invalid API Key'}), Answer(200, ValueError('no json')),
                                     Answer(200, {'error': 'No API Key provided'})])
def test_failure_is_told_without_the_key(xi, trouble):
    server, _, answers = xi
    answers['servicestatus'] = trouble
    result = server._get_status()
    assert result.error and 'SECRETKEY' not in result.error


def test_list_with_less_rows_than_told_is_no_answer(xi):
    server, _, answers = xi
    answers['hoststatus'] = Answer(200, {'recordcount': 5, 'hoststatus': HOSTS['hoststatus']})
    assert 'incomplete' in server._get_status().error


def test_only_reading(xi):
    server, _, _ = xi
    assert server.MENU_ACTIONS == ['Monitor']
