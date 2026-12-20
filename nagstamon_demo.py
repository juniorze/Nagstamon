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
Nagstamon as a demonstration: synthetic monitors in a throwaway profile, see Nagstamon/demo.py

python nagstamon_demo.py

Nothing leaves the computer, no program is started and the real profile is never read. Closing removes the profile.
"""

import runpy
import sys
from pathlib import Path

from Nagstamon import demo

if __name__ == '__main__':
    folder = demo.make_profile()
    demo.activate(folder)
    print(f'Demonstration in {folder}, removed when it ends.', flush=True)
    sys.argv = [sys.argv[0], str(folder)]
    try:
        runpy.run_path(str(Path(__file__).with_name('nagstamon.py')), run_name='__main__')
    finally:
        demo.finish()
