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
Maps made with NagVis, imported to show the current states on a picture the team already knows

- the .cfg is only read as text, nothing in it is run and nothing is fetched from outside
- the background must be a PNG or JPG in the folder of the .cfg; its real type, size and dimensions are checked
- what is not understood is listed, never dropped in silence
- maps may name other maps; a circle among them is shown

Imported maps are stored in <configdir>/maps/<name>/ (map.json and the background). No GUI imports here.
"""

import json
from pathlib import Path
import re
import shutil
import struct

from Nagstamon.health import write_file

MAPS_FOLDER = 'maps'
MAX_CFG_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 8000
MAX_ELEMENTS = 5000
MAX_DEPTH = 10
KINDS = ('host', 'service', 'hostgroup', 'servicegroup', 'map', 'line', 'textbox')
NAME = re.compile(r'[\w.-]{1,80}')
DOWN_STATES = ('DOWN', 'UNREACHABLE', 'DISASTER', 'CRITICAL')


class MapError(Exception):
    """
    the text is meant for the user
    """


def parse(text):
    """
    {'global': {...}, 'elements': [...], 'unsupported': [...]} out of the text of a NagVis .cfg
    """
    sections, current = [], None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(('#', ';')):
            continue
        opened = re.fullmatch(r'define\s+(\w+)\s*\{', line)
        if opened:
            if current is not None:
                raise MapError(f'Line {number}: a section begins before the last one ended.')
            current = {'kind': opened.group(1).lower(), 'line': number, 'values': {}}
        elif line == '}':
            if current is None:
                raise MapError(f'Line {number}: "}}" without a section.')
            sections.append(current)
            current = None
        elif current is not None and '=' in line:
            key, value = line.split('=', 1)
            current['values'][key.strip().lower()] = value.strip()
        else:
            raise MapError(f'Line {number} can not be read.')
    if current is not None:
        raise MapError('The last section does not end.')
    found = {'global': {}, 'elements': [], 'unsupported': []}
    for section in sections:
        values, kind = section['values'], section['kind']
        if kind == 'global':
            found['global'].update(values)
        elif kind in KINDS:
            element = make_element(kind, values)
            if element:
                found['elements'].append(element)
            else:
                found['unsupported'].append(f'{kind} in line {section["line"]}: no name or position')
        else:
            found['unsupported'].append(f'{kind} in line {section["line"]}')
    if len(found['elements']) > MAX_ELEMENTS:
        raise MapError(f'More than {MAX_ELEMENTS} elements.')
    return found


def get_number(text):
    try:
        return max(0, min(MAX_PIXELS, int(float(text))))
    except (TypeError, ValueError):
        return None


def make_element(kind, values):
    if kind == 'line':
        xs, ys = values.get('x', '').split(','), values.get('y', '').split(',')
        points = [(get_number(x), get_number(y)) for x, y in zip(xs, ys)]
        if len(points) < 2 or any(None in point for point in points):
            return None
        return {'kind': 'line', 'points': points[:50]}
    x, y = get_number(values.get('x')), get_number(values.get('y'))
    if x is None or y is None:
        return None
    element = {'kind': kind, 'x': x, 'y': y}
    if kind == 'textbox':
        element['text'] = re.sub(r'<[^>]*>', '', values.get('text', ''))[:300]
        return element
    names = {'host': 'host_name', 'service': 'host_name', 'hostgroup': 'hostgroup_name',
             'servicegroup': 'servicegroup_name', 'map': 'map_name'}
    element['name'] = values.get(names[kind], '')[:200]
    if kind == 'service':
        element['service'] = values.get('service_description', '')[:200]
    return element if element['name'] else None


def check_image(path):
    """
    'png' or 'jpg' with width and height, by the bytes and not by the name
    """
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise MapError(f'The picture is bigger than {MAX_IMAGE_BYTES // 1024 // 1024} MB.')
    with open(path, 'rb') as file:
        head = file.read(64 * 1024)
    if head.startswith(b'\x89PNG\r\n\x1a\n') and head[12:16] == b'IHDR':
        kind, (width, height) = 'png', struct.unpack('>II', head[16:24])
    elif head.startswith(b'\xff\xd8'):
        kind, width, height = 'jpg', *get_jpg_size(head)
    else:
        raise MapError('The picture is no PNG or JPG.')
    if not (0 < width <= MAX_PIXELS and 0 < height <= MAX_PIXELS):
        raise MapError(f'The picture is bigger than {MAX_PIXELS} pixels or has no size.')
    return kind, width, height


def get_jpg_size(head):
    position = 2
    while position + 9 < len(head):
        if head[position] != 0xFF:
            break
        marker = head[position + 1]
        length = struct.unpack('>H', head[position + 2:position + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack('>HH', head[position + 5:position + 9])
            return width, height
        position += 2 + length
    raise MapError('The size of the JPG can not be found.')


def import_map(cfg_path, config_dir, name=None):
    """
    reads, checks and stores a map - nothing is stored if anything is wrong
    """
    cfg_path = Path(cfg_path)
    if cfg_path.stat().st_size > MAX_CFG_BYTES:
        raise MapError('The file is bigger than 1 MB.')
    try:
        text = cfg_path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        text = cfg_path.read_text(encoding='latin-1')
    found = parse(text)
    name = name or cfg_path.stem
    if not NAME.fullmatch(name):
        raise MapError('The name may have letters, digits, ".", "-" and "_" only.')
    image = found['global'].get('map_image', '')
    background = None
    if image:
        source = (cfg_path.parent / image).resolve()
        folder = cfg_path.parent.resolve()
        if source.parent != folder or Path(image).is_absolute() or '..' in Path(image).parts:
            raise MapError('The picture has to be in the folder of the map.')
        if not source.is_file():
            found['unsupported'].append(f'picture {image}: not found next to the map')
        else:
            kind, width, height = check_image(source)
            background = {'file': f'background.{kind}', 'width': width, 'height': height}
    target = Path(config_dir) / MAPS_FOLDER / name
    target.mkdir(parents=True, exist_ok=True)
    if background:
        shutil.copyfile(source, target / background['file'])
    data = {'schema': 1, 'name': name, 'alias': found['global'].get('alias', '')[:200], 'background': background,
            'elements': found['elements'], 'unsupported': found['unsupported']}
    write_file(target / 'map.json', data)
    return data


def list_maps(config_dir):
    folder = Path(config_dir) / MAPS_FOLDER
    return sorted(path.parent.name for path in folder.glob('*/map.json')) if folder.is_dir() else []


def load_map(config_dir, name):
    if not NAME.fullmatch(name):
        raise MapError('There is no such map.')
    path = Path(config_dir) / MAPS_FOLDER / name / 'map.json'
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise MapError(f'The map {name} can not be read: {error}') from error


def load_picture(config_dir, name):
    """
    the bytes of the background, checked again: only a picture leaves the folder of the map
    """
    file = (load_map(config_dir, name).get('background') or {}).get('file')
    if file not in ('background.png', 'background.jpg'):
        raise MapError(f'The map {name} has no picture.')
    path = Path(config_dir) / MAPS_FOLDER / name / file
    try:
        check_image(path)
        return path.read_bytes()
    except OSError as error:
        raise MapError(f'The picture of the map {name} can not be read.') from error


def link_element(config_dir, name, number, host, service=''):
    """
    the user tells which host or service an element stands for - the name in the NagVis file is kept
    """
    data = load_map(config_dir, name)
    elements = data['elements']
    if not 0 <= number < len(elements) or elements[number]['kind'] not in ('host', 'service'):
        raise MapError('Only hosts and services can be linked.')
    host, service = host.strip()[:200], service.strip()[:200]
    if not host:
        raise MapError('A host is needed.')
    element = elements[number]
    element.setdefault('linked_from', element['name'] + (f' / {element["service"]}' if element.get('service') else ''))
    element.update(kind='service' if service else 'host', name=host)
    if service:
        element['service'] = service
    else:
        element.pop('service', None)
    write_file(Path(config_dir) / MAPS_FOLDER / name / 'map.json', data)
    return element


def remove_map(config_dir, name):
    if NAME.fullmatch(name):
        shutil.rmtree(Path(config_dir) / MAPS_FOLDER / name, ignore_errors=True)


def find_circles(config_dir):
    """
    maps which come back to themselves through the maps they name
    """
    names = {name: {element['name'] for element in load_map(config_dir, name)['elements'] if element['kind'] == 'map'}
             for name in list_maps(config_dir)}
    circled = set()
    for start in names:
        todo, seen = list(names[start]), set()
        while todo:
            current = todo.pop()
            if current == start:
                circled.add(start)
                break
            if current not in seen:
                seen.add(current)
                todo.extend(names.get(current, ()))
    return circled


def get_state(element, alerts, config_dir=None, depth=0):
    """
    'down', 'problem', 'ok', 'missing' or 'circle' for an element, alerts are (monitor, host, service, status) of all
    monitors - a name found in several monitors counts with all of them
    """
    kind = element['kind']
    if kind in ('line', 'textbox'):
        return ''
    if kind == 'host':
        found = [status for _, host, _, status in alerts if host == element['name']]
    elif kind == 'service':
        found = [status for _, host, service, status in alerts
                 if host == element['name'] and service == element.get('service')]
    elif kind == 'map':
        if config_dir is None or element['name'] not in list_maps(config_dir):
            return 'missing'
        if depth >= MAX_DEPTH or element['name'] in find_circles(config_dir):
            return 'circle'
        inner = [get_state(other, alerts, config_dir, depth + 1)
                 for other in load_map(config_dir, element['name'])['elements']]
        return 'down' if 'down' in inner else 'problem' if 'problem' in inner else 'ok'
    else:
        # groups are not known by the monitors here
        return 'unknown'
    if any(status in DOWN_STATES for status in found):
        return 'down'
    return 'problem' if found else 'ok'
