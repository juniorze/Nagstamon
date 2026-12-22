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
DashManage, the page in the browser: who gets in, what is told and what may be changed
"""

import http.client
import json
import os
from pathlib import Path
import re

import pytest

from Nagstamon import web_panel
from Nagstamon.dashboard import make_heatmap
from Nagstamon.shift_panel import Entry
from Nagstamon.web_panel import make_status, prepare_overview, WebPanel


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def panel():
    asked = []

    def overview(monitor, period):
        asked.append((monitor, period))
        if monitor == 'gone':
            raise ValueError('unknown monitor')
        if monitor == 'broken':
            raise OSError('C:/secret/path')
        return {'monitor': monitor}

    clock = Clock()
    panel = WebPanel(lambda: {'alerts': [{'host': 'höst'}]}, overview, clock=clock).start()
    panel.asked, panel.test_clock = asked, clock
    yield panel
    panel.stop()


def ask(panel, path, method='GET', body=None, token=None, **headers):
    connection = http.client.HTTPConnection('127.0.0.1', panel.port, timeout=5)
    headers = {name.replace('_', '-'): value for name, value in headers.items()}
    headers.setdefault('X-DashManage', '1')
    if token:
        headers['Cookie'] = f'other=1; {panel.cookie}={token}'
    connection.request(method, path, body, headers)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def get_key(panel):
    return panel.make_link().split('#key=')[1]


def sign_in(panel, key=None, origin=None):
    response, data = ask(panel, '/session', 'POST', json.dumps({'key': key or get_key(panel)}),
                         Origin=origin or f'http://127.0.0.1:{panel.port}', Content_Type='application/json')
    cookie = response.getheader('Set-Cookie')
    if not cookie:
        return response.status, None
    # no script gets it, neither in the answer nor from the cookie
    assert json.loads(data) == {} and cookie.endswith('; Path=/api; HttpOnly; Secure; SameSite=Strict')
    return response.status, re.match(rf'{panel.cookie}=([\w-]+);', cookie)[1]


def test_link_works_once_and_opens_a_session(panel):
    link = panel.make_link()
    # behind the # the key is never sent by the browser, nor written in any log
    assert re.fullmatch(rf'http://127\.0\.0\.1:{panel.port}/next/#key=[\w-]{{40,}}', link)
    key = link.split('=')[1]
    status, token = sign_in(panel, key)
    assert status == 200 and token and token != key
    response, data = ask(panel, '/api/status', token=token)
    assert response.status == 200 and json.loads(data)['alerts'] == [{'host': 'höst'}]
    assert sign_in(panel, key) == (401, None)


def test_link_expires(panel):
    key = get_key(panel)
    panel.test_clock.now += web_panel.KEY_SECONDS + 1
    assert sign_in(panel, key)[0] == 401


def test_nothing_is_told_without_a_session(panel):
    for token in (None, 'wrong', 'ü', get_key(panel)):
        response, data = ask(panel, '/api/status', token=token and token.encode('utf-8').decode('latin-1'))
        assert response.status == 401 and b'alerts' not in data
    # the page itself has no data
    response, data = ask(panel, '/')
    assert response.status == 200 and b'DashManage' in data


def test_websites_do_not_get_in(panel):
    key = get_key(panel)
    assert sign_in(panel, key, origin='https://evil.example')[0] == 403
    assert sign_in(panel, key, origin='null')[0] == 403
    status, token = sign_in(panel, key)
    assert status == 200
    # a name which points to 127.0.0.1
    assert ask(panel, '/api/status', token=token, Host=f'evil.example:{panel.port}')[0].status == 403
    assert ask(panel, '/', Host='evil.example')[0].status == 403
    assert ask(panel, '/api/status', token=token, Origin='https://evil.example')[0].status == 403
    assert ask(panel, '/api/status', token=token, Sec_Fetch_Site='cross-site')[0].status == 403
    # another program of this computer with a page of its own
    assert ask(panel, '/api/status', token=token, Sec_Fetch_Site='same-site')[0].status == 403


def test_page_has_to_send_its_own_header(panel):
    token = sign_in(panel)[1]
    connection = http.client.HTTPConnection('127.0.0.1', panel.port, timeout=5)
    connection.request('GET', '/api/status', headers={'Cookie': f'{panel.cookie}={token}'})
    assert connection.getresponse().status == 403
    connection.close()


def test_answers_are_protected_in_the_browser(panel):
    for path in ('/', '/app.js', '/app.css', '/api/status', '/nothing'):
        response = ask(panel, path)[0]
        policy = response.getheader('Content-Security-Policy')
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and 'unsafe' not in policy
        assert response.getheader('X-Content-Type-Options') == 'nosniff'
        assert response.getheader('Referrer-Policy') == 'no-referrer'
        assert response.getheader('Cache-Control') == 'no-store'
        assert response.getheader('Access-Control-Allow-Origin') is None


def test_only_known_files_and_methods(panel):
    token = sign_in(panel)[1]
    for path in ('/../config.py', '/%2e%2e/config.py', '/app.js/..', '/api/action', '/api/settings'):
        assert ask(panel, path, token=token)[0].status == 404
    for method in ('PUT', 'DELETE', 'PATCH', 'OPTIONS'):
        assert ask(panel, '/api/status', method, token=token)[0].status == 405


def change(panel, token, path='/api/do', body='{"do": "x"}', number='1', **headers):
    own = {'Origin': f'http://127.0.0.1:{panel.port}', 'Content_Type': 'application/json', 'X_Request_Id': number}
    own.update(headers)
    return ask(panel, path, 'POST', body, token, **{name: value for name, value in own.items() if value is not None})


def test_changes_need_more_than_a_session(panel):
    written = []
    panel.write = lambda path, request: written.append((path, request)) or {'ok': True}
    token = sign_in(panel)[1]
    assert change(panel, None)[0].status == 401
    for wrong in ({'Origin': None}, {'Origin': 'https://evil.example'}, {'Content_Type': 'text/plain'},
                  {'Sec_Fetch_Site': 'cross-site'}, {'Host': 'evil.example'}):
        assert change(panel, token, **wrong)[0].status == 403, wrong
    for body in ('[]', '{', '[' * 60000, 'x' * (web_panel.MAX_BODY + 1)):
        assert change(panel, token, body=body)[0].status == 400
    for number in (None, '', 'a b', 'x' * 65):
        assert change(panel, token, number=number)[0].status == 400
    assert not written
    assert change(panel, token)[0].status == 200 and written == [('/api/do', {'do': 'x'})]


def test_a_change_is_made_only_once(panel):
    written = []

    def write(path, request):
        written.append(request)
        raise OSError('C:/secret/path')
    panel.write = write
    token = sign_in(panel)[1]
    # it might have been done although the answer was an error
    response, data = change(panel, token)
    assert response.status == 503 and b'secret' not in data
    assert change(panel, token)[0].status == 409 and len(written) == 1
    assert change(panel, token, number='2')[0].status == 503 and len(written) == 2


def test_changes_are_limited(panel):
    panel.write = lambda path, request: {'ok': True}
    token = sign_in(panel)[1]
    codes = [change(panel, token, number=str(number))[0].status for number in range(web_panel.MAX_WRITES + 1)]
    assert set(codes[:-1]) == {200} and codes[-1] == 429


def test_overview_and_its_errors(panel):
    token = sign_in(panel)[1]
    assert json.loads(ask(panel, '/api/overview?monitor=a%26b&period=604800', token=token)[1]) == {'monitor': 'a&b'}
    assert panel.asked == [('a&b', 604800)]
    for query in ('period=5', 'period=x', 'monitor=gone'):
        assert ask(panel, f'/api/overview?{query}', token=token)[0].status == 400
    response, data = ask(panel, '/api/overview?monitor=broken', token=token)
    assert response.status == 503 and b'secret' not in data


def test_busy_window_is_told(panel):
    def busy():
        raise TimeoutError
    panel.get_status = busy
    assert ask(panel, '/api/status', token=sign_in(panel)[1])[0].status == 503


def test_guessing_is_limited(panel):
    codes = [sign_in(panel, 'x' * 43)[0] for _ in range(web_panel.MAX_SIGN_INS + 1)]
    assert codes[0] == 401 and codes[-1] == 429


def test_too_large_and_broken_requests(panel):
    own = {'Origin': f'http://127.0.0.1:{panel.port}', 'Content_Type': 'application/json'}
    for body in ('x' * 5000, '[]', '{', '{"key": 5}'):
        assert ask(panel, '/session', 'POST', body, **own)[0].status in (400, 401)


def test_old_sessions_end(panel):
    first = sign_in(panel)[1]
    for _ in range(web_panel.MAX_SESSIONS):
        last = sign_in(panel)[1]
        panel.sign_ins.events.clear()
    assert ask(panel, '/api/status', token=first)[0].status == 401
    assert ask(panel, '/api/status', token=last)[0].status == 200


def entry(host, **values):
    return Entry('mon', host, 'disk', 'CRITICAL', 2, 60, '', float('inf'), '', 'new', False, (), None)._replace(**values)


def test_status_is_in_the_order_of_the_queue():
    status = make_status(
        [(entry('late', priority=3), {'info': 'x'}),
         (entry('mine', responsible='Ana', incident='i', remaining=60, tickets=('GLPI 7',)), {'info': '<b>'})],
        [{'name': 'mon'}], 'ana', 4)
    assert [alert['host'] for alert in status['alerts']] == ['mine', 'late']
    first, second = status['alerts']
    assert first['info'] == '<b>' and first['filters'] == ['mine', 'risk', 'ticket'] and first['tickets'] == ['GLPI 7']
    # JSON has no infinite number
    assert second['remaining'] is None and second['filters'] == ['nobody']
    json.dumps(status, allow_nan=False)
    assert status['monitors'] == [{'name': 'mon'}] and status['hidden'] == 4
    assert status['stages'][0] == ['new', 'New']


def test_overview_can_be_sent():
    heatmap = make_heatmap([0], 0, {}, 0, 7 * 86400, None)
    table = {'headers': ['a'], 'rows': [(1, 'x')], 'alerts': [('m', 'h', 's')]}
    answer = prepare_overview({'coverage': '5 %', 'numbers': {'New': 1}, 'response': table,
                               'ranking': dict(table, rows=[(number,) for number in range(50)]),
                               'heatmaps': {('new', 'local'): heatmap}, 'trends': {('new', 'local'): []}, 'automation': 'none'})
    json.dumps(answer, allow_nan=False)
    assert answer['heatmaps']['new']['local'] == heatmap and answer['trends'] == {'new': {'local': []}}
    assert len(answer['ranking']['rows']) == web_panel.MAX_RANKING


def test_picture_is_sent_as_it_is_and_only_to_the_page():
    panel = WebPanel(lambda: {}, lambda monitor, period: {}, lambda path, query: b'\x89PNG' if path == '/api/picture' else None)
    panel.start()
    try:
        cookie = f'{panel.cookie}={panel.sign_in(panel.make_link().split("=")[1])}'
        for headers, wanted in (({'Cookie': cookie, 'X-DashManage': '1'}, 200), ({'Cookie': cookie}, 403), ({'X-DashManage': '1'}, 401)):
            connection = http.client.HTTPConnection('127.0.0.1', panel.port, timeout=5)
            connection.request('GET', '/api/picture', headers=headers)
            response = connection.getresponse()
            body = response.read()
            connection.close()
            assert response.status == wanted and (body == b'\x89PNG') == (wanted == 200)
            assert response.getheader('X-Content-Type-Options') == 'nosniff'
    finally:
        panel.stop()


def test_page_never_builds_html_from_data():
    folder = Path(web_panel.FOLDER)
    scripts = list(folder.glob('*.js'))
    assert {f'/{path.name}' for path in scripts} == {path for path in web_panel.FILES if path.endswith('.js') and not path.startswith('/next/')}
    for script in scripts:
        assert not re.search(r'innerHTML|outerHTML|insertAdjacentHTML|document\.write|Storage|eval\(|new Function',
                             script.read_text(encoding='utf-8')), script
    page = (folder / 'index.html').read_text(encoding='utf-8')
    # the policy of the page forbids both, so they would not work
    assert not re.search(r'\son\w+=|style=|https?://', page)


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_menu_opens_the_page_with_the_alerts_of_the_window(tmp_path):
    from test_alert_table import run
    from test_reports_window import SETUP
    run(SETUP + '''
import http.client, json, threading
from getpass import getuser
from Nagstamon.alert_marks import get_marks
from Nagstamon.qui import menu
from Nagstamon.qui import web_panel as bridge
links = []
bridge.webbrowser_open = links.append
collect(A, B)
fill(C, on='other')
get_marks(conf.configdir).set_responsible([('fake', 'a', 'disk')], getuser())
assert bridge.web.panel is None
action = menu.action_dashmanage
assert action.text() == 'Open DashManage'
action.trigger()
port = bridge.web.panel.port
def ask(method, path, body=None, **headers):
    answers = []
    def work():
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        answers.append((response.status, json.loads(response.read()), response.getheader('Set-Cookie')))
    # the window has to go on, it is asked for the alerts
    threading.Thread(target=work, daemon=True).start()
    wait(lambda: answers)
    return answers[0]
status, answer, cookie = ask('POST', '/session', json.dumps({'key': links[0].split('=')[1]}), Origin=f'http://127.0.0.1:{port}')
assert status == 200, answer
token = {'Cookie': cookie.split(';')[0], 'X-DashManage': '1'}
status, answer, _ = ask('GET', '/api/status', **token)
assert status == 200, answer
alerts = {alert['host']: alert for alert in answer['alerts']}
assert set(alerts) == {'a', 'b', 'c'} and alerts['c']['monitor'] == 'other'
assert 'mine' in alerts['a']['filters'] and 'nobody' in alerts['b']['filters']
assert alerts['a']['info'] == A[3], alerts['a']
assert {monitor['name'] for monitor in answer['monitors']} == {'fake', 'other'}
status, answer, _ = ask('GET', '/api/overview?monitor=fake&period=604800', **token)
assert status == 200 and answer['heatmaps']['new']['utc'], answer
assert ask('GET', '/api/overview?monitor=nobody', **token)[0] == 400
# what changes in the tables is told by itself
from Nagstamon import web_events
seen = []
def listen():
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    connection.request('GET', '/api/stream', headers=token)
    response = connection.getresponse()
    while line := response.readline():
        if line.startswith((b'event', b'data')):
            seen.append(line.decode().strip().partition(': ')[2])
threading.Thread(target=listen, daemon=True).start()
wait(lambda: len(seen) >= 2)
assert seen[0] == 'snapshot' and len(json.loads(seen[1])['alerts']) == 3
del seen[:]
# not found by looking now and then
web_events.LOOK_SECONDS = 1000
collect(A)
wait(lambda: 'change' in seen and len(seen) > seen.index('change') + 1)
told = json.loads(seen[seen.index('change') + 1])
assert told['count'] == 2 and not [part for part in told['parts'] if isinstance(part, dict)], told
# the look is kept for the next start
assert ask('GET', '/api/view', **token)[1] == {}
view = {'theme': 'light', 'columns': ['status', 'host']}
own = dict(token, Origin=f'http://127.0.0.1:{port}', **{'Content-Type': 'application/json'})
assert ask('POST', '/api/view', json.dumps({'view': view}), **own, **{'X-Request-Id': 'v1'})[:2] == (200, view)
assert ask('POST', '/api/view', json.dumps({'view': {'token': 'x'}}), **own, **{'X-Request-Id': 'v2'})[0] == 400
assert ask('GET', '/api/view', **token)[1] == view
from pathlib import Path
assert '"theme": "light"' in Path(conf.configfile).read_text()
# the second time the same page is used with a new key
action.trigger()
assert bridge.web.panel.port == port and len(set(links)) == 2
bridge.web.stop()
assert bridge.web.panel is None
''', tmp_path)


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_settings_marks_and_entries_of_the_page(tmp_path):
    from test_alert_table import run
    from test_reports_window import SETUP
    run(SETUP + '''
import json, threading
from pathlib import Path
from Nagstamon.alert_marks import get_marks
from Nagstamon.qui import menu, web_settings
from Nagstamon.qui.web_panel import web
collect(A, B)
def write(path, request):
    answers = []
    def work():
        try:
            answers.append(web.write(path, request))
        except Exception as error:
            answers.append(error)
    threading.Thread(target=work, daemon=True).start()
    wait(lambda: answers)
    return answers[0]
# the right click stays short, everything else is one step away
texts = [action.text() for action in menu.actions() if not action.isSeparator()]
assert texts[:3] == ['Refresh', 'Recheck all', 'Open DashManage'] and texts[-1] == 'Exit' and 'Settings...' in texts, texts
assert len(texts) <= 8, texts
windows = [action.text() for action in menu.menu_windows.actions()]
assert 'Incidents...' in windows and 'History...' in windows and 'Dashboard...' not in windows, windows

assert write('/api/do', {'do': 'take', 'alerts': [['fake', 'a', 'disk']]}) == {'ok': True}
marks = get_marks(conf.configdir)
assert marks.get_responsible('fake', 'a', 'disk') and marks.get_stage('fake', 'a', 'disk') == 'working'
assert isinstance(write('/api/do', {'do': 'take', 'alerts': [['fake', 'gone', 'disk']]}), ValueError)

entries = {entry['name']: entry for tab in web_settings.read()['tabs'] for entry in tab['entries']
           if entry['name'] in conf.__dict__ and entry['name'] not in dialogs.settings.integrations.get_fields()}
assert len(entries) > 100 and entries['re_host_pattern']['kind'] == 'text'
# neither commands nor files
for name in entries:
    assert not any(word in name for word in ('_string', 'keyring', 'debug_file', 'custom_browser')) \
        or name == 'use_custom_browser', name
seen = []
dialogs.settings.changed.connect(lambda: seen.append(1))
before = dict(conf.__dict__)
for bad in ({}, {'custom_browser': 'calc.exe'}, {'servers': 'x'}, {'re_host_pattern': '('}, {'debug_mode': 'yes'},
            {'update_interval_seconds': 0.5}, {'update_interval_seconds': 10 ** 9}, {'color_ok_text': 'red; x'},
            {'default_sort_order': 'x'}, {'fullscreen': False}, {'short_display': True, 'long_display': True},
            {'re_host_pattern': 'fine', 'configdir': 'x'}):
    answer = write('/api/settings', {'values': bad})
    assert isinstance(answer, ValueError), (bad, answer)
assert {key: conf.__dict__[key] for key in entries} == {key: before[key] for key in entries} and not seen
good = {'re_host_pattern': '^x$', 're_host_enabled': True, 'update_interval_seconds': 77, 'color_ok_text': '#123456',
        'default_sort_field': 'Host', 'long_display': True}
from PyQt6.QtCore import QCoreApplication, QEvent
from Nagstamon.qui.qt import QAction
# what the running application deletes as soon as it is idle
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
# the button at the top uses this one, it must survive every new menu
assert menu.menuAction() in menu.findChildren(QAction)
gone = []
menu.menu_windows.destroyed.connect(lambda: gone.append('submenu'))
assert write('/api/settings', {'values': good}) == {'ok': True, 'note': ''}
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
assert gone == ['submenu'] and menu.menuAction() in menu.findChildren(QAction)
assert seen and conf.re_host_pattern == '^x$' and conf.update_interval_seconds == 77 and conf.color_ok_text == '#123456'
assert conf.default_sort_field == 'host' and conf.long_display is True and conf.short_display is False
# the window knows it too, so its OK does not bring the old values back
window = dialogs.settings.window
assert window.input_lineedit_re_host_pattern.text() == '^x$' and window.input_radiobutton_long_display.isChecked()
assert window.input_spinbox_update_interval_seconds.value() == 77
assert '77' in Path(conf.configfile).read_text(encoding='utf-8')
dialogs.settings.show()
assert isinstance(write('/api/settings', {'values': {'debug_mode': True}}), ValueError)
dialogs.settings.window.close()

# the menu was made again with the new settings, its entries still work
assert not dialogs.history.window.isVisible()
assert write('/api/entry', {'name': 'history'}) == {'ok': True}
wait(lambda: dialogs.history.window.isVisible())
assert isinstance(write('/api/entry', {'name': 'clear'}), ValueError)
''', tmp_path)
