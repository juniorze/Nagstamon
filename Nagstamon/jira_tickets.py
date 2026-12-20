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
What the Jira window of an alert does, without Qt: draft, create once, link an existing issue, comment

Nothing is written without the user pressing a button and confirming it. Every write goes through itsm_writes.py, with a
key of the alert and the number of its ticket, so pressing twice or a lost answer never makes a second issue.

No GUI imports here.
"""

import hashlib

from Nagstamon.itsm import COMMENT, CREATE, Draft, ItsmError, MAX_TITLE, Policy, READ, TicketRef
from Nagstamon.itsm_jira import JiraAdapter
from Nagstamon.itsm_writes import get_writes
from Nagstamon.log_sanitizer import sanitize
from Nagstamon.ticket_links import get_links

MAX_MESSAGE = 4000


def is_set_up(conf):
    return all(str(getattr(conf, option, '') or '').strip()
               for option in ('jira_url', 'jira_email', 'jira_token', 'jira_project'))


def get_adapter(conf, send=None):
    if not is_set_up(conf):
        raise ItsmError('invalid', 'Jira is not set up: Settings, Integrations, Jira.')
    return JiraAdapter(conf.jira_url, conf.jira_email, conf.jira_token, conf.jira_project, conf.jira_issue_type,
                       send=send)


def make_draft(monitor, host, service, status, message, duration=''):
    target = f'{service} on {host}' if service else host
    title = f'{status} {target}'[:MAX_TITLE]
    lines = [f'Monitor: {monitor}', f'Host: {host}'] + ([f'Service: {service}'] if service else []) + \
            [f'State: {status}'] + ([f'Since: {duration}'] if duration else []) + \
            ['', sanitize(str(message or ''))[:MAX_MESSAGE], '', 'Opened with Nagstamon.']
    return title, '\n'.join(lines)


def create(conf, alert, title, text, by, send=None):
    """
    (result of the write, ticket or None) - the issue is linked to the alert as soon as it is confirmed
    """
    adapter = get_adapter(conf, send)
    links = get_links(conf.configdir)
    number = len(links.get(alert)) + 1
    key = f'jira:{":".join(alert)}:{number}'
    result = get_writes(conf.configdir).write(adapter, Policy(frozenset({CREATE, COMMENT})), CREATE, key,
                                              payload=Draft(title.strip(), text), actor=by, origin='window')
    if result.ok and result.ticket:
        links.add(alert, result.ticket, f'{adapter.base}/browse/{result.ticket.id}', by)
    return result


def link(conf, alert, issue, by, send=None):
    """
    an issue which exists already - it has to be readable
    """
    adapter = get_adapter(conf, send)
    ref = adapter.ref(str(issue).strip().upper())
    adapter.require(READ)
    ticket = adapter.read(ref)
    added = get_links(conf.configdir).add(alert, ref, ticket.url, by)
    return ticket, added


def comment(conf, ticket_key, text, by, send=None):
    adapter = get_adapter(conf, send)
    ref = TicketRef.from_key(ticket_key)
    digest = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()[:16]
    return get_writes(conf.configdir).write(adapter, Policy(frozenset({CREATE, COMMENT})), COMMENT,
                                            f'jira-comment:{ticket_key}:{digest}', target=ref, payload=text,
                                            actor=by, origin='window')
