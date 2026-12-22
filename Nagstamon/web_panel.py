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
DashManage: Nagstamon as a page in the browser of this computer

- listens on 127.0.0.1 only, on a random free port, and not before the menu was used for the first time
- the menu opens a link with a key which works once and for a minute; the page changes it for a session cookie, which
  no script can read (HttpOnly) and which is not sent for other websites (SameSite)
- the page has to send a header of its own too, which no other website is allowed to send
- Host, Origin and Sec-Fetch-Site are checked, so websites which point to 127.0.0.1 do not get in
- what the page may do is a fixed list, see web_pages.py; every command has an id which works only once
- passwords, keys and tokens are never sent to the page, it may only replace or remove them
- commands and programs which this computer starts are only changed in the windows
- what changed is told by a stream too (web_events.py), with the same checks as everything else; it ends with the session
- not the API of the agents (agent_api.py), which refuses browsers on purpose and has other tokens

No GUI imports here, qui/web_panel.py connects this with the window.
"""

from collections import OrderedDict
import hashlib
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs, urlparse

from Nagstamon.agent_api import RateLimiter, REQUEST_ID
from Nagstamon.alert_marks import STAGE_NAMES
from Nagstamon.log_sanitizer import print_exc
from Nagstamon.shift_panel import FILTERS, get_rank
from Nagstamon import web_events

FOLDER = Path(__file__).resolve().parent / 'resources' / 'web'
FILES = {'/': ('index.html', 'text/html'), '/app.css': ('app.css', 'text/css'), **{f'/{name}': (name, 'text/javascript') for name in
                                                               ('app.js', 'actions.js', 'forms.js', 'pages.js')},
         # the new look, built from the folder web/
         '/next/': ('next/index.html', 'text/html'), '/next/app.js': ('next/app.js', 'text/javascript'),
         '/next/app.css': ('next/app.css', 'text/css'), '/next/licenses.txt': ('next/licenses.txt', 'text/plain')}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; " \
         "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
KEY_SECONDS = 60
MAX_KEYS, MAX_SESSIONS = 5, 20
# per minute
MAX_SIGN_INS, MAX_READS, MAX_WRITES = 20, 300, 240
MAX_BODY, MAX_IDS = 262144, 10000
DAY = 86400
PERIODS = (DAY, 7 * DAY, 28 * DAY, 84 * DAY)
MAX_RANKING = 20
OWN_HEADER = 'X-DashManage'


def make_status(alerts, monitors, me, hidden=0, defaults=None, entries=()):
    """
    alerts are pairs of an Entry of the shift panel and a dictionary with more texts, told in the order of the queue
    """
    listed = []
    for entry, more in sorted(alerts, key=lambda pair: get_rank(pair[0])):
        listed.append({**more, **entry._asdict(),
                       'remaining': None if entry.remaining == float('inf') else entry.remaining,
                       'filters': [name for name, test in FILTERS.items() if test(entry, me)],
                       'tickets': list(entry.tickets)})
    return {'generated': int(time.time()), 'user': me, 'monitors': monitors, 'alerts': listed, 'hidden': hidden,
            'defaults': defaults or {}, 'entries': list(entries),
            'stages': [list(item) for item in STAGE_NAMES.items()]}


def prepare_overview(overview):
    """
    make_overview() of dashboard.py without what JSON does not know
    """
    pictures = {'heatmaps': {}, 'trends': {}}
    for name, found in pictures.items():
        for (metric, zone), picture in overview[name].items():
            found.setdefault(metric, {})[zone] = picture
    tables = {name: {'headers': list(overview[name]['headers']),
                     'rows': [list(row) for row in overview[name]['rows'][:MAX_RANKING]]}
              for name in ('response', 'ranking')}
    return {**overview, **pictures, **tables}


def digest(secret):
    # looking up a digest tells nothing by the time it takes
    return hashlib.sha256(secret.encode('utf-8', 'replace')).digest()


class WebPanel:
    """
    all of the functions are called by the threads of the server:
    get_status(), get_overview(monitor, period), get_page(path, query) and write(path, request)
    """
    def __init__(self, get_status, get_overview, get_page=lambda path, query: None, write=lambda path, request: None,
                 clock=time.monotonic):
        self.get_status, self.get_overview, self.clock = get_status, get_overview, clock
        self.get_page, self.write = get_page, write
        self.log, self.stopped = web_events.StatusLog(get_status, clock), threading.Event()
        # of requests which were accepted already
        self.ids = OrderedDict()
        self.httpd = None
        self.lock = threading.Lock()
        # digest -> when it was made, the oldest first
        self.keys, self.sessions = OrderedDict(), OrderedDict()
        self.sign_ins = RateLimiter(MAX_SIGN_INS, 60)
        self.reads = RateLimiter(MAX_READS, 60)
        self.writes = RateLimiter(MAX_WRITES, 60)

    @property
    def port(self):
        return self.httpd.server_address[1] if self.httpd else None

    @property
    def cookie(self):
        # cookies do not know ports, so two Nagstamon must not take the session of each other
        return f'dashmanage_{self.port}'

    def remember(self, secrets_, limit):
        secret = secrets.token_urlsafe(32)
        with self.lock:
            secrets_[digest(secret)] = self.clock()
            while len(secrets_) > limit:
                secrets_.popitem(last=False)
        return secret

    def make_link(self):
        # browsers do not send what is behind the #
        return f'http://127.0.0.1:{self.port}/next/#key={self.remember(self.keys, MAX_KEYS)}'

    def sign_in(self, key):
        """
        token of a new session or None
        """
        with self.lock:
            made = self.keys.pop(digest(key), None)
        if made is None or self.clock() - made > KEY_SECONDS:
            return None
        return self.remember(self.sessions, MAX_SESSIONS)

    def is_session(self, token):
        with self.lock:
            return digest(token) in self.sessions

    def is_new(self, identifier):
        with self.lock:
            if identifier in self.ids:
                return False
            self.ids[identifier] = True
            while len(self.ids) > MAX_IDS:
                self.ids.popitem(last=False)
            return True

    def read(self, path, query):
        """
        None if there is nothing like that, ValueError if the question is wrong
        """
        if path == '/api/status':
            return self.get_status()
        if path == '/api/overview':
            period = query.get('period', str(PERIODS[1]))
            if period not in map(str, PERIODS):
                raise ValueError('unknown period')
            return self.get_overview(query.get('monitor', ''), int(period))
        return self.get_page(path, query)

    def start(self):
        panel = self

        class Handler(BaseHTTPRequestHandler):
            # seconds, for clients which do not send what they announce
            timeout = 30

            def log_message(self, *args):
                pass

            def reply(self, code, body, kind='application/json', cookie=None):
                if kind == 'application/json':
                    body = json.dumps(body, ensure_ascii=False, default=str).encode('utf-8', 'replace')
                self.send_head(code, kind)
                self.send_header('Content-Length', str(len(body)))
                if cookie:
                    self.send_header('Set-Cookie', f'{panel.cookie}={cookie}; Path=/api; HttpOnly; Secure; SameSite=Strict')
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(body)

            def send_head(self, code, kind):
                self.send_response(code)
                for name, value in (('Content-Type', f'{kind}; charset=utf-8'),
                                    ('Content-Security-Policy', POLICY), ('X-Content-Type-Options', 'nosniff'),
                                    ('Referrer-Policy', 'no-referrer'), ('Cache-Control', 'no-store'),
                                    ('Cross-Origin-Resource-Policy', 'same-origin')):
                    self.send_header(name, value)

            def stream(self, last):
                if not panel.log.streams.enter():
                    self.reply(503, {'error': 'too many pages are open'})
                    return
                session = self.get_session()
                try:
                    self.close_connection = True
                    self.connection.settimeout(web_events.SEND_SECONDS)
                    self.send_head(200, 'text/event-stream')
                    self.end_headers()
                    panel.log.tell(last, lambda event: self.wfile.write(web_events.format_event(event)),
                                   lambda: not panel.stopped.is_set() and panel.is_session(session), panel.stopped.wait)
                except OSError:
                    # the page is gone or does not read
                    pass
                finally:
                    panel.log.streams.leave()

            def send_error(self, code, message=None, explain=None):
                self.close_connection = True
                self.reply(405 if code == 501 else code, {'error': 'invalid request'})

            def is_own(self):
                own = f'127.0.0.1:{panel.port}'
                if self.headers.get('Host') == own and self.headers.get('Origin', f'http://{own}') == f'http://{own}':
                    return True
                self.reply(403, {'error': 'only the page itself may ask'})
                return False

            def get_session(self):
                try:
                    morsel = SimpleCookie(self.headers.get('Cookie', '')).get(panel.cookie)
                except CookieError:
                    return ''
                return morsel.value if morsel else ''

            def do_GET(self):
                if not self.is_own():
                    return
                url = urlparse(self.path)
                if url.path in FILES:
                    name, kind = FILES[url.path]
                    self.reply(200, (FOLDER / name).read_bytes(), kind)
                    return
                if not self.is_signed_in():
                    return
                if not panel.reads.allow():
                    self.reply(429, {'error': 'too many requests, try again later'})
                    return
                query = {name: values[0] for name, values in parse_qs(url.query).items()}
                if url.path == '/api/stream':
                    self.stream(query.get('last', ''))
                    return
                self.answer(lambda: panel.read(url.path, query))

            def is_signed_in(self):
                # links to the page may come from anywhere, its data only goes to the page
                if self.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin' or OWN_HEADER not in self.headers:
                    self.reply(403, {'error': 'only the page itself may ask'})
                    return False
                if not panel.is_session(self.get_session()):
                    self.reply(401, {'error': 'open DashManage from the menu of Nagstamon'})
                    return False
                return True

            def answer(self, method):
                try:
                    answer = method()
                except ValueError as error:
                    self.reply(400, {'error': str(error)})
                except TimeoutError:
                    self.reply(503, {'error': 'Nagstamon is busy'})
                except Exception:
                    # the reason may tell paths, it is only in the log
                    print_exc()
                    self.reply(503, {'error': 'not available now'})
                else:
                    if isinstance(answer, bytes):
                        # a picture, the page knows its kind already
                        self.reply(200, answer, 'application/octet-stream')
                        return
                    self.reply(*((404, {'error': 'not found'}) if answer is None else (200, answer)))

            def change(self, path, body, length):
                if not self.is_signed_in():
                    return
                # browsers always tell it for this kind of request
                if 'Origin' not in self.headers or self.headers.get_content_type() != 'application/json':
                    self.reply(403, {'error': 'only the page itself may ask'})
                    return
                try:
                    request = json.loads(body) if length <= MAX_BODY else None
                except (ValueError, RecursionError):
                    request = None
                if not isinstance(request, dict):
                    self.reply(400, {'error': 'invalid request'})
                    return
                if not panel.writes.allow():
                    self.reply(429, {'error': 'too many requests, try again later'})
                    return
                identifier = self.headers.get('X-Request-Id', '')
                if not REQUEST_ID.fullmatch(identifier):
                    self.reply(400, {'error': 'X-Request-Id is missing'})
                    return
                if not panel.is_new(identifier):
                    self.reply(409, {'error': 'this request was already accepted'})
                    return
                self.answer(lambda: panel.write(path, request))

            def do_POST(self):
                length = self.headers.get('Content-Length', '')
                length = int(length) if length.isdecimal() else 0
                # read first, otherwise the connection might be reset before the page got the answer
                body = self.rfile.read(min(length, 2 * MAX_BODY))
                self.close_connection = True
                if not self.is_own():
                    return
                path = urlparse(self.path).path
                if path.startswith('/api/'):
                    self.change(path, body, length)
                    return
                if path != '/session':
                    self.reply(404, {'error': 'not found'})
                    return
                if not panel.sign_ins.allow():
                    self.reply(429, {'error': 'too many attempts, try again later'})
                    return
                try:
                    key = json.loads(body)['key'] if length <= MAX_BODY else None
                except (ValueError, KeyError, TypeError, RecursionError):
                    key = None
                if not isinstance(key, str):
                    self.reply(400, {'error': 'invalid request'})
                    return
                token = panel.sign_in(key)
                if token:
                    self.reply(200, {}, cookie=token)
                else:
                    self.reply(401, {'error': 'open DashManage from the menu of Nagstamon'})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, name='web-panel', daemon=True).start()
        return self

    def stop(self):
        self.stopped.set()
        with self.lock:
            self.keys.clear()
            self.sessions.clear()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
