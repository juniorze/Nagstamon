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
B-156 the name of an operator from Microsoft Graph, cached for a day, never needed to work
"""

from types import SimpleNamespace

from Nagstamon.graph_names import GraphNames, operator_name


class Graph:
    def __init__(self, status=200):
        self.status, self.asked = status, []

    def __call__(self, url, headers, data):
        self.asked.append(url)
        if 'oauth2' in url:
            return 200, {'access_token': 'AT', 'expires_in': 3600}
        return self.status, {'displayName': 'Ana Souza'} if self.status == 200 else {'error': {'code': 'denied'}}


def conf(tmp_path, **others):
    return SimpleNamespace(**{'configdir': str(tmp_path), 'graph_names_enabled': True,
                              'graph_names_domain': 'example.com', 'mail_graph_tenant': 't', 'mail_graph_client': 'c',
                              'mail_graph_secret': 'S', **others})


def test_name_is_read_once_and_cached(tmp_path):
    graph = Graph()
    clock = [1000.0]
    names = GraphNames(tmp_path, get=graph, clock=lambda: clock[0])
    settings = conf(tmp_path)
    assert names.name(settings, 'ana') == 'Ana Souza'
    assert graph.asked[-1].endswith('/users/ana%40example.com?$select=displayName')
    names.name(settings, 'ana')
    assert sum('/users/' in url for url in graph.asked) == 1
    assert GraphNames(tmp_path, get=graph, clock=lambda: clock[0]).cached('ana') == 'Ana Souza'
    clock[0] += 2 * 86400
    names.name(settings, 'ana')
    assert sum('/users/' in url for url in graph.asked) == 2


def test_refused_or_off_gives_the_login(tmp_path):
    assert GraphNames(tmp_path, get=Graph(403)).name(conf(tmp_path), 'ana') == 'ana'
    assert operator_name(conf(tmp_path, graph_names_enabled=False), 'ana') == 'ana'
