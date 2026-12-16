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
Operational priority P1 to P5 out of impact and urgency

- the impact comes from the first rule of the user which fits to monitor, host and service, without one it is medium
- the urgency comes from the status the monitor reports, which itself never gets changed

The rules are stored as JSON text in nagstamon.conf. No GUI imports here.
"""

from functools import lru_cache
import json
import re

IMPACTS = ('high', 'medium', 'low')
DEFAULT_IMPACT = 'medium'
PATTERNS = ('monitor', 'host', 'service')
PRIORITIES = (1, 2, 3, 4, 5)
MAX_RULES = 200

# what is not known might be bad
URGENCIES = {'INFORMATION': 'low', 'WARNING': 'medium', 'AVERAGE': 'medium', 'UNKNOWN': 'medium'}
MATRIX = {'high': {'high': 1, 'medium': 2, 'low': 3},
          'medium': {'high': 2, 'medium': 3, 'low': 4},
          'low': {'high': 3, 'medium': 4, 'low': 5}}


def is_rule(rule):
    if not isinstance(rule, dict) or rule.get('impact') not in IMPACTS or \
            not all(isinstance(rule.get(key), str) for key in PATTERNS):
        return False
    try:
        return all(re.compile(rule[key]) for key in PATTERNS)
    except re.error:
        return False


@lru_cache(8)
def load_rules(text):
    """
    the order counts, so one broken rule makes all of them useless
    """
    try:
        rules = json.loads(text)
    except (TypeError, ValueError):
        return ()
    return tuple(rules) if isinstance(rules, list) and all(is_rule(rule) for rule in rules) else ()


def save_rules(rules):
    return json.dumps([{key: rule[key] for key in (*PATTERNS, 'impact')} for rule in rules], ensure_ascii=False) \
        if rules else ''


def find_problem(rules):
    """
    what the user has to correct, empty if all is fine
    """
    for number, rule in enumerate(rules, 1):
        for key in PATTERNS:
            try:
                re.compile(rule[key])
            except re.error as error:
                return f'Rule {number}: the expression for the {key} can not be used: {error}.'
    return ''


def decide(rules, monitor, host, service, status):
    """
    priority and the reason for it
    """
    impact, source = DEFAULT_IMPACT, 'no rule fits'
    for number, rule in enumerate(rules, 1):
        if all(not rule[key] or re.search(rule[key], value)
               for key, value in (('monitor', monitor), ('host', host), ('service', service))):
            impact, source = rule['impact'], f'rule {number}'
            break
    urgency = URGENCIES.get(status, 'high')
    priority = MATRIX[impact][urgency]
    return priority, f'P{priority}: {impact} impact ({source}) and {urgency} urgency ({status})'
