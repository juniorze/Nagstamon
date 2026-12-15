"""
an open dialog must stay reachable when the status window is requested - both used to lock up

The GUI boots in a subprocess with a throwaway configuration folder and the offscreen platform.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = '''
import os, sys
from Nagstamon.config import conf, Server
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.notification = conf.check_for_new_version = False
for mode in ('statusbar_floating', 'icon_in_systray', 'windowed', 'fullscreen'):
    setattr(conf, mode, mode == os.environ['MODE'])
server = Server()
server.name, server.type, server.enabled = 'fake', 'Nagios', True
server.monitor_url = server.monitor_cgi_url = 'http://127.0.0.1:9'
conf.servers['fake'] = server
from Nagstamon.qui import app, dialogs, statuswindow
from Nagstamon.qui.globals import statuswindow_properties
from Nagstamon.qui.qt import Qt

def request_status_window():
    for vbox in statuswindow.servers_vbox.children():
        vbox.server.all_ok, vbox.server.status = False, 'ERROR'
    if conf.icon_in_systray:
        statuswindow.show_window_systrayicon()
    else:
        statuswindow.show_window()

statuswindow.show()
dialog = dialogs.downtime
dialog.show()
request_status_window()
if conf.windowed:
    assert dialog.window.windowHandle().transientParent() is statuswindow.windowHandle()
else:
    # alerts are shown, but behind the dialog
    on_top = Qt.WindowType.WindowStaysOnTopHint
    assert statuswindow_properties.is_shown
    assert dialog.window.windowHandle().flags() & on_top
    # the dialog does not stay on top longer than necessary
    statuswindow.decrease_shown_timestamp()
    statuswindow.hide_window()
    assert not statuswindow_properties.is_shown
    assert dialog.window.isVisible()
    assert not dialog.window.windowHandle().flags() & on_top
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
@pytest.mark.parametrize('mode', ['icon_in_systray', 'statusbar_floating', 'windowed'])
def test_dialog_is_not_locked_by_status_window(tmp_path, mode):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', MODE=mode, PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
