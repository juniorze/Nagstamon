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
B-114 jobs of Rundeck and AWX started by a runbook step: only allowed jobs, one start, a state which is never guessed
"""

import json

import pytest
import requests

from Nagstamon import job_runners
from Nagstamon.job_runners import cancel, JobError, launch, parse_allowed, state


class Fake:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, method, url, headers, body=None):
        self.asked.append((method, url, headers, body))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


SYSTEMS = {'rundeck': ('https://rundeck.example', 'R'), 'awx': ('https://awx.example', 'A')}


def test_only_allowed_jobs_are_known():
    assert parse_allowed('rundeck:9f1-ab, awx:12,  bad, other:3, awx:x y') == {('rundeck', '9f1-ab'), ('awx', '12')}


def test_rundeck_start_state_and_abort():
    fake = Fake((200, {'id': 77, 'status': 'running'}), (200, {'id': 77, 'status': 'succeeded'}),
                (200, {'abort': {'status': 'aborted'}}))
    assert launch('rundeck', '9f1', {'host': 'h1'}, SYSTEMS, send=fake) == '77'
    method, url, headers, body = fake.asked[0]
    assert (method, url) == ('POST', f'https://rundeck.example/api/{job_runners.RUNDECK_API}/job/9f1/run')
    assert headers['X-Rundeck-Auth-Token'] == 'R' and json.loads(body) == {'options': {'host': 'h1'}}
    assert state('rundeck', '77', SYSTEMS, send=fake) == 'succeeded'
    assert cancel('rundeck', '77', SYSTEMS, send=fake) == 'canceled'
    assert fake.asked[2][:2] == ('GET', f'https://rundeck.example/api/{job_runners.RUNDECK_API}/execution/77/abort')


def test_awx_start_state_and_cancel():
    fake = Fake((201, {'job': 501, 'id': 501}), (200, {'status': 'failed'}), (202, {}))
    assert launch('awx', '12', {'host': 'h1'}, SYSTEMS, send=fake) == '501'
    method, url, headers, body = fake.asked[0]
    assert (method, url) == ('POST', 'https://awx.example/api/v2/job_templates/12/launch/')
    assert headers['Authorization'] == 'Bearer A'
    assert json.loads(json.loads(body)['extra_vars']) == {'host': 'h1'}
    assert state('awx', '501', SYSTEMS, send=fake) == 'failed'
    assert cancel('awx', '501', SYSTEMS, send=fake) == 'canceled'
    assert fake.asked[2][:2] == ('POST', 'https://awx.example/api/v2/jobs/501/cancel/')


@pytest.mark.parametrize('remote, ours', [('running', 'running'), ('scheduled', 'running'), ('pending', 'running'),
                                          ('aborted', 'canceled'), ('timedout', 'failed'), ('error', 'failed'),
                                          ('successful', 'succeeded'), ('strange', 'unknown')])
def test_states_are_told_in_our_words(remote, ours):
    assert state('awx', '1', SYSTEMS, send=Fake((200, {'status': remote}))) == ours


def test_refused_start_is_no_start_and_lost_answer_is_unknown():
    with pytest.raises(JobError) as refused:
        launch('awx', '12', {}, SYSTEMS, send=Fake((403, {'detail': 'no'})))
    assert not refused.value.maybe_started
    # nothing reached it
    with pytest.raises(JobError) as unreached:
        launch('awx', '12', {}, SYSTEMS, send=Fake(requests.exceptions.ConnectTimeout()))
    assert not unreached.value.maybe_started
    # it may run without anybody knowing, so it is never sent again
    for lost in (requests.exceptions.ReadTimeout(), (502, {}), (201, {})):
        fake = Fake(lost)
        with pytest.raises(JobError) as error:
            launch('awx', '12', {}, SYSTEMS, send=fake)
        assert error.value.maybe_started and len(fake.asked) == 1


def test_state_which_can_not_be_read_is_unknown_and_no_system_no_start():
    assert state('rundeck', '7', SYSTEMS, send=Fake(OSError('reset'))) == 'unknown'
    with pytest.raises(JobError, match='not set up'):
        launch('rundeck', '1', {}, {'rundeck': ('', '')}, send=Fake())
