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
Linked tickets are read again now and then: their state, assignee and changes are known to Nagstamon

- only reads: a resolved or closed ticket never resolves, acknowledges or ends anything in a monitor
- every SYNC_SECONDS for a ticket, in a thread of its own after a collection, so a slow system never delays it
- closed tickets are read for one more day, then left as they are
- failures keep the last known state and tell their kind: login, network, permission, not found
- only refusals of this one ticket (permission or not found) lasting INACCESSIBLE_SECONDS mark it as inaccessible; the
  link stays and it is read again
- comments are not copied between the ticket system and Nagstamon: an internal note must never become public

No GUI imports here.
"""

import threading

from Nagstamon.itsm import ItsmError, TicketRef

SYNC_SECONDS = 300
INACCESSIBLE_SECONDS = 24 * 3600
CLOSED_SECONDS = 24 * 3600
REFUSALS = ('permission', 'not_found')


def is_due(link, now):
    if now - link.get('synced', 0) < SYNC_SECONDS:
        return False
    return not (link.get('state') == 'closed' and now - link.get('closed_at', now) >= CLOSED_SECONDS)


def sync(links, adapters, now):
    """
    reads what is due, returns the changes as texts - adapters is {(platform, instance): adapter}
    """
    changes = []
    for alert, link in links.all():
        if not is_due(link, now):
            continue
        ref = TicketRef.from_key(link['ticket'])
        adapter = adapters.get((ref.platform, ref.instance))
        if adapter is None:
            links.update(alert, link['ticket'], synced=now, error='The ticket system is not set up anymore.')
            continue
        try:
            ticket = adapter.read(ref)
        except ItsmError as error:
            fields = {'synced': now, 'error': f'{error.kind}: {error}'}
            if error.kind in REFUSALS:
                since = link.get('refused_since') or now
                fields['refused_since'] = since
                if now - since >= INACCESSIBLE_SECONDS and not link.get('inaccessible'):
                    fields['inaccessible'] = True
                    changes.append(f'{ref.id}: can not be read anymore')
            else:
                # the system is gone for a moment, that tells nothing about the ticket
                fields['refused_since'] = 0 if not link.get('refused_since') else link['refused_since']
            links.update(alert, link['ticket'], **fields)
            continue
        before = link.get('state')
        fields = {'synced': now, 'error': '', 'refused_since': 0, 'inaccessible': False, 'state': ticket.state,
                  'native': ticket.native_state, 'assignee': ticket.assignee, 'title': ticket.title}
        if ticket.state == 'closed' and before != 'closed':
            fields['closed_at'] = now
        if not link.get('url'):
            fields['url'] = ticket.url
        if before != ticket.state:
            changes.append(f'{ref.id}: ' + (f'{before} -> {ticket.state}' if before else ticket.state))
        elif link.get('assignee', '') != ticket.assignee and ticket.assignee:
            changes.append(f'{ref.id}: assigned to {ticket.assignee}')
        links.update(alert, link['ticket'], **fields)
    return changes


def describe_link(link, now):
    """
    one line for the details of the alert
    """
    ticket_id = TicketRef.from_key(link['ticket']).id
    state, native = link.get('state', ''), link.get('native', '')
    parts = [native, state if state != native.lower() else '', link.get('assignee', '')]
    text = f'{ticket_id} ' + (f'({", ".join(part for part in parts if part)}) ' if any(parts) else '') + link['url']
    if link.get('inaccessible'):
        text += ' - can not be read anymore'
    elif link.get('error'):
        text += f' - last reading failed, {link["error"].split(":")[0]}'
    if link.get('synced'):
        text += f', read {int((now - link["synced"]) // 60)} min ago'
    return text


reading = threading.Lock()


def refresh(conf, now):
    """
    called after a collection - reads in a thread of its own, never waits
    """
    from Nagstamon import tickets
    from Nagstamon.ticket_links import get_links
    links = get_links(conf.configdir)
    if not any(is_due(link, now) for _, link in links.all()) or not reading.acquire(blocking=False):
        return

    def run():
        try:
            adapters = {}
            for platform in tickets.available(conf):
                try:
                    adapter = tickets.get_adapter(conf, platform)
                    adapters[(adapter.platform, adapter.instance)] = adapter
                except ItsmError:
                    pass
            sync(links, adapters, now)
        except Exception:
            pass
        finally:
            reading.release()

    threading.Thread(target=run, name='ticket-sync', daemon=True).start()
