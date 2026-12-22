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
Handing over a shift: every open alert with its responsible, the last action, the next step and when it is due

The finished ones are kept in <configdir>/handovers.json, so the next one begins with what was agreed before.
It is only known on this computer, the other side gets an exported file.

No GUI imports here: this module must stay importable without Qt.
"""

from datetime import datetime
import json
import os
from pathlib import Path

from Nagstamon.health import write_file
from Nagstamon.history import ACTIONS
from Nagstamon.priority import load_rules
from Nagstamon.reports import describe_coverage, format_minute, format_zone, get_alert, get_priority, make_table, \
    observed_table

HANDOVERS_FILE = 'handovers.json'
MAX_HANDOVERS = 200
MAX_TEXT = 500
DUE_FORMAT = '%Y-%m-%d %H:%M'
COLUMNS = (('priority', 'Priority'), ('monitor', 'Monitor'), ('host', 'Host'), ('service', 'Service'),
           ('status', 'Status'), ('since', 'Since'), ('acknowledged', 'Acknowledged'), ('downtime', 'Downtime'),
           ('responsible', 'Responsible'), ('last_action', 'Last action'), ('origin', 'Origin'),
           ('ruled_out', 'Ruled out'), ('next_step', 'Next step'), ('due', 'Due'))


class HandoverError(Exception):
    """
    the text is meant for the user
    """


def load_handovers(config_dir):
    """
    the oldest one first
    """
    path = Path(config_dir) / HANDOVERS_FILE
    try:
        entries = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(entries, list) or not all(
                isinstance(entry, dict) and isinstance(entry.get('items'), list) and
                all(isinstance(item, dict) for item in entry['items']) for entry in entries):
            raise ValueError
        return entries
    except FileNotFoundError:
        return []
    except ValueError:
        # the next one must not overwrite what may be repaired
        os.replace(path, path.with_suffix('.broken.json'))
        return []


def prepare(history, since, until, monitor, conf, marks, config_dir):
    """
    everything which is open now, the most important first
    """
    rules, coverage = load_rules(conf.priority_rules), history.coverage(since, until, monitor)
    cases = [case for case in history.cases(since, until, monitor) if not case['ended']]
    actions, evidence = history.last_actions(until), history.open_evidence(until)
    # a newer one wins
    agreed = {item.get('incident'): item for entry in load_handovers(config_dir) for item in entry['items']}
    items = []
    for case in sorted(cases, key=lambda case: (get_priority(case, rules), case['start'], get_alert(case))):
        alert, before = get_alert(case), agreed.get(case['incident'], {})
        moment, action, author = actions.get(case['incident'], (None, '', ''))
        texts = {'change': [], 'action': []}
        for event in evidence.get(case['incident'], ()):
            texts[event['kind']].append(event['text'])
        items.append({
            'incident': case['incident'], 'priority': f'P{get_priority(case, rules)}', 'monitor': alert[0],
            'host': alert[1], 'service': alert[2], 'status': case['states'][-1][1],
            'since': ('' if case['start_known'] else 'before ') + format_minute(case['start']),
            'acknowledged': 'yes' if case['acknowledged'] else 'no',
            'downtime': 'yes' if case['downtimes'] and case['downtimes'][-1][1] is None else 'no',
            'responsible': marks.get_responsible(*alert),
            'last_action': f'{ACTIONS.get(action, action)} by {author}, {format_minute(moment)}' if action else '',
            'origin': '; '.join(texts['change']), 'ruled_out': '; '.join(texts['action']),
            'next_step': str(before.get('next_step', '')), 'due': str(before.get('due', ''))})
    return {'since': since, 'until': until, 'monitor': monitor, 'items': items,
            'coverage': describe_coverage(coverage, since, until), 'observed': observed_table(coverage, since, until)}


def find_problem(giver, taker, items):
    if not giver.strip() or not taker.strip():
        return 'Tell who hands over and who takes over.'
    for item in items:
        if item['due']:
            try:
                datetime.strptime(item['due'], DUE_FORMAT)
            except ValueError:
                return f'"{item["due"]}" of {item["host"]} is no time, it has to look like 2026-12-31 08:00.'
    return ''


def finish(found, giver, taker, remark, config_dir):
    """
    keep it and make a report of it, which can be exported like the others
    """
    giver, taker, remark = (' '.join(text.split())[:MAX_TEXT] for text in (giver, taker, remark))
    items = [{**item, 'next_step': item['next_step'].strip()[:MAX_TEXT]} for item in found['items']]
    generated = format_minute(found['until'])
    try:
        entries = load_handovers(config_dir)
        write_file(Path(config_dir) / HANDOVERS_FILE, (entries + [{
            'time': generated, 'zone': format_zone(found['until']), 'from': giver, 'to': taker, 'remark': remark,
            'monitor': found['monitor'], 'items': items}])[-MAX_HANDOVERS:])
    except OSError as error:
        raise HandoverError(f'The handover could not be stored: {error}') from error

    def count(text, condition):
        return text, sum(map(condition, items))
    notes = [f'From: {giver}', f'To: {taker}'] + ([f'Remark: {remark}'] if remark else [])
    if not items:
        notes.append('Nothing is open.')
    notes.append('Responsible and next step are only known on the computer which made this.')
    return {'title': 'Shift handover', 'period': f'{format_minute(found["since"])} to {generated}',
            'time_zone': format_zone(found['until']), 'generated': generated,
            'monitor': found['monitor'] or 'All monitors', 'coverage': found['coverage'], 'notes': notes,
            'tables': [
                make_table('Summary', ('What', 'Number'), (
                    ('Open', len(items)), count('Not acknowledged', lambda item: item['acknowledged'] == 'no'),
                    count('Without responsible', lambda item: not item['responsible']),
                    count('Without next step', lambda item: not item['next_step']))),
                make_table('Open alerts', [name for _, name in COLUMNS],
                           [[item[key] for key, _ in COLUMNS] for item in items]),
                found['observed']]}
