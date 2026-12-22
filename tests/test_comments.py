"""
comments of the monitor - every answer of a monitor here is made up after the sources of Nagios and the API of Zabbix
"""
import json

import pytest

from Nagstamon.comments import Comment, latest_comment, NO_COMMENT, NOT_SUPPORTED, UNAVAILABLE, plain_text
from Nagstamon.config import conf
from test_alert_table import run
from test_monitor_versions import add_service, web  # noqa: F401
from test_source_state import make_server

HEAD = "<html><body><DIV CLASS='commentTitle'>%s Comments</DIV><TABLE BORDER=0 CLASS='comment'><TR CLASS='comment'>" \
       "<TH CLASS='comment'>Host Name</TH>%s<TH CLASS='comment'>Entry Time</TH><TH CLASS='comment'>Author</TH>" \
       "<TH CLASS='comment'>Comment</TH><TH CLASS='comment'>Comment ID</TH><TH CLASS='comment'>Persistent</TH>" \
       "<TH CLASS='comment'>Type</TH><TH CLASS='comment'>Expires</TH><TH CLASS='comment'>Actions</TH></TR>"
END = "</TABLE></body></html>"
EMPTY = "<TR CLASS='commentOdd'><TD CLASS='commentOdd' COLSPAN=9>There are no %s comments</TD></TR>"


def row(number, author, text, *names, date='12-15-2026 09:40:00'):
    cells = [f"<A HREF='extinfo.cgi?type=1'>{name}</A>" for name in names] + \
            [date, author, text, number, 'Yes', 'User', 'N/A', "<a href='cmd.cgi?cmd_typ=4'><img src='delete.gif'></a>"]
    return "<tr CLASS='commentOdd'>" + ''.join(f"<td CLASS='commentOdd'>{cell}</td>" for cell in cells) + '</tr>'


def page(hosts='', services=''):
    return HEAD % ('Host', '') + (hosts or EMPTY % 'host') + '</TABLE>' + \
        HEAD % ('Service', "<TH CLASS='comment'>Service</TH>") + (services or EMPTY % 'service') + END


@pytest.fixture(autouse=True)
def profile(monkeypatch, tmp_path):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    yield
    conf.servers.pop('fake', None)


def nagios(web, answer):  # noqa: F811
    server = make_server(web(answer).url)
    add_service(server, 'Disk', 'Disk')
    add_service(server, 'CPU', 'CPU')
    return server


def texts(comments):
    return [(comment.author, comment.text) for comment in comments]


def test_nagios_comments_belong_to_their_host_or_service_newest_first(web):  # noqa: F811
    server = nagios(web, lambda request: page(
        hosts=row(3, 'ann', 'host is moved', 'db01'),
        services=row(9, 'bob', 'old one', 'db01', 'Disk', date='12-31-2025 10:00:00') +
        row(12, 'ann', 'cleaning &lt;b&gt;logs&lt;/b&gt;', 'db01', 'Disk', date='01-02-2026 10:00:00') +
        row(11, '', 'nobody told', 'db01', 'Disk') + row(13, 'eve', 'other host', 'db02', 'Disk')))
    assert texts(server.get_comments('db01', 'Disk')) == [('ann', 'cleaning <b>logs</b>'), ('', 'nobody told'),
                                                          ('bob', 'old one')]
    assert server.get_comments('db01', 'Disk')[0].date == '01-02-2026 10:00:00'
    assert texts(server.get_comments('db01', '')) == [('ann', 'host is moved')]
    assert server.get_comments('db01', 'CPU') == []


@pytest.mark.parametrize('answer', ('<html><body>It appears as though you do not have permission</body></html>', ''))
def test_no_answer_is_not_the_same_as_no_comment(web, answer):  # noqa: F811
    server = nagios(web, lambda request: answer)
    assert server.get_comments('db01', 'Disk') is None
    server.collect_comments()
    item = server.hosts['db01'].services['Disk']
    assert latest_comment(server, item) == UNAVAILABLE
    # the status of the monitor itself is still fine
    assert server.status_description == '' and not server.tls_error and not server.refresh_authentication


def test_column_tells_the_states_apart(web):  # noqa: F811
    server = nagios(web, lambda request: page(services=row(1, 'bob', 'cleaning logs', 'db01', 'Disk') +
                                              row(2, '', 'line one\nline two', 'db01', 'CPU')))
    disk, cpu = server.hosts['db01'].services['Disk'], server.hosts['db01'].services['CPU']
    # nothing has been asked yet
    assert latest_comment(server, disk) == ''
    server.collect_comments()
    assert latest_comment(server, disk) == 'bob: cleaning logs'
    assert latest_comment(server, cpu) == '(unknown): line one line two'
    assert latest_comment(server, server.hosts['db01']) == NO_COMMENT

    dynatrace = make_server(server_type='Dynatrace')
    dynatrace.collect_comments()
    assert latest_comment(dynatrace, disk) == NOT_SUPPORTED
    assert dynatrace.get_comments('db01', 'Disk') is None


@pytest.mark.parametrize('version, parameter', (('6.0.1', 'select_acknowledges'), ('7.0.3', 'selectAcknowledges')))
@pytest.mark.parametrize('server_type', ('Zabbix', 'ZabbixProblemBased'))
def test_zabbix_comments(web, server_type, version, parameter):  # noqa: F811
    asked = []

    def answer(request):
        call = json.loads(request.body)
        result = {'apiinfo.version': version, 'user.checkAuthentication': {'sessionid': 'x'},
                  'user.login': 'made-up'}.get(call['method'], [])
        if call['method'] == 'event.get':
            asked.append(call['params'])
            entry = {'clock': '1765789200', 'message': 'cleaning', 'username': 'bob', 'name': 'Bob', 'surname': ''}
            result = [{'eventid': '7', 'acknowledges': [
                entry, dict(entry, clock='1765789300', message='done', username='', name=''),
                # acknowledged without a word
                dict(entry, clock='1765789400', message='')]}, {'eventid': '8', 'acknowledges': []}]
        return json.dumps({'jsonrpc': '2.0', 'result': result, 'id': call['id']}), {'Content-Type': 'application/json'}

    server = make_server(web(answer).url, server_type)
    server.get_status()
    add_service(server, '1', 'Disk full', eventid='7')
    add_service(server, '2', 'CPU', eventid='8')
    add_service(server, '3', 'No event', eventid='0')
    assert texts(server.get_comments('db01', 'Disk full')) == [('', 'done'), ('bob', 'cleaning')]
    assert asked[0]['eventids'] == ['7'] and parameter in asked[0], asked
    assert server.get_comments('db01', 'No event') == []

    services = server.hosts['db01'].services
    server.nagitems_filtered = {'services': {'WARNING': list(services.values())}}
    server.collect_comments()
    assert latest_comment(server, services['1']) == '(unknown): done'
    assert latest_comment(server, services['2']) == NO_COMMENT
    assert latest_comment(server, services['3']) == NO_COMMENT


def test_zabbix_refusal_is_unavailable(web):  # noqa: F811
    def answer(request):
        call = json.loads(request.body)
        if call['method'] == 'event.get':
            return json.dumps({'jsonrpc': '2.0', 'error': {'code': -1, 'message': 'x', 'data': 'no'}, 'id': call['id']})
        result = {'apiinfo.version': '7.0.0', 'user.login': 'made-up'}.get(call['method'], [])
        return json.dumps({'jsonrpc': '2.0', 'result': result, 'id': call['id']})
    for server_type in ('Zabbix', 'ZabbixProblemBased'):
        server = make_server(web(answer).url, server_type)
        server.get_status()
        assert server.source_state == 'OK', server_type
        add_service(server, '1', 'Disk full', eventid='7')
        assert server.get_comments('db01', 'Disk full') is None, server_type


def test_copied_text_is_plain():
    comments = [Comment(date='12-15-2026 09:40:00', author='bob', text='a\x1b[31mred\u202e text\r\nnext\tline\x00'),
                Comment(date='', author='', text='b')]
    assert plain_text(comments) == '12-15-2026 09:40:00  bob: a[31mred text next line\n(unknown): b'


def test_column_is_loaded_only_if_shown_and_never_holds_up_the_table(tmp_path):
    run('''
from Nagstamon.comments import Comment
from Nagstamon.table_columns import load_columns
assert dict(load_columns(conf.table_columns))['comment'] is False
column = HEADERS['comment']['column']
assert table.isColumnHidden(column)

log = []
def get_comments(items):
    log.append([tuple(row) for row in model.data_array])
    return {('a', 'disk'): [Comment(date='d', author='bob', text='cleaning logs')]}
server._get_comments = get_comments
from Nagstamon.objects import Result
def get_status(stopped=None):
    server.last_success = __import__('datetime').datetime.now()
    server.hosts = {}
    return Result()
server.get_status = get_status
server.schedule_poll = lambda: None
fill(A, B)

server.poll_due = lambda: True
worker.poll()
app.processEvents()
assert log == [], 'asked for comments nobody sees'

conf.table_columns = 'host,service,comment'
table.apply_columns()
assert not table.isColumnHidden(column)
worker.poll()
app.processEvents()
# the new status was displayed before the comments were asked for
assert len(log) == 1 and len(log[0]) == 2, log
comments = {row[0]: row[column] for row in model.data_array}
assert comments == {'a': 'bob: cleaning logs', 'b': '-'}, comments

# copied only if the column is shown
from Nagstamon.qui.globals import clipboard
server.hosts = {item.host: GenericHost() for item in server.nagitems_filtered['services']['WARNING']}
select(('a', 'disk'))
table.action_clipboard_action_all()
assert 'Comment: bob: cleaning logs' in clipboard.text(), clipboard.text()
conf.table_columns = ''
table.action_clipboard_action_all()
assert 'Comment' not in clipboard.text()
conf.table_columns = 'host,service,comment'

# a search finds them too
toparea.search.setText('cleaning')
toparea.search_now()
assert shown() == [('a', 'disk')]
toparea.search.clear()
toparea.search_now()

# the last comments are not kept if the monitor does not answer any more
def fail(items):
    raise RuntimeError('no')
server._get_comments = fail
worker.poll()
app.processEvents()
# a collection of the worker itself may still have been on its way
wait(lambda: {row[column] for row in model.data_array} == {'(unavailable)'})
''', tmp_path)


def test_window_with_all_comments(tmp_path):
    run('''
from Nagstamon.comments import Comment
from Nagstamon.qui.globals import clipboard
answers = {'disk': [Comment(date='12-15-2026 09:40:00', author='bob', text='<b>cleaning</b>'),
                    Comment(date='12-15-2026 08:12:00', author='', text='ticket')], 'cpu': [], 'mem': None}
server.get_comments = lambda host, service: answers[service]
opened = []
server.open_monitor = lambda host, service='': opened.append((host, service))
fill(A, B, D)
dialog = dialogs.comments
window = dialog.window

table.action_menu.show_at_cursor = lambda: None
select(('a', 'disk'))
table.cell_clicked()
entry = [action for action in table.action_menu.actions() if action.text() == 'Comments']
assert len(entry) == 1
entry[0].trigger()
assert window.isVisible() and 'Loading' in window.label_state.text()
assert not window.button_copy.isEnabled()
wait(lambda: window.table_comments.rowCount() == 2)
cells = [[window.table_comments.item(row, column).text() for column in range(3)] for row in range(2)]
assert cells == [['12-15-2026 09:40:00', 'bob', '<b>cleaning</b>'], ['12-15-2026 08:12:00', '(unknown)', 'ticket']], cells
assert window.label_state.isHidden()
window.button_copy.click()
assert clipboard.text() == '12-15-2026 09:40:00  bob: <b>cleaning</b>\\n12-15-2026 08:12:00  (unknown): ticket'
window.button_monitor.click()
assert opened == [('a', 'disk')]

# an answer which comes too late belongs to another alert
dialog.initialize(server, 'b', 'cpu')
dialog.show_comments(server.name, 'a', 'disk', answers['disk'])
assert window.table_comments.rowCount() == 0 and 'Loading' in window.label_state.text()
dialog.show_comments(server.name, 'b', 'cpu', [])
assert 'no comments' in window.label_state.text() and not window.button_copy.isEnabled()
dialog.initialize(server, 'd', 'mem')
dialog.show_comments(server.name, 'd', 'mem', None)
assert 'not available' in window.label_state.text()
window.close()

# only for one alert at a time and only if the monitor can tell
fill(A, B)
select(('a', 'disk'), ('b', 'cpu'))
table.cell_clicked()
assert 'Comments' not in [action.text() for action in table.action_menu.actions()]
select(('a', 'disk'))
server.HAS_COMMENTS = False
table.cell_clicked()
assert 'Comments' not in [action.text() for action in table.action_menu.actions()]
''', tmp_path)
