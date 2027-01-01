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
What the ticket window of an alert does, without Qt: draft, create once, link an existing ticket, comment

Works with every configured ticket system (Jira, GLPI, ServiceNow). Nothing is written without the user pressing a
button and confirming it. Every write goes through itsm_writes.py, with a key of the system, the alert and the number of
its ticket, so pressing twice or a lost answer never makes a second ticket.

No GUI imports here.
"""

import hashlib

from Nagstamon.desk_options import DESKS, make_adapter, needed
from Nagstamon.itsm import (COMMENT, CREATE, Draft, ItsmError, MAX_TITLE, Policy, READ, REOPEN, RESOLVE, TicketRef,
                            TRANSITIONS)
from Nagstamon.itsm_writes import get_writes
from Nagstamon.log_sanitizer import sanitize
from Nagstamon.ticket_links import get_links

MAX_MESSAGE = 4000
# platform: (name, options which are needed)
SYSTEMS = {'jira': ('Jira', ('jira_url', 'jira_email', 'jira_token', 'jira_project')),
           'glpi': ('GLPI', ('glpi_url', 'glpi_user_token')),
           'servicenow': ('ServiceNow', ('servicenow_url', 'servicenow_user', 'servicenow_password')),
           # B-158 to B-164
           **{platform: (name, needed(platform)) for platform, (name, _) in DESKS.items()}}
POLICY = Policy(frozenset({CREATE, COMMENT}))


def is_set_up(conf, platform):
    return all(str(getattr(conf, option, '') or '').strip() for option in SYSTEMS[platform][1])


def available(conf):
    return [platform for platform in SYSTEMS if is_set_up(conf, platform)]


def get_adapter(conf, platform='jira', send=None):
    if platform not in SYSTEMS or not is_set_up(conf, platform):
        raise ItsmError('invalid', f'{SYSTEMS.get(platform, (platform,))[0]} is not set up: Settings, Integrations.')
    if platform == 'jira':
        from Nagstamon.itsm_jira import JiraAdapter
        return JiraAdapter(conf.jira_url, conf.jira_email, conf.jira_token, conf.jira_project, conf.jira_issue_type,
                           send=send)
    if platform == 'glpi':
        from Nagstamon.itsm_glpi import GlpiAdapter
        return GlpiAdapter(conf.glpi_url, conf.glpi_app_token, conf.glpi_user_token, send=send,
                           entity=conf.glpi_entity, category=conf.glpi_category, group=conf.glpi_group)
    if platform in DESKS:
        return make_adapter(conf, platform, send)
    from Nagstamon.itsm_servicenow import ServiceNowAdapter
    return ServiceNowAdapter(conf.servicenow_url, conf.servicenow_user, conf.servicenow_password, send=send,
                             group=conf.servicenow_group)


def make_draft(monitor, host, service, status, message, duration=''):
    target = f'{service} on {host}' if service else host
    title = f'{status} {target}'[:MAX_TITLE]
    lines = [f'Monitor: {monitor}', f'Host: {host}'] + ([f'Service: {service}'] if service else []) + \
            [f'State: {status}'] + ([f'Since: {duration}'] if duration else []) + \
            ['', sanitize(str(message or ''))[:MAX_MESSAGE], '', 'Opened with Nagstamon.']
    return title, '\n'.join(lines)


def create(conf, alert, title, text, by, platform='jira', send=None):
    """
    result of the write - the ticket is linked to the alert as soon as it is confirmed
    """
    adapter = get_adapter(conf, platform, send)
    links = get_links(conf.configdir)
    number = len(links.get(alert)) + 1
    # the first system keeps its keys of before
    writes = get_writes(conf.configdir)
    key = writes.retry_key(f'{platform}:{":".join(alert)}:{number}')
    result = writes.write(adapter, POLICY, CREATE, key, payload=Draft(title.strip(), text), actor=by, origin='window')
    if result.ok and result.ticket:
        try:
            url = adapter.read(result.ticket).url
        except ItsmError:
            # the ticket exists, its address comes with the next reading, see ticket_sync.py
            url = ''
        links.add(alert, result.ticket, url, by)
    return result


def link(conf, alert, ticket_id, by, platform='jira', send=None):
    """
    a ticket which exists already - it has to be readable
    """
    adapter = get_adapter(conf, platform, send)
    ticket_id = str(ticket_id).strip()
    ref = adapter.ref(ticket_id.upper() if platform == 'jira' else ticket_id)
    adapter.require(READ)
    ticket = adapter.read(ref)
    added = get_links(conf.configdir).add(alert, ticket.ref, ticket.url, by)
    return ticket, added


def comment(conf, ticket_key, text, by, send=None):
    ref = TicketRef.from_key(ticket_key)
    adapter = get_adapter(conf, ref.platform, send)
    digest = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()[:16]
    return get_writes(conf.configdir).write(adapter, POLICY, COMMENT, f'{ref.platform}-comment:{ticket_key}:{digest}',
                                            target=ref, payload=text, actor=by, origin='window')


def can(conf, ticket_key, operation):
    try:
        ref = TicketRef.from_key(ticket_key)
        return ref.platform in available(conf) and operation in get_adapter(conf, ref.platform).capabilities
    except (ItsmError, ValueError):
        return False


def can_resolve(conf, ticket_key):
    return can(conf, ticket_key, RESOLVE)


def transition(conf, ticket_key, operation, text, by, send=None):
    """
    B-144 resolve, close or reopen, only after somebody confirmed it - never called by the policy itself
    """
    ref = TicketRef.from_key(ticket_key)
    adapter = get_adapter(conf, ref.platform, send)
    if operation == REOPEN and adapter.read(ref).state == 'closed':
        raise ItsmError('forbidden', f'{ref.id} is closed and is never opened again: create a new ticket.')
    # every transition is a write of its own, the same one twice is found as done
    links = get_links(conf.configdir)
    done = max((link.get('transitions', 0) for _, link in links.all() if link['ticket'] == ticket_key), default=0)
    key = f'{ref.platform}-{operation}:{ticket_key}:{done}'
    result = get_writes(conf.configdir).write(adapter, Policy(frozenset({operation})), operation, key, target=ref,
                                              payload=text, actor=by, origin='window')
    if result.ok:
        from Nagstamon.auto_tickets import get_auto_tickets
        get_auto_tickets(conf.configdir).done(ticket_key)
        links.update_all(ticket_key, by, state=TRANSITIONS[operation][0], transitions=done + 1)
    return result


def resolve(conf, ticket_key, text, by, send=None):
    return transition(conf, ticket_key, RESOLVE, text, by, send)


def create_related(conf, alert, previous_key, title, text, by, send=None):
    """
    B-144 the problem is back and the ticket is closed: a new one which names the old one
    """
    previous = TicketRef.from_key(previous_key)
    result = create(conf, alert, title, f'{text}\n\nRelated to the earlier ticket {previous.id}.', by,
                    previous.platform, send)
    if result.ok:
        from Nagstamon.auto_tickets import get_auto_tickets
        get_auto_tickets(conf.configdir).done(previous_key)
        get_links(conf.configdir).update(alert, result.ticket.key, related=previous_key)
    return result


def read(conf, ticket_key, send=None):
    ref = TicketRef.from_key(ticket_key)
    return get_adapter(conf, ref.platform, send).read(ref)
