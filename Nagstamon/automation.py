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
Script automation engine.

Runs local scripts when monitored hosts/services change state. Rules live in
<configdir>/automation_rules.yaml (or automation_rules.json) and every execution is
written as one JSON line into <configdir>/automation.log.

The engine has no Qt dependency. It is fed from the server polling threads via
process() and runs the scripts in its own daemon worker threads, so neither the GUI
nor the polling ever waits for a script.

Monitor credentials are never handed to scripts.

Optional limits in the rules file: allowed_paths (folders scripts may be started from) and
minimal_environment (scripts do not get the whole environment of Nagstamon).

With dry_run, for one rule or for all, it is only logged what would be run.

What became of every run is kept by automation_runs.py. Optional for a rule: look if the alert is over after the
script has worked (verify_seconds) and pause it for an alert after failures (breaker_failures).
"""

import json
import logging
import logging.handlers
import math
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from Nagstamon.automation_runs import get_target, make_run, Runs
from Nagstamon.log_sanitizer import sanitize

try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

RULES_FILES = ('automation_rules.yaml', 'automation_rules.yml', 'automation_rules.json')
LOG_FILE = 'automation.log'
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 3
OUTPUT_MAX_CHARS = 4096
# more is read, otherwise the script would block, but not kept
OUTPUT_MAX_BYTES = 64 * 1024
# runs waiting for a free worker
QUEUE_MAX = 1000
# seconds between two looks at runs whose result is awaited
CHECK_SECONDS = 5

# states which mean 'no problem' - a change back to them is a recovery
OK_STATES = ('OK', 'UP')
# used when a rule does not define 'status': only problems trigger, recoveries do not
DEFAULT_STATUS_PATTERN = r'^(?!OK$|UP$).+'

# characters cmd.exe interprets even inside arguments of a batch file call
CMD_UNSAFE = re.compile(r'[&|<>^%!"\r\n]')

CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

VARIABLES = ('SERVER', 'HOST', 'SERVICE', 'STATUS', 'PREVIOUS-STATUS', 'STATUS-INFO',
             'DURATION', 'ATTEMPT', 'RULE')
# values given by somebody who starts a runbook, see runbooks.py
PARAMETER = 'PARAM-'
PLACEHOLDER = re.compile(r'\$(' + '|'.join(VARIABLES) + '|' + PARAMETER + r'[A-Za-z0-9_]+)\$')

TRIGGERS = ('transition', 'always', 'manual')

RULE_FIELDS = ('name', 'enabled', 'ignore_case', 'server', 'host', 'service', 'status', 'status_info', 'trigger',
               'cooldown_seconds', 'timeout_seconds', 'respect_filters', 'fire_on_startup', 'script', 'args',
               'interpreter', 'cwd', 'dry_run', 'verify_seconds', 'recheck_after', 'breaker_failures',
               'breaker_seconds')

# may be set for all rules too
DEFAULT_FIELDS = ('cooldown_seconds', 'timeout_seconds', 'respect_filters', 'fire_on_startup', 'dry_run',
                  'verify_seconds', 'recheck_after', 'breaker_failures', 'breaker_seconds')
FILE_FIELDS = DEFAULT_FIELDS + ('enabled', 'max_workers', 'max_per_server', 'max_per_target', 'max_wait_seconds',
                                'allowed_paths', 'minimal_environment', 'rules')

# what scripts need to work at all, used for minimal_environment
MINIMAL_ENVIRONMENT = ('PATH', 'PATHEXT', 'SYSTEMROOT', 'SYSTEMDRIVE', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'TMPDIR',
                       'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH', 'HOME', 'USERNAME', 'USER', 'APPDATA', 'LOCALAPPDATA',
                       'PROGRAMDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'LANG', 'LC_ALL', 'PSMODULEPATH')


def get_bool(data, key, default):
    """
    'false' in quotes is a text and would count as true
    """
    value = data.get(key, default)
    # 0 and 1 always meant what they say
    if not isinstance(value, int) or value not in (0, 1):
        raise ValueError(f'{key} must be true or false')
    return bool(value)


def get_number(data, key, default, convert=float):
    """
    not negative, 0 switches a limit off
    """
    value = convert(data.get(key, default))
    if not (math.isfinite(value) and value >= 0):
        raise ValueError(f'{key} must not be negative')
    return value


def get_strings(data, key):
    value = data.get(key) or []
    if not isinstance(value, list):
        value = [value]
    if any(isinstance(item, (dict, list)) for item in value):
        raise ValueError(f'{key} must be a text or a list of texts')
    return [str(item) for item in value]


class Rule:
    """
    one validated automation rule
    """

    def __init__(self, data, defaults):
        if not isinstance(data, dict):
            raise ValueError('rule must be a mapping')
        self.name = str(data.get('name') or 'unnamed')
        self.enabled = get_bool(data, 'enabled', True)
        self.unknown_fields = sorted(str(key) for key in data if key not in RULE_FIELDS)
        flags = re.IGNORECASE if get_bool(data, 'ignore_case', True) else 0
        self.patterns = {}
        for field in ('server', 'host', 'service', 'status_info'):
            pattern = data.get(field)
            self.patterns[field] = re.compile(str(pattern), flags) if pattern not in (None, '') else None
        self.patterns['status'] = re.compile(str(data.get('status') or DEFAULT_STATUS_PATTERN), flags)
        self.trigger = str(data.get('trigger', 'transition')).lower()
        # manual ones are only started by runbooks
        if self.trigger not in TRIGGERS:
            raise ValueError(f"trigger must be 'transition', 'always' or 'manual', not {self.trigger!r}")
        self.cooldown = float(data.get('cooldown_seconds', defaults.get('cooldown_seconds', 300)))
        self.timeout = float(data.get('timeout_seconds', defaults.get('timeout_seconds', 120)))
        if not (math.isfinite(self.cooldown) and self.cooldown >= 0):
            raise ValueError('cooldown_seconds must not be negative')
        if not (math.isfinite(self.timeout) and self.timeout > 0):
            raise ValueError('timeout_seconds must be greater than 0')
        self.respect_filters = get_bool(data, 'respect_filters', defaults.get('respect_filters', True))
        self.fire_on_startup = get_bool(data, 'fire_on_startup', defaults.get('fire_on_startup', False))
        # a rule can not switch off what was switched on for all
        self.dry_run = get_bool(data, 'dry_run', False) | get_bool(defaults, 'dry_run', False)
        settings = {**defaults, **data}
        self.verify = get_number(settings, 'verify_seconds', 0)
        self.recheck = get_bool(settings, 'recheck_after', False)
        self.breaker_failures = get_number(settings, 'breaker_failures', 0, int)
        self.breaker_seconds = get_number(settings, 'breaker_seconds', 1800)
        self.script = str(data.get('script') or '')
        if not self.script:
            raise ValueError('script is missing')
        self.args = get_strings(data, 'args')
        self.interpreter = get_strings(data, 'interpreter') or None
        self.cwd = data.get('cwd')
        if self.cwd is not None and not isinstance(self.cwd, str):
            raise ValueError('cwd must be a text')

    def matches(self, event):
        for field, pattern in self.patterns.items():
            if pattern is not None and not pattern.search(event[field] or ''):
                return False
        if self.respect_filters and not event['visible']:
            return False
        return True


def expand(text, event, batch=False):
    """
    replace $VARIABLE$ placeholders with event values
    for batch files the values get cmd.exe metacharacters replaced to avoid command injection
    all at once, so a value looking like a placeholder stays just that text
    """
    def replace(match):
        if match.group(1).startswith(PARAMETER) and match.group(1)[len(PARAMETER):] not in event.get('parameters', {}):
            return match.group()
        value = event_value(event, match.group(1))
        return CMD_UNSAFE.sub('_', value) if batch else value

    return PLACEHOLDER.sub(replace, text)


def event_value(event, variable):
    if variable.startswith(PARAMETER):
        return str(event['parameters'][variable[len(PARAMETER):]]).replace('\x00', ' ')
    # no program accepts a null character
    return str(event.get(variable.lower().replace('-', '_'), '')).replace('\x00', ' ')


# how batch files are started
BATCH = ['cmd.exe', '/d', '/c']


def build_command(rule, event):
    """
    build the argument list for subprocess depending on the script type
    """
    script = os.path.expandvars(rule.script)
    extension = Path(script).suffix.lower()
    batch = extension in ('.bat', '.cmd')
    args = [expand(a, event, batch=batch) for a in rule.args]

    if rule.interpreter:
        return rule.interpreter + [script] + args
    if extension == '.py':
        # in a frozen build sys.executable is Nagstamon.exe itself, so use the Python launcher
        if getattr(sys, 'frozen', False):
            launcher = shutil.which('py')
            return ([launcher, '-3'] if launcher else ['python']) + [script] + args
        return [sys.executable, script] + args
    if extension == '.ps1':
        return ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                '-File', script] + args
    if batch:
        return BATCH + [script] + args
    return [script] + args


def build_environment(event, minimal=False):
    """
    copy of the current environment plus the alert context - never credentials of monitors
    """
    environment = {key: value for key, value in os.environ.items()
                   if not minimal or key.upper() in MINIMAL_ENVIRONMENT}
    for variable in VARIABLES:
        environment['NAGSTAMON_' + variable.replace('-', '_')] = event_value(event, variable)
    for name in event.get('parameters', {}):
        environment[f'NAGSTAMON_PARAM_{name.upper()}'] = event_value(event, PARAMETER + name)
    return environment


def is_allowed(script, allowed_paths):
    """
    without allowed_paths every script of the rules file may run
    """
    if allowed_paths is None:
        return True
    script = Path(os.path.expandvars(script))
    return script.is_absolute() and any(script.resolve().is_relative_to(Path(os.path.expandvars(path)).resolve())
                                        for path in allowed_paths)


def kill_tree(process):
    """
    a script might have started other programs, killing only the script would leave them running
    """
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                           creationflags=CREATE_NO_WINDOW)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    process.kill()


def run_limited(command, timeout, **options):
    """
    run a command with limited time and limited memory for its output
    returns exit code, stdout, stderr and if it took too long
    """
    if os.name == 'nt' and command[:3] == BATCH:
        # cmd.exe removes the first and the last quote, which would cut a path with spaces
        command = f'{" ".join(BATCH[:2])} /s /c "{subprocess.list2cmdline(command[3:])}"'
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=CREATE_NO_WINDOW, start_new_session=os.name != 'nt', **options)
    outputs = (bytearray(), bytearray())

    def read(stream, output):
        with stream:
            while chunk := stream.read1(65536):
                output.extend(chunk[:OUTPUT_MAX_BYTES - len(output)])

    readers = [threading.Thread(target=read, args=arguments, daemon=True)
               for arguments in zip((process.stdout, process.stderr), outputs)]
    for reader in readers:
        reader.start()
    end = time.monotonic() + timeout
    timed_out = False
    try:
        process.wait(timeout)
        # other programs started by the script may still write
        for reader in readers:
            reader.join(max(0, end - time.monotonic()))
        timed_out = any(reader.is_alive() for reader in readers)
    except subprocess.TimeoutExpired:
        timed_out = True
    if timed_out:
        kill_tree(process)
        process.wait(10)
        for reader in readers:
            reader.join(2)
    return process.returncode, bytes(outputs[0]), bytes(outputs[1]), timed_out


def decode_output(data):
    """
    script output is UTF-8 for most tools, but cmd.exe and many console programs on Windows
    write in the OEM code page
    """
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        encoding = 'oem' if sys.platform == 'win32' else 'latin-1'
        return data.decode(encoding, errors='replace')


def truncate(text):
    if len(text) > OUTPUT_MAX_CHARS:
        return text[:OUTPUT_MAX_CHARS] + '...[truncated]'
    return text


class RunQueue:
    """
    runs waiting for their turn - one which has to wait for others of the same monitor or alert lets the next pass
    """

    def __init__(self, maxsize):
        self.maxsize = maxsize
        # at the same time, 0 is no limit
        self.per_server = self.per_target = 0
        self.waiting = []
        self.active = Counter()
        self.running = 0
        self.changed = threading.Condition()

    @property
    def unfinished_tasks(self):
        with self.changed:
            return len(self.waiting) + self.running

    def qsize(self):
        return len(self.waiting)

    @staticmethod
    def get_keys(event):
        return event['server'], (event['server'], event['host'], event['service'])

    def put(self, rule, event):
        with self.changed:
            if len(self.waiting) >= self.maxsize:
                raise queue.Full
            self.waiting.append((rule, event))
            self.changed.notify()

    def get(self, timeout=None):
        """
        the first one which may run now, None if there is none in time
        """
        with self.changed:
            while True:
                for number, (rule, event) in enumerate(self.waiting):
                    server, target = self.get_keys(event)
                    if (not self.per_server or self.active[server] < self.per_server) and \
                            (not self.per_target or self.active[target] < self.per_target):
                        del self.waiting[number]
                        self.active.update((server, target))
                        self.running += 1
                        return rule, event
                if not self.changed.wait(timeout):
                    return None

    def task_done(self, event):
        with self.changed:
            for key in self.get_keys(event):
                self.active[key] -= 1
                if not self.active[key]:
                    del self.active[key]
            self.running -= 1
            self.changed.notify_all()

    def drain(self):
        with self.changed:
            waiting, self.waiting = self.waiting, []
            self.changed.notify_all()
            return waiting

    def join(self):
        while self.unfinished_tasks:
            time.sleep(0.005)


class AutomationEngine:
    """
    watches state changes and runs matching rules
    """

    def __init__(self, config_dir, synchronous=False):
        self.config_dir = Path(config_dir)
        # synchronous mode runs scripts inline, used by tests
        self.synchronous = synchronous
        self.lock = threading.Lock()
        self.rules = []
        self.enabled = False
        self.rules_file = None
        self.rules_mtime = None
        self.max_workers = 4
        # last known states per server: {(host, service): status}
        self.states = {}
        # time of last execution per (rule, server, host, service)
        self.last_run = {}
        self.queue = RunQueue(QUEUE_MAX)
        self.max_wait = 0
        self.runs = Runs(config_dir)
        # runs whose result is awaited: {id: {'rule', 'event', 'finished', 'deadline', 'seen'}}
        self.checks = {}
        self.checks_lock = threading.Lock()
        # id of the incident of an alert in the history and a new check by the monitor, both get monitor, host, service
        self.find_incident = lambda *alert: ''
        self.recheck = None
        self.allowed_paths = None
        self.minimal_environment = False
        self.workers = []
        self.logger = None
        # set when Nagstamon is closed, nothing new is started then
        self.closed = False

    # --- configuration -------------------------------------------------------------------

    def find_rules_file(self):
        for name in RULES_FILES:
            path = self.config_dir / name
            if path.is_file():
                if path.suffix in ('.yaml', '.yml') and not YAML_AVAILABLE:
                    continue
                return path
        return None

    def reload_if_changed(self):
        """
        (re)load rules when the file appears, changes or vanishes
        """
        path = self.find_rules_file()
        if path is None:
            self.enabled = False
            self.rules = []
            self.rules_file = self.rules_mtime = None
            return
        mtime = path.stat().st_mtime
        if path == self.rules_file and mtime == self.rules_mtime:
            return
        self.rules_file, self.rules_mtime = path, mtime
        try:
            text = path.read_text(encoding='utf-8')
            data = yaml.safe_load(text) if path.suffix in ('.yaml', '.yml') else json.loads(text)
            data = data or {}
            if not isinstance(data, dict):
                raise ValueError('top level must be a mapping with a "rules" list')
            switched_on = get_bool(data, 'enabled', True)
            minimal_environment = get_bool(data, 'minimal_environment', False)
            allowed_paths = get_strings(data, 'allowed_paths') if 'allowed_paths' in data else None
            max_workers = max(1, min(16, int(data.get('max_workers', 4))))
            per_server, per_target = (get_number(data, key, 0, int) for key in ('max_per_server', 'max_per_target'))
            max_wait = get_number(data, 'max_wait_seconds', 0)
        except Exception as error:
            self.enabled = False
            self.rules = []
            self.log({'event': 'config_error', 'file': str(path), 'error': str(error)})
            return
        self.allowed_paths, self.minimal_environment = allowed_paths, minimal_environment
        self.max_workers, self.max_wait = max_workers, max_wait
        self.queue.per_server, self.queue.per_target = per_server, per_target
        unknown_fields = sorted(str(key) for key in data if key not in FILE_FIELDS)
        if unknown_fields:
            self.log({'event': 'config_warning', 'file': str(path),
                      'warning': 'unknown settings are ignored: ' + ', '.join(unknown_fields)})
        defaults = {key: data[key] for key in DEFAULT_FIELDS if key in data}
        rules = []
        for index, rule_data in enumerate(data.get('rules') or []):
            try:
                rule = Rule(rule_data, defaults)
                if rule.unknown_fields:
                    self.log({'event': 'config_warning', 'file': str(path), 'rule': rule.name,
                              'warning': 'unknown fields are ignored: ' + ', '.join(rule.unknown_fields)})
                if rule.enabled:
                    if not is_allowed(rule.script, allowed_paths):
                        raise ValueError(f'script is not in allowed_paths: {rule.script}')
                    rules.append(rule)
            except Exception as error:
                self.log({'event': 'config_error', 'file': str(path), 'rule_index': index, 'error': str(error)})
        self.rules = rules
        self.enabled = switched_on and bool(rules)
        self.log({'event': 'config_loaded', 'file': str(path), 'rules': [r.name for r in rules],
                  'enabled': self.enabled})

    # --- logging ---------------------------------------------------------------------------

    def log(self, record):
        if self.logger is None:
            logger = logging.getLogger(f'nagstamon.automation.{id(self)}')
            logger.setLevel(logging.INFO)
            logger.propagate = False
            try:
                self.config_dir.mkdir(parents=True, exist_ok=True)
                handler = logging.handlers.RotatingFileHandler(self.config_dir / LOG_FILE,
                                                               maxBytes=LOG_MAX_BYTES,
                                                               backupCount=LOG_BACKUP_COUNT,
                                                               encoding='utf-8')
                handler.setFormatter(logging.Formatter('%(message)s'))
                logger.addHandler(handler)
            except OSError:
                logger.addHandler(logging.NullHandler())
            self.logger = logger
        record = {'ts': datetime.now().astimezone().isoformat(timespec='seconds'), **record}
        self.logger.info(json.dumps(sanitize(record), ensure_ascii=False))

    def close(self):
        self.runs.close()
        if self.logger:
            for handler in list(self.logger.handlers):
                handler.close()
                self.logger.removeHandler(handler)

    # --- state tracking --------------------------------------------------------------------

    @staticmethod
    def snapshot(hosts):
        """
        {(host, service): item fields} for every item in trouble, service '' means the host itself
        """
        items = {}
        for host in hosts.values():
            if host.status not in OK_STATES:
                items[(host.name, '')] = {'status': host.status,
                                          'status_info': host.status_information,
                                          'duration': host.duration,
                                          'attempt': host.attempt,
                                          'visible': bool(host.visible)}
            for service in host.services.values():
                if service.status not in OK_STATES:
                    items[(host.name, service.name)] = {'status': service.status,
                                                        'status_info': service.status_information,
                                                        'duration': service.duration,
                                                        'attempt': service.attempt,
                                                        'visible': bool(service.visible)}
        return items

    def process(self, server_name, hosts, started=None):
        """
        called after every successful poll of a server with its current hosts, started is when the poll began
        """
        started = time.monotonic() if started is None else started
        with self.lock:
            self.reload_if_changed()
            current = self.snapshot(hosts)
            first_run = server_name not in self.states
            previous = self.states.get(server_name, {})
            self.states[server_name] = {key: item['status'] for key, item in current.items()}
            self.check_results(server_name, current, started)
            if not self.enabled:
                return

            events = []
            for (host, service), item in current.items():
                previous_status = previous.get((host, service), 'UP' if service == '' else 'OK')
                events.append(dict(item, server=server_name, host=host, service=service,
                                   previous_status=previous_status,
                                   changed=previous_status != item['status']))
            # recoveries: items which were in trouble before and are gone now
            if not first_run:
                for (host, service), status in previous.items():
                    if (host, service) not in current:
                        events.append({'server': server_name, 'host': host, 'service': service,
                                       'status': 'UP' if service == '' else 'OK',
                                       'previous_status': status, 'status_info': '',
                                       'duration': '', 'attempt': '', 'visible': True, 'changed': True})

            now = time.monotonic()
            for event in events:
                for rule in self.rules:
                    if rule.trigger == 'manual':
                        continue
                    if first_run and not rule.fire_on_startup:
                        continue
                    if rule.trigger == 'transition' and not event['changed'] and not first_run:
                        continue
                    if not rule.matches(event):
                        continue
                    blocked = self.triaged_out(event)
                    if blocked:
                        if event['changed']:
                            self.log({'event': 'triage', 'triage_rule': blocked['name'], **self.describe(rule, event)})
                        continue
                    # a simulation must not keep the real script from being run later
                    key = (rule.name, rule.dry_run, server_name, event['host'], event['service'])
                    last = self.last_run.get(key)
                    if last is not None and now - last < rule.cooldown:
                        continue
                    if rule.breaker_failures and not rule.dry_run and \
                            not self.runs.is_allowed(get_target(rule.name, event)):
                        if event['changed']:
                            self.log({'event': 'paused', **self.describe(rule, event)})
                        continue
                    self.last_run[key] = now
                    self.submit(rule, dict(event, rule=rule.name,
                                           origin='startup' if first_run else rule.trigger))

    @staticmethod
    def triaged_out(event):
        """
        the triage rule which keeps scripts away from this alert, None if none - never for recoveries
        """
        if event['status'] in ('OK', 'UP'):
            return None
        from Nagstamon import triage
        from Nagstamon.config import conf
        try:
            return triage.suppresses(conf, 'command', event['server'], event['host'], event['service'],
                                     event['status'], duration=event.get('duration', ''))
        except Exception:
            # the rules never break the automation
            return None

    # --- runbooks --------------------------------------------------------------------------

    def find_rule(self, name):
        """
        rule a runbook may start - only if the file tells which folders scripts may come from
        """
        with self.lock:
            self.reload_if_changed()
            rules = [rule for rule in self.rules if rule.name == name]
            if not self.enabled or not rules:
                raise ValueError(f'there is no active automation rule "{name}"')
            if len(rules) > 1:
                raise ValueError(f'there are several automation rules "{name}"')
            if not self.allowed_paths:
                raise ValueError('allowed_paths is missing in the file of the automation rules, runbooks need it')
            return rules[0]

    def start(self, rule, event):
        """
        run a rule because somebody wants it to, the pause after failures is valid here too
        returns the run or None if it was only simulated
        """
        event = dict(event, rule=rule.name, origin='runbook')
        if rule.breaker_failures and not rule.dry_run and not self.runs.is_allowed(get_target(rule.name, event)):
            raise ValueError(f'the rule "{rule.name}" is paused for this alert after failures')
        return self.submit(rule, event)

    # --- execution -------------------------------------------------------------------------

    @staticmethod
    def describe(rule, event):
        return {'rule': rule.name, 'server': event['server'], 'host': event['host'], 'service': event['service'],
                'status': event['status']}

    def drop(self, rule, event, error):
        run = event['run']
        run.update(state='canceled', error=error, ended=self.runs.clock())
        self.runs.add_step(run, 'canceled')
        self.runs.release(get_target(rule.name, event))
        self.log({'event': 'dropped', 'run': run['id'], **self.describe(rule, event), 'error': error})

    def stop(self, deadline):
        """
        Nagstamon is closed - scripts which did not start are logged as dropped, running ones may finish
        until deadline (time.monotonic()), otherwise they keep running without being logged
        """
        self.closed = True
        for rule, event in self.queue.drain():
            self.drop(rule, event, 'Nagstamon was closed before the script could start')
        while self.queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)

    def submit(self, rule, event):
        if rule.dry_run and not self.closed:
            self.simulate(rule, event)
            return None
        event = dict(event, run=make_run(rule.name, event.get('origin', 'transition'), event, now=self.runs.clock(),
                                         incident=self.get_incident(event)), queued=time.monotonic())
        if self.closed:
            self.drop(rule, event, 'Nagstamon was closed')
            return event['run']
        self.runs.save(event['run'])
        if self.synchronous:
            self.execute(rule, event)
            return event['run']
        try:
            self.queue.put(rule, event)
        except queue.Full:
            self.drop(rule, event, f'more than {self.queue.maxsize} runs are waiting')
            return event['run']
        while len(self.workers) < self.max_workers:
            worker = threading.Thread(target=self.work, name='nagstamon-automation', daemon=True)
            worker.start()
            self.workers.append(worker)
        return event['run']

    def work(self):
        while True:
            job = self.queue.get(CHECK_SECONDS if self.checks else None)
            if job is None:
                self.check_deadlines()
                continue
            rule, event = job
            try:
                if self.closed:
                    self.drop(rule, event, 'Nagstamon was closed before the script could start')
                elif self.max_wait and time.monotonic() - event['queued'] > self.max_wait:
                    self.drop(rule, event, f'waited longer than {self.max_wait:g}s')
                else:
                    self.execute(rule, event)
            except Exception as error:
                # the other ones still need this thread
                text = f'{type(error).__name__}: {error}'
                event['run'].update(state='failed', error=text, ended=self.runs.clock())
                self.runs.add_step(event['run'], 'internal error')
                self.runs.release(get_target(rule.name, event))
                self.log({'event': 'internal_error', **self.describe(rule, event), 'error': text})
            finally:
                self.queue.task_done(event)

    def get_incident(self, event):
        try:
            return self.find_incident(event['server'], event['host'], event['service'])
        except Exception:
            return ''

    def get_command(self, rule, event):
        """
        command and folder to run it in
        """
        # might be a link which points to somewhere else now
        if not is_allowed(rule.script, self.allowed_paths):
            raise PermissionError('script is not in allowed_paths')
        cwd = rule.cwd or str(Path(os.path.expandvars(rule.script)).parent)
        return build_command(rule, event), cwd if Path(cwd).is_dir() else None

    def simulate(self, rule, event):
        """
        log what would be run - says nothing about what the script would do
        """
        record = {'event': 'simulation', 'rule': rule.name, 'trigger': rule.trigger, 'server': event['server'],
                  'host': event['host'], 'service': event['service'], 'status': event['status'],
                  'previous_status': event['previous_status'], 'status_info': event['status_info'],
                  'script': rule.script, 'timeout_seconds': rule.timeout, 'cooldown_seconds': rule.cooldown,
                  'error': ''}
        try:
            record['command'], record['cwd'] = self.get_command(rule, event)
            script = Path(os.path.expandvars(rule.script))
            # other ones are searched for by the system
            if script.is_absolute() and not script.is_file():
                record['error'] = 'script not found'
        except Exception as error:
            record['error'] = f'{type(error).__name__}: {error}'
        self.log(record)

    def execute(self, rule, event):
        run = event['run']
        run.update(state='running', started=self.runs.clock())
        self.runs.add_step(run, 'started')
        record = {'event': 'execution', 'run': run['id'], 'rule': rule.name, 'server': event['server'], 'host': event['host'],
                  'service': event['service'], 'status': event['status'],
                  'previous_status': event['previous_status'], 'status_info': event['status_info'],
                  'script': rule.script, 'exit_code': None, 'duration_ms': None, 'stdout': '', 'stderr': '',
                  'error': ''}
        started = time.monotonic()
        try:
            command, cwd = self.get_command(rule, event)
            record['command'] = run['command'] = command
            if 'confirm' in event:
                # it may have waited, only what was approved is run
                event['confirm'](command)
            exit_code, stdout, stderr, timed_out = run_limited(
                command, rule.timeout, env=build_environment(event, self.minimal_environment),
                cwd=cwd)
            if timed_out:
                record['error'] = f'timeout after {rule.timeout:g}s, process killed'
            record['exit_code'] = exit_code
            record['stdout'] = truncate(decode_output(stdout).strip())
            record['stderr'] = truncate(decode_output(stderr).strip())
        except Exception as error:
            record['error'] = f'{type(error).__name__}: {error}'
        record['duration_ms'] = int((time.monotonic() - started) * 1000)
        self.log(record)
        worked = record['exit_code'] == 0 and not record['error']
        verify = worked and rule.verify > 0 and event['status'] not in OK_STATES
        run.update({key: record[key] for key in ('exit_code', 'stdout', 'stderr', 'error')}, ended=self.runs.clock(),
                   state='succeeded' if worked else 'failed', result='checking' if verify else '')
        self.runs.add_step(run, record['error'] or f'ended with exit code {record["exit_code"]}')
        if verify:
            self.expect_result(rule, event)
        else:
            self.report(rule, event, worked)
        return record

    # --- is the alert over? ----------------------------------------------------------------

    def expect_result(self, rule, event):
        finished = time.monotonic()
        if rule.recheck and self.recheck is not None:
            try:
                outcome = self.recheck(event['server'], event['host'], event['service'])
            except Exception as error:
                outcome = str(error)
            self.runs.add_step(event['run'], f'recheck: {outcome}')
        with self.checks_lock:
            self.checks[event['run']['id']] = {'rule': rule, 'event': event, 'finished': finished,
                                               'deadline': finished + rule.verify, 'seen': False}

    def check_results(self, server_name, current, started):
        """
        only a collection which began after the end of the script tells something
        """
        with self.checks_lock:
            recovered = []
            for identifier, check in list(self.checks.items()):
                event = check['event']
                if event['server'] == server_name and started >= check['finished']:
                    if (event['host'], event['service']) in current:
                        check['seen'] = True
                    else:
                        recovered.append(self.checks.pop(identifier))
        for check in recovered:
            self.finish_check(check, 'recovered')
        self.check_deadlines()

    def check_deadlines(self, now=None):
        now = time.monotonic() if now is None else now
        with self.checks_lock:
            overdue = [self.checks.pop(identifier) for identifier, check in list(self.checks.items())
                       if now >= check['deadline']]
        for check in overdue:
            self.finish_check(check, 'not_recovered' if check['seen'] else 'unverifiable')

    def finish_check(self, check, result):
        rule, event = check['rule'], check['event']
        event['run']['result'] = result
        self.runs.add_step(event['run'], {'recovered': 'alert is over', 'not_recovered': 'alert still exists',
                                          'unverifiable': 'monitor did not answer in time'}[result])
        self.log({'event': 'verification', 'run': event['run']['id'], **self.describe(rule, event), 'result': result,
                  # somebody has to have a look
                  'attention': result != 'recovered'})
        if result == 'unverifiable':
            self.runs.release(get_target(rule.name, event))
        else:
            self.report(rule, event, result == 'recovered')

    # --- pauses after failures -------------------------------------------------------------

    def report(self, rule, event, worked):
        change = self.runs.report(get_target(rule.name, event), worked, rule.breaker_failures, rule.breaker_seconds)
        if change:
            self.log({'event': change, **self.describe(rule, event), 'failures_allowed': rule.breaker_failures,
                      'pause_seconds': rule.breaker_seconds})

    def resume(self, paused, author):
        """
        somebody ends a pause, see Runs.paused()
        """
        target = tuple(paused[key] for key in ('rule', 'monitor', 'host', 'service'))
        if self.runs.forget(target):
            self.log({'event': 'breaker_reset', 'rule': target[0], 'server': target[1], 'host': target[2],
                      'service': target[3], 'author': author})


_engine = None
_engine_lock = threading.Lock()


def find_incident(monitor, host, service):
    from Nagstamon.config import conf
    from Nagstamon.history import get_history
    return get_history(conf.configdir).find_incident(monitor, host, service)


def send_recheck(monitor, host, service):
    """
    the same way agents and the Telegram bot do it, with all of its checks
    """
    from Nagstamon.agent_api import append_action_log, conf_defaults, run_action
    from Nagstamon.config import conf
    from Nagstamon.servers import servers
    request = {'action': 'recheck', 'server': monitor, 'host': host, 'service': service}
    try:
        result = run_action(servers, request, conf_defaults(conf), source='automation', config_dir=conf.configdir)
    except Exception as error:
        append_action_log(conf.configdir, request, error=str(error), source='automation')
        raise
    append_action_log(conf.configdir, request, result=result, source='automation')
    return result['outcome']


def get_engine():
    """
    engine for the configured config folder, created on first use
    """
    global _engine
    with _engine_lock:
        if _engine is None:
            from Nagstamon.config import conf
            _engine = AutomationEngine(conf.configdir)
            _engine.find_incident, _engine.recheck = find_incident, send_recheck
        return _engine


def stop_engine(deadline):
    """
    let the engine of this Nagstamon end, if there is one
    """
    with _engine_lock:
        engine = _engine
    if engine is not None:
        engine.stop(deadline)
