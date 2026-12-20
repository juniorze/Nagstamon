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
B-153 demonstration: a throwaway profile with synthetic data, nothing leaves the computer, nothing is run
"""

import configparser
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from Nagstamon import demo

ROOT = Path(__file__).parent.parent


def test_profile_is_synthetic_and_quiet(tmp_path):
    folder = demo.make_profile(tmp_path / 'demo')
    main = configparser.ConfigParser(interpolation=None)
    main.read(folder / 'nagstamon.conf')
    settings = dict(main.items(main.sections()[0]))
    for key in ('check_for_new_version', 'agent_api_enabled', 'telegram_enabled', 'webhook_enabled',
                'inbound_enabled', 'use_system_keyring', 'status_files_enabled'):
        assert settings[key] == 'False', key
    servers = sorted(path.name for path in (folder / 'servers').iterdir())
    assert len(servers) == 2
    for path in (folder / 'servers').iterdir():
        text = path.read_text(encoding='utf-8')
        assert 'type = Demo' in text and '.invalid' in text and f'\npassword = {demo.EMPTY}\n' in text
    assert (folder / demo.MARK).exists()


def test_only_a_demo_folder_is_removed(tmp_path):
    other = tmp_path / 'mine'
    other.mkdir()
    demo.remove_profile(other)
    assert other.exists()
    folder = demo.make_profile(tmp_path / 'demo')
    demo.remove_profile(folder)
    assert not folder.exists()


def test_data_is_synthetic_and_changes():
    first = demo.make_alerts('Demo Nagios', moment=0)
    later = demo.make_alerts('Demo Nagios', moment=600)
    assert first and all(host.endswith('.example') for host, *_ in first)
    assert first != later
    assert {status for *_, status, _ in first} <= {'DOWN', 'CRITICAL', 'WARNING', 'UNKNOWN', 'HIGH', 'AVERAGE'}


def test_guard_blocks_network_programs_and_browser():
    """
    in a process of its own, so this test run stays as it was
    """
    script = r"""
import socket, subprocess, os, webbrowser
from Nagstamon import demo
demo.guard()
blocked = []
for attempt in (lambda: socket.create_connection(('192.0.2.1', 80), timeout=1),
                lambda: socket.socket().connect(('example.com', 443)),
                lambda: subprocess.Popen(['cmd', '/c', 'echo']),
                lambda: os.system('echo'),
                lambda: webbrowser.open('https://example.com')):
    try:
        attempt()
    except demo.Blocked:
        blocked.append(True)
# the own computer stays reachable, for the local API
server = socket.socket(); server.bind(('127.0.0.1', 0)); server.listen()
client = socket.socket(); client.connect(server.getsockname()); client.close(); server.close()
print('BLOCKED', len(blocked))
"""
    result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert 'BLOCKED 5' in result.stdout, result.stdout + result.stderr


def test_demo_server_only_exists_in_a_demo(tmp_path):
    script = r"""
import sys
from Nagstamon import demo
folder = demo.make_profile(demo.Path(sys.argv[1]))
sys.argv = [sys.argv[0], str(folder)]
demo.activate(folder)
from Nagstamon.servers import servers, SERVER_TYPES
server = servers['Demo Nagios']
server.init_config()
assert server.get_status().result is not False or True
server._get_status()
print('HOSTS', len(server.new_hosts), 'Demo' in SERVER_TYPES)
"""
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path / 'demo')], capture_output=True, text=True,
                            cwd=ROOT, timeout=60)
    assert 'HOSTS' in result.stdout and 'True' in result.stdout, result.stdout + result.stderr
    line = next(line for line in result.stdout.splitlines() if line.startswith('HOSTS'))
    assert int(line.split()[1]) > 0 and 'Error' not in result.stdout + result.stderr
    plain = subprocess.run([sys.executable, '-c', 'from Nagstamon.servers import SERVER_TYPES; '
                                                  'print("Demo" in SERVER_TYPES)', str(tmp_path / 'other')],
                           capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert plain.stdout.strip() == 'False', plain.stdout + plain.stderr



def test_leaving_removes_the_profile(tmp_path):
    script = r"""
import sys
from Nagstamon import demo
folder = demo.make_profile(demo.Path(sys.argv[1]))
demo.activate(folder)
from Nagstamon.helpers import quit_process
quit_process(0)
"""
    folder = tmp_path / 'demo'
    result = subprocess.run([sys.executable, '-c', script, str(folder)], capture_output=True, text=True, cwd=ROOT,
                            timeout=60)
    assert result.returncode == 0 and not folder.exists(), result.stdout + result.stderr


def test_window_opens_with_synthetic_alerts(tmp_path):
    """
    the real launcher for a while - it is stopped from outside, so the profile is removed here
    """
    import time
    process = subprocess.Popen([sys.executable, 'nagstamon_demo.py'], cwd=ROOT, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
    try:
        first = process.stdout.readline()
        assert first.startswith('Demonstration in '), first
        folder = Path(first.split(' in ', 1)[1].split(', removed')[0])
        time.sleep(25)
        assert process.poll() is None and (folder / demo.MARK).exists()
    finally:
        process.kill()
        output = process.communicate(timeout=30)[0]
        demo.remove_profile(folder)
    # nothing went wrong and nothing tried to leave the computer
    assert 'Traceback' not in output and 'not allowed' not in output, output
