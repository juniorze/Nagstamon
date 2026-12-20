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
B-156 names of operators from Microsoft Graph, instead of their logins

- optional, off by default; uses the app of the e-mail by Graph, which then also needs the application permission
  User.Read.All - refused, the login stays as it is
- login@domain is asked as user principal name, only the displayName
- only the name is cached, for a day, in graph_names.json; a failure is cached for an hour, so a refusal is not asked
  again with every action
- asked in the background: whoever needs a name gets the cached one or the login, never waits

No GUI imports here.
"""

import json
from pathlib import Path
import threading
import time
from urllib.parse import quote

import requests

from Nagstamon.health import write_file

NAMES_FILE = 'graph_names.json'
NAME_SECONDS = 86400
FAILURE_SECONDS = 3600


def get_json(url, headers, data=None):
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(url, headers=headers, timeout=20, allow_redirects=False)
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        return response.status_code, answer if isinstance(answer, dict) else {}


class GraphNames:
    def __init__(self, config_dir, get=None, clock=time.time):
        self.path = Path(config_dir) / NAMES_FILE
        self.get, self.clock = get, clock
        self.lock = threading.Lock()
        self.transport = None
        try:
            self.names = {login: entry for login, entry in json.loads(self.path.read_text(encoding='utf-8')).items()
                          if isinstance(entry, dict)}
        except (OSError, ValueError, AttributeError):
            self.names = {}

    def cached(self, login):
        with self.lock:
            entry = self.names.get(login)
            return entry.get('name') or login if entry else login

    def is_fresh(self, login):
        entry = self.names.get(login)
        return entry is not None and self.clock() - entry['time'] < (NAME_SECONDS if entry.get('name')
                                                                      else FAILURE_SECONDS)

    def name(self, conf, login):
        """
        asks Graph now if needed - from a thread, never from the GUI
        """
        with self.lock:
            if self.is_fresh(login):
                return self.names[login].get('name') or login
        name = ''
        try:
            name = self.ask(conf, login)
        except Exception:
            pass
        with self.lock:
            self.names[login] = {'name': name, 'time': self.clock()}
            try:
                write_file(self.path, self.names)
            except OSError:
                pass
        return name or login

    def ask(self, conf, login):
        from Nagstamon.mail import GraphMail
        if self.transport is None:
            self.transport = GraphMail(conf.mail_graph_tenant, conf.mail_graph_client, conf.mail_graph_secret, '',
                                       post=self.get)
        user = quote(f'{login}@{conf.graph_names_domain}', safe='')
        status, answer = (self.get or get_json)(f'https://graph.microsoft.com/v1.0/users/{user}?$select=displayName',
                                                {'Authorization': f'Bearer {self.transport.get_token()}'}, None)
        return str(answer.get('displayName', ''))[:100] if status == 200 else ''


names = {}
names_lock = threading.Lock()


def get_names(config_dir):
    with names_lock:
        if str(config_dir) not in names:
            names[str(config_dir)] = GraphNames(config_dir)
        return names[str(config_dir)]


def is_on(conf):
    options = ('graph_names_domain', 'mail_graph_tenant', 'mail_graph_client', 'mail_graph_secret')
    return getattr(conf, 'graph_names_enabled', False) is True and \
        all(str(getattr(conf, option, '') or '').strip() for option in options)


def operator_name(conf, login):
    """
    the name if it is known already, else the login - a missing one is asked in the background
    """
    if not is_on(conf):
        return login
    found = get_names(conf.configdir)
    with found.lock:
        fresh = found.is_fresh(login)
    if not fresh:
        threading.Thread(target=found.name, args=(conf, login), name='graph-names', daemon=True).start()
    return found.cached(login)
