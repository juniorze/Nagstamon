"""
text of an alert must never become a part of a command - only harmless made-up values here
"""
import json
import os
import subprocess
import sys

import pytest

from Nagstamon.custom_actions import event_command, fill, policy_warnings

VALUES = {'HOST': 'web01', 'SERVICE': 'Disk /var', 'STATUS-INFO': '95 % used', 'USERNAME': 'bob', 'PASSWORD': 'p&ss'}
HOSTILE = ['x & echo INJECTED', 'x" & echo INJECTED & "', 'x | echo INJECTED', 'x\necho INJECTED', '%OS%', '$(echo INJECTED)',
           '`echo INJECTED`', "x' ; echo INJECTED ; '", 'x ^& echo INJECTED', '> injected.txt']


def test_placeholders_are_filled():
    assert fill('ssh $USERNAME$@$HOST$ $UNKNOWN$', VALUES) == 'ssh bob@web01 $UNKNOWN$'
    assert fill('http://x/?s=$$SERVICE$$&h=$HOST$', VALUES) == 'http://x/?s=Disk%20/var&h=web01'
    assert fill('$HOST$$SERVICE$', VALUES) == 'web01Disk /var'


@pytest.mark.parametrize('command', [False, True])
def test_value_is_not_searched_for_placeholders(command):
    values = dict(VALUES, HOST='$PASSWORD$', **{'STATUS-INFO': '$$PASSWORD$$'})
    assert 'p&ss' not in fill('$HOST$ $STATUS-INFO$', values, command=command)


def test_own_values_stay_as_they_are():
    assert fill('"$PASSWORD$"', VALUES, command=True) == '"p&ss"'


@pytest.mark.parametrize('quotes', ['"', ''])
@pytest.mark.parametrize('value', HOSTILE)
def test_alert_text_does_not_start_anything(tmp_path, value, quotes):
    script = tmp_path / 'args.py'
    script.write_text('import json, sys; print(json.dumps(sys.argv[1:]))')
    template = f'"{sys.executable}" "{script}" {quotes}$STATUS-INFO${quotes}'
    for command in (fill(template, {'STATUS-INFO': value}, command=True),
                    event_command(template.replace('$STATUS-INFO$', '$EVENT$'), [value], '|')):
        if os.name == 'nt':
            # cmd.exe removes the outer quotes the same way as with Popen(string, shell=True)
            result = subprocess.run(command, shell=True, capture_output=True, text=True, cwd=tmp_path)
        else:
            result = subprocess.run(['/bin/sh', '-c', command], capture_output=True, text=True, cwd=tmp_path)
        # exactly the output of the script and nothing else
        arguments = json.loads(result.stdout)
        assert 'Windows_NT' not in arguments
        assert [path.name for path in tmp_path.iterdir()] == ['args.py']


def test_alert_text_is_no_option():
    assert fill('ssh $HOST$', {'HOST': '-oProxyCommand=x'}, command=True) == 'ssh _oProxyCommand=x'


def test_separator_of_the_user_is_kept():
    assert event_command('tool "$EVENTS$"', ['a|b', 'c'], '|') == 'tool "a_b|c"'


def test_policy_warnings():
    assert policy_warnings('browser', 'http://$HOST$/$PASSWORD$') == []
    assert policy_warnings('command', 'ssh $HOST$ "$SERVICE$"') == []
    assert len(policy_warnings('command', 'tool $STATUS-INFO$')) == 1
    assert len(policy_warnings('command', 'tool -p $PASSWORD$')) == 1


@pytest.mark.skipif(os.name != 'nt', reason='quoting of Windows')
def test_backslash_at_the_end_does_not_join_arguments(tmp_path):
    script = tmp_path / 'args.py'
    script.write_text('import json, sys; print(json.dumps(sys.argv[1:]))')
    start = f'"{sys.executable}" "{script}"'
    for command in (fill(f'{start} "$SERVICE$" "$HOST$"', {'SERVICE': 'Disk C:\\', 'HOST': 'srv1'}, command=True),
                    event_command(f'{start} "$EVENTS$" "srv1"', ['Disk C:\\'], '|')):
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        assert json.loads(result.stdout) == ['Disk C:\\', 'srv1']
    assert fill('tool $SERVICE$ x', {'SERVICE': 'C:\\'}, command=True) == 'tool C:\\ x'
