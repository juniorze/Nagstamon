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
What the user writes about an incident: checklist with evidence, review after it and messages about an outage

Nothing is sent or executed here. No GUI imports: this module must stay importable without Qt.
"""

from copy import deepcopy
from datetime import date
import re
import sys

from Nagstamon.agent_api import append_action_log
from Nagstamon.history import describe
from Nagstamon.incidents import IncidentError
from Nagstamon.log_sanitizer import print_exc, sanitize
from Nagstamon.reports import format_minute, format_zone, make_table

MAX_TEXT, MAX_MESSAGE, MAX_VERSIONS = 4000, 3000, 50
MISSING = '[{} is missing]'
AUDIENCES = {
    'customers': ('{service}: {state}\n\n{impact}\n\nWe are sorry for the trouble. Next update: {next_update}'),
    'management': ('Incident: {service}\nState: {state}\nSince: {since}\nImpact: {impact}\n'
                   'Next update: {next_update}'),
    'technicians': ('{service}: {state}, {alerts}\nSince: {since}\nImpact: {impact}\nNext update: {next_update}')}
STATES = {'new': 'We are looking into a problem', 'open': 'We are looking into a problem',
          'acknowledged': 'We know the problem and work on it', 'in treatment': 'We know the problem and work on it',
          'resolved': 'The problem is solved', 'closed': 'The problem is solved'}
INTERNAL = ((re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b'), 'an IP address'), (re.compile(r'https?://', re.I), 'an address'),
            (re.compile(r'\[[^\]]* is missing\]'), 'a field which is missing'))


def describe_incident(incident):
    """
    lines about what belongs together and why
    """
    lines = [f'{incident["name"]}: {incident["state"]}, since {format_minute(incident["created"])}']
    for member in sorted(incident['members'], key=lambda member: (member['ended'] is not None, member['started'])):
        alert = ' '.join(filter(None, (member['host'], member['service'])))
        lines.append(f'{member["status"]} {alert} ({member["monitor"]}), {format_minute(member["started"])}' + (
            f' to {format_minute(member["ended"])}' if member['ended'] else '') +
            f', seen {member["count"]} times - {member["reason"]}')
    return lines


# --- checklist

def choose_checklists(incident, catalog):
    """
    those for the system or one of its tags, the ones for everything last
    """
    system = catalog.by_id.get(incident['system'])
    tags = set(map(str.lower, system['tags'])) if system else set()

    def rank(entry):
        if incident['system'] in entry['systems']:
            return 0
        if tags & set(map(str.lower, entry['tags'])):
            return 1
        return None if entry['systems'] or entry['tags'] else 2
    return sorted((entry for entry in catalog.checklists if rank(entry) is not None), key=rank)


def attach_checklist(incidents, identifier, checklist):
    """
    a copy, so a new version does not change what was already done
    """
    used = incidents.get(identifier).get('checklist')
    if used and any(step['done'] or step['evidence'] for step in used['steps']):
        raise IncidentError('A checklist is already used for this incident.')
    incidents.change(identifier, checklist={'name': checklist['name'], 'version': checklist['version'], 'steps': [
        {**deepcopy(step), 'done': False, 'evidence': '', 'by': '', 'time': None} for step in checklist['steps']]})


def mark_step(incidents, identifier, number, done, evidence, author):
    checklist = incidents.get(identifier).get('checklist')
    if not checklist:
        raise IncidentError('This incident has no checklist.')
    checklist['steps'][number].update(done=bool(done), evidence=sanitize(evidence.strip())[:MAX_TEXT], by=author,
                                      time=incidents.clock())
    incidents.change(identifier, checklist=checklist)


# --- review

def save_review(incidents, identifier, review, author):
    """
    versions before are kept
    """
    texts = {key: sanitize(str(review.get(key, '')).strip())[:MAX_TEXT] for key in ('cause', 'impact', 'solution')}
    confirmed = review.get('confirmed') is True
    if confirmed and not texts['cause']:
        raise IncidentError('Only a cause which is told can be confirmed.')
    actions = [{key: sanitize(str(action.get(key, '')).strip())[:MAX_TEXT] for key in ('text', 'owner', 'due')}
               for action in review.get('actions', ())]
    for action in actions:
        if not action['text']:
            raise IncidentError('Tell what has to be done in every action.')
        try:
            action['due'] = action['due'] and date.fromisoformat(action['due']).isoformat()
        except ValueError as error:
            raise IncidentError('The time of an action has to look like 2026-12-31.') from error
    content = {**texts, 'confirmed': confirmed, 'actions': actions}
    incident = incidents.get(identifier)
    before = incident.get('review')
    if before and all(before.get(key) == value for key, value in content.items()):
        return
    versions = (incident.get('reviews') or []) + ([before] if before else [])
    incidents.change(identifier, reviews=versions[-MAX_VERSIONS:], review={
        **content, 'version': before.get('version', 1) + 1 if before else 1, 'author': author,
        'time': incidents.clock()})


def make_review(incident, history=None):
    """
    report which can be exported like the others
    """
    review = incident.get('review') or {}
    cause = review.get('cause', '')
    events = []
    for member in incident['members']:
        name = ' '.join(filter(None, (member['host'], member['service'])))
        known = history.events_around(member['monitor'], member['host'], member['service'], member['started']) \
            if history else []
        if known:
            events.extend((event['observed'], name, describe(event)) for event in known)
        else:
            events.append((member['started'], name, f'{format_minute(member["started"])} Opened: {member["worst"]}'))
            if member['ended']:
                events.append((member['ended'], name, f'{format_minute(member["ended"])} Resolved'))
    events.sort(key=lambda event: event[0])
    ends = [member['ended'] for member in incident['members']]
    now = max([incident['created'], *(member['seen'] for member in incident['members'])])
    checklist = incident.get('checklist') or {'steps': ()}
    return {'title': 'Incident review', 'period': f'{format_minute(incident["created"])} to ' + (
                format_minute(max(ends)) if all(ends) else 'now'),
            'time_zone': format_zone(now), 'generated': format_minute(now), 'monitor': incident['name'],
            'coverage': 'see timeline',
            'notes': [f'Incident: {incident["id"]}', f'State: {incident["state"]}',
                      f'Version {review["version"]} by {review["author"]}, {format_minute(review["time"])}'
                      if review.get('version') else 'Nothing was written yet.',
                      'Only what Nagstamon observed is part of the timeline.'],
            'tables': [
                make_table('Review', ('What', 'Text'), (
                    ('Confirmed cause' if review.get('confirmed') else 'Hypothesis about the cause' if cause else 'Cause',
                     cause or 'not known'),
                    ('Impact', review.get('impact') or 'not told'), ('Solution', review.get('solution') or 'not told'))),
                make_table('Actions', ('Action', 'Owner', 'Due'),
                           [(entry['text'], entry['owner'], entry['due']) for entry in review.get('actions', ())]),
                make_table('Checklist', ('Step', 'Required', 'Done', 'Evidence', 'By'), [
                    (step['text'], 'yes' if step['required'] else 'no', 'yes' if step['done'] else 'no',
                     step['evidence'], step['by']) for step in checklist['steps']]),
                make_table('Alerts', ('Monitor', 'Host', 'Service', 'Worst', 'Why it belongs to it'), [
                    (member['monitor'], member['host'], member['service'], member['worst'], member['reason'])
                    for member in incident['members']]),
                make_table('Timeline', ('Alert', 'Event'), [event[1:] for event in events])]}


# --- messages

def draft_message(incident, audience, service='', impact='', next_update=''):
    active = sum(member['ended'] is None for member in incident['members'])
    return AUDIENCES[audience].format(
        state=STATES[incident['state']], since=format_minute(incident['created']),
        alerts=f'{active} of {len(incident["members"])} alerts are open',
        **{key: value.strip() or MISSING.format(key.replace('_', ' '))
           for key, value in (('service', service), ('impact', impact), ('next_update', next_update))})


def find_message_problem(incident, text):
    """
    why a message must not leave yet, empty if it may
    """
    if not text.strip():
        return 'The message is empty.'
    if len(text) > MAX_MESSAGE:
        return f'The message is longer than {MAX_MESSAGE} characters.'
    for expression, name in INTERNAL:
        found = expression.search(text)
        if found:
            return f'The message contains {name}: {found.group()}'
    if sanitize(text) != text:
        return 'The message seems to contain a password or a token.'
    # shorter names would be found in common words
    for host in sorted({member['host'] for member in incident['members'] if len(member['host']) > 2}):
        if re.search(rf'(?<!\w){re.escape(host)}(?!\w)', text, re.I):
            return f'The message contains the name of the host {host}.'
    return ''


def add_message(incidents, identifier, audience, text, channel, author):
    """
    the user has approved exactly this text
    """
    incident = incidents.get(identifier)
    problem = find_message_problem(incident, text)
    if problem:
        raise IncidentError(problem)
    incidents.change(identifier, messages=(incident.get('messages') or []) + [{
        'time': incidents.clock(), 'audience': audience, 'text': text, 'channel': channel, 'by': author}])
    try:
        append_action_log(incidents.config_dir, {
            'action': 'message', 'server': '', 'host': incident['name'], 'service': '',
            'comment': f'{audience}: {text}'}, source='window', outcome='confirmed')
    except OSError:
        print_exc(file=sys.stdout)
