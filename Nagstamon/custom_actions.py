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
Command lines of custom actions and notification actions.

They are written by the user and run in a shell, so the text of an alert, which comes from
the outside, must never be able to become a part of the command.

No GUI imports here.
"""

import os
import re
from urllib.parse import quote

# these come from the monitor, everything else from the own configuration
ALERT_VALUES = ('HOST', 'SERVICE', 'ADDRESS', 'STATUS-INFO', 'STATUS', 'DURATION')
# the ones which usually contain spaces
TEXT_VALUES = ('SERVICE', 'STATUS-INFO')

# characters with a meaning for cmd.exe even inside of quotes, or ending the quotes
CMD_UNSAFE = re.compile(r'[&|<>^%!"\x00-\x1f]')
POSIX_UNSAFE = re.compile(r'''[&|<>^%!"'`$\\;()*?\[\]{}~#\x00-\x1f]''')

PLACEHOLDER = re.compile(r'\$(\$[A-Z-]+\$)\$|(\$[A-Z-]+\$)')


def clean_for_shell(value):
    """
    replace everything a shell could interpret, a value should not be taken as an option either
    """
    value = (CMD_UNSAFE if os.name == 'nt' else POSIX_UNSAFE).sub('_', str(value))
    return '_' + value[1:] if value.startswith('-') else value


def keep_quote(value, rest):
    """
    a backslash right before a closing quote would take the quote as text and join the next argument on Windows
    """
    if os.name == 'nt' and rest.startswith('"'):
        value += '\\' * (len(value) - len(value.rstrip('\\')))
    return value


def fill(template, values, command=False):
    """
    replace $NAME$ by its value and $$NAME$$ by its URL-quoted value, all at once, so a value
    containing $PASSWORD$ stays just that text
    """
    def replace(match):
        name = (match.group(1) or match.group(2)).strip('$')
        if name not in values:
            return match.group(0)
        value = str(values[name])
        if command and name in ALERT_VALUES:
            value = clean_for_shell(value)
            if not match.group(1):
                value = keep_quote(value, template[match.end():])
        return quote(value) if match.group(1) else value

    return PLACEHOLDER.sub(replace, template)


def event_command(template, events, separator):
    """
    command line for notification actions, where $EVENT$ and $EVENTS$ mean the same
    """
    text = separator.join(clean_for_shell(event) for event in events)
    return re.sub(r'\$EVENTS?\$', lambda match: keep_quote(text, template[match.end():]), template)


def policy_warnings(action_type, template):
    """
    what the user should know before saving an action
    """
    if action_type.lower() != 'command':
        return []
    warnings = []
    if '$PASSWORD$' in template:
        warnings.append('$PASSWORD$ makes the monitor password visible to other programs while the command runs.')
    unquoted = [name for name in TEXT_VALUES
                if any(template[:match.start()].count('"') % 2 == 0
                       for match in re.finditer(re.escape(f'${name}$'), template))]
    if unquoted:
        names = ' and '.join(f'${name}$' for name in unquoted)
        warnings.append(f'Put {names} into double quotes, otherwise spaces split the value into several arguments.')
    return warnings
