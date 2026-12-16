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
Words of the search field against the texts of an alert, ignoring case and accents

No GUI imports here: this module must stay importable without Qt.
"""

from unicodedata import combining, normalize


def simplify(text):
    """
    the same letters for 'Memória', 'MEMORIA' and 'memoria'
    """
    if text.isascii():
        return text.lower()
    return ''.join(character for character in normalize('NFKD', text) if not combining(character)).casefold()


def split_words(text):
    return tuple(simplify(text).split())


def find_rows(words, texts):
    """
    numbers of the simplified texts which contain every word
    """
    return [number for number, text in enumerate(texts) if all(word in text for word in words)]
