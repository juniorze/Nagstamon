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
"""
What helps when an alert comes back: where it comes from and which hypotheses were ruled out before

Changes, GMUDs and deploys which fit to the begin of an alert are written into its history when it begins, so they are
still known when the change is long gone. They only fit in time, which is no proof, and the texts say so.

No GUI imports here: this module must stay importable without Qt.
"""

from datetime import datetime, timedelta

from Nagstamon.automatic_downtime import load_gmud_rules
from Nagstamon.catalog import describe as describe_system, load, TIME_FORMAT
from Nagstamon.deploys import get_deploys
from Nagstamon.history import format_time, get_history

# a change might still be the cause for a while
CHANGE_SECONDS = 2 * 3600
MAX_TEXT = 300
NO_PROOF = 'same time, no proof'


class EvidenceError(Exception):
    """
    the text is meant for the user
    """


def find_changes(catalog, systems, environment, begin):
    """
    [(change, names of the touched systems, its end)] of what was done at this time or shortly before
    """
    found = []
    for change in catalog.changes:
        touched = [describe_system(catalog.by_id[name]) for name in change['systems'] if name in systems and
                   name in catalog.by_id and catalog.by_id[name]['environment'] == environment]
        # reading times is slow, and thousands of alerts may begin at once
        if touched:
            start, end = (datetime.strptime(change[key], TIME_FORMAT) for key in ('start', 'end'))
            if start <= begin <= end + timedelta(seconds=CHANGE_SECONDS):
                found.append((change, touched, end))
    return found


def find_deploys(config_dir, catalog, systems, environment, begin):
    """
    [(deploy, its time)] shortly before
    """
    return [(deploy, moment) for deploy, system in get_deploys(config_dir).of_systems(catalog, systems)
            for moment in [datetime.fromtimestamp(deploy['time'])] if system['environment'] == environment and
            moment <= begin <= moment + timedelta(seconds=CHANGE_SECONDS)]


def count_minutes(begin, since):
    return int((begin - since).total_seconds() // 60)


def find_origins(key, started, observed, conf, catalog=None):
    """
    texts about what was going on when an alert began, key is (monitor, host, service)
    """
    catalog = catalog or load(conf.configdir)
    begin, found = datetime.fromtimestamp(started), []
    system, _ = catalog.find(*key)
    if system:
        scope = catalog, {system['id'], *catalog.causes(system['id'])}, system['environment'], begin
        for change, touched, end in find_changes(*scope):
            when = 'during it' if begin <= end else f'{count_minutes(begin, end)} min after its end'
            found.append(f'From GMUD: {change["number"]}, {change["start"]} to {change["end"]}, {", ".join(touched)}, '
                         f'the alert began {when} ({NO_PROOF})')
        for deploy, moment in find_deploys(conf.configdir, *scope):
            found.append(f'From deploy: {deploy["service"]} {deploy["version"]} ({deploy["environment"]}), '
                         f'{moment:{TIME_FORMAT}}, told by {deploy["source"]}, the alert began '
                         f'{count_minutes(begin, moment)} min after it ({NO_PROOF})')
    # these have no begin, so they tell nothing about an alert which is older than its first observation
    if observed - started <= CHANGE_SECONDS:
        for rule in load_gmud_rules(conf.gmud_downtime_rules):
            if rule.enabled and rule.validate() and begin <= rule.deadline and rule.server == key[0] and \
                    any(word.casefold() in key[2].casefold() for word in rule.keywords):
                found.append(f'From GMUD: {rule.number}, until {rule.deadline:{TIME_FORMAT}}, its begin is not known '
                             f'({NO_PROOF})')
    return found


def rule_out(conf, keys, hypothesis, reason, author):
    """
    nobody has to try it again: neither the next shift nor when the alert comes back
    """
    hypothesis, reason = ' '.join(hypothesis.split()), ' '.join(reason.split())
    if not hypothesis:
        raise EvidenceError('Tell which hypothesis was ruled out.')
    if max(len(hypothesis), len(reason)) > MAX_TEXT:
        raise EvidenceError(f'At most {MAX_TEXT} characters are possible.')
    if conf.history_enabled is not True:
        raise EvidenceError('The history is switched off in the settings, so this could not be kept.')
    history = get_history(conf.configdir)
    for key in keys:
        if not history.find_incident(*key):
            raise EvidenceError(f'The history does not know {key[1]} as an open alert.')
    for key in keys:
        history.record_action(*key, 'ruled_out', author, ' - '.join(filter(None, (hypothesis, reason))), '')


def describe_known(history, monitor, host, service):
    """
    lines about the alert as it is now and about the times before, the newest first
    """
    now, before = [], []
    for event, is_open in history.evidence(monitor, host, service):
        text = event['text'] if event['kind'] == 'change' else f'Ruled out by {event["author"]}: {event["text"]}'
        (now if is_open else before).append(f'{format_time(event["observed"])}  {text}')
    return now, before
