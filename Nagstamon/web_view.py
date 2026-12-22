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
How the page in the browser looks like, kept for the next time as JSON in the setting dashmanage_view

Only the look: neither searches nor chosen monitors, so nobody starts with a list where alerts are missing, and
nothing of the monitoring gets into it.

No GUI imports here.
"""

import json

# the same as in web/src
COLUMNS = ('status', 'priority', 'host', 'service', 'info', 'duration', 'responsible', 'stage', 'sla', 'tickets', 'last_check',
           'attempt', 'comment', 'monitor')
FIXED = {'status', 'host'}
CHOICES = {'theme': ('dark', 'light', 'night', 'contrast'), 'density': ('compact', 'comfortable', 'expanded'),
           'group': ('', 'host', 'monitor', 'status', 'incident')}


def is_valid(name, value):
    if name in CHOICES:
        return isinstance(value, str) and value in CHOICES[name]
    if name == 'reduced':
        return isinstance(value, bool)
    if name == 'columns':
        return isinstance(value, list) and all(isinstance(column, str) and column in COLUMNS for column in value) and \
            len(set(value)) == len(value) and FIXED <= set(value)
    if name == 'sorting':
        return isinstance(value, dict) and value.keys() == {'column', 'down'} and isinstance(value['column'], str) and \
            value['column'] in COLUMNS and isinstance(value['down'], bool)
    return False


def read(conf):
    """
    what is not known here, maybe from a newer version, is left out
    """
    try:
        view = json.loads(conf.dashmanage_view)
    except (ValueError, RecursionError):
        return {}
    return {name: value for name, value in view.items() if is_valid(name, value)} if isinstance(view, dict) else {}


def change(conf, view):
    """
    all of it, what is not mentioned is as usual again
    """
    if not isinstance(view, dict) or not all(is_valid(name, value) for name, value in view.items()):
        raise ValueError('unknown view')
    text = json.dumps(view) if view else ''
    if text != conf.dashmanage_view:
        conf.dashmanage_view = text
        conf.save_config()
    return view
