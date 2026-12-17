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
Evidence about an alert before anything is done

Every check only reads. There are no others than these ones, and one which is not declared by the runbook is denied.

No GUI imports here: this module must stay importable without Qt.
"""

from collections import Counter
import sys
import threading
import time

from Nagstamon.agent_api import find_services, source_state
from Nagstamon.log_sanitizer import print_exc, sanitize

SECONDS = 20
MAX_LINES, MAX_LINE = 50, 500


class Unavailable(Exception):
    """
    the check could not find out anything
    """


def find_alert(servers, target):
    """
    server and item of an alert, the item is None if it is over
    """
    monitor, host, service = target
    server = servers.get(monitor)
    if server is None or not getattr(server, 'enabled', True):
        raise Unavailable('the monitor is unknown or switched off')
    item = server.hosts.get(host)
    if item is not None and service:
        found = find_services(item, service)
        if len(found) > 1:
            raise Unavailable('more than one problem of this host has this name')
        item = found[0][1] if found else None
    elif item is not None and item.status in ('', 'UP'):
        item = None
    return server, item


def check_alert(context):
    server, item = find_alert(context['servers'], context['target'])
    state = source_state(server)
    lines = [] if state == 'OK' else [f'The monitor is not up to date: {state}']
    if item is None:
        return lines + ['The monitor does not report this alert anymore.']
    lines.append(f'{item.status} for {item.duration or "an unknown time"}, attempt {item.attempt or "unknown"}')
    for name, value in (('acknowledged', item.acknowledged), ('in downtime', item.scheduled_downtime)):
        lines.append(f'{name}: {"yes" if value else "no"}')
    return lines + [str(item.status_information)]


def check_host(context):
    server, _ = find_alert(context['servers'], context['target'])
    monitor, name, service = context['target']
    host = server.hosts.get(name)
    others = [] if host is None else [
        f'{item.status} {item.get_service_name()}: {item.status_information}' for item in list(host.services.values())
        if item.get_service_name() != service and item.status != 'OK']
    if host is not None and service and host.status not in ('', 'UP'):
        others.insert(0, f'{host.status} {name}: {host.status_information}')
    return others or ['No other alert of this host.']


def check_comments(context):
    server, _ = find_alert(context['servers'], context['target'])
    if not server.HAS_COMMENTS:
        raise Unavailable('this monitor has no comments')
    comments = server.get_comments(*context['target'][1:])
    if comments is None:
        raise Unavailable('the monitor did not tell its comments')
    return [f'{comment.date} {comment.author}: {comment.text}' for comment in comments] or ['No comments.']


def check_history(context):
    from Nagstamon.history import describe, get_history
    if context['conf'].history_enabled is not True:
        raise Unavailable('the history is switched off')
    events = get_history(context['conf'].configdir).timeline(*context['target'])
    return [describe(event) for event in events][-MAX_LINES:] or ['Nothing is known from before.']


def check_system(context):
    from Nagstamon.catalog import describe, load
    catalog = load(context['conf'].configdir)
    system, problem = catalog.find(*context['target'])
    if system is None:
        return [problem or 'The alert belongs to no system.']
    alerts = [(server.name, host.name, service.get_service_name(), service.status)
              for server in list(context['servers'].values()) for host in list(server.hosts.values())
              for service in list(host.services.values()) if service.status != 'OK']
    alerts += [(server.name, host.name, '', host.status) for server in list(context['servers'].values())
               for host in list(server.hosts.values()) if host.status not in ('', 'UP')]
    open_alerts = Counter(found['id'] for found, _ in (catalog.find(*alert[:3]) for alert in alerts) if found)
    lines = [f'{describe(system)}, {open_alerts[system["id"]]} open alerts']
    lines += [f'depends on {describe(catalog.by_id[name])}, {open_alerts[name]} open alerts'
              for name in catalog.causes(system['id'])]
    return lines


# name: (what it tells, method, where it comes from)
CHECKS = {'alert': ('State of the alert', check_alert, 'last collection'),
          'host': ('Other alerts of the host', check_host, 'last collection'),
          'comments': ('Comments', check_comments, 'asked the monitor'),
          'history': ('History', check_history, 'history of this Nagstamon'),
          'system': ('System and what it depends on', check_system, 'catalog and last collection')}


def diagnose(wanted, declared, servers, conf, target, seconds=SECONDS, checks=CHECKS, clock=time.time):
    """
    results in the order of wanted: {'check', 'title', 'state', 'source', 'time', 'lines'}
    state is ok, failed, denied or timeout - one which does not work never stops the others
    """
    results, threads = [], []
    context = {'servers': servers, 'conf': conf, 'target': tuple(target)}
    for name in wanted:
        title, method, source = checks.get(name, (name, None, ''))
        result = {'check': name, 'title': title, 'state': 'timeout', 'source': source, 'time': clock(),
                  'lines': ['No answer in time.']}
        results.append(result)
        if method is None or name not in declared:
            result.update(state='denied', lines=['The runbook does not declare this check.' if method else
                                                 'There is no such check.'])
            continue
        thread = threading.Thread(target=run, args=(method, context, result), name='nagstamon-diagnostic', daemon=True)
        thread.start()
        threads.append(thread)
    end = time.monotonic() + seconds
    for thread in threads:
        thread.join(max(0, end - time.monotonic()))
    # one which is late must not change what was already shown
    return [dict(result) for result in results]


def run(method, context, result):
    try:
        lines = [sanitize(' '.join(str(line).split()))[:MAX_LINE] for line in method(context)]
        found = {'state': 'ok', 'lines': lines[:MAX_LINES] +
                 ([f'and {len(lines) - MAX_LINES} more'] if len(lines) > MAX_LINES else [])}
    except Unavailable as error:
        found = {'state': 'failed', 'lines': [str(error)]}
    except Exception as error:
        print_exc(file=sys.stdout)
        found = {'state': 'failed', 'lines': [sanitize(f'{type(error).__name__}: {error}')[:MAX_LINE]]}
    result.update(found)


def describe_results(results):
    lines = []
    for result in results:
        moment = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(result['time']))
        lines.append(f'{result["title"]} - {result["state"]}' +
                     (f' ({result["source"]}, {moment})' if result['source'] else f' ({moment})'))
        lines += [f'    {line}' for line in result['lines']]
    return '\n'.join(lines)
