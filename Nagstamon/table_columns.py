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
Order and visibility of the alert table columns, stored as one string in nagstamon.conf:
column keys in display order, hidden ones prefixed with '-', e.g. 'status,host,-attempt'

No GUI imports here: this module must stay importable without Qt.
"""

# flag icons (acknowledged, downtime, new...) always accompany the column they belong to
COLUMNS = ('host', 'service', 'status', 'priority', 'sla', 'stage', 'responsible', 'customer', 'system', 'tags',
           'last_check', 'duration', 'attempt',
           'status_information', 'alert_occurrences', 'comment')

# columns which have to be asked for: comments need extra requests to the monitor, the others something
# the user has to tell
HIDDEN_BY_DEFAULT = ('comment', 'priority', 'sla', 'stage', 'responsible', 'customer', 'system', 'tags')


def load_columns(text):
    """
    list of (key, visible) with every known column exactly once - unknown keys are dropped and
    columns missing in the stored value follow the one they follow by default, so older and newer configs stay usable
    """
    columns = {}
    for part in str(text or '').split(','):
        part = part.strip()
        key = part.lstrip('-')
        if key in COLUMNS and key not in columns:
            columns[key] = not part.startswith('-')
    order = list(columns)
    for number, key in enumerate(COLUMNS):
        if key not in columns:
            columns[key] = key not in HIDDEN_BY_DEFAULT
            order.insert(order.index(COLUMNS[number - 1]) + 1 if number else 0, key)
    # a table without any column would be useless
    if not any(columns.values()):
        return [(key, key not in HIDDEN_BY_DEFAULT) for key in COLUMNS]
    return [(key, columns[key]) for key in order]


def save_columns(columns):
    return ','.join(key if visible else f'-{key}' for key, visible in columns)


def is_shown(text, key):
    return (key, True) in load_columns(text)
