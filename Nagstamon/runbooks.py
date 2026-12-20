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
Library of procedures for alerts, stored in <configdir>/runbooks.json

Reading, importing and choosing a runbook never executes anything. A step which acts needs two things: the version of
the runbook has to be released by somebody, and the step itself has to be approved for this alert, see approvals.py.
Commands for monitors go the same way as those of agents, scripts are started by rules of the automation.

No GUI imports here: this module must stay importable without Qt.
"""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

from Nagstamon.agent_api import (ACTIONS,
                                 append_action_log,
                                 MAX_COMMENT,
                                 MAX_DOWNTIME_HOURS,
                                 run_action,
                                 source_state)
from Nagstamon.approvals import Approvals, Denied, get_digest, SECONDS
from Nagstamon.automation import build_command, expand
from Nagstamon.catalog import get_list, get_names, get_text, CatalogError
from Nagstamon.diagnostics import CHECKS, find_alert, Unavailable
from Nagstamon.health import write_file
from Nagstamon import job_runners

RUNBOOKS_FILE = 'runbooks.json'
SCHEMA = 1
MAX_RUNBOOKS, MAX_STEPS, MAX_LONG, MAX_VERSIONS = 500, 50, 4000, 20
PATTERNS = ('monitor', 'host', 'service', 'status')
KINDS = ('manual', *ACTIONS, 'script', 'job')
CONTENT = ('name', 'text', 'match', 'systems', 'tags', 'parameters', 'permissions', 'diagnostics', 'steps')
# may change without another state of the alert
VOLATILE = ('status_info', 'duration', 'attempt')
# what a parameter may be besides its own expression
TYPES = {'text': r'.*', 'number': r'-?\d{1,15}(\.\d{1,10})?', 'yes/no': r'yes|no'}
WHEN, ON_FAILURE = ('success', 'failure'), ('stop', 'continue', 'undo')
MAX_WAIT = 3600
PARAMETER_NAME = re.compile(r'[A-Za-z0-9_]{1,40}')
# used if a parameter has no expression of its own
DEFAULT_VALUE = re.compile(r'[^\x00-\x1f\x7f]{1,200}')


class RunbookError(CatalogError):
    """
    the text is meant for the user
    """
    # the action may have been done nevertheless
    executed = False


# --- checking

def get_long(entry, key, where):
    value = entry.get(key, '')
    if not isinstance(value, str) or len(value) > MAX_LONG:
        raise RunbookError(f'{where}: "{key}" has to be a text of up to {MAX_LONG} characters.')
    return value.strip()


def check_expression(value, where):
    if not isinstance(value, str) or len(value) > MAX_LONG:
        raise RunbookError(f'{where}: an expression has to be a text.')
    try:
        re.compile(value)
    except re.error as error:
        raise RunbookError(f'{where}: the expression "{value}" can not be used: {error}.') from error
    return value


def check_step(entry, where, permissions):
    kind = entry.get('kind')
    if kind not in KINDS:
        raise RunbookError(f'{where}: "{kind}" is no known kind of step, use one of {", ".join(KINDS)}.')
    if kind != 'manual' and kind not in permissions:
        raise RunbookError(f'{where}: "{kind}" is not one of the permissions of the runbook.')
    step = {'kind': kind, 'text': get_long(entry, 'text', where)}
    if kind == 'manual' and not step['text']:
        raise RunbookError(f'{where}: tell what has to be done.')
    if kind in ('acknowledge', 'downtime'):
        step['comment'] = get_text(entry, 'comment', where)
    if kind == 'downtime':
        for key in ('hours', 'minutes'):
            value = entry.get(key, 0)
            if isinstance(value, str) and value.isdecimal():
                value = int(value)
            if type(value) is not int or not 0 <= value <= (MAX_DOWNTIME_HOURS if key == 'hours' else 59):
                raise RunbookError(f'{where}: "{key}" has to be a whole number.')
            step[key] = value
        if not step['hours'] and not step['minutes']:
            raise RunbookError(f'{where}: the downtime needs a duration.')
    if kind == 'script':
        step['rule'] = get_text(entry, 'rule', where, True)
    if kind == 'job':
        step['job'] = get_text(entry, 'job', where)
        if not job_runners.parse_allowed(step['job']) or ',' in step['job']:
            raise RunbookError(f'{where}: a job is told as rundeck:<id> or awx:<id of the job template>.')
    if kind != 'manual':
        step.update(check_order(entry, where))
    return step


def check_order(entry, where):
    """
    how a step behaves in a chain, see chains.py - only told if it is not the usual way, so what was released before
    stays the same
    """
    order = {}
    needs = entry.get('needs', '')
    if isinstance(needs, str):
        needs = [part.strip() for part in needs.split(',') if part.strip()]
    if not isinstance(needs, list) or not all(str(need).isdecimal() and int(need) for need in needs):
        raise RunbookError(f'{where}: "needs" has to be numbers of steps, separated by commas.')
    if needs:
        order['needs'] = sorted({int(need) for need in needs})
    for key, known in (('when', WHEN), ('on_failure', ON_FAILURE)):
        value = entry.get(key) or known[0]
        if value not in known:
            raise RunbookError(f'{where}: "{key}" has to be one of {", ".join(known)}.')
        if value != known[0]:
            order[key] = value
    for key, highest in (('wait', MAX_WAIT), ('undoes', MAX_STEPS)):
        value = entry.get(key)
        if value in (None, ''):
            continue
        if isinstance(value, str) and value.isdecimal():
            value = int(value)
        if type(value) is not int or not 0 < value <= highest:
            raise RunbookError(f'{where}: "{key}" has to be a whole number up to {highest}.')
        order[key] = value
    return order


def check_chain(steps, where):
    """
    a step may only need earlier ones, so there are no circles
    """
    undone = set()
    for number, step in enumerate(steps, 1):
        for other in [*step.get('needs', ()), *filter(None, [step.get('undoes')])]:
            if other >= number or steps[other - 1]['kind'] == 'manual' or steps[other - 1].get('undoes'):
                raise RunbookError(f'{where}, step {number}: it may only refer to a step before which is executed, not '
                                   f'to {other}.')
        if step.get('undoes'):
            if set(step) & {'needs', 'when', 'on_failure'} or step['undoes'] in undone:
                raise RunbookError(f'{where}, step {number}: a step which undoes another one has no other conditions, '
                                   'and every step has only one of them.')
            undone.add(step['undoes'])
        elif step.get('when') == 'failure':
            needs = step.get('needs')
            if not needs or any(steps[need - 1].get('on_failure') != 'continue' for need in needs):
                raise RunbookError(f'{where}, step {number}: to run after a failure, tell the steps it "needs" and let '
                                   'them "continue" on failure.')


def check_runbook(entry):
    if not isinstance(entry, dict):
        raise RunbookError('Every runbook has to be an object.')
    name = get_text(entry, 'name', 'A runbook', True)
    where = f'Runbook "{name}"'
    unknown = sorted(set(entry) - {*CONTENT, 'id', 'version', 'released', 'earlier'})
    if unknown:
        raise RunbookError(f'{where}: unknown fields: {", ".join(unknown)}.')
    runbook = {'id': get_text(entry, 'id', where) or uuid.uuid4().hex, 'name': name, 'text': get_long(entry, 'text', where),
               'systems': get_names(entry, 'systems', where), 'tags': get_names(entry, 'tags', where)}
    runbook['match'] = []
    for rule in get_list(entry, 'match', where, dict):
        rule = {key: check_expression(rule.get(key, ''), where) for key in PATTERNS}
        if not any(rule.values()):
            raise RunbookError(f'{where}: an empty rule would fit to everything.')
        runbook['match'].append(rule)
    for key, known in (('permissions', KINDS[1:]), ('diagnostics', tuple(CHECKS))):
        runbook[key] = get_names(entry, key, where)
        if set(runbook[key]) - set(known):
            raise RunbookError(f'{where}: "{key}" may only have {", ".join(known)}.')
    runbook['parameters'] = []
    for parameter in get_list(entry, 'parameters', where, dict):
        key = get_text(parameter, 'name', where, True)
        if not PARAMETER_NAME.fullmatch(key):
            raise RunbookError(f'{where}: the parameter "{key}" may only have letters, digits and _.')
        runbook['parameters'].append({'name': key, 'default': get_text(parameter, 'default', where),
                                      'pattern': check_expression(parameter.get('pattern', ''), where)})
        kind = parameter.get('type') or 'text'
        if kind not in TYPES:
            raise RunbookError(f'{where}: the type of "{key}" has to be one of {", ".join(TYPES)}.')
        if kind != 'text':
            runbook['parameters'][-1]['type'] = kind
    if len({parameter['name'].upper() for parameter in runbook['parameters']}) < len(runbook['parameters']):
        raise RunbookError(f'{where}: every parameter needs another name.')
    steps = get_list(entry, 'steps', where, dict)
    if not 0 < len(steps) <= MAX_STEPS:
        raise RunbookError(f'{where}: it needs 1 to {MAX_STEPS} steps.')
    runbook['steps'] = [check_step(step, f'{where}, step {number}', runbook['permissions'])
                        for number, step in enumerate(steps, 1)]
    check_chain(runbook['steps'], where)
    version = entry.get('version', 1)
    if type(version) is not int or version < 1:
        raise RunbookError(f'{where}: the version has to be a whole number.')
    return {**runbook, 'version': version}


def get_content(runbook):
    return {key: runbook[key] for key in CONTENT}


def is_released(runbook):
    """
    the text of the file might have been changed by hand since then
    """
    released = runbook.get('released')
    return isinstance(released, dict) and released.get('version') == runbook['version'] and \
        released.get('digest') == get_digest(get_content(runbook))


# --- library

class Library:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / RUNBOOKS_FILE
        self.clock = clock
        self.lock = threading.RLock()
        self.mtime = None
        self.runbooks, self.problem = [], ''

    def load(self):
        """
        all runbooks, sorted by name - a broken file is told and never overwritten
        """
        with self.lock:
            try:
                mtime = self.path.stat().st_mtime_ns
            except OSError:
                self.runbooks, self.problem, self.mtime = [], '', None
                return []
            if mtime != self.mtime:
                self.mtime = mtime
                try:
                    self.runbooks, self.problem = read(self.path, trusted=True), ''
                except CatalogError as error:
                    self.runbooks, self.problem = [], str(error)
            return sorted(deepcopy(self.runbooks), key=lambda runbook: runbook['name'].lower())

    def get(self, identifier):
        runbook = next((entry for entry in self.load() if entry['id'] == identifier), None)
        if runbook is None:
            raise RunbookError('This runbook does not exist anymore.')
        return runbook

    def write(self, runbooks):
        self.load()
        if self.problem:
            raise RunbookError(f'The file of the runbooks can not be used, so it is not changed: {self.problem}')
        if len(runbooks) > MAX_RUNBOOKS:
            raise RunbookError(f'There may be up to {MAX_RUNBOOKS} runbooks.')
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_file(self.path, {'schema': SCHEMA, 'runbooks': runbooks})
        except OSError as error:
            raise RunbookError(f'The runbooks could not be stored: {error}') from error
        self.mtime = None

    def save(self, entry):
        """
        other content is another version, which has to be released again
        """
        with self.lock:
            runbook = check_runbook(entry)
            known = self.load()
            before = next((other for other in known if other['id'] == runbook['id']), None)
            if any(other['name'].lower() == runbook['name'].lower() for other in known if other is not before):
                raise RunbookError(f'There is already a runbook "{runbook["name"]}".')
            if before:
                if get_content(before) == get_content(runbook):
                    return before
                runbook['version'] = before['version'] + 1
                runbook['earlier'] = (before.get('earlier', []) + [{
                    'version': before['version'], 'released': before.get('released'), 'until': self.clock(),
                    'content': get_content(before)}])[-MAX_VERSIONS:]
            self.write([other for other in known if other is not before] + [runbook])
            return runbook

    def add(self, runbooks):
        """
        imported ones replace those with the same id as new version, returns how many there are
        """
        with self.lock:
            before = self.load()
            try:
                for runbook in runbooks:
                    self.save(runbook)
            except CatalogError:
                # all or nothing
                self.write(before)
                raise
            return len(runbooks)

    def delete(self, identifier):
        with self.lock:
            self.write([runbook for runbook in self.load() if runbook['id'] != identifier])

    def release(self, identifier, by):
        """
        somebody has read this version and lets its steps be approved
        """
        with self.lock:
            runbooks = self.load()
            for runbook in runbooks:
                if runbook['id'] == identifier:
                    runbook['released'] = {'version': runbook['version'], 'by': by, 'time': self.clock(),
                                           'digest': get_digest(get_content(runbook))}
            self.write(runbooks)


def read(path, trusted=False):
    """
    only our own file tells what was released, an imported one starts without
    """
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as error:
        raise RunbookError(f'The file can not be read: {error}') from error
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        raise RunbookError(f'This is no file with runbooks of the version {SCHEMA}.')
    runbooks = []
    for entry in get_list(data, 'runbooks', 'File', dict):
        runbook = check_runbook(entry)
        if trusted:
            runbook.update({key: entry[key] for key in ('released', 'earlier') if key in entry})
        runbooks.append(runbook)
    if len({runbook['id'] for runbook in runbooks}) < len(runbooks):
        raise RunbookError('Several runbooks have the same id.')
    return runbooks


def export(path, runbooks):
    write_file(Path(path), {'schema': SCHEMA, 'runbooks': [
        {**get_content(runbook), 'id': runbook['id'], 'version': runbook['version']} for runbook in runbooks]})


def search(runbooks, text):
    words = text.lower().split()
    return [runbook for runbook in runbooks if all(word in json.dumps(
        [runbook['name'], runbook['text'], runbook['tags'], runbook['systems'], runbook['steps']],
        ensure_ascii=False).lower() for word in words)]


def find_fitting(runbooks, alert, catalog=None):
    """
    runbooks for an alert, which is monitor, host, service and status
    """
    system = catalog.find(*alert[:3])[0] if catalog else None
    tags = set(map(str.lower, system['tags'])) if system else set()
    return [runbook for runbook in runbooks if
            any(all(re.search(rule[key], value or '', re.I) for key, value in zip(PATTERNS, alert))
                for rule in runbook['match']) or
            system and system['id'] in runbook['systems'] or tags & set(map(str.lower, runbook['tags']))]


# --- plan, approval and execution

def check_parameters(runbook, values):
    result = {}
    for parameter in runbook['parameters']:
        value = str(values.get(parameter['name'], parameter['default']))
        fits = DEFAULT_VALUE.fullmatch(value) and \
            re.fullmatch(TYPES[parameter.get('type', 'text')], value, re.A) and (
                not parameter['pattern'] or re.fullmatch(parameter['pattern'], value))
        if not fits:
            raise RunbookError(f'The value of the parameter "{parameter["name"]}" is not allowed.')
        result[parameter['name']] = value
    return result


def hash_script(path):
    try:
        with open(os.path.expandvars(path), 'rb') as file:
            digest = sha256()
            while block := file.read(1024 * 1024):
                digest.update(block)
            return digest.hexdigest()
    except OSError as error:
        raise RunbookError(f'The script can not be read: {error}') from error


class Runner:
    """
    prepares steps, checks their approval and executes them
    """

    def __init__(self, servers, conf, engine, library, defaults, clock=time.time):
        self.servers, self.conf, self.engine = servers, conf, engine
        self.library, self.defaults, self.clock = library, defaults, clock
        self.approvals = Approvals()

    @property
    def permitted(self):
        return self.conf.runbooks_access == 'actions'

    def get_state(self, target):
        """
        what has to stay the same until the action, the message may change all the time
        """
        try:
            server, item = find_alert(self.servers, target)
        except Unavailable as error:
            raise RunbookError(f'No action is possible: {error}.') from error
        if source_state(server) != 'OK':
            raise RunbookError('The monitor is not up to date, so no action is possible.')
        if item is None:
            raise RunbookError('The monitor does not report this alert anymore.')
        return item, {'status': item.status, 'acknowledged': bool(item.acknowledged),
                      'downtime': bool(item.scheduled_downtime), 'incident': self.engine.get_incident(
                          dict(zip(('server', 'host', 'service'), target)))}

    def prepare(self, identifier, number, target, values=None, event=None, chain=False):
        """
        everything about a step as it would be executed now, nothing is done
        event is what was already approved, in a chain the steps before may have acknowledged the alert
        """
        runbook = self.library.get(identifier)
        if not 0 <= number < len(runbook['steps']):
            raise RunbookError('This step does not exist anymore.')
        step = runbook['steps'][number]
        if step['kind'] == 'manual':
            raise RunbookError('This step has to be done by hand.')
        if not is_released(runbook):
            raise RunbookError('This version of the runbook is not released yet.')
        parameters = check_parameters(runbook, values or {})
        item, state = self.get_state(target)
        if chain:
            state = {key: state[key] for key in ('status', 'incident')}
        monitor, host, service = target
        before = event or {}
        event = {'server': monitor, 'host': host, 'service': service, 'status': item.status,
                 'previous_status': '', 'status_info': item.status_information, 'duration': item.duration,
                 'attempt': item.attempt, 'visible': True, 'changed': False, 'parameters': parameters}
        event.update({key: before[key] for key in VOLATILE if key in before})
        plan = {'runbook': runbook['id'], 'name': runbook['name'], 'version': runbook['version'], 'step': number,
                'kind': step['kind'], 'target': list(target), 'parameters': parameters, 'state': state,
                'event': event}
        if step['kind'] == 'script':
            try:
                rule = self.engine.find_rule(step['rule'])
                command = build_command(rule, event)
            except (ValueError, OSError) as error:
                raise RunbookError(f'The script can not be started: {error}.') from error
            plan.update(command=command, script=hash_script(rule.script), simulated=rule.dry_run)
            plan['rule'] = rule
        elif step['kind'] == 'job':
            system, job = next(iter(job_runners.parse_allowed(step['job'])))
            if (system, job) not in job_runners.parse_allowed(getattr(self.conf, 'jobs_allowed', '')):
                raise RunbookError(f'The job {system}:{job} is not allowed in the settings.')
            # what the job is told is checked: parameters of the runbook and the alert
            plan['request'] = {'action': 'job', 'system': system, 'job': job, 'options': {
                **parameters, 'monitor': monitor, 'host': host, 'service': service, 'status': item.status}}
        else:
            request = {'action': step['kind'], 'server': monitor, 'host': host, 'service': service}
            if step['kind'] != 'recheck':
                comment = expand(step['comment'], event) or self.defaults[f'{step["kind"]}_comment']
                request['comment'] = ' '.join(comment.split())[:MAX_COMMENT]
                flags = ('sticky', 'notify', 'persistent') if step['kind'] == 'acknowledge' else ('fixed',)
                request.update({flag: bool(self.defaults[f'{step["kind"]}_{flag}']) for flag in flags})
            if step['kind'] == 'downtime':
                request.update(hours=step['hours'], minutes=step['minutes'])
            plan['request'] = request
        return plan

    def approve(self, plan, by, seconds=SECONDS):
        identifier = self.approvals.approve(plan, by, self.permitted, seconds)
        self.log(plan, by, 'approved')
        return identifier

    def execute(self, approval, identifier, number, target, values, by, chain=False):
        """
        what is done now is made again out of the stored runbook and the current alert and compared with the approval
        returns {'outcome', 'run', 'time', 'kind', 'target', 'text'}
        """
        target = tuple(target)
        try:
            plan = self.prepare(identifier, number, target, values, self.approvals.recall(approval), chain)
        except RunbookError as error:
            self.log({'kind': 'runbook', 'target': target, 'name': identifier, 'version': '', 'step': number}, by,
                     'denied', str(error))
            raise
        try:
            self.approvals.take(approval, plan, by, self.permitted)
        except Denied as error:
            self.log(plan, by, 'denied', str(error))
            raise RunbookError(str(error)) from error
        result = {'kind': plan['kind'], 'target': target, 'time': self.clock(), 'run': None}
        if plan['kind'] == 'script':
            def confirm(command):
                if command != plan['command'] or hash_script(plan['rule'].script) != plan['script']:
                    raise PermissionError('the script changed after the approval')
            try:
                run = self.engine.start(plan['rule'], {**plan['event'], 'confirm': confirm})
            except ValueError as error:
                self.log(plan, by, 'denied', str(error))
                raise RunbookError(f'The script was not started: {error}.') from error
            self.log(plan, by, 'started' if run else 'simulated')
            return {**result, 'run': run and run['id'], 'outcome': 'started' if run else 'simulated',
                    'text': 'The script was started.' if run else
                            'Only simulated because of dry_run, see automation.log.'}
        if plan['kind'] == 'job':
            return self.start_job(plan, by, result)
        try:
            answer = run_action(self.servers, plan['request'], self.defaults, source='runbook',
                                config_dir=self.conf.configdir)
        except Exception as error:
            append_action_log(self.conf.configdir, plan['request'], error=str(error) or repr(error), source='runbook')
            failure = RunbookError(f'The action failed: {error}')
            failure.executed = True
            raise failure from error
        append_action_log(self.conf.configdir, plan['request'], result=answer, source='runbook')
        return {**result, 'outcome': answer['outcome'],
                'text': answer.get('message', 'The monitor took the command.')}

    def start_job(self, plan, by, result):
        """
        sent once - a lost answer is unknown, never repeated
        """
        request = plan['request']
        try:
            execution = job_runners.launch(request['system'], request['job'], request['options'],
                                           job_runners.get_systems(self.conf))
        except job_runners.JobError as error:
            self.log(plan, by, 'unknown' if error.maybe_started else 'failed', str(error))
            if not error.maybe_started:
                failure = RunbookError(str(error))
                failure.executed = True
                raise failure from error
            return {**result, 'job': None, 'outcome': 'unknown', 'text': str(error)}
        self.log(plan, by, 'started')
        return {**result, 'job': [request['system'], request['job'], execution], 'outcome': 'started',
                'text': f'{request["system"]} started execution {execution}.'}

    def cancel(self, result):
        """
        asks Rundeck or AWX to stop a started job, other steps can not be stopped
        """
        if not result.get('job'):
            return 'unknown'
        system, _, execution = result['job']
        return job_runners.cancel(system, execution, job_runners.get_systems(self.conf))

    def validate(self, result):
        """
        what became of an executed step - only a collection which began later tells something
        """
        if 'job' in result:
            if not result['job']:
                return 'unknown'
            system, _, execution = result['job']
            answer = job_runners.state(system, execution, job_runners.get_systems(self.conf))
            # a moment without answer is no result yet
            return 'checking' if answer == 'unknown' else answer
        if result['run']:
            run = self.engine.runs.get(result['run'])
            if run is None:
                return 'unknown'
            return run['result'] or run['state']
        if result['outcome'] == 'simulated':
            return 'simulated'
        server = self.servers.get(result['target'][0])
        if server is None or source_state(server) != 'OK' or not server.last_attempt or \
                server.last_attempt.timestamp() <= result['time'] or server.last_success < server.last_attempt:
            return 'checking'
        try:
            _, item = find_alert(self.servers, result['target'])
        except Unavailable:
            return 'unverifiable'
        if item is None:
            return 'recovered'
        if result['kind'] == 'recheck':
            return 'alert still exists'
        return 'confirmed' if (item.acknowledged if result['kind'] == 'acknowledge' else item.scheduled_downtime) \
            else 'not seen by the monitor yet'

    def log(self, plan, by, outcome, error=None):
        monitor, host, service = plan['target']
        append_action_log(self.conf.configdir, {
            'action': plan['kind'], 'server': monitor, 'host': host, 'service': service,
            'comment': f'runbook "{plan["name"]}" version {plan["version"]}, step {plan["step"] + 1}, by {by}'},
            error=error, source='runbook', pending=True, outcome=outcome)


def describe_plan(plan):
    """
    exactly what somebody approves
    """
    monitor, host, service = plan['target']
    lines = [f'Action: {plan["kind"]}' + (' (only simulated because of dry_run)' if plan.get('simulated') else ''),
             f'Alert: {" ".join(filter(None, (host, service)))} on {monitor}, now {plan["state"]["status"]}',
             f'Runbook: {plan["name"]}, version {plan["version"]}, step {plan["step"] + 1}']
    lines += [f'Parameter {name}: {value}' for name, value in plan['parameters'].items()]
    if plan['kind'] == 'job':
        request = plan['request']
        lines += [f'Job: {request["system"]}:{request["job"]}'] + [
            f'    {name} = {value}' for name, value in request['options'].items()]
    elif 'command' in plan:
        lines += ['Command:'] + [f'    {part}' for part in plan['command']] + [f'Script: SHA-256 {plan["script"]}']
    else:
        lines += [f'{key.capitalize()}: {value if not isinstance(value, bool) else "yes" if value else "no"}'
                  for key, value in plan['request'].items() if key not in ('action', 'server', 'host', 'service')]
    return '\n'.join(lines)


_libraries = {}
_lock = threading.Lock()
_runner = None


def get_library(config_dir):
    with _lock:
        return _libraries.setdefault(str(config_dir), Library(config_dir))


def get_runner():
    """
    the one of this Nagstamon
    """
    global _runner
    from Nagstamon.agent_api import conf_defaults
    from Nagstamon.automation import get_engine
    from Nagstamon.config import conf
    from Nagstamon.servers import servers
    engine, library = get_engine(), get_library(conf.configdir)
    with _lock:
        if _runner is None:
            _runner = Runner(servers, conf, engine, library, {})
        # the user might have changed them meanwhile
        _runner.defaults = conf_defaults(conf)
        return _runner
