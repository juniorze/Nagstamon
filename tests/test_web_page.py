"""
The page of DashManage: files built from web/, and their design tokens
"""

import json
from pathlib import Path
import re

import pytest

from Nagstamon import web_pages, web_panel
from Nagstamon.dashboard import ZONES
from Nagstamon.reports import REPORTS

ROOT = Path(__file__).resolve().parent.parent
BUILT = web_panel.FOLDER
SOURCE = ROOT / 'web'
# licenses which fit to the GPL version 2 or later of Nagstamon; Apache-2.0 does not fit to version 2
LICENSES = {'MIT', 'ISC', 'BSD-2-Clause', 'BSD-3-Clause', '0BSD'}


def test_served_files_are_the_built_files():
    served = {name for name, _kind in web_panel.FILES.values()}
    assert served == {path.name for path in BUILT.iterdir()}


def test_page_fits_to_policy_and_needs_no_internet():
    page = (BUILT / 'index.html').read_text(encoding='utf-8')
    assert not re.search(r'\son\w+=|style=|<style|https?://', page)
    assert not re.search(r'<script(?![^>]*\ssrc=")', page)
    assert set(re.findall(r'(?:src|href)="([^"]+)"', page)) == {'./app.js', './app.css'}
    styles = (BUILT / 'app.css').read_text(encoding='utf-8')
    assert not re.search(r'url\(|@import|@font-face', styles)


def test_source_is_safe():
    paths = list(SOURCE.glob('src/**/*.ts*'))
    assert paths
    for path in paths:
        assert not re.search(r'dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|document\.write|Storage|eval\(|new Function|https?://', path.read_text(encoding='utf-8')), path


def test_every_page_of_the_server_can_be_reached():
    routes = (SOURCE / 'src' / 'route.ts').read_text(encoding='utf-8')
    pages = re.findall(r"id: '(\w+)', name: '[^']+'", routes)
    assert len(pages) == len(set(pages)) == 20
    listings = re.search(r'LISTINGS.*?= \{(.*?)\n\}', routes, re.S)[1]
    assert set(re.findall(r"(\w+): '", listings)) == set(web_pages.PAGES) < set(pages)


def test_choices_are_the_ones_the_server_takes():
    def get_keys(name, constant):
        source = (SOURCE / 'src' / 'pages' / name).read_text(encoding='utf-8')
        return set(re.findall(r"'?(\w+)'?: '", re.search(rf'{constant} = \{{(.*?)\}}', source)[1]))
    assert get_keys('dashboard.tsx', 'PERIODS') == set(map(str, web_panel.PERIODS))
    assert get_keys('dashboard.tsx', 'ZONES') == set(ZONES)
    assert get_keys('reports.tsx', 'KINDS') == set(REPORTS)


def test_what_reaches_everybody_or_ends_the_page_is_asked_first():
    more = (SOURCE / 'src' / 'pages' / 'more.tsx').read_text(encoding='utf-8')
    assert set(re.findall(r'^  (\w+): ', more[more.index('const CONFIRM'):more.index('export function')], re.M)) == {'recheck', 'exit'}
    commands = (SOURCE / 'src' / 'commands.ts').read_text(encoding='utf-8')
    told = dict(re.findall(r"^  (\w+): \['[^']+', '([^']+)'\],", commands, re.M))
    assert set(told) == {'acknowledge', 'downtime', 'recheck', 'take', 'responsible', 'stage', 'snooze', 'pin', 'priority',
                         'rule_out'}
    assert all('monitor' in told[name] for name in ('acknowledge', 'downtime', 'recheck'))
    assert all('this Nagstamon' in told[name] for name in ('take', 'responsible', 'stage', 'snooze', 'pin', 'priority', 'rule_out'))


def test_size():
    assert (BUILT / 'app.js').stat().st_size < 520_000
    assert (BUILT / 'app.css').stat().st_size < 60_000


def test_licenses():
    packages = json.loads((SOURCE / 'package-lock.json').read_text(encoding='utf-8'))['packages']
    shipped = {path.rpartition('node_modules/')[2]: more for path, more in packages.items() if path and not more.get('dev')}
    assert {name: more.get('license') for name, more in shipped.items() if more.get('license') not in LICENSES} == {}
    # everything comes from the registry and has a checksum, except for what is inside of another package
    assert all(more['resolved'].startswith('https://registry.npmjs.org/') and more['integrity']
               for path, more in packages.items() if path and not more.get('inBundle'))
    notices = (BUILT / 'licenses.txt').read_text(encoding='utf-8')
    for name in ('react', 'react-dom', 'lucide-react', '@tanstack/react-virtual', 'cmdk', 'tailwindcss'):
        assert re.search(rf'^{re.escape(name)} \d', notices, re.M), name


def get_themes():
    text = (SOURCE / 'src' / 'tokens.css').read_text(encoding='utf-8')
    return {name: dict(re.findall(r'--([\w-]+):\s*(#[0-9a-f]+)', body))
            for name, body in re.findall(r"\[data-theme='(\w+)'\]\s*{(.*?)}", text, re.S)}


def cover(*layers):
    """
    the color which is seen, the first layer is the lowest one
    """
    seen = (0, 0, 0)
    for layer in layers:
        red, green, blue, *alpha = bytes.fromhex(layer[1:])
        part = alpha[0] / 255 if alpha else 1
        seen = tuple(new * part + old * (1 - part) for new, old in zip((red, green, blue), seen))
    return seen


def get_contrast(one, other):
    def get_light(color):
        parts = [part / 255 for part in color]
        parts = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((get_light(one), get_light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize('theme, wanted', [('dark', 4.5), ('light', 4.5), ('night', 4.5), ('contrast', 7)])
def test_contrast(theme, wanted):
    """
    WCAG 2.2 AA on every surface, glass with the glow behind it as well as without
    """
    token = get_themes()[theme]
    surfaces = {name: cover(token[name]) for name in ('background', 'surface', 'raised', 'selected')}
    surfaces['glass'] = cover(token['background'], token['glass'])
    surfaces['glass on glow'] = cover(token['background'], token['glow'], token['glass'])
    bad = []
    for surface, color in surfaces.items():
        for name in ('text', 'muted', 'accent', 'critical', 'high', 'warning', 'unknown', 'information', 'ok'):
            if get_contrast(cover(token[name]), color) < wanted:
                bad.append((name, surface, round(get_contrast(cover(token[name]), color), 2)))
        # every border is seen in high contrast, not only the ones of controls
        for name in ('control', 'accent', *(['line'] if theme == 'contrast' else [])):
            if get_contrast(cover(token[name]), color) < 3:
                bad.append((name, surface, round(get_contrast(cover(token[name]), color), 2)))
    assert bad == []
    assert get_contrast(cover(token['on-accent']), cover(token['accent'])) >= wanted


def test_every_theme_is_complete_and_can_be_kept():
    from Nagstamon.web_view import CHOICES
    themes = get_themes()
    assert set(themes) == set(CHOICES['theme'])
    assert len({frozenset(tokens) for tokens in themes.values()}) == 1
    # nothing shines through in the themes for the night and for contrast
    assert all(len(themes[name]['glass']) == 7 for name in ('night', 'contrast'))
