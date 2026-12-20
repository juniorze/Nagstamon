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
Configuration items of the hosts, read from the CMDB of GLPI - only read, only what is needed, cached with its age

- the legacy REST API of GLPI: initSession with a user token, computers page by page, killSession at the end
- only GET requests; nothing is ever written to GLPI
- a failure keeps what was read before, marked as old after STALE_SECONDS; the monitoring never waits for it

No GUI imports here.
"""

import json
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

CACHE_FILE = 'cmdb_cache.json'
REFRESH_SECONDS = 3600
STALE_SECONDS = 24 * 3600
PAGE = 500
MAX_ITEMS = 50000
TIMEOUT = 20
FIELDS = ('name', 'serial', 'otherserial', 'locations_id', 'states_id', 'users_id_tech', 'groups_id_tech', 'comment',
          'date_mod')
MAX_TEXT = 200
SHOWN = (('serial', 'serial'), ('states_id', 'state'), ('locations_id', 'location'),
         ('groups_id_tech', 'technical group'), ('users_id_tech', 'technician'))


def send_request(method, url, headers):
    """
    the one way out to GLPI: no redirects, no proxy of the environment, certificates checked
    """
    with requests.Session() as session:
        session.trust_env = False
        response = session.request(method, url, headers=headers, timeout=TIMEOUT, allow_redirects=False)
        if response.status_code >= 400:
            raise OSError(f'GLPI answered HTTP {response.status_code}')
        return response.status_code, response.headers, response.json()


def read_glpi(url, app_token, user_token, send=send_request, page=PAGE):
    """
    {lower case name: fields} of all computers which the user token may see
    """
    base = url.rstrip('/')
    if urlsplit(base).scheme not in ('https', 'http'):
        raise ValueError('The address of GLPI has to start with https://')
    headers = {'Authorization': f'user_token {user_token}', 'Content-Type': 'application/json'}
    if app_token:
        headers['App-Token'] = app_token
    _, _, answer = send('GET', f'{base}/initSession/', headers)
    session = {key: value for key, value in headers.items() if key != 'Authorization'}
    session['Session-Token'] = answer['session_token']
    items = {}
    try:
        start = 0
        while start < MAX_ITEMS:
            _, answer_headers, rows = send('GET', f'{base}/Computer/?range={start}-{start + page - 1}'
                                                  f'&expand_dropdowns=true&is_deleted=0', session)
            for row in rows or []:
                name = str(row.get('name') or '').strip()
                if name:
                    items[name.lower()] = {field: str(row.get(field) or '')[:MAX_TEXT] for field in FIELDS}
            total = str(answer_headers.get('Content-Range', '')).rpartition('/')[2]
            start += page
            if not rows or not total.isdecimal() or start >= int(total):
                break
    finally:
        try:
            send('GET', f'{base}/killSession/', session)
        except Exception:
            pass
    return items


class Cache:
    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / CACHE_FILE
        self.clock = clock
        self.lock = threading.Lock()
        self.data = {'items': {}, 'read': None, 'tried': None, 'error': ''}
        try:
            self.data.update(json.loads(self.path.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            pass

    def is_due(self):
        return self.data['tried'] is None or self.clock() - self.data['tried'] >= REFRESH_SECONDS

    def store(self, items=None, error=''):
        with self.lock:
            self.data.update(tried=self.clock(), error=str(error)[:300])
            if items is not None:
                self.data.update(items=items, read=self.clock(), error='')
            try:
                self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding='utf-8')
            except OSError:
                pass

    def age(self):
        return None if self.data['read'] is None else self.clock() - self.data['read']

    def find(self, host):
        """
        (fields or None, old, error of the last reading)
        """
        age = self.age()
        return (self.data['items'].get(str(host).lower()), age is None or age >= STALE_SECONDS, self.data['error'])


def describe(item, stale, error, age=None):
    if item is None:
        return 'Not in the CMDB.' if not error else f'Not in the CMDB, the last reading failed: {error}'
    parts = [f'{name} {item[field]}' for field, name in SHOWN if item.get(field)]
    text = ', '.join(parts) or 'known, without details'
    if age is not None:
        text += f' (read {int(age // 3600)} h ago)'
    if stale:
        text = 'OLD DATA: ' + text
    if error:
        text += f'; the last reading failed: {error}'
    return text


caches = {}
reading = threading.Lock()


def get_cache(config_dir):
    if str(config_dir) not in caches:
        caches[str(config_dir)] = Cache(config_dir)
    return caches[str(config_dir)]


def refresh(conf):
    """
    called after a collection: reads in a thread of its own when due, so the monitor never waits for GLPI
    """
    if conf.cmdb_enabled is not True or not str(conf.cmdb_url).strip():
        return
    cache = get_cache(conf.configdir)
    if not cache.is_due() or not reading.acquire(blocking=False):
        return

    def run():
        from Nagstamon.integration_health import tracker
        try:
            tracker.attempt('CMDB (GLPI)', 'itsm')
            cache.store(read_glpi(conf.cmdb_url, conf.cmdb_app_token, conf.cmdb_user_token))
            tracker.success('CMDB (GLPI)', 'itsm')
        except Exception as error:
            cache.store(None, error)
            tracker.failure('CMDB (GLPI)', 'itsm', error)
        finally:
            reading.release()

    threading.Thread(target=run, name='cmdb', daemon=True).start()
