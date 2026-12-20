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
Decides after every collection what is told to the webhook, and who has to be reminded of alerts nobody cares for

An alert is told as soon as it is one the user wants to know: it is shown and its state is one of those which are
notified. From then on everything about it is told until it is over, also if it gets hidden meanwhile.

No GUI imports here: this module must stay importable without Qt.
"""

import json
import uuid

from Nagstamon import triage
from Nagstamon.alert_marks import get_marks
from Nagstamon.deliveries import get_deliveries
from Nagstamon.history import collect_alerts, compare
from Nagstamon.incidents import get_group_seconds, is_storm, why_inhibited
from Nagstamon.oncall import Escalation, get_oncall, WATCH_SECONDS
from Nagstamon.priority import decide, load_rules, PRIORITIES
from Nagstamon.status_files import iso
from Nagstamon.telegram_bot import alert_states, get_telegram_targets
from Nagstamon import mail, slack, teams
from Nagstamon.webhook import find_problem, get_target, SCHEMA, WebhookSender

# their messages do not wait for others
URGENT_STATES = ('DOWN', 'UNREACHABLE', 'DISASTER', 'CRITICAL', 'HIGH')
DETAILS = ('acknowledged', 'unacknowledged', 'downtime', 'downtime_end')
KINDS = ('opened', 'replaced', 'status', 'resolved', 'reminder') + DETAILS
MAX_REMINDER_MINUTES, MAX_REMINDERS = 1440, 20
# what is kept about an alert besides the incident itself
MARKS = {'told': False, 'noticed': 0, 'reminders': 0, 'waiting': 0, 'level': 0}


# --- settings

def load_reminders(text):
    """
    {priority: {'minutes', 'times'}} - broken ones are left out
    """
    try:
        data = json.loads(text or '{}')
        rules = {priority: data.get(str(priority)) for priority in PRIORITIES}
    except (ValueError, AttributeError):
        return {}
    return {priority: {'minutes': rule['minutes'], 'times': rule['times']} for priority, rule in rules.items()
            if isinstance(rule, dict) and type(rule.get('minutes')) is int and type(rule.get('times')) is int and
            0 < rule['minutes'] <= MAX_REMINDER_MINUTES and 0 < rule['times'] <= MAX_REMINDERS}


def save_reminders(rules):
    rules = {str(priority): rule for priority, rule in rules.items() if rule['minutes'] and rule['times']}
    return json.dumps(rules) if rules else ''


def is_webhook_on(conf):
    return conf.webhook_enabled is True and not find_problem(conf.webhook_url)


def is_teams_on(conf):
    return getattr(conf, 'teams_enabled', False) is True and not teams.find_problem(getattr(conf, 'teams_url', ''))


def get_channels(conf):
    """
    B-075, B-076 and B-077: {channel: (targets, sender)} of the channels which get the same changes as the webhook
    """
    channels = {}
    if is_teams_on(conf):
        channels['teams'] = ([teams.get_target(conf.teams_url)],
                             lambda: teams.TeamsSender(conf.teams_url, get_monitor_links(conf)))
    if getattr(conf, 'slack_enabled', False) is True and conf.slack_token and slack.parse_channels(conf.slack_channels):
        channels['slack'] = (slack.parse_channels(conf.slack_channels), lambda: slack.SlackSender(conf.slack_token))
    if getattr(conf, 'mail_enabled', False) is True and mail.is_set_up(conf):
        channels['mail'] = (['mail'], lambda: mail.MailSender(mail.get_transport(conf),
                                                              mail.parse_recipients(conf.mail_recipients)))
    return channels


def get_monitor_links(conf):
    return {name: str(getattr(server, 'monitor_url', '') or '')
            for name, server in getattr(conf, 'servers', {}).items()}


def get_reminded_chats(conf):
    return get_telegram_targets(conf) if load_reminders(conf.reminder_rules) else []


def is_escalating(conf):
    data = get_oncall(conf.configdir).load()
    return data['mode'] != 'off' and bool(data['policies'])


def configure(queue, conf):
    queue.valid_seconds = max(1, int(conf.delivery_minutes)) * 60
    queue.window = get_group_seconds(conf)


def apply_webhook(conf=None, queue=None):
    """
    follow the settings - called at startup and after OK in settings
    """
    if conf is None:
        from Nagstamon.config import conf
    wanted = is_webhook_on(conf)
    queue = queue or get_deliveries(conf.configdir)
    configure(queue, conf)
    channels = get_channels(conf)
    if not wanted and not channels and not get_reminded_chats(conf) and not is_escalating(conf):
        # later everything is new again, but nobody wants to be told about it
        queue.known = {}
        queue.forget_known()
    queue.end('webhook')
    queue.drop_others('webhook', {get_target(conf.webhook_url)} if wanted else ())
    if wanted:
        queue.start('webhook', WebhookSender(conf.webhook_url, conf.webhook_secret))
    # B-075, B-076 and B-077 the same changes in Teams, Slack and by e-mail
    for channel in ('teams', 'slack', 'mail'):
        queue.end(channel)
        targets, make_sender = channels.get(channel, ((), None))
        queue.drop_others(channel, set(targets))
        if make_sender:
            try:
                queue.start(channel, make_sender())
            except ValueError:
                # settings which can not work, the settings dialog tells why
                pass


# --- collections

def describe(event):
    target = event['host'] + (f' / {event["service"]}' if event['service'] else '')
    return f'{event["status"]} {target} ({event["monitor"]})'


def update(monitor, known, items, conf, now, marks, escalation=None):
    """
    (what is known now, events) - known is None if nobody looked before
    """
    first, last = known is None, (known or {}).get('last')
    before = {} if first else {(entry['site'], entry['host'], entry['service']): entry for entry in known['incidents']}
    incidents, changed, found, _ = compare(monitor, before, items, now, last)
    states, reminders, rules = alert_states(conf), load_reminders(conf.reminder_rules), load_rules(conf.priority_rules)
    # only what was watched counts for the escalation
    missed = now - last if last and now - last > WATCH_SECONDS else 0
    by_incident = {}
    for event in found:
        by_incident.setdefault(event['incident'], []).append(event)
    events = []

    def tell(incident, kind, item=None, event=None, **others):
        event = event or {}
        events.append({
            'schema': SCHEMA, 'id': uuid.uuid4().hex, 'time': iso(now), 'event': kind,
            'not_before': iso(event.get('not_before')), 'monitor': monitor, 'alert': incident['id'],
            'site': incident['site'], 'host': incident['host'], 'service': incident['service'],
            'native': incident['native'], 'status': incident['status'], 'previous': event.get('previous', ''),
            'priority': f'P{get_priority(incident)}', 'text': item.status_information if item else '', **others})

    def get_priority(incident):
        name = monitor, incident['host'], incident['service']
        adjusted = marks.get_priority(*name)
        return adjusted['priority'] if adjusted else decide(rules, *name, incident['status'])[0]

    for key, incident in incidents.items():
        item = items[key]
        for name, value in MARKS.items():
            incident.setdefault(name, value)
        # only needed by the history
        incident['message'] = ''
        wanted = bool(item.visible) and item.status in states and \
            not why_inhibited(conf, monitor, incident['host'], incident['service']) and \
            not triage.suppresses(conf, 'notify', monitor, incident['host'], incident['service'], item.status,
                                  getattr(item, 'groups', ''), getattr(item, 'duration', ''))
        news = by_incident.get(incident['id'], [])
        if not incident['told']:
            if not wanted:
                continue
            incident.update(told=True, noticed=now, reminders=0, waiting=now, level=0)
            if not first:
                opened = next((event for event in news if event['kind'] == 'opened'), None)
                tell(incident, 'opened', item, opened or {'not_before': last})
            continue
        for event in news:
            if event['kind'] in KINDS:
                tell(incident, event['kind'], item, event)
            if event['kind'] in ('status', 'replaced'):
                incident.update(noticed=now, reminders=0)
        if item.acknowledged or item.scheduled_downtime and not getattr(item, 'escalated', False):
            # somebody cares for it
            incident.update(noticed=now, reminders=0, waiting=now, level=0)
            continue
        # alerts told by a version before do not have it
        incident['waiting'] = (incident['waiting'] or now) + missed
        if marks.get_responsible(monitor, incident['host'], incident['service']):
            incident.update(waiting=now, level=0)
        elif wanted and escalation:
            escalation.look_at(monitor, incident, get_priority(incident), item.status_information)
        if wanted and reminders:
            rule = reminders.get(get_priority(incident))
            if rule and incident['reminders'] < rule['times'] and now - incident['noticed'] >= rule['minutes'] * 60:
                incident.update(noticed=now, reminders=incident['reminders'] + 1)
                tell(incident, 'reminder', item, reminder=incident['reminders'], reminders=rule['times'])
    for incident in changed:
        if incident['ended'] is not None and incident.get('told'):
            tell(incident, 'resolved', event=by_incident[incident['id']][-1])
    return {'last': now, 'incidents': list(incidents.values())}, events


def observe(monitor, hosts, conf, queue=None):
    """
    a collection has succeeded
    """
    webhook = is_webhook_on(conf)
    channels = get_channels(conf)
    chats = get_reminded_chats(conf)
    escalation = Escalation(conf, 0)
    if not webhook and not channels and not chats and not escalation.active:
        return
    queue = queue or get_deliveries(conf.configdir)
    configure(queue, conf)
    # every monitor has only one thread, so nobody else changes its state
    if monitor not in queue.known:
        queue.known[monitor] = queue.load_known(monitor)
    storm = is_storm(conf)
    escalation.now = now = queue.clock()
    known, events = update(monitor, queue.known[monitor], collect_alerts(hosts), conf, now,
                           get_marks(conf.configdir), escalation)
    queue.known[monitor] = known
    state = monitor, known
    if webhook:
        wanted = [event for event in events if conf.webhook_details is True or event['event'] not in DETAILS]
        queue.add('webhook', get_target(conf.webhook_url), [
            {'id': event['id'], 'summary': f'{event["event"]}: {describe(event)}',
             'urgent': event['event'] in ('opened', 'status', 'reminder') and
             (event['priority'] == 'P1' if storm else event['status'] in URGENT_STATES),
             'payload': event} for event in wanted], state)
        state = None
    for channel, (targets, _) in channels.items():
        for target in targets:
            queue.add(channel, target, [
                {'id': event['id'],
                 'summary': f'{event["event"]}: {describe(event)}',
                 'urgent': event['event'] in ('opened', 'status', 'reminder') and
                 (event['priority'] == 'P1' if storm else event['status'] in URGENT_STATES),
                 'payload': event} for event in events if event['event'] not in DETAILS], state)
            state = None
    for chat in chats:
        queue.add('telegram', chat, [
            {'id': event['id'], 'summary': f'reminder: {describe(event)}', 'urgent': event['status'] in URGENT_STATES,
             'payload': {'text': f'Reminder {event["reminder"]} of {event["reminders"]}: {describe(event)}\n'
                                 f'  {event["text"]}'}}
            for event in events if event['event'] == 'reminder'], state)
        state = None
    usual = get_telegram_targets(conf)
    for chat, entries in escalation.get_messages(usual, bool(usual)).items():
        queue.add('telegram', chat, entries, state)
        state = None
    if state:
        # nobody is told anything, but the time goes on
        queue.add('telegram', '', [], state)
        # no sender may be running
        queue.persist()
