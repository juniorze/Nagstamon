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
Alerts which another program sends to this Nagstamon, see Nagstamon/inbound.py

There is nothing to connect to. The password of the monitor is the secret the messages are signed with, and the monitor
URL is only opened in the browser.
"""

import datetime

from Nagstamon.config import conf
from Nagstamon.helpers import (human_readable_duration_from_timestamp,
                               webbrowser_open)
from Nagstamon.inbound import get_store, MIN_SECRET, SERVER_TYPE
from Nagstamon.objects import (GenericHost,
                               GenericService,
                               Result)
from Nagstamon.servers.Generic import GenericServer


class ExternalServer(GenericServer):
    TYPE = SERVER_TYPE
    HAS_ATTEMPTS = False

    # whoever sends the alerts does not listen
    MENU_ACTIONS = ['Monitor']

    BROWSER_URLS = {'monitor': '$MONITOR$',
                    'hosts': '$MONITOR$',
                    'services': '$MONITOR$',
                    'history': '$MONITOR$'}

    def __init__(self, **kwds):
        GenericServer.__init__(self, **kwds)
        self.urls = {}

    def init_config(self):
        """
        nothing CGI-like to prepare
        """

    def init_http(self):
        """
        never connects to anything
        """

    def _get_status(self):
        if conf.inbound_enabled is not True:
            return Result(result='ERROR', error='Receiving alerts is switched off, see Settings, Integrations')
        if len(str(self.password or '')) < MIN_SECRET:
            return Result(result='ERROR', error=f'The secret of this source needs at least {MIN_SECRET} characters')
        alerts, silent, within = get_store(conf.configdir).get(self.name)
        if alerts is None:
            return Result(result='ERROR', error='Nothing was received from this source yet')
        if within is not None and silent > within:
            # what is known stays visible as not up to date
            return Result(result='ERROR', error=f'Nothing received for {round(silent / 60)} minutes, the source '
                                                f'promised to tell something every {round(within / 60)} minutes')
        new_hosts, urls = {}, {}
        for alert in sorted(alerts, key=lambda alert: (alert['started'], alert['id'])):
            host = new_hosts.get(alert['host'])
            if host is None:
                host = new_hosts[alert['host']] = GenericHost()
                host.name, host.server, host.status, host.status_type = alert['host'], self.name, 'UP', 'hard'
            name = alert['service']
            if name:
                if name in host.services:
                    # another alert of the same name stays one of its own
                    name = f'{name} ({alert["id"]})'
                item = host.services[name] = GenericService()
                item.host, item.name, item.server, item.status_type = host.name, name, self.name, 'hard'
            elif host.status != 'UP':
                # a host has only one line
                host.status_information += f' | {alert["status"]} {alert["message"]}'
                continue
            else:
                item = host
            item.status, item.status_information = alert['status'], alert['message']
            item.duration = human_readable_duration_from_timestamp(alert['started'])
            item.last_check = datetime.datetime.fromtimestamp(alert['time']).strftime('%Y-%m-%d %H:%M:%S')
            item.attempt = '1/1'
            item.acknowledged = alert['acknowledged']
            item.native_tags = tuple(f'external:{tag}' for tag in alert['tags'])
            urls[host.name, name] = alert['url']
        self.new_hosts, self.urls = new_hosts, urls
        return Result()

    def open_monitor(self, host, service=''):
        webbrowser_open(self.urls.get((host, service)) or self.monitor_url)
