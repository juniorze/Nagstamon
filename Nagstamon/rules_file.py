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
Changes the file of the automation rules the way somebody would do it with an editor: only what is different is
written, so comments, the order and unknown fields stay

What comes out is read again before it is stored. If it does not tell exactly what was wanted, nothing is written.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import os
from pathlib import Path

from Nagstamon.automation import (AutomationEngine,
                                  build_command,
                                  DEFAULT_FIELDS,
                                  is_allowed,
                                  OK_STATES,
                                  Rule,
                                  RULE_FIELDS,
                                  RULES_FILES,
                                  YAML_AVAILABLE)

if YAML_AVAILABLE:
    import yaml

# what may be changed besides the rules
SETTINGS = ('enabled', 'dry_run', 'allowed_paths')


class RulesError(Exception):
    """
    the text is meant for the user
    """


def parse(text, is_yaml):
    try:
        data = yaml.safe_load(text) if is_yaml else json.loads(text or '{}')
    except (ValueError, yaml.YAMLError if YAML_AVAILABLE else ValueError) as error:  # noqa: B030 - both are classes
        raise RulesError(f'The file of the rules can not be read: {error}') from error
    data = {} if data is None else data
    if not isinstance(data, dict) or not isinstance(data.get('rules') or [], list) or \
            not all(isinstance(rule, dict) for rule in data.get('rules') or []):
        raise RulesError('The file of the rules needs a list "rules" of mappings.')
    return data


class RulesFile:
    """
    what is in the file now, missing is like empty
    """

    def __init__(self, config_dir):
        self.path = next((path for name in RULES_FILES if (path := Path(config_dir) / name).is_file() and
                          (YAML_AVAILABLE or path.suffix == '.json')), None)
        if self.path is None:
            self.path = Path(config_dir) / RULES_FILES[0 if YAML_AVAILABLE else -1]
        self.is_yaml = self.path.suffix != '.json'
        self.text = self.read()
        self.data = parse(self.text, self.is_yaml)
        self.rules = self.data.get('rules') or []
        self.settings = {key: value for key, value in self.data.items() if key != 'rules'}

    def read(self):
        try:
            with open(self.path, encoding='utf-8-sig', newline='') as file:
                return file.read()
        except FileNotFoundError:
            return ''
        except (OSError, UnicodeDecodeError) as error:
            raise RulesError(f'The file of the rules can not be read: {error}') from error

    def check(self, rules, settings):
        """
        rules are (number in the file or None, content)
        """
        try:
            defaults = {key: settings[key] for key in DEFAULT_FIELDS if key in settings}
            allowed_paths = settings.get('allowed_paths')
            names = [str(content.get('name') or '') for _, content in rules]
            for number, content in rules:
                before = self.rules[number] if number is not None else {}
                name = content.get('name')
                if content == before:
                    # not touched, the engine tells in its log if something is wrong with it
                    continue
                if not name:
                    raise ValueError('a rule needs a name')
                if names.count(str(name)) > 1:
                    raise ValueError(f'there is more than one rule "{name}"')
                unknown = set(content) - set(RULE_FIELDS) - set(before)
                if unknown:
                    raise ValueError(f'the rule "{name}" has unknown fields: {", ".join(sorted(map(str, unknown)))}')
                try:
                    rule = Rule(content, defaults)
                except Exception as error:
                    raise ValueError(f'the rule "{name}" can not be used: {error}') from error
                if rule.enabled and not is_allowed(rule.script, allowed_paths):
                    raise ValueError(f'the script of the rule "{name}" is not in one of the allowed folders')
        except ValueError as error:
            text = str(error)
            raise RulesError(f'{text[0].upper()}{text[1:]}.') from error

    def change(self, rules, settings):
        """
        new text of the file, the same one if nothing is different
        """
        self.check(rules, settings)
        wanted = {**settings, 'rules': [content for _, content in rules]}
        if {**self.data, 'rules': self.rules} == wanted and [number for number, _ in rules] == \
                list(range(len(self.rules))):
            return self.text
        text = change_yaml(self.text, self.rules, rules, self.settings, settings) if self.is_yaml else \
            json.dumps({**{key: wanted[key] for key in self.data if key in wanted}, **wanted}, ensure_ascii=False,
                       indent=2) + '\n'
        try:
            data = parse(text, self.is_yaml)
        except RulesError:
            data = None
        if data is None or {**data, 'rules': data.get('rules') or []} != wanted:
            raise RulesError('The file of the rules is written in a way which can not be changed here without losing '
                             f'something. Please use a text editor: {self.path}')
        return text

    def save(self, rules, settings):
        """
        returns if something had to be written, the file before is kept as .bak
        """
        text = self.change(rules, settings)
        if text == self.text:
            return False
        if self.read() != self.text:
            raise RulesError('The file of the rules was changed by somebody else meanwhile. Open this window again.')
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists():
                self.path.with_name(self.path.name + '.bak').write_bytes(self.path.read_bytes())
            temporary = self.path.with_name(self.path.name + '.tmp')
            with open(temporary, 'w', encoding='utf-8', newline='') as file:
                file.write(text)
            os.replace(temporary, self.path)
        except OSError as error:
            raise RulesError(f'The rules could not be stored: {error}') from error
        self.__init__(self.path.parent)
        return True


# --- YAML

def to_yaml(value):
    """
    one line, texts in single quotes so paths of Windows stay readable
    """
    if isinstance(value, str):
        if value.isprintable():
            return "'" + value.replace("'", "''") + "'"
        return json.dumps(value)
    if isinstance(value, list):
        return '[' + ', '.join(map(to_yaml, value)) + ']'
    if isinstance(value, dict):
        return '{' + ', '.join(f'{to_yaml(key)}: {to_yaml(entry)}' for key, entry in value.items()) + '}'
    return json.dumps(value)


def get_end(node):
    """
    blocks end where the next thing begins, which may be after comments
    """
    if not isinstance(node, yaml.ScalarNode) and not node.flow_style and node.value:
        last = node.value[-1]
        return get_end(last[1] if isinstance(last, tuple) else last)
    return node.end_mark.index


class Text:
    """
    collects changes of a text, they are done from the end to the beginning
    """

    def __init__(self, text):
        self.text, self.changes = text, []
        self.newline = '\r\n' if '\r\n' in text else '\n'

    def replace(self, start, end, text):
        # a scalar in several lines ends after its last line break
        while end > start and self.text[end - 1] in '\r\n \t':
            end -= 1
        self.changes.append((start, end, text))

    def line_start(self, position):
        return self.text.rfind('\n', 0, position) + 1

    def line_end(self, position):
        """
        behind the line break
        """
        while position and self.text[position - 1] in '\r\n':
            position -= 1
        end = self.text.find('\n', position)
        return len(self.text) if end < 0 else end + 1

    def insert_line(self, position, lines):
        """
        after the line of position
        """
        position = self.line_end(position)
        begin = '' if not position or self.text[position - 1] == '\n' else self.newline
        self.changes.append((position, position, begin + ''.join(line + self.newline for line in lines)))

    def remove_lines(self, start, end):
        self.changes.append((self.line_start(start), self.line_end(end), ''))

    def get(self):
        text = self.text
        # of two at the same place the first one has to be in front
        for start, end, new in sorted(reversed(self.changes), key=lambda change: change[:2], reverse=True):
            text = text[:start] + new + text[end:]
        return text


def change_mapping(text, node, before, after):
    """
    returns False if it has to be written again as a whole
    """
    if node.flow_style or not node.value:
        return False
    nodes = {key.value: (key, value) for key, value in node.value}
    if len(nodes) != len(node.value) or set(nodes) != set(map(str, before)):
        return False
    first = node.value[0][0].value
    if first in before and first not in after:
        return False
    for name, (key, value) in nodes.items():
        if name not in after:
            text.remove_lines(key.start_mark.index, get_end(value))
        elif type(after[name]) is not type(before[name]) or after[name] != before[name]:
            text.replace(key.end_mark.index, max(get_end(value), key.end_mark.index + 1), f': {to_yaml(after[name])}')
    added = [f'{" " * node.start_mark.column}{key}: {to_yaml(value)}' for key, value in after.items() if key not in before]
    if added:
        text.insert_line(get_end(node), added)
    return True


def make_item(content, indent):
    return [f'{" " * indent}{"- " if number == 0 else "  "}{key}: {to_yaml(value)}'
            for number, (key, value) in enumerate(content.items())]


def change_yaml(source, before, rules, settings_before, settings):
    text = Text(source)
    root = yaml.compose(source, Loader=yaml.SafeLoader)
    if root is None:
        # nothing or only comments
        text.insert_line(len(source), [f'{key}: {to_yaml(value)}' for key, value in settings.items()] + ['rules:'] +
                         [line for _, content in rules for line in make_item(content, 2)])
        return text.get()
    nodes = {key.value: (key, value) for key, value in root.value}
    key, listing = nodes.get('rules', (None, None))
    has_rules = isinstance(listing, yaml.SequenceNode) and not listing.flow_style and bool(listing.value)
    placeholder = {'rules': None} if key else {}
    if not change_mapping(text, root, {**settings_before, **placeholder}, {**settings, **placeholder}):
        raise RulesError('The file of the rules can only be changed by a text editor.')
    new = [content for number, content in rules if number is None]
    if not has_rules:
        lines = text.newline.join(line for content in new for line in make_item(content, 2))
        if before:
            raise RulesError('The list of the rules can only be changed by a text editor.')
        if not key:
            text.insert_line(len(source), ['rules:', lines])
        elif new:
            text.replace(key.end_mark.index, max(get_end(listing), key.end_mark.index + 1), f':{text.newline}{lines}')
        return text.get()
    kept = {number: content for number, content in rules if number is not None}
    if sorted(kept) != [number for number, _ in rules if number is not None]:
        raise RulesError('The order of the rules can only be changed by a text editor.')
    for number, node in enumerate(listing.value):
        if number not in kept:
            text.remove_lines(node.start_mark.index, get_end(node))
        elif kept[number] != before[number] and not change_mapping(text, node, before[number], kept[number]):
            lines = make_item(kept[number], node.start_mark.column - 2)
            text.replace(node.start_mark.index, get_end(node), text.newline.join(lines).lstrip()[2:])
    if new:
        indent = listing.start_mark.column
        text.insert_line(get_end(listing), [line for content in new for line in make_item(content, indent)])
    return text.get()


# --- preview

def preview(content, settings, servers):
    """
    (monitor, host, service, status, command) of the alerts which are open now and fit to the rule, nothing is run
    """
    try:
        rule = Rule(content, {key: settings[key] for key in DEFAULT_FIELDS if key in settings})
    except Exception as error:
        raise RulesError(f'The rule can not be used: {error}') from error
    found = []
    for server in list(servers.values()):
        for (host, service), item in AutomationEngine.snapshot(dict(server.hosts)).items():
            event = {**item, 'server': server.name, 'host': host, 'service': service,
                     'previous_status': 'OK' if service else 'UP', 'rule': rule.name, 'changed': True}
            if item['status'] not in OK_STATES and rule.matches(event):
                found.append((server.name, host, service, item['status'], build_command(rule, event)))
    return found
