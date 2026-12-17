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
Alerts and events which other programs send to this Nagstamon by HTTP POST, see docs/fork-user-guide.md

- listens on 127.0.0.1 only and is switched off by default, no port is ever opened to the network
- every message is signed like those of webhook.py, has to be recent and is taken only once
- /v1/alerts brings alerts of a source, which is a monitor of the type External with its own secret, so no source can
  touch the alerts of another one. What is older than what is already known changes nothing.
- /v1/deploys brings new versions of services, see deploys.py
- /v1/refresh only asks for an earlier collection of a monitor, which goes on to be asked regularly anyway
- nothing here acknowledges, closes or executes anything

No GUI imports here: this module must stay importable without Qt.
"""

from copy import deepcopy
from datetime import datetime
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlsplit

from Nagstamon.agent_api import RateLimiter
from Nagstamon.deploys import get_deploys, KEEP_SECONDS
from Nagstamon.health import write_file
from Nagstamon.helpers import STATES
from Nagstamon.log_sanitizer import print_exc, sanitize

ALERTS_FILE = 'inbound_alerts.json'
SCHEMA = 1
SERVER_TYPE = 'External'
DEFAULT_PORT, MIN_PORT, MAX_PORT = 8642, 1024, 65535
MIN_SECRET = 16
# seconds the clocks may differ, nothing is repeated after it
TOLERANCE = 300
MAX_BODY, MAX_ALERTS, MAX_KNOWN = 256 * 1024, 500, 2000
MAX_TEXT, MAX_MESSAGE = 300, 4000
# messages per minute of one source, and of all which could not be verified
MAX_MESSAGES, MAX_REFUSED = 120, 60
# an alert which is over is remembered, so a late message does not bring it back
REMEMBER = 24 * 3600
# seconds between two collections of a monitor because of events
MIN_GAP = 15
# an event of the last seconds means that the source is connected
LIVE_SECONDS = 300
OVER = ('OK', 'UP')
HOST_STATES = ('DOWN', 'UNREACHABLE', 'UNKNOWN', 'UP')
SERVICE_STATES = tuple(state for state in STATES if state not in ('DOWN', 'UNREACHABLE', 'UP')) + ('OK',)
MESSAGE_FIELDS = {'schema', 'id', 'source', 'time', 'full', 'next_within', 'alerts'}
DEPLOY_FIELDS = {'schema', 'id', 'source', 'service', 'version', 'environment', 'time', 'url'}
ALERT_FIELDS = {'id', 'host', 'service', 'status', 'message', 'time', 'started', 'acknowledged', 'tags', 'url'}


class Refused(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


# --- contract

def get_text(entry, key, where, needed=False, limit=MAX_TEXT):
    value = entry.get(key, '')
    if not isinstance(value, str) or len(value) > limit:
        raise Refused(400, f'{where}: "{key}" has to be a text of up to {limit} characters')
    # line breaks and the like could pretend something else in a table
    value = ' '.join(''.join(char if char.isprintable() else ' ' for char in value).split())
    if needed and not value:
        raise Refused(400, f'{where}: "{key}" is missing')
    return value


def get_time(entry, key, where, default, now):
    value = entry.get(key)
    if value is None:
        return default
    try:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            raise ValueError
        seconds = moment.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        raise Refused(400, f'{where}: "{key}" has to look like 2026-12-31T08:00:00+00:00') from None
    if seconds > now + TOLERANCE:
        # it would keep every later message from being taken
        raise Refused(400, f'{where}: "{key}" is in the future')
    return max(seconds, 0)


def get_flag(entry, key, where):
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise Refused(400, f'{where}: "{key}" has to be true or false')
    return value


def refuse_unknown(entry, known, where):
    unknown = sorted(map(str, set(entry) - known))
    if unknown:
        raise Refused(400, f'{where}: unknown fields: {", ".join(unknown)}')


def read_message(body, fields):
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise Refused(400, 'the message is no JSON') from None
    if not isinstance(data, dict):
        raise Refused(400, 'the message has to be an object')
    if data.get('schema') != SCHEMA or isinstance(data.get('schema'), bool):
        raise Refused(400, f'"schema" has to be {SCHEMA}')
    refuse_unknown(data, fields, 'message')
    return data


def get_url(entry, where):
    url = get_text(entry, 'url', where)
    if url and not url.lower().startswith(('http://', 'https://')):
        raise Refused(400, f'{where}: "url" has to begin with https:// or http://')
    return url


def check_alert(entry, where, moment, now):
    if not isinstance(entry, dict):
        raise Refused(400, f'{where} has to be an object')
    refuse_unknown(entry, ALERT_FIELDS, where)
    alert = {'id': get_text(entry, 'id', where, True), 'host': get_text(entry, 'host', where, True),
             'service': get_text(entry, 'service', where), 'status': entry.get('status'),
             'message': get_text(entry, 'message', where, limit=MAX_MESSAGE),
             'time': get_time(entry, 'time', where, moment, now),
             'acknowledged': get_flag(entry, 'acknowledged', where), 'url': get_url(entry, where)}
    known = SERVICE_STATES if alert['service'] else HOST_STATES
    if alert['status'] not in known:
        raise Refused(400, f'{where}: "status" has to be one of {", ".join(known)}')
    alert['started'] = get_time(entry, 'started', where, None, now)
    tags = entry.get('tags', [])
    if not isinstance(tags, list) or len(tags) > 50 or not all(isinstance(tag, str) for tag in tags):
        raise Refused(400, f'{where}: "tags" has to be a list of texts')
    alert['tags'] = [get_text({'tag': tag}, 'tag', where) for tag in tags]
    return alert


def check_deploy(body, now):
    data = read_message(body, DEPLOY_FIELDS)
    deploy = {key: get_text(data, key, 'message', True) for key in ('id', 'source', 'service', 'version')}
    deploy.update(environment=get_text(data, 'environment', 'message') or 'production', url=get_url(data, 'message'),
                  time=get_time(data, 'time', 'message', now, now), digest=hashlib.sha256(body).hexdigest())
    if deploy['time'] < now - KEEP_SECONDS:
        raise Refused(400, 'message: "time" is too long ago')
    return deploy


def check_message(body, now):
    data = read_message(body, MESSAGE_FIELDS)
    message = {'id': get_text(data, 'id', 'message', True), 'source': get_text(data, 'source', 'message', True),
               'time': get_time(data, 'time', 'message', now, now), 'full': get_flag(data, 'full', 'message')}
    within = data.get('next_within')
    if within is not None and (type(within) is not int or not 60 <= within <= 86400):
        raise Refused(400, 'message: "next_within" has to be 60 to 86400 seconds')
    message['next_within'] = within
    alerts = data.get('alerts', [])
    if not isinstance(alerts, list) or len(alerts) > MAX_ALERTS:
        raise Refused(400, f'message: "alerts" has to be a list of up to {MAX_ALERTS} alerts')
    if message['full'] and 'alerts' not in data:
        raise Refused(400, 'message: "alerts" is missing, "full" would end all of them')
    message['alerts'] = [check_alert(alert, f'alert {number}', message['time'], now)
                         for number, alert in enumerate(alerts, 1)]
    if len({alert['id'] for alert in message['alerts']}) < len(alerts):
        raise Refused(400, 'message: every alert needs another "id"')
    return message


# --- what the sources told

class Store:
    """
    every source for its own: {'alerts': {id: alert}, 'messages': {id: [time, digest]}, 'received', 'next_within'}
    a message is stored before it is confirmed, so nothing is lost if Nagstamon ends
    """

    def __init__(self, config_dir, clock=time.time):
        self.path = Path(config_dir) / ALERTS_FILE
        self.clock = clock
        self.lock = threading.RLock()
        self.sources = self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data['schema'] != SCHEMA:
                raise ValueError('unknown schema')
            return {name: {'alerts': dict(source['alerts']), 'messages': dict(source['messages']),
                           'received': float(source['received']), 'next_within': source['next_within']}
                    for name, source in data['sources'].items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # kept for somebody who wants to have a look, the sources are shown as unknown until they tell something
            print_exc(file=sys.stdout)
            try:
                os.replace(self.path, self.path.with_suffix('.broken'))
            except OSError:
                pass
            return {}

    def take(self, body, source):
        """
        returns how many alerts changed, None if the same message was already taken
        """
        now = self.clock()
        message = check_message(body, now)
        if message['source'] != source:
            raise Refused(403, 'this source is signed with the secret of another one')
        with self.lock:
            known = deepcopy(self.sources.get(source, {'alerts': {}, 'messages': {}}))
            digest = hashlib.sha256(body).hexdigest()
            if message['id'] in known['messages']:
                if known['messages'][message['id']][1] != digest:
                    raise Refused(409, 'another message with this "id" was already taken')
                return None
            alerts, changed = known['alerts'], 0
            for alert in message['alerts']:
                changed += self.put(alerts, alert)
            if message['full']:
                # everything which is not told anymore is over, unless something newer is known about it
                told = {alert['id'] for alert in message['alerts']}
                for identifier, alert in alerts.items():
                    if identifier not in told and alert['status'] not in OVER and alert['time'] <= message['time']:
                        alert.update(status='OK' if alert['service'] else 'UP', time=message['time'])
                        changed += 1
            known['alerts'] = {identifier: alert for identifier, alert in alerts.items()
                               if alert['status'] not in OVER or alert['time'] > now - REMEMBER}
            if sum(alert['status'] not in OVER for alert in known['alerts'].values()) > MAX_KNOWN:
                raise Refused(413, f'a source may have up to {MAX_KNOWN} open alerts')
            # the signature of an older one is not valid anymore
            known['messages'] = {identifier: entry for identifier, entry in known['messages'].items()
                                 if entry[0] > now - 3 * TOLERANCE}
            known['messages'][message['id']] = [now, digest]
            known.update(received=now, next_within=message['next_within'])
            sources = {**self.sources, source: known}
            self.write(sources)
            self.sources = sources
            return changed

    @staticmethod
    def put(alerts, alert):
        """
        returns if something is different now
        """
        before = alerts.get(alert['id'])
        if before and alert['time'] < before['time']:
            return False
        if before is None and alert['status'] in OVER:
            # something older about it may still be on its way
            alerts[alert['id']] = alert
            return False
        if alert['started'] is None:
            alert['started'] = before['started'] if before and before['status'] not in OVER else alert['time']
        alerts[alert['id']] = alert
        return before is None or {**before, 'time': 0} != {**alert, 'time': 0}

    def write(self, sources):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_file(self.path, {'schema': SCHEMA, 'sources': sources})

    def keep(self, names):
        """
        forget sources which are not configured anymore
        """
        with self.lock:
            sources = {name: source for name, source in self.sources.items() if name in names}
            if len(sources) < len(self.sources):
                self.write(sources)
                self.sources = sources

    def get(self, source):
        """
        open alerts, seconds the source is silent and the ones after which it should have told something
        """
        with self.lock:
            known = self.sources.get(source)
            if known is None:
                return None, 0, None
            return [dict(alert) for alert in known['alerts'].values() if alert['status'] not in OVER], \
                max(0, self.clock() - known['received']), known['next_within']


# --- earlier collections

class Refresher:
    """
    many events at once are one collection, and a monitor which fails is not asked more often because of them
    """

    def __init__(self, gap=MIN_GAP, clock=time.monotonic, timer=threading.Timer):
        self.gap, self.clock, self.timer = gap, clock, timer
        self.lock = threading.Lock()
        self.last, self.waiting = {}, {}
        # when a monitor or source was heard of
        self.heard = {}

    def ask(self, server, gap=None):
        """
        returns if an earlier collection was planned by this event
        """
        with self.lock:
            now = self.clock()
            self.heard[server.name] = now
            if server.name in self.waiting:
                return False
            # sources do not cost anything, and what they tell may be what ends the failure
            if gap is None and (server.failed_polls > 1 or server.get_retry_after()):
                return False
            gap = self.gap if gap is None else gap
            wait = self.last.get(server.name, now - gap) + gap - now
            if wait <= 0:
                self.last[server.name] = now
                server.request_poll()
                return True
            timer = self.timer(wait, self.run, (server,))
            timer.daemon = True
            self.waiting[server.name] = timer
            timer.start()
            return True

    def run(self, server):
        with self.lock:
            if self.waiting.pop(server.name, None) is None:
                return
            self.last[server.name] = self.clock()
        server.request_poll()

    def is_live(self, name):
        heard = self.heard.get(name)
        return heard is not None and self.clock() - heard < LIVE_SECONDS

    def stop(self):
        with self.lock:
            for timer in self.waiting.values():
                timer.cancel()
            self.waiting, self.heard = {}, {}


# --- listener

class Inbound:
    def __init__(self, store, servers, get_secret, clock=time.time, refresher=None, deploys=None):
        """
        get_secret() is the secret for events, the ones for alerts are the passwords of the sources
        """
        self.store, self.servers, self.get_secret, self.clock = store, servers, get_secret, clock
        self.refresher = refresher or Refresher()
        self.deploys = deploys or get_deploys(store.path.parent)
        self.messages, self.refused = RateLimiter(MAX_MESSAGES, 60), RateLimiter(MAX_REFUSED, 60)
        self.httpd = None

    @property
    def port(self):
        return self.httpd.server_address[1] if self.httpd else None

    def verify(self, headers, body, secrets):
        """
        name belonging to the secret the message was signed with
        """
        timestamp = headers.get('X-Nagstamon-Timestamp', '')
        signature = headers.get('X-Nagstamon-Signature', '')
        found = None
        for name, secret in secrets:
            if len(secret) < MIN_SECRET:
                continue
            right = hmac.new(secret.encode('utf-8'), timestamp.encode('utf-8', 'replace') + b'.' + body, hashlib.sha256)
            if hmac.compare_digest(f'sha256={right.hexdigest()}'.encode(), signature.encode('utf-8', 'replace')):
                found = name
        if found is None:
            if not self.refused.allow():
                raise Refused(429, 'too many messages, try again later')
            raise Refused(401, 'the signature is not valid')
        if not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) > 12 or \
                abs(self.clock() - int(timestamp)) > TOLERANCE:
            raise Refused(401, 'the timestamp is too old or too new')
        if not self.messages.allow(found):
            raise Refused(429, 'too many messages, try again later')
        return found

    def handle(self, path, headers, body):
        """
        code and answer
        """
        if path == '/v1/alerts':
            sources = [(name, str(server.password or '')) for name, server in list(self.servers.items())
                       if getattr(server, 'TYPE', '') == SERVER_TYPE and server.enabled]
            # two sources with the same secret could not be told from each other
            secrets = [secret for _, secret in sources]
            source = self.verify(headers, body, [entry for entry in sources if secrets.count(entry[1]) == 1])
            changed = self.store.take(body, source)
            server = self.servers.get(source)
            if server is not None:
                # it is only read from the own file
                self.refresher.ask(server, 1)
            return 200, {'ok': True, 'repeated': changed is None, 'changed': changed or 0}
        if path == '/v1/deploys':
            self.verify(headers, body, [('/events', str(self.get_secret() or ''))])
            added = self.deploys.add(check_deploy(body, self.clock()))
            if added is None:
                raise Refused(409, 'another deploy with this "id" was already taken')
            return 200, {'ok': True, 'repeated': not added}
        if path == '/v1/refresh':
            self.verify(headers, body, [('/events', str(self.get_secret() or ''))])
            data = read_message(body, {'schema', 'monitor'})
            server = self.servers.get(get_text(data, 'monitor', 'message', True))
            if server is None or not server.enabled:
                raise Refused(404, 'this monitor is unknown or switched off')
            return 202, {'ok': True, 'planned': self.refresher.ask(server)}
        raise Refused(404, 'not found')

    def start(self, port):
        inbound = self

        class Handler(BaseHTTPRequestHandler):
            # seconds, for clients which do not send what they announce
            timeout = 10

            def log_message(self, *args):
                pass

            def reply(self, code, payload):
                body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                if code == 429:
                    self.send_header('Retry-After', '60')
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                try:
                    length = self.headers.get('Content-Length', '')
                    if not length.isdecimal():
                        raise Refused(411, 'Content-Length is missing')
                    body = self.rfile.read(min(int(length), MAX_BODY))
                    if int(length) > MAX_BODY:
                        # throw away some more, so a client slightly above the limit gets the answer
                        self.rfile.read(min(int(length) - MAX_BODY, MAX_BODY))
                        raise Refused(413, f'the message is larger than {MAX_BODY} bytes')
                    if len(body) < int(length):
                        raise Refused(400, 'the message is not complete')
                    # browsers send an Origin, and a website pointing to 127.0.0.1 is revealed by its Host
                    if 'Origin' in self.headers or \
                            self.headers.get('Host') not in (f'127.0.0.1:{inbound.port}', f'localhost:{inbound.port}'):
                        raise Refused(403, 'only local programs may use this')
                    if self.headers.get_content_type() != 'application/json':
                        raise Refused(415, 'Content-Type must be application/json')
                    self.reply(*inbound.handle(urlsplit(self.path).path, self.headers, body))
                except Refused as error:
                    self.reply(error.code, {'error': sanitize(str(error))})
                except (ConnectionError, TimeoutError):
                    self.close_connection = True
                except Exception:
                    # not stored, so the source has to send it again
                    print_exc(file=sys.stdout)
                    self.reply(500, {'error': 'the message could not be stored, try again later'})

        class Listener(ThreadingHTTPServer):
            daemon_threads = True
            # on Windows another program could take over the port otherwise
            allow_reuse_address = os.name != 'nt'

        self.httpd = Listener(('127.0.0.1', port), Handler)
        threading.Thread(target=self.httpd.serve_forever, name='inbound', daemon=True).start()
        return self

    def stop(self):
        self.refresher.stop()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


# --- the one of this Nagstamon

current = None
problem = ''
_stores = {}
_lock = threading.Lock()


def get_store(config_dir):
    with _lock:
        key = str(config_dir)
        if key not in _stores:
            _stores[key] = Store(config_dir)
        return _stores[key]


def get_port(value):
    return value if type(value) is int and MIN_PORT <= value <= MAX_PORT else DEFAULT_PORT


def apply_inbound():
    """
    start, restart or stop it like the settings tell - a problem is told there and never stops Nagstamon
    """
    global current, problem
    from Nagstamon.config import conf
    from Nagstamon.servers import servers
    wanted = get_port(conf.inbound_port) if conf.inbound_enabled is True else None
    if current is not None and current.port == wanted:
        return
    stop_inbound()
    problem = ''
    if wanted is None:
        return
    try:
        store = get_store(conf.configdir)
        store.keep([name for name, server in conf.servers.items() if server.type == SERVER_TYPE])
        current = Inbound(store, servers, lambda: conf.inbound_secret).start(wanted)
    except OSError as error:
        problem = f'Port {wanted} can not be used: {error.strerror or type(error).__name__}'


def stop_inbound():
    global current
    if current is not None:
        current.stop()
        current = None


def is_live(name):
    return current is not None and current.refresher.is_live(name)
