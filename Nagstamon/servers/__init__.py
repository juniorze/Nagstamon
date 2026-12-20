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

"""Module servers"""

import urllib.request
import urllib.error
import urllib.parse

from collections import OrderedDict

# load only the server types supported by this build
# (Nagios-focused fork: Nagios, Zabbix, Dynatrace and alerts sent by other programs)
from Nagstamon.servers.NagiosXI import NagiosXIServer
from Nagstamon.servers.Nagios import NagiosServer
from Nagstamon.servers.Zabbix import ZabbixServer
from Nagstamon.servers.ZabbixProblemBased import ZabbixProblemBasedServer
from Nagstamon.servers.Dynatrace import DynatraceServer
from Nagstamon.servers.External import ExternalServer

from Nagstamon.config import conf

from Nagstamon.helpers import STATES


# dictionary for servers
servers = OrderedDict()

# contains dict with available server classes
# key is type of server, value is server class
# used for automatic config generation
# and holding this information in one place
SERVER_TYPES = OrderedDict()

# server types of upstream Nagstamon which are not part of this build - actions bound to
# one of them must stay hidden instead of being shown for every server
REMOVED_SERVER_TYPES = frozenset(('Alertmanager', 'Centreon', 'Checkmk Multisite', 'Icinga',
                                  'Icinga2API', 'IcingaDBWeb', 'IcingaDBWebNotifications',
                                  'IcingaWeb2', 'LibreNMS', 'Livestatus', 'Monit', 'Monitos3',
                                  'monitos4x', 'op5Monitor', 'Opsview', 'Prometheus',
                                  'SNAG-View 3', 'Sensu', 'SensuGo', 'Thruk', 'Zenoss'))


def register_server(server):
    """
    Once new server class is created, should be registered with this function
    for being visible in config and accessible in application.
    """
    if server.TYPE not in SERVER_TYPES:
        SERVER_TYPES[server.TYPE] = server


def get_enabled_servers():
    """
    list of enabled servers which connections outside should be used to check
    """
    # other threads read while the window changes the servers
    return [x for x in list(servers.values()) if x.enabled is True]


def get_worst_status():
    """
    get the worst status of all servers
    """
    worst_status = 'UP'
    for server in get_enabled_servers():
        worst_status_current = server.get_worst_status_current()
        if STATES.index(worst_status_current) > STATES.index(worst_status):
            worst_status = worst_status_current
        del worst_status_current
    return worst_status


def get_status_count():
    """
    get all states of all servers and count them
    """
    state_count = {'UNKNOWN': 0,
                   'INFORMATION': 0,
                   'WARNING': 0,
                   'AVERAGE': 0,
                   'HIGH': 0,
                   'CRITICAL': 0,
                   'DISASTER': 0,
                   'UNREACHABLE': 0,
                   'DOWN': 0}
    for server in get_enabled_servers():
        state_count['UNKNOWN'] += server.unknown
        state_count['INFORMATION'] += server.information
        state_count['WARNING'] += server.warning
        state_count['AVERAGE'] += server.average
        state_count['HIGH'] += server.high
        state_count['CRITICAL'] += server.critical
        state_count['DISASTER'] += server.disaster
        state_count['UNREACHABLE'] += server.unreachable
        state_count['DOWN'] += server.down

    return state_count


def get_unasked():
    """
    find out if there is any server whose status is not known yet, so nobody can say that all is OK
    """
    return any(server.source_state == 'UNKNOWN' for server in get_enabled_servers())


def get_errors():
    """
    find out if any server has any error, used by statusbar error label
    """
    for server in get_enabled_servers():
        if server.has_error:
            return True
            break

    # return default value
    return False


def create_server(server=None):
    """
    create server from config
    """
    if server.type not in SERVER_TYPES:
        print(f'Server type not supported by this build, skipped: {server.type}')
        return
    # give argument servername so CentreonServer could use it for initializing MD5 cache
    new_server = SERVER_TYPES[server.type](name=server.name)
    # apparently somewhat hacky but at the end works - might be used for others than Centreon as well
    if hasattr(new_server, 'ClassServerReal'):
        new_server = new_server.ClassServerReal(name=server.name)
    new_server.type = server.type
    new_server.enabled = server.enabled
    new_server.monitor_url = server.monitor_url
    new_server.monitor_cgi_url = server.monitor_cgi_url
    new_server.username = server.username
    new_server.password = server.password
    new_server.use_proxy = server.use_proxy
    new_server.use_proxy_from_os = server.use_proxy_from_os
    new_server.proxy_address = server.proxy_address
    new_server.proxy_username = server.proxy_username
    new_server.proxy_password = server.proxy_password
    new_server.authentication = server.authentication
    # The default timeout setting was increased to 30 seconds, but the old value of 10 seconds
    # will always be returned back coming from config file.
    # To avoid this mess it is now hardcoded to 30 seconds and the old value is not used anymore.
    #new_server.timeout = server.timeout
    new_server.timeout = 30

    # SSL/TLS
    new_server.ignore_cert = server.ignore_cert
    new_server.custom_cert_use = server.custom_cert_use
    new_server.custom_cert_ca_file = server.custom_cert_ca_file
    new_server.client_cert_file = server.client_cert_file
    new_server.client_key_file = server.client_key_file

    # ECP authentication
    new_server.idp_ecp_endpoint = server.idp_ecp_endpoint

    # Centreon-style autologin fields are still read by the authentication dialog
    new_server.use_autologin = server.use_autologin
    new_server.autologin_key = server.autologin_key

    # Zabbix
    new_server.use_description_name_service = server.use_description_name_service

    # server's individual preparations for HTTP connections (for example cookie creation)
    # is done in GetStatus() method of monitor
    if server.enabled is True:
        new_server.enabled = True

    # start with high thread counter so server update thread does not have to wait
    new_server.thread_counter = conf.update_interval_seconds

    # debug
    if conf.debug_mode is True:
        new_server.debug(server=server.name, debug="Created server.")

    return new_server


# moved registration process here because of circular dependencies
servers_list = [DynatraceServer,
                ExternalServer,
                NagiosServer,
                NagiosXIServer,
                ZabbixProblemBasedServer,
                ZabbixServer]

for server in servers_list:
    register_server(server)

# the synthetic monitor exists only in a demonstration, see Nagstamon/demo.py
from Nagstamon import demo
if demo.ACTIVE:
    from Nagstamon.servers.Demo import DemoServer
    register_server(DemoServer)

# create servers
for server in conf.servers.values():
    created_server = create_server(server)
    if created_server is not None:
        servers[server.name] = created_server


