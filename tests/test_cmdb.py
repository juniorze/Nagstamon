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
B-092 configuration items read from GLPI: only GET, paged, cached with its age, a failure keeps what was known
"""

import pytest

from Nagstamon.cmdb import Cache, describe, read_glpi, REFRESH_SECONDS, STALE_SECONDS


def computer(number):
    return {'id': number, 'name': f'Host{number}', 'serial': f'S{number}', 'otherserial': '',
            'locations_id': 'Datacenter A', 'states_id': 'Production', 'users_id_tech': 'ana',
            'groups_id_tech': 'Linux team', 'comment': 'x' * 900, 'date_mod': '2026-12-01 10:00:00',
            'password_field_nobody_wants': 'never'}


class FakeGlpi:
    def __init__(self, total=3, fail_on=None):
        self.total, self.fail_on, self.asked = total, fail_on, []

    def __call__(self, method, url, headers):
        self.asked.append((method, url, dict(headers)))
        if self.fail_on and self.fail_on in url:
            raise OSError('connection reset')
        if url.endswith('/initSession/'):
            assert headers['Authorization'] == 'user_token U' and headers['App-Token'] == 'A'
            return 200, {}, {'session_token': 'S1'}
        if url.endswith('/killSession/'):
            return 200, {}, {}
        assert headers['Session-Token'] == 'S1'
        start, end = map(int, url.split('range=')[1].split('&')[0].split('-'))
        rows = [computer(number) for number in range(start, min(end + 1, self.total))]
        return 206 if end + 1 < self.total else 200, {'Content-Range': f'{start}-{end}/{self.total}'}, rows


def test_reads_every_page_only_with_get_and_ends_the_session():
    glpi = FakeGlpi(total=3)
    items = read_glpi('https://glpi.example/apirest.php', 'A', 'U', send=glpi, page=2)
    assert sorted(items) == ['host0', 'host1', 'host2']
    assert {method for method, *_ in glpi.asked} == {'GET'}
    assert glpi.asked[-1][1].endswith('/killSession/')
    # only the fields which are needed, short
    item = items['host1']
    assert 'password_field_nobody_wants' not in item and len(item['comment']) <= 200
    assert item['groups_id_tech'] == 'Linux team' and 'expand_dropdowns=true' in glpi.asked[1][1]


def test_session_is_ended_also_after_a_failure():
    glpi = FakeGlpi(fail_on='Computer')
    with pytest.raises(OSError):
        read_glpi('https://glpi.example/apirest.php', 'A', 'U', send=glpi)
    assert glpi.asked[-1][1].endswith('/killSession/')


def test_cache_keeps_items_on_failure_and_tells_the_age(tmp_path):
    clock = [1000.0]
    cache = Cache(tmp_path, clock=lambda: clock[0])
    assert cache.is_due()
    cache.store({'host1': {'name': 'Host1', 'serial': 'S1', 'locations_id': 'A', 'states_id': 'Production',
                           'groups_id_tech': 'Linux team'}})
    assert not cache.is_due()
    clock[0] += REFRESH_SECONDS
    assert cache.is_due()
    cache.store(None, 'timeout')
    item, stale, error = cache.find('HOST1')
    assert item['serial'] == 'S1' and error == 'timeout'
    # a new cache of the same folder knows it after a restart
    again = Cache(tmp_path, clock=lambda: clock[0])
    assert again.find('host1')[0]['serial'] == 'S1'
    clock[0] += STALE_SECONDS
    text = describe(*again.find('host1'), age=again.age())
    assert 'OLD' in text and 'S1' in text and 'Linux team' in text
    assert describe(None, False, '', age=10) == 'Not in the CMDB.'


def test_refresh_only_when_switched_on_and_never_waits(tmp_path, monkeypatch):
    import threading
    from types import SimpleNamespace
    from Nagstamon import cmdb
    monkeypatch.setattr(cmdb, 'caches', {})
    started = threading.Event()
    monkeypatch.setattr(cmdb, 'read_glpi', lambda *arguments: started.wait(5) and {'h': {'name': 'h'}})
    conf = SimpleNamespace(cmdb_enabled=False, cmdb_url='https://glpi.example/apirest.php', cmdb_app_token='',
                           cmdb_user_token='U', configdir=str(tmp_path))
    cmdb.refresh(conf)
    assert not (tmp_path / cmdb.CACHE_FILE).exists()
    conf.cmdb_enabled = True
    cmdb.refresh(conf)
    # the collection went on while GLPI is still being read
    assert cmdb.reading.locked()
    started.set()
    for _ in range(50):
        if not cmdb.reading.locked():
            break
        threading.Event().wait(0.1)
    assert cmdb.get_cache(tmp_path).find('H')[0] == {'name': 'h'}
