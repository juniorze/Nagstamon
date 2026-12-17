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

"""
Nagstamon without a window, for computers without a desktop or as base of a service

    python nagstamon_headless.py [config folder]

It needs a config folder which was set up with the window before, ~/.nagstamon if none is given. The window and this
one can not use the same folder at the same time. Qt is not needed.
"""

import importlib.util
import os
import socket
import sys


def main():
    arguments = sys.argv[1:]
    # the configuration itself ignores what it does not understand and would use the default folder
    if len(arguments) > 1 or arguments and arguments[0].startswith('-'):
        print(__doc__.strip())
        return 0 if arguments[0] in ('-h', '--help') else 2
    if arguments and not os.path.isfile(os.path.join(arguments[0], 'nagstamon.conf')):
        print(f'There is no nagstamon.conf in {arguments[0]}')
        return 2
    # same as in nagstamon.py
    if importlib.util.find_spec('truststore') is not None:
        import truststore
        truststore.inject_into_ssl()
    socket.setdefaulttimeout(30)

    from Nagstamon.config import conf
    from Nagstamon.helpers import lock_config_folder
    if not conf.unconfigured and not lock_config_folder(conf.configdir):
        print(f'An instance is already running this config ({conf.configdir})')
        return 1
    from Nagstamon.headless import main as run
    return run()


if __name__ == '__main__':
    code = main()
    if 'Nagstamon.helpers' in sys.modules:
        # without waiting for threads which are stuck in a request
        from Nagstamon.helpers import quit_process
        quit_process(code)
    sys.exit(code)
