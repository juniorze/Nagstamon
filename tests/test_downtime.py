"""
Downtime end time: the configured duration must define the end, not the 2 hours Nagios suggests
"""

import datetime
import os
import subprocess
import sys
from pathlib import Path

import pytest

from Nagstamon.helpers import detect_monitor_date_format, downtime_duration, downtime_end_time

NOW = datetime.datetime(2026, 12, 11, 21, 0, 0)


@pytest.mark.parametrize('start, end, expected', [
    ('12-11-2026 21:00:00', '12-11-2026 23:00:00', '%m-%d-%Y %H:%M:%S'),   # us, December 11
    ('11-12-2026 21:00:00', '11-12-2026 23:00:00', '%d-%m-%Y %H:%M:%S'),   # euro, 11 December
    ('2026-12-11 21:00:00', '2026-12-11 23:00:00', '%Y-%m-%d %H:%M:%S'),   # iso8601
    ('2026-12-11T21:00:00', '2026-12-11T23:00:00', '%Y-%m-%dT%H:%M:%S'),   # strict-iso8601
    ('12-25-2026 21:00:00', '12-25-2026 23:00:00', '%m-%d-%Y %H:%M:%S'),   # day > 12 is unambiguous
])
def test_detect_format(start, end, expected):
    assert detect_monitor_date_format(start, end, now=NOW) == expected


def test_unknown_format_keeps_old_behaviour():
    assert detect_monitor_date_format('n/a', 'n/a', now=NOW) is None
    assert downtime_end_time('n/a', 3, 0, '%Y-%m-%d %H:%M:%S') is None


def test_end_respects_duration_beyond_two_hours():
    date_format = detect_monitor_date_format('12-11-2026 21:00:00', '12-11-2026 23:00:00', now=NOW)
    # 3 hours crosses midnight - must become December 12, not November 13
    assert downtime_end_time('12-11-2026 21:00:00', 3, 0, date_format) == '12-12-2026 00:00:00'
    assert downtime_end_time('12-11-2026 21:00:00', 48, 30, date_format) == '12-13-2026 21:30:00'


def test_euro_end_crossing_midnight():
    date_format = detect_monitor_date_format('11-12-2026 21:00:00', '11-12-2026 23:00:00', now=NOW)
    assert downtime_end_time('11-12-2026 21:00:00', 3, 0, date_format) == '12-12-2026 00:00:00'


def test_server_sends_end_time_from_dialog():
    """
    GenericServer._set_downtime() passes start/end/hours/minutes unchanged to cmd.cgi
    """
    from unittest import mock
    from Nagstamon.config import Server
    from Nagstamon.servers import create_server

    server_conf = Server()
    server_conf.name = 'nagios-downtime'
    server_conf.type = 'Nagios'
    server_conf.monitor_url = 'http://localhost/nagios'
    server_conf.monitor_cgi_url = 'http://localhost/nagios/cgi-bin'
    server_conf.use_autologin = False
    server = create_server(server_conf)
    with mock.patch.object(type(server), 'fetch_url') as fetch:
        server._set_downtime('web1', 'HTTP', 'me', 'maintenance', 1,
                             '2026-12-11 21:00:00', '2026-12-12 00:00:00', 3, 0)
    cgi_data = fetch.call_args.kwargs['cgi_data']
    assert cgi_data['cmd_typ'] == '56'
    assert cgi_data['fixed'] == 1
    assert cgi_data['end_time'] == '2026-12-12 00:00:00'
    assert cgi_data['hours'] == 3


def test_duration_between_start_and_end():
    us = '%m-%d-%Y %H:%M:%S'
    assert downtime_duration('12-11-2026 21:00:00', '12-12-2026 00:30:00', us) == (3, 30)
    # started minutes are counted, the suggested start has seconds
    assert downtime_duration('12-11-2026 21:00:17', '12-11-2026 23:00:00', us) == (2, 0)
    # an end before the start leaves nothing
    assert downtime_duration('12-11-2026 21:00:00', '12-11-2026 20:00:00', us) == (0, 0)
    # still being typed
    assert downtime_duration('12-11-2026 21:00:00', '12-11-2026 2', us) is None


def test_zabbix_format_without_seconds():
    date_format = detect_monitor_date_format('2026-12-11 21:00', '2026-12-11 23:00', now=NOW)
    assert downtime_end_time('2026-12-11 21:00', 3, 30, date_format) == '2026-12-12 00:30'


DIALOG_SCRIPT = '''
import sys
from Nagstamon.config import conf
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
from PyQt6.QtTest import QTest
from Nagstamon.qui import dialogs
dialog = dialogs.downtime
w = dialog.window
start, end = w.input_lineedit_start_time, w.input_lineedit_end_time
hours, minutes = w.input_spinbox_duration_hours, w.input_spinbox_duration_minutes

def type_into(field, text):
    field.selectAll()
    QTest.keyClicks(field, text)

def shown():
    return start.text(), end.text(), hours.value(), minutes.value()

def check(*expected):
    assert shown() == expected, shown()

for suffix in (':00', ''):
    hours.setValue(2), minutes.setValue(0)
    dialog.set_start_end('2026-12-25 21:00' + suffix, '2026-12-25 23:00' + suffix)
    # end -> duration, the typed text is kept
    type_into(end, '2026-12-26 00:45' + suffix)
    check('2026-12-25 21:00' + suffix, '2026-12-26 00:45' + suffix, 3, 45)
    # duration -> end
    hours.setValue(1)
    check('2026-12-25 21:00' + suffix, '2026-12-25 22:45' + suffix, 1, 45)
    # start -> end, the duration stays
    type_into(start, '2026-12-25 22:00' + suffix)
    check('2026-12-25 22:00' + suffix, '2026-12-25 23:45' + suffix, 1, 45)
# unknown format: nothing is calculated
dialog.set_start_end('n/a', 'n/a')
type_into(end, 'x')
check('n/a', 'x', 1, 45)
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_dialog_keeps_times_and_duration_in_line(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', DIALOG_SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
