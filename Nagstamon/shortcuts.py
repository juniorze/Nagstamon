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
Keyboard shortcuts of the window, changed ones are stored as JSON text in nagstamon.conf

No GUI imports here: this module must stay importable without Qt.
"""

import json
import re

# key: text and default - an empty one switches the shortcut off
SHORTCUTS = {'search': ('Search', 'Ctrl+F'),
             'refresh': ('Refresh', 'F5'),
             'next_monitor': ('Go to the next monitor', 'F6'),
             'details': ('Show or hide details', 'Ctrl+I'),
             'monitor': ('Open alert in monitor', 'Ctrl+O'),
             'comments': ('Show comments', 'Ctrl+M'),
             'acknowledge': ('Acknowledge', 'Ctrl+K'),
             'downtime': ('Downtime', 'Ctrl+D'),
             'recheck': ('Recheck', 'Ctrl+R'),
             'snooze': ('Snooze', 'Ctrl+S'),
             'pin': ('Pin or unpin', 'Ctrl+P')}

# used by tables, text fields and the operating system
RESERVED = {'ctrl+a', 'ctrl+c', 'ctrl+v', 'ctrl+x', 'ctrl+y', 'ctrl+z', 'alt+f4', 'ctrl+ins', 'shift+ins'}


def find_key_problem(keys):
    """
    why these keys can not be used, empty if they can
    """
    keys = keys.lower()
    if not keys:
        return ''
    if ', ' in keys:
        return 'only one key combination is possible'
    if keys in RESERVED:
        return 'it is reserved'
    if 'ctrl+alt+' in keys:
        return 'some keyboards use Ctrl+Alt as AltGr to write characters'
    if not re.fullmatch(r'(shift\+)?f\d+|(ctrl|alt|meta)\+.+', keys):
        return 'it needs Ctrl, Alt or a function key'
    return ''


def find_problem(shortcuts):
    """
    first key which can not be used as chosen and the reason, None if all are fine
    """
    used = {}
    # tell about the changed one if it collides with a default
    for key in sorted(shortcuts, key=lambda name: shortcuts[name] != SHORTCUTS[name][1]):
        keys = shortcuts[key].lower()
        problem = find_key_problem(keys)
        if not problem and keys in used:
            problem = f'it is used twice, also for "{SHORTCUTS[used[keys]][0]}"'
        if problem:
            return key, problem
        if keys:
            used[keys] = key
    return None


def load_shortcuts(text):
    """
    keys of all shortcuts, unusable ones are replaced by their default
    """
    try:
        stored = json.loads(text)
    except (TypeError, ValueError):
        stored = {}
    shortcuts = {}
    for key, keys in stored.items() if isinstance(stored, dict) else ():
        if key in SHORTCUTS and isinstance(keys, str) and find_problem({**shortcuts, key: keys}) is None:
            shortcuts[key] = keys
    used = {keys.lower() for keys in shortcuts.values()}
    return {key: shortcuts.get(key, '' if default.lower() in used else default)
            for key, (_, default) in SHORTCUTS.items()}


def save_shortcuts(shortcuts):
    changed = {key: keys for key, keys in shortcuts.items() if keys != SHORTCUTS[key][1]}
    return json.dumps(changed) if changed else ''
