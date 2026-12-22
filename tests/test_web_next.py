"""
The new look of DashManage: files built from web/, and their design tokens
"""

import json
from pathlib import Path
import re

import pytest

from Nagstamon import web_panel

ROOT = Path(__file__).resolve().parent.parent
BUILT = web_panel.FOLDER / 'next'
SOURCE = ROOT / 'web'
# licenses which fit to the GPL version 2 or later of Nagstamon; Apache-2.0 does not fit to version 2
LICENSES = {'MIT', 'ISC', 'BSD-2-Clause', 'BSD-3-Clause', '0BSD'}


def test_served_files_are_the_built_files():
    served = {name for name, _kind in web_panel.FILES.values() if name.startswith('next/')}
    assert served == {f'next/{path.name}' for path in BUILT.iterdir()}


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
        assert not re.search(r'dangerouslySetInnerHTML|innerHTML|Storage|eval\(|new Function|https?://', path.read_text(encoding='utf-8')), path


def test_both_pages_lead_to_each_other():
    assert '<a href="next/">' in (web_panel.FOLDER / 'index.html').read_text(encoding='utf-8')
    assert 'href={`/#${page}`}' in (SOURCE / 'src' / 'app.tsx').read_text(encoding='utf-8')


def test_every_page_of_the_other_look_is_here():
    routes = (SOURCE / 'src' / 'route.ts').read_text(encoding='utf-8')
    other = re.findall(r'<a href="#([a-z]+)">([^<]+?)\s*<', (web_panel.FOLDER / 'index.html').read_text(encoding='utf-8'))
    assert len(other) == 20 and set(other) == set(re.findall(r"id: '(\w+)', name: '([^']+)'", routes))
    # the pages made of tables, with the window each of them opens
    scripts = (web_panel.FOLDER / 'pages.js').read_text(encoding='utf-8')
    listings = re.search(r'LISTINGS.*?= \{(.*?)\n\}', routes, re.S)[1]
    windows = re.findall(r"(\w+): \['[^']+', '([^']*)'\]", scripts[:scripts.index('const TYPING')])
    assert len(windows) == 13 and set(windows) == set(re.findall(r"(\w+): '([^']*)'", listings))


def test_questions_and_choices_are_the_ones_of_the_other_page():
    folder = SOURCE / 'src' / 'pages'
    more, actions = (folder / 'more.tsx').read_text(encoding='utf-8'), (web_panel.FOLDER / 'actions.js').read_text(encoding='utf-8')
    start = actions.index('const ENTRIES')
    entry = r"(\w+): '([^']+)'"
    wanted = re.findall(entry, actions[start:actions.index('const MAX_LISTED')])
    assert len(wanted) == 11 and wanted == re.findall(entry, more[:more.index('export function')])
    other = (web_panel.FOLDER / 'index.html').read_text(encoding='utf-8')
    for name, selects in (('dashboard', ('period', 'metric', 'zone')), ('history', ('past-period',)), ('reports', ('report-kind', 'report-period'))):
        source = (folder / f'{name}.tsx').read_text(encoding='utf-8')
        known = {(key.strip("'"), text) for key, text in re.findall(r"('?\w*'?): '([^']+)'", source)}
        for select in selects:
            box = re.search(rf'<select id="{select}".*?</select>', other, re.S)[0]
            choices = set(re.findall(r'<option value="(\w*)"[^>]*>([^<]+)<', box))
            assert choices and choices <= known, select


def test_commands_are_the_ones_of_the_other_page():
    old = (web_panel.FOLDER / 'actions.js').read_text(encoding='utf-8')
    new = (SOURCE / 'src' / 'commands.ts').read_text(encoding='utf-8')
    entry = r"^  (\w+): \['([^']+)', '([^']+)'\],"
    # what they are called and what the user is told before, without the entries of the menu
    assert re.findall(entry, new, re.M) == re.findall(entry, old, re.M) and len(re.findall(entry, new, re.M)) == 9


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
