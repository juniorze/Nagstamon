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
Masks credentials in everything which is about to be logged.

Only copies made for logging are changed, the data sent to the monitors never is.
When in doubt too much is masked rather than too little.
"""

import logging
import re
import sys
import traceback

MASK = '***'
OMITTED = '<omitted: could not be sanitized>'
MAX_DEPTH = 20

# names which tell that their value is a credential
NAME = (r'(?:pass(?:word|wd|phrase|code)|pwd|secret|token|credential|cookie|csrf|authorization|'
        r'api[_-]?key|autologin_key|private[_-]?key|access[_-]?key|encryption[_-]?key|session_?id)')
# short names are only credentials if they stand alone
EXACT_NAME = r'(?:pass|pw|auth|zbx_auth|sid|key)'
KEY_BODY = rf'(?:[\w.-]*?{NAME}[\w.\[\]-]{{0,50}}|{EXACT_NAME})(?![\w-])'
# names are looked for once per word, otherwise long texts take ages
KEY = rf'(?<![\w.-]){KEY_BODY}'
SENSITIVE_KEY = re.compile(rf'(?:.*{NAME}.*|{EXACT_NAME}|.*pass(?!ive).*)', re.IGNORECASE | re.DOTALL)

# quoted value, also inside of JSON in JSON - without closing quote everything up to the end
QUOTED = (r'''(?:b?(?P<{0}>["'])(?:\\.|(?!(?P={0}))[^\\])*(?:(?P={0})|\\?$)'''
          r'''|(?P<{0}e>\\+["'])(?:(?!(?<!\\)(?P={0}e)).)*(?:(?P={0}e)|$))''')
NOTHING = r'''(?!(?:None|null|true|false)(?:[\s,;&})\]]|$))'''

FLAGS = re.IGNORECASE | re.DOTALL
PATTERNS = (
    # https://user:password@host
    (re.compile(r'''(?<![a-z0-9+.-])([a-z][a-z0-9+.-]{0,20}://)[^/\s?#"'<>]{1,500}@''', FLAGS), rf'\1{MASK}@'),
    # HTTP headers, the whole line belongs to the value
    (re.compile(r'(?<![\w-])((?:proxy-)?authorization|(?:set-)?cookie)([ \t]*:[ \t]*)(?!["\'])[^\r\n]+', FLAGS),
     rf'\1\2{MASK}'),
    # ('password', 'value') and '--password', 'value'
    (re.compile(rf'''((?:\([ ]?b?|(?<![\w.-])--?)["']?{KEY_BODY}["'][ ]?,[ ]?){QUOTED.format('q')}''', FLAGS), rf'\1{MASK}'),
    # --password value
    (re.compile(rf'''(?<![\w.-])(--?{KEY_BODY}[ \t]+)(?:{QUOTED.format('q')}|[^\s"']+)''', FLAGS), rf'\1{MASK}'),
    # short options of common tools: -p value, sshpass -pvalue, curl -u user:value, /p:value
    (re.compile(rf'''(?<![\w.-])(-p[ \t]+|sshpass[ \t]+-p|/p:)(?:{QUOTED.format('q')}|[^\s"']+)''', FLAGS),
     rf'\1{MASK}'),
    (re.compile(r'''(?<![\w.-])((?:-u|--user)[ \t]*["']?[^\s"':]+:)[^\s"']+''', FLAGS), rf'\1{MASK}'),
    # key=value, key: value, "key": "value", key%3Dvalue
    (re.compile(rf'''({KEY}(?:%5D)?\\*["']?(?:[ \t]*[:=][ \t]*|%3[AD])){NOTHING}'''
                rf'''(?:{QUOTED.format('q')}|[\[({{].*|(?:(?!%26)[^\s&"'<>])+)''', FLAGS), rf'\1{MASK}'),
    # tokens recognizable without a name
    (re.compile(r'\b(Bearer|Api-Token)([ \t]+)[\w+/=.~-]{8,}', FLAGS), rf'\1\2{MASK}'),
    (re.compile(r'\b(Basic|Negotiate)([ \t]+)[\w+/=.~-]{16,}', FLAGS), rf'\1\2{MASK}'),
    (re.compile(r'''(["']result\\*["'][ ]?:[ ]?\\*["'])[0-9a-f]{32,}''', FLAGS), rf'\1{MASK}'),
    (re.compile(r'(?<!\d)\d{6,12}:[\w-]{30,}'), MASK),
    (re.compile(r'\bdt0[a-z]\d\d\.[\w.-]+', FLAGS), MASK),
    (re.compile(r'\beyJ[\w-]+\.[\w-]+(?:\.[\w-]*)?'), MASK),
)


def is_sensitive(key):
    if isinstance(key, bytes):
        key = key.decode('utf-8', 'replace')
    return isinstance(key, str) and SENSITIVE_KEY.fullmatch(key) is not None


def sanitize_text(text):
    """
    text with all recognizable credentials masked, never raises
    """
    try:
        if isinstance(text, bytes):
            text = text.decode('utf-8', 'replace')
        text = str(text)
        for pattern, replacement in PATTERNS:
            text = pattern.sub(replacement, text)
        return text
    except Exception:
        return OMITTED


def sanitize(data, depth=0):
    """
    masked copy of nested data, the original stays untouched
    """
    if data is None or isinstance(data, (bool, int, float)):
        return data
    if depth > MAX_DEPTH:
        return OMITTED
    try:
        if isinstance(data, dict):
            return {key: MASK if is_sensitive(key) and value is not None else sanitize(value, depth + 1)
                    for key, value in data.items()}
        if isinstance(data, (list, tuple, set, frozenset)):
            # a pair like ('password', 'value')
            if isinstance(data, tuple) and len(data) == 2 and is_sensitive(data[0]):
                return data[0], MASK
            result = []
            hide_next = False
            for item in data:
                result.append(MASK if hide_next else sanitize(item, depth + 1))
                # a command line like ['--password', 'value']
                hide_next = isinstance(item, str) and item.startswith('-') and is_sensitive(item.lstrip('-'))
            return tuple(result) if isinstance(data, tuple) else result
        return sanitize_text(data)
    except Exception:
        return OMITTED


class SanitizedQueue(list):
    """
    debug_queue - whoever adds a line cannot forget to sanitize it
    """

    def append(self, line):
        super().append(sanitize_text(line))

    def extend(self, lines):
        super().extend(sanitize_text(line) for line in lines)

    def insert(self, index, line):
        super().insert(index, sanitize_text(line))


class SanitizingFilter(logging.Filter):
    """
    for handlers of the logging module
    """

    def filter(self, record):
        try:
            message = record.getMessage()
            if record.exc_info:
                message += '\n' + ''.join(traceback.format_exception(*record.exc_info)).rstrip()
        except Exception:
            message = OMITTED
        record.msg, record.args = sanitize_text(message), None
        record.exc_info = record.exc_text = None
        return True


def print_exc(file=None):
    """
    traceback.print_exc() without credentials
    """
    print(sanitize_text(traceback.format_exc()), end='', file=file or sys.stderr)
