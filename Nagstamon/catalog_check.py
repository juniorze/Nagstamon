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
Alerts which belong to no or to several systems, missing systems and how the processes are

No GUI imports: this module must stay importable without Qt.
"""

from Nagstamon.deploys import describe as describe_deploy, get_deploys
from Nagstamon.history import format_time

MAX_SHOWN = 200


def get_open_alerts(servers):
    """
    what the monitors told last, filters do not matter here
    """
    alerts = []
    for server in list(servers.values()):
        for host in list(server.hosts.values()):
            if host.status != 'UP':
                alerts.append((server.name, host.name, '', host.status))
            alerts.extend((server.name, host.name, service.get_service_name(), service.status)
                          for service in list(host.services.values()) if service.status != 'OK')
    return alerts


def describe_check(catalog, servers, config_dir):
    unknown, conflicts = [], []
    alerts = get_open_alerts(servers)
    for monitor, host, service, _ in alerts:
        system, problem = catalog.find(monitor, host, service)
        if system is None:
            name = f'{monitor}: {host} {service}'.rstrip()
            (conflicts if problem else unknown).append(f'{name} - {problem}' if problem else name)
    lines = []
    for title, entries in (
            (f'Open alerts of several systems, so they belong to none ({len(conflicts)})', conflicts),
            ('Dependencies on systems which do not exist', [f'{name}: {other}' for name, other in catalog.missing()]),
            ('Deploys of services which are no system of their environment', [
                f'{format_time(entry["time"])} {describe_deploy(entry)}'
                for entry in get_deploys(config_dir).unknown(catalog)]),
            (f'Open alerts without a system ({len(unknown)} of {len(alerts)})', unknown)):
        lines += [title] + [f'    {entry}' for entry in entries[:MAX_SHOWN] or ['none']] + \
                 ([f'    and {len(entries) - MAX_SHOWN} more'] if len(entries) > MAX_SHOWN else []) + ['']
    lines.append('Processes, estimated out of the open alerts')
    healthy = {server.name for server in servers.values() if server.source_state == 'OK'}
    enabled = {server.name for server in servers.values() if server.enabled}
    for entry in catalog.processes(alerts, healthy, enabled):
        lines.append(f'    {entry["process"]} ({entry["criticality"]}): {entry["state"]}')
        lines.extend(f'        {text}' for text in entry['evidence'][:10])
    return '\n'.join(lines)
