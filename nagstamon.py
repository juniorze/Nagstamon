#!/usr/bin/env python3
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

import importlib.util
import os
import sys
import socket

# make sure to inject truststore into ssl very early
if importlib.util.find_spec('truststore') is not None:
    import truststore
    truststore.inject_into_ssl()

# fix/patch for https://bugs.launchpad.net/ubuntu/+source/nagstamon/+bug/732544
socket.setdefaulttimeout(30)

# the exe has no separate Python, so it serves MCP itself: nagstamon.exe --mcp [--config-dir PATH]
# checked before anything else, the MCP server must never load the GUI or the configuration
if __name__ == '__main__' and '--mcp' in sys.argv[1:]:
    import nagstamon_mcp
    nagstamon_mcp.main([arg for arg in sys.argv[1:] if arg != '--mcp'])
    sys.exit(0)

try:
    if __name__ == '__main__':
        from Nagstamon.config import (conf,
                                      debug_queue,
                                      OS,
                                      OS_WINDOWS)

        from Nagstamon.helpers import (is_translated_by_rosetta,
                                       lock_config_folder)

        # Acquire the lock
        if not lock_config_folder(conf.configdir):
            message = 'An instance is already running this config ({})'.format(conf.configdir)
            print(message)
            # the exe has no console, so without a dialog a second start just silently vanishes
            if OS == OS_WINDOWS:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, message + '\n\nClose the other Nagstamon '
                                                 'or start this one with another config folder.',
                                                 'Nagstamon', 0x30)
            sys.exit(1)

        # an Intel build started on Apple Silicon works, but slower and with subtle Qt
        # differences - saying so saves everybody from debugging the wrong download
        if is_translated_by_rosetta():
            message = 'Running the Intel build translated by Rosetta - ' \
                      'please use the ARM build for Apple Silicon Macs.'
            print(message)
            debug_queue.append(message)

        # get GUI
        from Nagstamon.qui import (app,
                                   check_version,
                                   statuswindow)
        from Nagstamon.qui.helpers import check_servers

        # ask for help if no servers are configured
        check_servers.check()

        # show and resize the status window
        statuswindow.show()
        if not conf.fullscreen:
            statuswindow.adjustSize()

        if conf.check_for_new_version is True:
            check_version.check(start_mode=True, parent=statuswindow)

        # local API for AI agents (MCP) - a failure here must never stop Nagstamon
        if conf.agent_api_enabled:
            try:
                from Nagstamon.agent_api import start_agent_api
                start_agent_api()
            except Exception:
                from Nagstamon.log_sanitizer import print_exc
                print_exc()

        # Telegram bot - same rule, never stop Nagstamon
        try:
            from Nagstamon.telegram_bot import apply_telegram
            apply_telegram()
        except Exception:
            from Nagstamon.log_sanitizer import print_exc
            print_exc()

        # alerts and events of other programs - same rule, never stop Nagstamon
        try:
            from Nagstamon.inbound import apply_inbound
            apply_inbound()
        except Exception:
            from Nagstamon.log_sanitizer import print_exc
            print_exc()

        # webhook - same rule, never stop Nagstamon
        try:
            from Nagstamon.notifier import apply_webhook
            apply_webhook()
        except Exception:
            from Nagstamon.log_sanitizer import print_exc
            print_exc()

        exit_code = app.exec()

        # leave without the Python and Qt teardown: a worker thread which is stuck in a
        # request running into the socket timeout cannot be stopped in time, and destroying
        # its QThread while it is still running makes Qt call qFatal() - see
        # https://github.com/HenriWahl/Nagstamon/issues/1055
        from Nagstamon.helpers import quit_process
        quit_process(exit_code)

except Exception as err:
    from Nagstamon.log_sanitizer import print_exc
    print_exc(file=sys.stdout)
