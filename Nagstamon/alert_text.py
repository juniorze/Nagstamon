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
Long messages of alerts in the table and in tooltips

No GUI imports here: this module must stay importable without Qt.
"""

from html import escape

MAX_LINES = 5
# nobody reads more than that in a tooltip, and it has to fit onto the screen
MAX_TOOLTIP = 1500
# more characters than that never fit into the lines of a row
MAX_CHARACTERS = 2000
# where a tooltip may break words which are too long
CHUNK = 60
ELLIPSIS = '\u2026'
ZERO_WIDTH_SPACE = '\u200b'


def message_lines(value):
    """
    configured number of lines per alert, the compact single one if there is nothing usable
    """
    try:
        return min(MAX_LINES, max(1, int(value)))
    except (TypeError, ValueError):
        return 1


def longest_fitting(text, fits):
    """
    how many of the first characters fit
    """
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if fits(text[:middle]):
            low = middle
        else:
            high = middle - 1
    return low


def wrap(text, count, width, measure):
    """
    not more than count lines, the last one tells if something is missing - measure gives the width of a text
    """
    text = ' '.join(text[:MAX_CHARACTERS].split())
    lines = []
    while len(lines) < count - 1 and measure(text) > width:
        length = max(1, longest_fitting(text, lambda part: measure(part) <= width))
        # rather between words
        space = text.rfind(' ', 0, length + 1)
        if space > 0:
            length = space
        lines.append(text[:length])
        text = text[length:].lstrip()
    if measure(text) > width:
        text = text[:longest_fitting(text, lambda part: measure(part + ELLIPSIS) <= width)] + ELLIPSIS
    return lines + [text]


def tooltip(host, service, text, note=''):
    """
    the text comes from outside, so it must never be taken as markup
    """
    hint = f'<br><i>{escape(note)}</i>' if note else ''
    if len(text) > MAX_TOOLTIP:
        text = text[:MAX_TOOLTIP]
        hint = f'{ELLIPSIS}{hint}<br><i>Open Details for the complete text.</i>'
    words = []
    for word in text.split(' '):
        parts = [word[start:start + CHUNK] for start in range(0, len(word), CHUNK)]
        words.append(ZERO_WIDTH_SPACE.join(escape(part) for part in parts))
    body = ' '.join(words).replace('\n', '<br>')
    return (f'<div style=white-space:pre;margin:3px;><b>{escape(host)}: {escape(service)}</b></div>'
            f'{body}{hint}')
