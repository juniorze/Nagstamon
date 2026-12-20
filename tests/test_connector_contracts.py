"""
docs/fork/CONECTORES.md has to tell what the connectors really do
"""

from pathlib import Path
import re

import pytest

from Nagstamon.servers import SERVER_TYPES
from test_source_state import conf, make_server

ROOT = Path(__file__).parent.parent
SOURCES = {'Nagios': ('servers/Nagios.py',),
           'Zabbix': ('servers/Zabbix.py', 'comments.py'),
           'ZabbixProblemBased': ('servers/ZabbixProblemBased.py', 'comments.py'),
           'Dynatrace': ('servers/Dynatrace.py',),
           'External': ('servers/External.py',),
           'Nagios XI': ('servers/NagiosXI.py',)}
FIELDS = ('Estado', 'Ações', 'Leitura', 'Escrita', 'Dados coletados', 'Permissões', 'Versões conferidas', 'Limites')
ZABBIX_METHOD = r"""['"]((?:apiinfo|user|trigger|problem|event|maintenance|hostinterface|host|history)\.[a-zA-Z]+)['"]"""


def section(kind):
    text = (ROOT / 'docs/fork/CONECTORES.md').read_text(encoding='utf-8')
    return re.search(rf'^## {kind}\n(.*?)(?=^## )', text, re.S | re.M).group(1)


def field(kind, name):
    return re.search(rf'^- \*\*{name}:\*\* (.*)$', section(kind), re.M).group(1)


def source(kind):
    return ''.join((ROOT / 'Nagstamon' / name).read_text(encoding='utf-8') for name in SOURCES[kind])


def test_every_connector_has_a_contract():
    assert set(SERVER_TYPES) == set(SOURCES)


@pytest.mark.parametrize('kind', SOURCES)
def test_contract_is_complete(kind):
    for name in FIELDS:
        assert field(kind, name)


@pytest.mark.parametrize('kind', SOURCES)
def test_actions_are_the_offered_ones(kind):
    server = make_server(server_type=kind)
    conf.servers.pop('fake', None)
    told = field(kind, 'Ações').rstrip('.')
    assert ([] if told == 'nenhuma' else told.split(', ')) == list(server.MENU_ACTIONS)


@pytest.mark.parametrize('kind', ('Zabbix', 'ZabbixProblemBased'))
def test_every_used_method_is_told(kind):
    # both of them read the list of problems there
    assert 'get_problems(' in source(kind)
    used = set(re.findall(ZABBIX_METHOD, source(kind))) | {'problem.get'}
    # the series of an alert are asked by a module both of them share
    assert 'read_zabbix(' in source(kind)
    used |= set(re.findall(ZABBIX_METHOD, (ROOT / 'Nagstamon/metric_series.py').read_text(encoding='utf-8')))
    told = set(re.findall(r'`([a-z]+\.[a-zA-Z]+)`', field(kind, 'Leitura') + field(kind, 'Escrita')))
    assert used == told


def test_every_used_page_is_told():
    generic = (ROOT / 'Nagstamon/servers/Generic.py').read_text(encoding='utf-8')
    used = set(re.findall(r'/(\w+\.cgi)', source('Nagios') + re.sub(r'BROWSER_URLS = \{.*?\}', '', generic, flags=re.S)))
    assert used == set(re.findall(r'`(\w+\.cgi)`', field('Nagios', 'Leitura') + field('Nagios', 'Escrita')))


def test_limits_are_the_real_ones():
    from Nagstamon.servers import Dynatrace
    from Nagstamon.zabbix_api import CHUNKS
    assert str(Dynatrace.PAGE_SIZE) in section('Dynatrace') and str(Dynatrace.MAX_PAGES) in section('Dynatrace')
    assert Dynatrace.LOOKBACK == 'now-30d' and '30 dias' in section('Dynatrace')
    assert str(CHUNKS['trigger.get']) in section('Zabbix') and str(CHUNKS['problem.get']) in section('Zabbix')
