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
Synthetic monitor of the demonstration, see Nagstamon/demo.py - only registered in a demonstration
"""

import datetime

from Nagstamon.demo import make_alerts
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers.Generic import GenericServer


class DemoServer(GenericServer):
    TYPE = 'Demo'
    HAS_ATTEMPTS = False
    # nothing is ever sent anywhere
    MENU_ACTIONS = []
    BROWSER_URLS = {'monitor': '$MONITOR$', 'hosts': '$MONITOR$', 'services': '$MONITOR$', 'history': '$MONITOR$'}

    def init_config(self):
        """
        nothing to prepare
        """

    def init_http(self):
        """
        never connects to anything
        """

    def _get_status(self):
        new_hosts = {}
        now = datetime.datetime.now()
        for host_name, service, status, message in make_alerts(self.name):
            host = new_hosts.get(host_name)
            if host is None:
                host = new_hosts[host_name] = GenericHost()
                host.name, host.server, host.status, host.status_type = host_name, self.name, 'UP', 'hard'
            item = host
            if service:
                item = host.services[service] = GenericService()
                item.host, item.name, item.server, item.status_type = host_name, service, self.name, 'hard'
            item.status, item.status_information = status, f'[demo] {message}'
            item.duration, item.attempt = '12m 30s', '3/3'
            item.last_check = now.strftime('%Y-%m-%d %H:%M:%S')
        self.new_hosts = new_hosts
        return Result()

    def open_monitor(self, host, service=''):
        """
        there is no monitor to open
        """
