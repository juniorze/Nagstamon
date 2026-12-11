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
"""

import json
import logging
import logging.handlers
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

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

# states which mean 'no problem' - a change back to them is a recovery
OK_STATES = ('OK', 'UP')
# used when a rule does not define 'status': only problems trigger, recoveries do not
DEFAULT_STATUS_PATTERN = r'^(?!OK$|UP$).+'

# characters cmd.exe interprets even inside arguments of a batch file call
CMD_UNSAFE = re.compile(r'[&|<>^%!"\r\n]')

CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

VARIABLES = ('SERVER', 'HOST', 'SERVICE', 'STATUS', 'PREVIOUS-STATUS', 'STATUS-INFO',
             'DURATION', 'ATTEMPT', 'RULE')


class Rule:
    """
    one validated automation rule
    """

    def __init__(self, data, defaults):
        if not isinstance(data, dict):
            raise ValueError('rule must be a mapping')
        self.name = str(data.get('name') or 'unnamed')
        self.enabled = bool(data.get('enabled', True))
        flags = re.IGNORECASE if data.get('ignore_case', True) else 0
        self.patterns = {}
        for field in ('server', 'host', 'service', 'status_info'):
            pattern = data.get(field)
            self.patterns[field] = re.compile(str(pattern), flags) if pattern not in (None, '') else None
        self.patterns['status'] = re.compile(str(data.get('status') or DEFAULT_STATUS_PATTERN), flags)
        self.trigger = str(data.get('trigger', 'transition')).lower()
        if self.trigger not in ('transition', 'always'):
            raise ValueError(f"trigger must be 'transition' or 'always', not {self.trigger!r}")
        self.cooldown = float(data.get('cooldown_seconds', defaults.get('cooldown_seconds', 300)))
        self.timeout = float(data.get('timeout_seconds', defaults.get('timeout_seconds', 120)))
        self.respect_filters = bool(data.get('respect_filters', defaults.get('respect_filters', True)))
        self.fire_on_startup = bool(data.get('fire_on_startup', defaults.get('fire_on_startup', False)))
        self.script = str(data.get('script') or '')
        if not self.script:
            raise ValueError('script is missing')
        args = data.get('args', [])
        if isinstance(args, str):
            args = [args]
        self.args = [str(a) for a in args]
        interpreter = data.get('interpreter')
        if isinstance(interpreter, str):
            interpreter = [interpreter]
        self.interpreter = [str(i) for i in interpreter] if interpreter else None
        self.cwd = data.get('cwd')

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
    """
    for variable in VARIABLES:
        value = str(event.get(variable.lower().replace('-', '_'), ''))
        if batch:
            value = CMD_UNSAFE.sub('_', value)
        text = text.replace(f'${variable}$', value)
    return text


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
        return ['cmd.exe', '/d', '/c', script] + args
    return [script] + args


def build_environment(event):
    """
    copy of the current environment plus the alert context - never credentials
    """
    environment = dict(os.environ)
    for variable in VARIABLES:
        environment['NAGSTAMON_' + variable.replace('-', '_')] = str(event.get(variable.lower().replace('-', '_'), ''))
    return environment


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
        self.queue = queue.Queue()
        self.workers = []
        self.logger = None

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
        except Exception as error:
            self.enabled = False
            self.rules = []
            self.log({'event': 'config_error', 'file': str(path), 'error': str(error)})
            return
        defaults = {key: data[key] for key in ('cooldown_seconds', 'timeout_seconds',
                                               'respect_filters', 'fire_on_startup') if key in data}
        self.max_workers = max(1, min(16, int(data.get('max_workers', 4))))
        rules = []
        for index, rule_data in enumerate(data.get('rules') or []):
            try:
                rule = Rule(rule_data, defaults)
                if rule.enabled:
                    rules.append(rule)
            except Exception as error:
                self.log({'event': 'config_error', 'file': str(path), 'rule_index': index, 'error': str(error)})
        self.rules = rules
        self.enabled = bool(data.get('enabled', True)) and bool(rules)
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
        self.logger.info(json.dumps(record, ensure_ascii=False))

    def close(self):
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

    def process(self, server_name, hosts):
        """
        called after every successful poll of a server with its current hosts
        """
        with self.lock:
            self.reload_if_changed()
            current = self.snapshot(hosts)
            first_run = server_name not in self.states
            previous = self.states.get(server_name, {})
            self.states[server_name] = {key: item['status'] for key, item in current.items()}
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
                    if first_run and not rule.fire_on_startup:
                        continue
                    if rule.trigger == 'transition' and not event['changed'] and not first_run:
                        continue
                    if not rule.matches(event):
                        continue
                    key = (rule.name, server_name, event['host'], event['service'])
                    last = self.last_run.get(key)
                    if last is not None and now - last < rule.cooldown:
                        continue
                    self.last_run[key] = now
                    self.submit(rule, dict(event, rule=rule.name))

    # --- execution -------------------------------------------------------------------------

    def submit(self, rule, event):
        if self.synchronous:
            self.execute(rule, event)
            return
        self.queue.put((rule, event))
        while len(self.workers) < self.max_workers:
            worker = threading.Thread(target=self.work, name='nagstamon-automation', daemon=True)
            worker.start()
            self.workers.append(worker)

    def work(self):
        while True:
            rule, event = self.queue.get()
            try:
                self.execute(rule, event)
            finally:
                self.queue.task_done()

    def execute(self, rule, event):
        record = {'event': 'execution', 'rule': rule.name, 'server': event['server'], 'host': event['host'],
                  'service': event['service'], 'status': event['status'],
                  'previous_status': event['previous_status'], 'status_info': event['status_info'],
                  'script': rule.script, 'exit_code': None, 'duration_ms': None, 'stdout': '', 'stderr': '',
                  'error': ''}
        started = time.monotonic()
        try:
            command = build_command(rule, event)
            record['command'] = command
            cwd = rule.cwd or (str(Path(os.path.expandvars(rule.script)).parent) or None)
            process = subprocess.Popen(command,
                                       stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE,
                                       env=build_environment(event),
                                       cwd=cwd if cwd and Path(cwd).is_dir() else None,
                                       creationflags=CREATE_NO_WINDOW)
            try:
                stdout, stderr = process.communicate(timeout=rule.timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                record['error'] = f'timeout after {rule.timeout:g}s, process killed'
            record['exit_code'] = process.returncode
            record['stdout'] = truncate(decode_output(stdout).strip())
            record['stderr'] = truncate(decode_output(stderr).strip())
        except Exception as error:
            record['error'] = f'{type(error).__name__}: {error}'
        record['duration_ms'] = int((time.monotonic() - started) * 1000)
        self.log(record)
        return record


_engine = None
_engine_lock = threading.Lock()


def get_engine():
    """
    engine for the configured config folder, created on first use
    """
    global _engine
    with _engine_lock:
        if _engine is None:
            from Nagstamon.config import conf
            _engine = AutomationEngine(conf.configdir)
        return _engine
