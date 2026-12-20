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
Demonstration without risk: a throwaway profile with synthetic monitors, see nagstamon_demo.py

- nothing leaves the computer: connections to other addresses, programs, scripts and the browser are refused
- the real profile is never read, the keyring is never used, and closing removes the throwaway profile
- every name is made up, hosts end with .example

No GUI imports here.
"""

import base64
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
import zlib
from pathlib import Path

# a demo folder carries this file, nothing else is ever removed
MARK = 'NAGSTAMON-DEMO'
MONITORS = (('Demo Nagios', 'Nagios'), ('Demo Zabbix', 'Zabbix'))
HOSTS = ('web-01.example', 'web-02.example', 'db-01.example', 'mail-01.example', 'erp-app.example',
         'erp-db.example', 'vpn-gw.example', 'files-01.example')
SERVICES = (('HTTP', 'HTTP/1.1 503 Service Unavailable'), ('Disk /var', 'Disk usage 93%'),
            ('CPU load', 'Load average 14.2'), ('Backup', 'Last backup 31 hours ago'),
            ('Certificate', 'Certificate expires in 6 days'), ('Replication', 'Replication lag 380 s'))
STATES = {'Nagios': ('CRITICAL', 'WARNING', 'UNKNOWN', 'DOWN'), 'Zabbix': ('HIGH', 'AVERAGE', 'WARNING', 'DISASTER')}
# the alerts change every few minutes, so the demonstration is alive
TURN_SECONDS = 300
SETTINGS = {'check_for_new_version': False, 'agent_api_enabled': False, 'telegram_enabled': False,
            'webhook_enabled': False, 'inbound_enabled': False, 'use_system_keyring': False,
            'status_files_enabled': False, 'incidents_enabled': True, 'history_enabled': True}
LOCAL = ('127.0.0.1', '::1', 'localhost')

ACTIVE = False
FOLDER = None


class Blocked(PermissionError):
    pass


def refuse(what):
    raise Blocked(f'Demonstration: {what} is not allowed')


def is_local(address):
    host = address[0] if isinstance(address, tuple) else address
    return str(host) in LOCAL or str(host).startswith('127.')


def guard():
    """
    refuse everything which could reach out or run something, for the rest of the process
    """
    connect, connect_ex, create_connection = socket.socket.connect, socket.socket.connect_ex, socket.create_connection

    def checked_connect(self, address):
        if not is_local(address):
            refuse(f'a connection to {address}')
        return connect(self, address)

    def checked_connect_ex(self, address):
        if not is_local(address):
            refuse(f'a connection to {address}')
        return connect_ex(self, address)

    def checked_create_connection(address, *args, **kwargs):
        if not is_local(address):
            refuse(f'a connection to {address}')
        return create_connection(address, *args, **kwargs)

    socket.socket.connect, socket.socket.connect_ex = checked_connect, checked_connect_ex
    socket.create_connection = checked_create_connection

    class NoProcess:
        def __init__(self, *args, **kwargs):
            refuse('starting a program')

    subprocess.Popen = NoProcess
    os.system = lambda *args, **kwargs: refuse('starting a program')
    if hasattr(os, 'startfile'):
        os.startfile = lambda *args, **kwargs: refuse('opening a file')
    webbrowser.open = webbrowser.open_new = webbrowser.open_new_tab = lambda *args, **kwargs: refuse('the browser')


def hide(text, count=5):
    """
    the same as Config.obfuscate(), which the profile expects for user names
    """
    data = text.encode()
    for _ in range(count):
        data = zlib.compress(base64.b64encode(data).decode()[::-1].encode())
    return base64.b64encode(data).decode()


EMPTY = hide('')


def make_profile(folder=None):
    folder = Path(folder or tempfile.mkdtemp(prefix='nagstamon-demo-'))
    (folder / 'servers').mkdir(parents=True, exist_ok=True)
    (folder / MARK).write_text('Throwaway demonstration profile, removed when the demonstration ends.\n',
                               encoding='utf-8')
    lines = ['[Nagstamon]'] + [f'{key} = {value}' for key, value in SETTINGS.items()]
    (folder / 'nagstamon.conf').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    for name, kind in MONITORS:
        text = '\n'.join((f'[server_{name}]', f'name = {name}', 'type = Demo', 'enabled = True',
                          f'monitor_url = https://{kind.lower()}.demo.invalid', 'save_password = False',
                          f'username = {EMPTY}', f'proxy_username = {EMPTY}', f'password = {EMPTY}',
                          f'proxy_password = {EMPTY}')) + '\n'
        (folder / 'servers' / f'server_{name.replace(" ", "%20")}.conf').write_text(text, encoding='utf-8')
    return folder


def remove_profile(folder):
    folder = Path(folder)
    if (folder / MARK).is_file():
        shutil.rmtree(folder, ignore_errors=True)


def activate(folder):
    """
    before anything else of Nagstamon is imported
    """
    global ACTIVE, FOLDER
    guard()
    ACTIVE, FOLDER = True, Path(folder)
    # without a hook PyQt ends the whole program when a click hits something refused
    sys.excepthook = tell_refused


def tell_refused(kind, error, trace):
    if isinstance(error, Blocked):
        print(error, flush=True)
    else:
        sys.__excepthook__(kind, error, trace)


def finish():
    if ACTIVE and FOLDER:
        remove_profile(FOLDER)


def make_alerts(monitor, moment=None):
    """
    (host, service, status, message) - the same for the same monitor and the same few minutes
    """
    moment = time.time() if moment is None else moment
    kind = dict(MONITORS).get(monitor, 'Nagios')
    chance = random.Random(f'{monitor}:{int(moment // TURN_SECONDS)}')
    alerts = []
    for host in chance.sample(HOSTS, 5):
        for service, message in chance.sample(SERVICES, chance.randint(1, 2)):
            alerts.append((host, service, chance.choice(STATES[kind][:3]), message))
    if kind == 'Nagios':
        alerts.append((chance.choice(HOSTS), '', 'DOWN', 'PING CRITICAL - Packet loss = 100%'))
    return sorted(set(alerts))
