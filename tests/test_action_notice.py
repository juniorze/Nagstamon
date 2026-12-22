"""
the window tells when a monitor did not accept what was done in it
"""

import os

import pytest

from Nagstamon.action_notice import judge
from Nagstamon.objects import Result
from test_action_results import CONFIRMED, monitor, profile, REFUSED, transport_error  # noqa: F401 - fixture
from test_alert_table import run
from test_reports_window import SETUP

only_windows = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


@pytest.mark.parametrize('answer,outcome,text', [
    (Result(result=CONFIRMED, status_code=200), 'sent', ''),
    # a connector which tells nothing
    (None, 'sent', ''),
    (Result(result=REFUSED, status_code=200), 'failed', 'not authorized'),
    (Result(result='', status_code=403), 'failed', '403'),
    (Result(result='ERROR', error='recheck is not possible for passive checks'), 'failed', 'passive'),
    (transport_error('ReadTimeout'), 'result unknown', 'check its state'),
    (transport_error('ConnectTimeout password=geheim'), 'failed', 'could not be reached'),
    (Result(result='<html>something else</html>', status_code=200), 'result unknown', 'check its state')])
def test_what_became_of_a_command(answer, outcome, text):
    found, problem = judge(monitor(), answer)
    assert found == outcome and text in problem and bool(problem) == bool(text) and 'geheim' not in problem


def acknowledge(server, services):
    return server.set_acknowledge({'host': 'db01', 'service': '', 'author': 'ana', 'comment': 'x', 'sticky': True,
                                   'notify': False, 'persistent': False, 'acknowledge_all_services': True,
                                   'all_services': services})


def test_one_refused_service_of_several_is_not_lost():
    server = monitor()
    answers = [CONFIRMED, CONFIRMED, REFUSED, CONFIRMED]
    server.fetch_url = lambda *args, **kwargs: Result(result=answers.pop(0), status_code=200)
    assert acknowledge(server, ['a', 'b', 'c']).result == REFUSED and not answers


def test_submitted_result_has_an_answer():
    server = monitor(answer=Result(result=REFUSED, status_code=200))
    for service, state in (('', 'down'), ('Disk', 'ok')):
        assert server.set_submit_check_result({'host': 'db01', 'service': service, 'state': state, 'comment': '',
                                               'check_output': 'x', 'performance_data': ''}).result == REFUSED


@only_windows
def test_notice_stays_until_it_is_closed(tmp_path):
    run(SETUP + f'''
from Nagstamon.objects import Result
REFUSED, CONFIRMED = {REFUSED!r}, {CONFIRMED!r}
''' + '''
collect(('a', '<b>disk</b>', 'CRITICAL', 'full'), ('b', 'cpu', 'WARNING', 'high'))
statuswindow.update_window()
notice = statuswindow.notice
info = {'server': server, 'host': 'a', 'service': '<b>disk</b>', 'author': 'ana', 'comment': 'on it',
        'acknowledge_all_services': False, 'all_services': []}
answer = Result(result=CONFIRMED, status_code=200)
server.set_acknowledge = server.set_downtime = server.set_recheck = lambda info: answer
worker.acknowledge(info)
assert notice.isHidden()
answer = Result(result=REFUSED, status_code=200)
before = statuswindow.get_real_height()
worker.acknowledge(info)
assert notice.isVisible() and statuswindow.get_real_height() > before
# it must never hide the alerts
wait(lambda: 20 < notice.height() < 80 and table.height() > 30 and
     notice.mapToGlobal(notice.rect().bottomLeft()).y() < table.mapToGlobal(table.rect().topLeft()).y())
text = notice.label.text()
assert text.startswith('Acknowledge of a: <b>disk</b> on fake: ') and 'not authorized' in text, text
assert notice.label.textFormat() == Qt.TextFormat.PlainText
# neither the next collection nor something which works takes it away
worker.change_label_status.emit('Last updated', '')
answer = Result(result=CONFIRMED, status_code=200)
worker.recheck({'host': 'b', 'service': 'cpu'})
assert notice.isVisible() and 'Acknowledge of a' in notice.label.text()
# the newest one is shown, all of them are in the tooltip
answer = Result(result='ERROR', error='ReadTimeout', status_code=-1)
worker.downtime(dict(info, host='b', service='cpu'))
assert notice.label.text().startswith('Downtime of b: cpu on fake') and '1 more' in notice.label.text()
assert 'Acknowledge of a' in notice.toolTip() and '<b>disk' not in notice.toolTip()
def broken(info):
    raise OSError('no network')
server.set_recheck = broken
worker.recheck({'host': 'b', 'service': ''})
assert 'Recheck of b on fake' in notice.label.text() and 'no network' in notice.label.text()
history.flush(5)
outcomes = [event['outcome'] for event in history.timeline('fake', 'a', '<b>disk</b>')[1] if event['kind'] == 'action']
assert outcomes == ['sent', 'failed']
notice.button.click()
assert notice.isHidden() and statuswindow.get_real_height() == before
worker.recheck({'host': 'b', 'service': ''})
assert notice.isVisible() and 'more' not in notice.label.text()
''', tmp_path)


@only_windows
def test_recheck_of_all_tells_once(tmp_path):
    run(SETUP + '''
from Nagstamon.objects import Result
collect(('a', 'disk', 'CRITICAL', 'full'), ('b', 'cpu', 'WARNING', 'high'), ('c', 'net', 'WARNING', 'x'))
statuswindow.update_window()
notice, answers = statuswindow.notice, {'a': Result(result='', status_code=403), 'b': Result(result='', status_code=403),
    'c': Result(result='ERROR', error='recheck is not possible for passive checks')}
server.set_recheck = lambda info: answers[info['host']]
worker.recheck_all()
assert '2 of 3 rechecks on fake' in notice.label.text() and '403' in notice.label.text(), notice.label.text()
notice.button.click()
# passive checks are nothing to worry about
answers = dict.fromkeys('abc', answers['c'])
worker.recheck_all()
assert notice.isHidden()
''', tmp_path)
