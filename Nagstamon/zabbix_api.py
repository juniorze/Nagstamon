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
What both Zabbix connectors have to know about the API: tokens, errors and big lists

No GUI imports here: this module must stay importable without Qt.
"""

from packaging import version

from Nagstamon.table_columns import is_shown

# how many objects are asked for at once, Zabbix gets slow or runs out of memory with too many
CHUNKS = {'trigger.get': 200, 'problem.get': 1000, 'hostinterface.get': 200}

# API tokens exist since
TOKEN_VERSION = '5.4'
# since this version the token and the session belong into the header, before into the request
HEADER_VERSION = '6.4'


def is_older(api_version, than):
    return version.parse(api_version) < version.parse(than)


def chunks(entries, method):
    size = CHUNKS[method]
    for start in range(0, len(entries), size):
        yield entries[start:start + size]


def find_token_problem(token, api_version):
    """
    why a token can not work at all, empty if it might
    """
    if not token:
        return 'The API token is missing.'
    if is_older(api_version, TOKEN_VERSION):
        return f'API tokens need Zabbix {TOKEN_VERSION} or newer, this is {api_version}.'
    return ''


def is_missing_permission(text):
    return 'no permissions to call' in text.lower()


def describe_error(text, uses_token):
    """
    text for the user and if another token would help - the API answers with HTTP 200 whatever happens
    """
    text = text.strip()
    if uses_token:
        if 'token expired' in text.lower():
            return 'The API token has expired.', True
        if 'not authorized' in text.lower() or 're-login' in text.lower():
            return 'The API token is not valid.', True
    if is_missing_permission(text):
        return f'Zabbix refused it, the permission is missing: {text}', False
    return f'Zabbix: {text}', False


def choose_problem(problems):
    """
    which of several open problems of the same trigger is shown - an acknowledged one must not hide the others
    """
    return max(problems, key=lambda problem: (problem['acknowledged'] == '0', int(problem['eventid'])))


def wanted_tags():
    """
    tags are only asked for if the user wants to see them
    """
    from Nagstamon.config import conf
    return {'selectTags': 'extend'} if is_shown(conf.table_columns, 'tags') else {}


def read_tags(trigger):
    return tuple(f'zabbix:{tag["tag"]}' + (f'={tag["value"]}' if tag.get('value') else '')
                 for tag in trigger.get('tags') or ())


def get_problems(request, parameters):
    """
    all current problems in parts - new ones always get higher numbers, so nothing is lost or comes twice
    """
    size, problems, first = CHUNKS['problem.get'], [], None
    while True:
        part = request('problem.get', {**parameters, 'sortfield': ['eventid'], 'sortorder': 'ASC', 'limit': size,
                                       **({} if first is None else {'eventid_from': first})})
        problems.extend(part)
        if len(part) < size:
            return problems
        first = str(int(part[-1]['eventid']) + 1)
