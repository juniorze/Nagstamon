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
Nagstamon without a window: collects from the monitors and runs the services beside, see nagstamon_headless.py

- same configuration, filters and services as the desktop, and only one of both at a time for one config folder
- nobody can be asked here, so a monitor which needs another password is only reported
- every monitor has its own thread, requests of the API only read what was collected last

No GUI imports here: this module must stay importable without Qt.
"""

import sys
import threading
from datetime import datetime
from time import monotonic

from Nagstamon.config import AppInfo, conf, debug_queue
from Nagstamon.health import CHECK_SECONDS, Watchdog, write_heartbeat
from Nagstamon.log_sanitizer import print_exc, sanitize
from Nagstamon.servers import create_server, servers
from Nagstamon.shutdown import start_services, stop_services

# time for running commands and messages when it ends
STOP_SECONDS = 5


def tell(text):
    print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {sanitize(text)}'.replace('\n', ' '), flush=True)


class Collector:
    """
    asks one monitor again and again, as the worker of the window does
    """
    def __init__(self, server):
        self.server = server
        self.stopped = threading.Event()
        self.told = None
        self.thread = threading.Thread(target=self.run, name=f'collect-{server.name}', daemon=True)

    def run(self):
        self.server.init_config()
        while not self.stopped.is_set():
            try:
                if self.server.poll_due():
                    self.server.get_status(stopped=self.stopped.is_set)
                    self.server.schedule_poll()
                    self.tell_state()
            except Exception:
                # whatever happened, this monitor has to be asked again
                self.server.error(sys.exc_info())
                self.server.schedule_poll()
            self.server.thread_counter += 1
            self.stopped.wait(1)

    def tell_state(self):
        """
        only if it changed
        """
        if self.stopped.is_set():
            return
        state = self.server.source_state
        if state != self.told:
            self.told = state
            reason = '' if state == 'OK' else str(self.server.login_problem or self.server.status_description)
            tell(f'{self.server.name}: {state}' + (f', {reason}' if reason else ''))


class Headless:
    def __init__(self):
        self.watchdog = Watchdog()
        self.collectors = {}

    def start(self):
        for name, server in list(servers.items()):
            if server.enabled:
                self.collect(name, server)
        start_services('headless')

    def collect(self, name, server):
        self.collectors[name] = Collector(server)
        self.collectors[name].thread.start()

    def check(self):
        """
        same as watchdog_tick() of the window
        """
        try:
            if conf.watchdog_enabled:
                for name, action in self.watchdog.check(servers):
                    if action == 'restart':
                        self.restart(name)
                        tell(f'{name}: collection had no progress and was restarted')
                    else:
                        tell(f'{name}: no progress, restart limit reached')
            if conf.heartbeat_file:
                write_heartbeat(conf.configdir, servers, self.watchdog, AppInfo.VERSION)
        except Exception:
            print_exc()

    def restart(self, name):
        """
        the stuck one is left behind and ends on its own
        """
        self.collectors[name].stopped.set()
        servers[name].enabled = False
        servers[name] = create_server(conf.servers[name])
        self.collect(name, servers[name])

    def run(self, stopped):
        """
        until stopped, a threading.Event, is set
        """
        checked = monotonic() - CHECK_SECONDS
        while not stopped.is_set():
            if monotonic() - checked >= CHECK_SECONDS:
                checked = monotonic()
                self.check()
            self.write_debug()
            stopped.wait(1)

    @staticmethod
    def write_debug():
        lines = []
        while debug_queue:
            lines.append(debug_queue.pop(0))
        if conf.debug_mode and lines:
            print('\n'.join(lines), flush=True)
            if conf.debug_to_file:
                try:
                    with open(conf.debug_file, 'a', encoding='utf-8') as file:
                        file.write('\n'.join(lines) + '\n')
                except OSError:
                    print_exc()

    def stop(self):
        deadline = monotonic() + STOP_SECONDS
        for collector in self.collectors.values():
            collector.stopped.set()
        stop_services(deadline)
        for collector in self.collectors.values():
            collector.thread.join(max(deadline - monotonic(), 0))
        self.write_debug()


def main():
    """
    exit code of the process
    """
    import signal
    if conf.unconfigured:
        tell(f'There is no configuration in {conf.configdir}. Set it up with the window of Nagstamon first.')
        return 2
    if not any(server.enabled for server in servers.values()):
        tell('No monitor is switched on in this configuration.')
        return 2
    stopped = threading.Event()
    for name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stopped.set())
    headless = Headless()
    headless.start()
    tell(f'Nagstamon {AppInfo.VERSION} without a window, {len(headless.collectors)} monitors, '
         f'local API {"on" if conf.agent_api_enabled else "off, see Settings, Integrations"}. Ctrl+C ends it.')
    headless.run(stopped)
    tell('Closing...')
    headless.stop()
    return 0
