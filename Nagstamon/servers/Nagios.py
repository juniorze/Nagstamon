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

import json

from Nagstamon.comments import nagios_comments
from Nagstamon import monitor_inventory
from Nagstamon.monitor_relations import parse_nagios
from Nagstamon.servers.Generic import GenericServer


class NagiosServer(GenericServer):
    """
        object of Nagios server - when nagstamon will be able to poll various servers this
        will be useful
        As Nagios is the default server type all its methods are in GenericServer
    """

    TYPE = u'Nagios'
    HAS_COMMENTS = True

    def read_relations(self):
        """
        parents of the hosts, from the JSON CGI of Nagios 4 - only read
        """
        answer = self.fetch_url(f'{self.monitor_cgi_url}/objectjson.cgi?query=hostlist&details=true', giveback='raw')
        if answer.error or answer.status_code >= 400:
            raise RuntimeError(answer.error or f'HTTP {answer.status_code}')
        return parse_nagios(json.loads(answer.result))

    def read_inventory(self):
        """
        how many hosts and services are fine, from the JSON CGI of Nagios 4 - only read
        """
        answers = []
        for query in ('hostcount', 'servicecount'):
            answer = self.fetch_url(f'{self.monitor_cgi_url}/statusjson.cgi?query={query}', giveback='raw')
            if answer.error or answer.status_code >= 400:
                raise RuntimeError(answer.error or f'HTTP {answer.status_code}')
            answers.append(json.loads(answer.result))
        return monitor_inventory.parse_nagios(*answers)

    def read_healthy(self):
        """
        which hosts are up and which services are OK, from the JSON CGI of Nagios 4 - only read, only when asked
        """
        answers = []
        for query in ('hostlist&hoststatus=up', 'servicelist&servicestatus=ok'):
            answer = self.fetch_url(f'{self.monitor_cgi_url}/statusjson.cgi?query={query}', giveback='raw')
            if answer.error or answer.status_code >= 400:
                raise RuntimeError(answer.error or f'HTTP {answer.status_code}')
            answers.append(json.loads(answer.result))
        return monitor_inventory.parse_nagios_list(*answers)

    def _get_comments(self, items):
        # one page has the comments of all hosts and services
        answer = self.fetch_url(f'{self.monitor_cgi_url}/extinfo.cgi?type=3')
        if answer.error or answer.status_code >= 400:
            raise RuntimeError(answer.error or f'HTTP {answer.status_code}')
        return nagios_comments(answer.result)
