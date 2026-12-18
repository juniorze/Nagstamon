"""
B-148 NagVis maps: read as text only, pictures checked by their bytes, unknown parts listed, circles shown
"""

import struct
import zlib

import pytest

from Nagstamon.nagvis_maps import (check_image, find_circles, get_state, import_map, list_maps, load_map, MapError,
                                   parse, remove_map)

CFG = """
# a map
define global {
    alias=Shop
    map_image=back.png
}
define host {
    host_name=web1
    x=100
    y=50
}
define service {
    host_name=db1
    service_description=disk
    x=200
    y=80
}
define map {
    map_name=inner
    x=10
    y=10
}
define line {
    x=1,50
    y=2,60
}
define textbox {
    text=<b>Hello</b>
    x=5
    y=5
}
define shape {
    icon=x.png
    x=1
    y=1
}
"""


def png(width=40, height=30):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + \
        chunk(b'IEND', b'')


def test_parse_lists_what_is_not_understood():
    found = parse(CFG)
    assert [element['kind'] for element in found['elements']] == ['host', 'service', 'map', 'line', 'textbox']
    assert found['elements'][4]['text'] == 'Hello'
    assert found['unsupported'] == ['shape in line 32']


def test_broken_cfg_is_refused():
    for text in ('define host {\nx=1\n', 'x=1\n', 'define host {\ndefine map {\n}\n}', '}'):
        with pytest.raises(MapError):
            parse(text)


def test_import_stores_map_and_picture(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'shop.cfg').write_text(CFG, encoding='utf-8')
    (source / 'back.png').write_bytes(png())
    config = tmp_path / 'config'
    data = import_map(source / 'shop.cfg', config)
    assert data['background'] == {'file': 'background.png', 'width': 40, 'height': 30}
    assert list_maps(config) == ['shop'] and load_map(config, 'shop')['alias'] == 'Shop'
    remove_map(config, 'shop')
    assert list_maps(config) == []


def test_picture_outside_the_folder_or_fake_is_refused(tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'secret.png').write_bytes(png())
    (tmp_path / 'sub' / 'a.cfg').write_text('define global {\nmap_image=../secret.png\n}\n', encoding='utf-8')
    with pytest.raises(MapError, match='folder'):
        import_map(tmp_path / 'sub' / 'a.cfg', tmp_path / 'config')
    (tmp_path / 'sub' / 'fake.png').write_text('<svg onload="x()"/>', encoding='utf-8')
    (tmp_path / 'sub' / 'b.cfg').write_text('define global {\nmap_image=fake.png\n}\n', encoding='utf-8')
    with pytest.raises(MapError, match='no PNG'):
        import_map(tmp_path / 'sub' / 'b.cfg', tmp_path / 'config')
    assert list_maps(tmp_path / 'config') == []


def test_giant_picture_is_refused(tmp_path):
    (tmp_path / 'big.png').write_bytes(png(9000, 10))
    with pytest.raises(MapError, match='pixels'):
        check_image(tmp_path / 'big.png')


def test_jpg_size_is_read(tmp_path):
    jpg = b'\xff\xd8' + b'\xff\xe0' + struct.pack('>H', 4) + b'ab' + b'\xff\xc0' + struct.pack('>HBHH', 11, 8, 20, 30) \
        + b'\x00' * 6
    (tmp_path / 'a.jpg').write_bytes(jpg)
    assert check_image(tmp_path / 'a.jpg') == ('jpg', 30, 20)


def test_states_and_circles(tmp_path):
    for name, inner in (('a', 'b'), ('b', 'a'), ('c', 'nowhere')):
        (tmp_path / f'{name}.cfg').write_text(f'define map {{\nmap_name={inner}\nx=1\ny=1\n}}\n'
                                              'define host {\nhost_name=web1\nx=2\ny=2\n}\n', encoding='utf-8')
        import_map(tmp_path / f'{name}.cfg', tmp_path / 'config')
    config = tmp_path / 'config'
    assert find_circles(config) == {'a', 'b'}
    alerts = [('zbx', 'web1', '', 'DOWN'), ('nag', 'web1', 'disk', 'WARNING')]
    host = {'kind': 'host', 'name': 'web1'}
    assert get_state(host, alerts) == 'down'
    assert get_state({'kind': 'service', 'name': 'web1', 'service': 'disk'}, alerts) == 'problem'
    assert get_state({'kind': 'host', 'name': 'other'}, alerts) == 'ok'
    assert get_state({'kind': 'map', 'name': 'a'}, alerts, config) == 'circle'
    assert get_state({'kind': 'map', 'name': 'c'}, alerts, config) == 'down'
    assert get_state({'kind': 'map', 'name': 'nowhere'}, alerts, config) == 'missing'


def test_manual_link_changes_what_an_element_shows(tmp_path):
    from Nagstamon.nagvis_maps import link_element
    (tmp_path / 'a.cfg').write_text('define host {\nhost_name=old-name\nx=1\ny=1\n}\n', encoding='utf-8')
    import_map(tmp_path / 'a.cfg', tmp_path / 'config')
    alerts = [('zbx', 'web1', '', 'DOWN')]
    element = load_map(tmp_path / 'config', 'a')['elements'][0]
    assert get_state(element, alerts) == 'ok'
    link_element(tmp_path / 'config', 'a', 0, 'web1', '')
    element = load_map(tmp_path / 'config', 'a')['elements'][0]
    assert (element['name'], element['linked_from']) == ('web1', 'old-name')
    assert get_state(element, alerts) == 'down'
    with pytest.raises(MapError):
        link_element(tmp_path / 'config', 'a', 5, 'x', '')
