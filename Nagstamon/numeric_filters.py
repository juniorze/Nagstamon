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
Filters which compare the duration and the number of attempts of an alert with a limit

An alert without a readable value is never hidden. No GUI imports here.
"""

import re

OPERATORS = {'less': lambda value, limit: value < limit,
             'more': lambda value, limit: value > limit}
UNITS = {'minutes': 60, 'hours': 3600, 'days': 86400}

# the first letters tell enough: 5m, 5 min and 5 minutes are the same
SECONDS = {'w': 604800, 'd': 86400, 'h': 3600, 'm': 60, 's': 1}
DURATION_PART = r'(\d+)(?:\.\d+)?\s*(w|weeks?|d|days?|h|hrs?|hours?|m|mins?|minutes?|s|secs?|seconds?)'
DURATION = re.compile(rf'\s*(?:{DURATION_PART}(?:\s+|$))+')
ATTEMPT = re.compile(r'\s*(\d+)\s*(?:/\s*\d+.*)?')


def duration_seconds(text):
    """
    seconds of a duration like '1d 2h 3m 4s' or '45 min', None if there is none
    """
    text = str(text or '')
    if not DURATION.fullmatch(text):
        return None
    return sum(int(number) * SECONDS[unit[0]] for number, unit in re.findall(DURATION_PART + r'(?=\s|$)', text))


def current_attempt(text):
    """
    2 for an attempt like '2/3', None if there is none
    """
    found = ATTEMPT.fullmatch(str(text or ''))
    return int(found.group(1)) if found else None


def is_hidden(value, operator, limit, unit=1):
    if value is None or unit is None or operator not in OPERATORS or not str(limit).isdecimal():
        return False
    return OPERATORS[operator](value, int(limit) * unit)


def duration_is_hidden(duration, conf):
    return conf.filter_duration_enabled is True and \
        is_hidden(duration_seconds(duration), conf.filter_duration_operator, conf.filter_duration_value,
                  UNITS.get(conf.filter_duration_unit))


def attempt_is_hidden(attempt, conf):
    return conf.filter_attempt_enabled is True and \
        is_hidden(current_attempt(attempt), conf.filter_attempt_operator, conf.filter_attempt_value)
