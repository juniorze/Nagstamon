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
Named filters and workspaces, stored as JSON text in nagstamon.conf

A filter is everything which decides about the alerts to be shown, a workspace additionally knows the look of
the window. Both consist only of the settings listed here, so credentials never get into them.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import re

from Nagstamon.numeric_filters import OPERATORS, UNITS
from Nagstamon.table_columns import COLUMNS

DEFAULT_WORKSPACE = 'Default'
MAX_NAME_LENGTH = 40

FLAGS = ('all_down_hosts', 'all_unreachable_hosts', 'all_unreachable_services', 'all_unknown_hosts',
         'all_flapping_hosts', 'all_unknown_services', 'all_information_services', 'all_warning_services',
         'all_average_services', 'all_high_services', 'all_critical_services', 'all_disaster_services',
         'all_flapping_services', 'acknowledged_hosts_services', 'hosts_services_disabled_notifications',
         'hosts_services_disabled_checks', 'hosts_services_maintenance', 'services_on_acknowledged_hosts',
         'services_on_down_hosts', 'services_on_hosts_in_maintenance', 'services_on_unreachable_hosts',
         'hosts_in_soft_state', 'services_in_soft_state', 'duration_enabled', 'attempt_enabled')
EXPRESSIONS = ('host', 'service', 'status_information', 'duration', 'attempt', 'groups')


def is_bool(value):
    return isinstance(value, bool)


def is_text(value):
    return isinstance(value, str)


def is_number(value):
    return type(value) is int and value >= 0


def is_expression(value):
    try:
        return is_text(value) and bool(re.compile(value))
    except re.error:
        return False


def is_one_of(*choices):
    return lambda value: value in choices if is_text(value) else False


def hidden_monitors(text):
    """
    names of the monitors which are not shown in the window
    """
    try:
        names = json.loads(text)
    except (TypeError, ValueError):
        return set()
    return set(names) if is_name_list(names) else set()


def is_name_list(names):
    return isinstance(names, list) and all(is_text(name) for name in names)


def is_monitors(value):
    try:
        return is_text(value) and is_name_list(json.loads(value))
    except ValueError:
        return False


# setting: default and check
FILTERS = {'search': ('', is_text),
           **{f'filter_{flag}': (False, is_bool) for flag in FLAGS},
           'filter_duration_operator': ('less', is_one_of(*OPERATORS)),
           'filter_duration_value': (5, is_number),
           'filter_duration_unit': ('minutes', is_one_of(*UNITS)),
           'filter_attempt_operator': ('less', is_one_of(*OPERATORS)),
           'filter_attempt_value': (2, is_number),
           **{f're_{name}_enabled': (False, is_bool) for name in EXPRESSIONS},
           **{f're_{name}_reverse': (False, is_bool) for name in EXPRESSIONS},
           **{f're_{name}_pattern': ('', is_expression) for name in EXPRESSIONS}}

WORKSPACES = {**FILTERS,
              'table_columns': ('', is_text),
              'default_sort_field': ('status', is_one_of(*COLUMNS)),
              'default_sort_order': ('descending', is_one_of('ascending', 'descending')),
              'details_panel': (False, is_bool),
              'hidden_monitors': ('[]', is_monitors)}


def normalize(key, value):
    """
    the settings dialog and older versions leave some values in another shape
    """
    default = WORKSPACES[key][0]
    if type(default) is int and str(value).isdecimal():
        return int(value)
    if is_text(default) and type(value) is int:
        return str(value)
    if key.startswith('default_sort_') and is_text(value):
        return value.lower().replace(' ', '_')
    return value


class SavedViews:
    """
    all filters or all workspaces
    """

    def __init__(self, config, key, settings):
        self.config, self.key, self.settings = config, key, settings

    def load(self):
        """
        everything which is stored, or None if it can not be read
        """
        text = getattr(self.config, self.key)
        if text == '':
            return {}
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def store(self, data):
        setattr(self.config, self.key, json.dumps(data))

    def unreadable(self):
        return self.load() is None

    def names(self):
        return sorted(self.load() or {}, key=str.lower)

    def find_problem(self, values):
        """
        why these settings can not be used, empty if they can
        """
        if not isinstance(values, dict):
            return 'no settings'
        wrong = [key for key, (_, check) in self.settings.items() if key in values and not check(values[key])]
        return f'invalid {", ".join(wrong)}' if wrong else ''

    def problem(self, name):
        return self.find_problem((self.load() or {}).get(name))

    def current(self, search=''):
        """
        the settings as they are now
        """
        return {key: search if key == 'search' else normalize(key, getattr(self.config, key))
                for key in self.settings}

    def get(self, name):
        """
        settings of a stored view - missing ones get their default, so the result is always the same
        """
        values = (self.load() or {}).get(name)
        problem = self.find_problem(values)
        if problem:
            raise ValueError(f'"{name}" can not be used: {problem}')
        return {key: values.get(key, default) for key, (default, _) in self.settings.items()}

    def save(self, name, values):
        self.check_name(name)
        problem = self.find_problem(values)
        if problem:
            raise ValueError(f'The current settings can not be saved: {problem}')
        self.store({**(self.load() or {}), name: values})

    def check_name(self, name, *, new=False):
        if not name.strip() or name != name.strip() or len(name) > MAX_NAME_LENGTH or not name.isprintable():
            raise ValueError(f'A name needs 1 to {MAX_NAME_LENGTH} characters.')
        if new and name in (self.load() or {}):
            raise ValueError(f'"{name}" already exists.')

    def rename(self, name, new_name):
        self.check_name(new_name, new=True)
        self.store({new_name if key == name else key: values for key, values in self.load().items()})

    def remove(self, name):
        self.store({key: values for key, values in self.load().items() if key != name})

    def use(self, values):
        for key, value in values.items():
            if key != 'search':
                setattr(self.config, key, value)

    def apply(self, name):
        """
        returns the settings, because the text to be searched is not part of the configuration
        """
        values = self.get(name)
        self.use(values)
        return values

    def matching(self, search=''):
        """
        name of the stored view which is the same as the current settings
        """
        current = self.current(search)
        for name in self.names():
            if not self.problem(name) and self.get(name) == current:
                return name
        return ''
