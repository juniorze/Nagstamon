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
Steps of a runbook which are executed one after the other, see runbooks.py

- what is approved is a list of exact actions, every one of them is checked again right before it is executed
- a step waits for the result of the ones it needs, and only goes on if the alert still has the state it had
- what is not known is never taken as success: the chain stops and somebody has to have a look
- nothing is undone unless the runbook tells how, and only what this chain has done
- a step by hand ends a chain, and closing Nagstamon does too

No GUI imports here: this module must stay importable without Qt.
"""

import threading
import time

from Nagstamon.diagnostics import find_alert, Unavailable
from Nagstamon.runbooks import describe_plan, RunbookError

MAX_SECONDS = 3600
INTERVAL = 1
PENDING = ('waiting', 'running', 'checking', 'not seen by the monitor yet')
GOOD = ('succeeded', 'recovered', 'confirmed', 'simulated', 'alert still exists')
UNKNOWN = ('unknown', 'unverifiable')

active, _lock = {}, threading.Lock()


def get_chain(steps, start):
    """
    (numbers of the steps from start on until something has to be done by hand, {step: number of the one undoing it})
    """
    numbers = []
    for number in range(start, len(steps)):
        if steps[number]['kind'] == 'manual':
            break
        numbers.append(number)
    undo = {steps[number]['undoes'] - 1: number for number in range(len(steps)) if steps[number].get('undoes')}
    numbers = [number for number in numbers if not steps[number].get('undoes')]
    if not numbers or numbers[0] != start:
        raise RunbookError('Begin with a step which can be executed.')
    return numbers, {number: undo[number] for number in numbers if number in undo}


class Chain:
    def __init__(self, runner, identifier, start, target, values, by, sleep=None, clock=time.monotonic):
        self.runner, self.identifier, self.target, self.values, self.by = runner, identifier, tuple(target), values, by
        self.stopped = threading.Event()
        self.sleep, self.clock = sleep or self.stopped.wait, clock
        steps = runner.library.get(identifier)['steps']
        self.steps = steps
        self.numbers, self.undo = get_chain(steps, start)
        self.needs = {}
        for position, number in enumerate(self.numbers):
            needs = [need - 1 for need in steps[number].get('needs', ())] or self.numbers[max(0, position - 1):position]
            if not set(needs) <= set(self.numbers):
                raise RunbookError(f'Step {number + 1} needs a step which is not part of this, so begin earlier.')
            self.needs[number] = needs
        self.plans = {number: runner.prepare(identifier, number, target, values, chain=True)
                      for number in [*self.numbers, *self.undo.values()]}
        # {number: text}, what is shown while it runs
        self.states = {number: 'waiting' for number in self.numbers}
        self.messages, self.outcome, self.approvals = [], '', {}

    def describe_name(self):
        plan = self.plans[self.numbers[0]]
        return f'"{plan["name"]}" version {plan["version"]}'

    def describe(self):
        """
        exactly what somebody approves
        """
        parts = []
        for number in self.numbers:
            step = self.steps[number]
            needs = ', '.join(str(need + 1) for need in self.needs[number])
            text = describe_plan(self.plans[number]) + f'\nWaits up to {step.get("wait", 600)} seconds for the result'
            if needs:
                text += f'\nOnly if step {needs} ' + ('failed' if step.get('when') == 'failure' else 'succeeded')
            text += {'stop': '\nIf it fails: stop', 'continue': '\nIf it fails: go on',
                     'undo': '\nIf it fails: undo the steps before and stop'}[step.get('on_failure', 'stop')]
            if number in self.undo:
                text += f'\nCan be undone by step {self.undo[number] + 1}:\n' + '\n'.join(
                    f'    {line}' for line in describe_plan(self.plans[self.undo[number]]).split('\n'))
            parts.append(f'--- Step {number + 1}\n{text}')
        return '\n\n'.join(parts)

    def approve(self):
        waits = sum(self.steps[number].get('wait', 600) for number in self.plans)
        seconds = min(MAX_SECONDS, waits) + 300
        self.approvals = {number: self.runner.approve(plan, self.by, seconds) for number, plan in self.plans.items()}

    def stop(self):
        """
        what already runs is not ended, but nothing else is started
        """
        self.stopped.set()

    def has_alert(self):
        try:
            return find_alert(self.runner.servers, self.target)[1] is not None
        except Unavailable:
            return True

    def execute(self, number):
        """
        'ok', 'failed', 'unknown' or 'denied'
        """
        approval = self.approvals.pop(number, '')
        try:
            result = self.runner.execute(approval, self.identifier, number, self.target, self.values, self.by,
                                         chain=True)
        except RunbookError as error:
            self.messages.append(f'Step {number + 1}: {error}')
            return 'failed' if error.executed else 'denied'
        except Exception as error:
            self.messages.append(f'Step {number + 1}: {type(error).__name__}')
            return 'unknown'
        server = self.runner.servers.get(self.target[0])
        if not result['run'] and result['outcome'] != 'simulated' and hasattr(server, 'request_poll'):
            server.request_poll()
        until = self.clock() + self.steps[number].get('wait', 600)
        while True:
            state = self.runner.validate(result)
            if state not in PENDING:
                break
            if self.clock() >= until:
                self.messages.append(f'Step {number + 1}: there was no result in time')
                return 'unknown'
            if self.stopped.is_set():
                if result.get('job'):
                    self.messages.append(f'Step {number + 1}: stopping the job: {self.runner.cancel(result)}')
                self.messages.append(f'Step {number + 1}: nobody waited for its result')
                return 'unknown'
            self.sleep(INTERVAL)
        self.messages.append(f'Step {number + 1}: {state.replace("_", " ")}')
        return 'ok' if state in GOOD else 'unknown' if state in UNKNOWN else 'failed'

    def run(self):
        """
        returns what became of it, may take some time
        """
        with _lock:
            if self.target in active:
                raise RunbookError('Other steps are already executed for this alert.')
            active[self.target] = self
        try:
            self.outcome = self.go() or 'All steps are done.'
        finally:
            with _lock:
                del active[self.target]
            for number, state in self.states.items():
                if state == 'waiting':
                    self.states[number] = 'skipped'
        return self.outcome

    def go(self):
        done = []
        for number in self.numbers:
            if self.stopped.is_set():
                return 'Stopped by the user.'
            step = self.steps[number]
            before = [self.states[need] for need in self.needs[number]]
            wanted = 'failed' if step.get('when') == 'failure' else 'ok'
            if before and not (wanted in before if wanted == 'failed' else all(state == 'ok' for state in before)):
                self.states[number] = 'skipped'
                continue
            if not self.has_alert():
                return 'The alert is over, so nothing else is done.'
            self.states[number] = 'running'
            self.states[number] = state = self.execute(number)
            if state == 'ok':
                done.append(number)
                continue
            if state == 'denied':
                return 'Stopped, because this is not what was approved.'
            if state == 'unknown':
                return 'Stopped, because the result is not known. Somebody has to have a look.'
            policy = step.get('on_failure', 'stop')
            if policy == 'stop':
                return 'Stopped after a failure.'
            if policy == 'undo':
                return self.take_back(done)
        return ''

    def take_back(self, done):
        """
        the latest one first, only those with a step for it
        """
        for number in reversed(done):
            if number not in self.undo:
                continue
            if self.stopped.is_set():
                return 'Stopped by the user while steps were undone. Somebody has to have a look.'
            if self.execute(self.undo[number]) != 'ok':
                return f'Step {number + 1} could not be undone. Somebody has to have a look.'
            self.states[number] = 'undone'
        kept = [str(number + 1) for number in done if self.states[number] != 'undone']
        return 'Stopped after a failure, the steps before were undone' + (
            f', except {", ".join(kept)}, which can not be undone.' if kept else '.')


def get_active(target):
    return active.get(tuple(target))


def stop_chains():
    for chain in list(active.values()):
        chain.stop()
