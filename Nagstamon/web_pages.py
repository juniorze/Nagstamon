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
What DashManage (web_panel.py) shows beside the alerts, and what may be done there

Every page is a note and some tables; a row may have details and buttons. Whatever is done goes through the same
functions the windows use. Forms are in web_forms.py.

No GUI imports here. All of this runs in the threads of the server.
"""

from datetime import date, datetime, timedelta
from getpass import getuser
import sqlite3
import time
from urllib.parse import urlsplit

from Nagstamon import agent_api, mail, notifier, slack, teams, telegram_bot, tickets, triage, web_forms, webhook
from Nagstamon.alert_evidence import describe_known, EvidenceError, rule_out
from Nagstamon.alert_marks import get_marks, MAX_SNOOZE_SECONDS, NEW, SEEN, STAGE_NAMES, STAGES, WORKING
from Nagstamon.auto_tickets import get_auto_tickets
from Nagstamon.automation import get_engine
from Nagstamon.automation_runs import describe_result, describe_run
from Nagstamon.catalog import CatalogError, describe as describe_system, load as load_catalog
from Nagstamon.catalog_check import describe_check, get_open_alerts
from Nagstamon.control_room import worst
from Nagstamon.deliveries import get_deliveries
from Nagstamon.history import describe, format_time, get_history, HistoryError
from Nagstamon.incident_context import describe_context
from Nagstamon.incident_documents import make_review
from Nagstamon.incidents import get_incidents, IncidentError
from Nagstamon.itsm import ItsmError
from Nagstamon.monitor_relations import get_relations
from Nagstamon.nagvis_maps import get_state, list_maps, load_map, load_picture, MapError
from Nagstamon.oncall import describe_log, find_person, get_holidays, get_oncall, plan
from Nagstamon.priority import PRIORITIES
from Nagstamon.report_files import to_csv, to_json, to_text
from Nagstamon.reports import make_report, REPORTS
from Nagstamon.runbooks import get_library, is_released
from Nagstamon.service_tree import build
from Nagstamon.system_map import get_relation_edges, get_states, make_map
from Nagstamon.web_forms import MODE_NAMES

SOURCE = 'dashmanage'
PAGE, MAX_ROWS, MAX_SHOWN = 100, 200, 200
MAX_TARGETS, MAX_TEXT = 200, 1000
MAX_MESSAGE, MAX_RELATIONS = 200, 1000
DAY = 86400
CALENDAR_DAYS = 14
NOT_SENT = ('failed', 'expired')
LEVELS = {'customer': 'Customer', 'environment': 'Environment', 'system': 'System', 'host': 'Host',
          'service': 'Service', 'source': 'Monitor'}


class Refused(ValueError):
    """
    the user is told why
    """


def make_table(title, headers, rows, **others):
    """
    others are lists with one entry for every row: ids, details (a text), buttons, indents
    """
    return {'title': title, 'headers': headers, 'rows': [[str(cell) for cell in row] for row in rows], **others}


def make_button(do, label, value='', confirm=''):
    """
    do is a request of do_something(), or form, copy, delete, text and entry, which the page knows
    """
    return {'do': do, 'label': label, 'value': value, 'confirm': confirm}


def make_edits(kind, name, *others, copied=False):
    """
    buttons of an entry which has a form
    """
    return [make_button('form', 'Edit', kind), *others, *([make_button('copy', 'Copy', kind)] if copied else []),
            make_button('delete', 'Delete', kind, f'Delete "{name}"? It can not be brought back.')]


def join(names):
    return ', '.join(names)


# --- pages

def show_incidents(conf, servers):
    if conf.incidents_enabled is not True:
        return {'note': 'Incidents are switched off. Settings > Notifications > Systems and incidents switches them on, '
                        'and Systems tells which alerts belong together.', 'tables': []}
    incidents = get_incidents(conf.configdir)
    rows, ids, details, buttons = [], [], [], []
    for entry in incidents.all()[:MAX_SHOWN]:
        active = [member for member in entry['members'] if member['ended'] is None]
        closed = entry['state'] == 'closed'
        rows.append((entry['state'], STAGE_NAMES.get(entry['stage'], entry['stage']), entry['name'],
                     format_time(entry['created']), f'{len(active)} of {len(entry["members"])}',
                     worst([member['status'] for member in active]) if active else '-'))
        ids.append(entry['id'])
        details.append('\n'.join(
            f'{member["status"]}  {member["host"]} {member["service"]} ({member["monitor"]})\n'
            f'    since {format_time(member["started"])}' +
            (f', ended {format_time(member["ended"])}' if member['ended'] else '') + f'. {member["reason"]}'
            for member in entry['members']))
        buttons.append([
            make_button('text', 'Context', 'context'), make_button('form', 'Checklist', 'steps'),
            make_button('form', 'Review', 'review'), make_button('text', 'Review as text', 'review'),
            make_button('form', 'Message', 'message'), make_button('form', 'Judge possible cause', 'cause'),
            make_button('form', 'Merge', 'merge'), make_button('form', 'Split', 'split'),
            *([make_button('form', 'Tell it anyway', 'overrule')] if conf.inhibit_enabled is True else []),
            make_button('incident_working', 'Not in treatment' if entry.get('working') else 'In treatment',
                        '' if entry.get('working') else 'yes'),
            *(make_button('incident_stage', f'Stage: {STAGE_NAMES[stage]}', stage) for stage in STAGES
              if stage != entry['stage']),
            make_button('incident_open', 'Open again') if closed else make_button(
                'incident_close', 'Close incident', confirm='Some alerts are still open in the monitor, which is not told '
                'about this. Close the incident nevertheless?' if active else 'Close this incident?')])
    storms = ' '.join(f'Storm of alerts: {storm["scope"]}, up to {storm["alerts"]} new alerts within 5 minutes since '
                      f'{format_time(storm["since"])}.' for storm in incidents.storms())
    return {'note': storms or f'{len(rows)} incidents. Click one to see and do more.',
            'tables': [make_table('Incidents', ('State', 'Stage', 'System', 'Began', 'Alerts', 'Worst now'), rows,
                                  ids=ids, details=details, buttons=buttons)]}


def show_relations(conf, servers):
    relations = get_relations(conf.configdir)
    found = sorted(relations.all(), key=lambda entry: entry['accepted'])
    readings = [f'{monitor}: ' + (f'read {format_time(reading["read"])}' if reading['read'] else 'never read') +
                (f', last try failed: {reading["error"]}' if reading['error'] else '')
                for monitor, reading in sorted(relations.readings().items())]
    note = [relations.problem, *readings, '' if conf.monitor_relations_enabled is True else
            'Settings > Notifications switches reading them on.',
            f'The first {MAX_RELATIONS} of {len(found)}.' if len(found) > MAX_RELATIONS else '',
            'Only accepted relations hold a notification back.']
    found = found[:MAX_RELATIONS]
    return {'note': ' '.join(filter(None, note)), 'tables': [make_table(
        'Parents and dependencies the monitors told', ('Accepted', 'Monitor', 'Parent', 'Child', 'Source', 'Read'), [
            ('circle - not used' if entry['circle'] else 'yes' if entry['accepted'] else 'no', entry['monitor'],
             entry['parent'], entry['child'], entry['source'], format_time(entry['read']) if entry['read'] else '')
            for entry in found], ids=[[entry['monitor'], entry['parent'], entry['child']] for entry in found],
        buttons=[[] if entry['circle'] else [make_button('relation_refuse', 'Refuse') if entry['accepted'] else
                                             make_button('relation_accept', 'Accept')] for entry in found])]}


def show_tree(conf, servers):
    problems = agent_api.snapshot(servers)['problems']
    sources = {name: server.source_state for name, server in list(servers.items()) if server.enabled}
    root = build([(problem['server'], problem['host'], problem['service'], problem['status']) for problem in problems],
                 load_catalog(conf.configdir), sources)
    rows, indents = [], []

    def add(node, depth):
        rows.append((node['name'], LEVELS.get(node['level'], node['level']), node['status'], node['count'], node['note']))
        indents.append(depth)
        for child in node['children']:
            add(child, depth + 1)
    for child in root['children']:
        add(child, 0)
    return {'note': f'{root["count"]} alerts, worst: {root["status"] or "none"}. Only what the monitors report as a problem '
                    'is in the tree; nothing here is healthy because it is missing.',
            'tables': [make_table('Tree of alerts', ('Name', 'Level', 'Worst', 'Alerts', 'Note'), rows, indents=indents)]}


def get_problems(servers):
    return [(problem['server'], problem['host'], problem['service'], problem['status'])
            for problem in agent_api.snapshot(servers)['problems']]


def show_maps(conf, servers):
    alerts = get_problems(servers)
    rows, details = [], []
    for name in list_maps(conf.configdir):
        try:
            elements = load_map(conf.configdir, name)['elements']
            states = [(element, get_state(element, alerts, conf.configdir)) for element in elements]
        except (MapError, KeyError, TypeError) as error:
            rows.append((name, '?', '?', '?'))
            details.append(str(error))
            continue
        found = [state for _, state in states]
        rows.append((name, len([state for state in found if state]), found.count('down'), found.count('problem')))
        details.append('\n'.join(f'{state}: {element.get("name", "")} {element.get("service") or ""}'.rstrip()
                                 for element, state in states if state not in ('', 'ok')) or 'Nothing is reported.')
    return {'note': 'Maps are imported and their elements are linked in the window, which draws them too.',
            'tables': [make_table('Maps', ('Map', 'Elements', 'Down', 'Problems'), rows, details=details)]}


def read_map(conf, servers, name):
    """
    an imported map with the state of every element and the alerts which make it
    """
    alerts = get_problems(servers)
    try:
        found = load_map(conf.configdir, name)
        elements = [{**element, 'state': get_state(element, alerts, conf.configdir), 'alerts': [
            f'{monitor}: {status}' + (f' {service}' if service and element['kind'] == 'host' else '')
            for monitor, host, service, status in alerts if element['kind'] in ('host', 'service') and
            host == element['name'] and (element['kind'] == 'host' or service == element.get('service'))][:MAX_SHOWN]}
                    for element in found['elements']]
        picture = found.get('background')
        return {'name': name, 'alias': found.get('alias', ''), 'elements': elements,
                'unsupported': found.get('unsupported', []), 'picture': {
                    'kind': 'image/png' if picture['file'].endswith('.png') else 'image/jpeg',
                    'width': picture['width'], 'height': picture['height']} if picture else None}
    except MapError as error:
        raise Refused(str(error)) from error
    except (KeyError, TypeError, AttributeError) as error:
        raise Refused(f'The map {name} can not be read.') from error


def read_map_picture(conf, name):
    try:
        return load_picture(conf.configdir, name)
    except MapError as error:
        raise Refused(str(error)) from error


def read_systems(conf, servers, around):
    """
    the systems and what they need as the window draws them, around is empty, environment:... or system:...
    """
    catalog = load_catalog(conf.configdir)
    if catalog.problem:
        raise Refused(catalog.problem)
    choices = [('', 'All systems'),
               *((f'environment:{name}', f'All systems of {name}')
                 for name in sorted({system['environment'] for system in catalog.systems})),
               *sorted(((f'system:{system["id"]}', f'Around {describe_system(system)}') for system in catalog.systems),
                       key=lambda choice: choice[1])]
    if around not in dict(choices):
        raise Refused('This system is not in the catalog anymore.')
    kind, _, name = around.partition(':')
    found = make_map(catalog, name if kind == 'system' else '', name if kind == 'environment' else '',
                     get_relation_edges(catalog, get_relations(conf.configdir)))
    states = get_states(catalog, get_open_alerts(servers))
    return {'choices': choices, 'edges': found['edges'], 'nodes': {
        identifier: {**node, 'state': 'not in the catalog' if node['missing'] else states.get(identifier, '')}
        for identifier, node in found['nodes'].items()}}


def show_systems(conf, servers):
    catalog = load_catalog(conf.configdir)
    names = {system['id']: describe_system(system) for system in catalog.systems}
    customers = {customer['id']: customer['name'] for customer in catalog.customers}
    systems = [(system['name'], system['environment'], customers.get(system['customer'], system['customer']),
                system['criticality'], join(system['owners']), join(system['tags']),
                join(names.get(relation['system'], relation['system']) + ('' if relation['verified'] else ' (suggested)')
                     for relation in system['depends_on'])) for system in catalog.systems]
    details = ['\n'.join([
        'Contacts:', *(f'    {text}' for text in catalog.contacts(system['id'], date.today())),
        'Alerts which belong to it:', *('    ' + join(f'{key}: {value}' for key, value in rule.items() if value)
                                        for rule in system['match'])]) for system in catalog.systems]
    return {'note': catalog.problem or 'Systems tell which alerts belong together.', 'new': [] if catalog.problem else [
        make_button('form', 'New system', 'system'), make_button('form', 'New customer', 'customer'),
        make_button('form', 'New checklist', 'checklist'), make_button('form', 'Changes', 'changes'),
        make_button('text', 'Check', 'systems')], 'tables': [
        make_table('Systems', ('Name', 'Environment', 'Customer', 'Criticality', 'Owners', 'Tags', 'Depends on'), systems,
                   details=details, ids=[system['id'] for system in catalog.systems],
                   buttons=[make_edits('system', system['name']) for system in catalog.systems]),
        make_table('Checklists', ('Name', 'Version', 'Systems', 'Tags', 'Steps'), [
            (entry['name'], entry['version'], join(names.get(name, name) for name in entry['systems']), join(entry['tags']),
             len(entry['steps'])) for entry in catalog.checklists], ids=[entry['name'] for entry in catalog.checklists],
            buttons=[make_edits('checklist', entry['name']) for entry in catalog.checklists]),
        make_table('Changes', ('Number', 'Begin', 'End', 'Systems', 'Note'), [
            (entry['number'], entry['start'], entry['end'], join(names.get(name, name) for name in entry['systems']),
             entry['note']) for entry in catalog.changes]),
        make_table('Customers', ('Name', 'Other names', 'Monitors'), [
            (customer['name'], join(customer['aliases']), join(customer['monitors'])) for customer in catalog.customers],
            ids=[customer['id'] for customer in catalog.customers],
            buttons=[make_edits('customer', customer['name']) for customer in catalog.customers])]}


def show_triage(conf, servers):
    rules = triage.load(conf.configdir)
    ended = {rule['name'] for rule in rules.ended()}
    return {'note': rules.problem or 'Read from top to bottom, the first rule which fits decides for its effect.',
            'new': [] if rules.problem else [make_button('form', 'New rule', 'triage'),
                                             make_button('text', 'Preview with the current alerts', 'triage')], 'tables': [
        make_table('Triage rules', ('Name', 'Effect', 'Action', 'On', 'Host', 'Service', 'Statuses', 'Until', 'Reason'), [
            (rule['name'], triage.EFFECT_NAMES[rule['effect']], rule['action'],
             'ended' if rule['name'] in ended else 'yes' if rule['enabled'] else 'no', rule['host'], rule['service'],
             join(rule['statuses']), rule['until'], rule['reason']) for rule in rules.rules],
            ids=[rule['name'] for rule in rules.rules],
            buttons=[make_edits('triage', rule['name'], make_button('triage_off', 'Switch off') if rule['enabled'] else
                                make_button('triage_on', 'Switch on', confirm=f'"{rule["name"]}": {rule["action"]}, '
                                            f'{triage.EFFECT_NAMES[rule["effect"]]}. It works from the next collection on. '
                                            'Switch it on?'),
                                make_button('triage_up', 'Move up'), make_button('triage_down', 'Move down'))
                     for rule in rules.rules])]}


def show_oncall(conf, servers):
    oncall = get_oncall(conf.configdir)
    data, holidays, now = oncall.load(), get_holidays(conf), time.time()
    days = [date.today() + timedelta(days=number) for number in range(CALENDAR_DAYS + 1)]
    marks = [datetime.combine(day, datetime.min.time()).timestamp() for day in days]
    current, columns = [], []
    for schedule in data['schedules']:
        name, reason = find_person(data, schedule, now, holidays)
        current.append((schedule['name'], name or 'nobody', reason))
        parts = plan(data, schedule, marks[0], CALENDAR_DAYS + 1, holidays)
        columns.append([join(dict.fromkeys(person or 'nobody' for begin, end, person, _ in parts
                                           if begin < marks[row + 1] and end > marks[row]))
                        for row in range(CALENDAR_DAYS)])
    calendar = [(f'{days[row]:%a %Y-%m-%d}', *(column[row] for column in columns)) for row in range(CALENDAR_DAYS)]
    return {'note': oncall.problem or f'Escalation: {MODE_NAMES[data["mode"]]}.' + ('' if current else ' Nobody is planned.'),
            'new': [] if oncall.problem else [
                make_button('form', 'New schedule', 'schedule'), make_button('form', 'People and absences', 'people'),
                make_button('form', 'New escalation', 'policy'), make_button('form', 'Switch escalation', 'mode')],
            'tables': [
        make_table('On call now', ('Schedule', 'Person', 'Why'), current,
                   ids=[schedule['name'] for schedule in data['schedules']],
                   buttons=[make_edits('schedule', schedule['name']) for schedule in data['schedules']]),
        make_table('Escalations', ('Name', 'Priorities', 'Levels'), [
            (policy['name'], join(f'P{priority}' for priority in policy['priorities']),
             join(f'{level["to"]} after {level["minutes"]} minutes' for level in policy['levels']))
            for policy in data['policies']], ids=[policy['name'] for policy in data['policies']],
            buttons=[make_edits('policy', policy['name']) for policy in data['policies']]),
        make_table('Calendar', ('Day', *(schedule['name'] for schedule in data['schedules'])), calendar if current else []),
        make_table('Told', ('What',), [(describe_log(entry),) for entry in reversed(oncall.log()[-MAX_ROWS:])])]}


def show_runbooks(conf, servers):
    library = get_library(conf.configdir)
    runbooks = library.load()
    return {'note': library.problem or 'Steps are only approved in the window, which shows exactly what would be done.',
            'new': [] if library.problem else [make_button('form', 'New runbook', 'runbook')], 'tables': [make_table(
                'Runbooks', ('Name', 'Version', 'Released', 'Steps', 'Tags'),
                [(runbook['name'], runbook['version'], 'yes' if is_released(runbook) else 'no', len(runbook['steps']),
                  join(runbook['tags'])) for runbook in runbooks],
                details=['\n'.join([runbook['text'], '', *(f'{number}. {step["kind"]}: {step.get("text") or ""}'
                                                           for number, step in enumerate(runbook['steps'], 1))]).strip()
                         for runbook in runbooks], ids=[runbook['id'] for runbook in runbooks],
                buttons=[make_edits('runbook', runbook['name'], *([] if is_released(runbook) else [make_button(
                    'runbook_release', 'Release', runbook['version'], f'Release version {runbook["version"]} of '
                    f'"{runbook["name"]}"? Steps which act: '
                    f'{join(step["kind"] for step in runbook["steps"] if step["kind"] != "manual") or "none"}. Nothing is '
                    'executed now, every step still has to be approved for its alert.')])) for runbook in runbooks])]}


def show_runs(conf, servers):
    engine = get_engine()
    runs, paused = engine.runs.latest(MAX_SHOWN), engine.runs.paused()
    note = ' '.join(filter(None, ('' if engine.enabled else 'There are no active rules.', engine.runs.problem)))
    return {'note': note or f'The latest {MAX_SHOWN} runs at most.', 'tables': [
        make_table('Paused rules', ('Rule', 'Monitor', 'Host', 'Service', 'Failures', 'Until'), [
            (*(entry[key] for key in ('rule', 'monitor', 'host', 'service')), entry['failures'],
             format_time(entry['until'])) for entry in paused],
            ids=[[entry[key] for key in ('rule', 'monitor', 'host', 'service')] for entry in paused],
            buttons=[[make_button('resume', 'Resume', confirm='Let this rule start its script again?')] for _ in paused]),
        make_table('Runs', ('Queued', 'Rule', 'Monitor', 'Host', 'Service', 'State', 'Result'), [
            (format_time(run['queued']), run['rule'], run['monitor'], run['host'], run['service'], run['state'],
             describe_result(run) or run['error']) for run in runs], details=[describe_run(run) for run in runs])]}


def show_deliveries(conf, servers):
    deliveries = get_deliveries(conf.configdir)
    rows = deliveries.latest(MAX_SHOWN)
    return {'note': f'Kept for 7 days, the latest {MAX_SHOWN} are listed. {deliveries.problem}'.strip(), 'tables': [
        make_table('Sent notifications', ('Created', 'Channel', 'Target', 'Summary', 'State', 'Attempts', 'Error'), [
            (format_time(row['created']), row['channel'], row['target'], row['summary'], row['state'], row['attempts'],
             row['error']) for row in rows], ids=[row['number'] for row in rows],
            buttons=[[make_button('retry', 'Send again')] if row['state'] in NOT_SENT else [] for row in rows])]}


def show_monitors(conf, servers):
    rows, buttons = [], []
    for name in sorted(conf.servers, key=str.lower):
        server = conf.servers[name]
        try:
            # an address may have a user and a password
            address = urlsplit(str(server.monitor_url)).hostname or ''
        except ValueError:
            address = ''
        rows.append((name, server.type, address, 'yes' if server.enabled else 'no',
                     servers[name].source_state if server.enabled and name in servers else ''))
        buttons.append(make_edits('monitor', name, *([make_button('entry', 'Open web page', f'monitor {name}')]
                                                     if server.enabled else []), copied=True))
    return {'note': 'Passwords may be set here, but are never shown.', 'new': [make_button('form', 'New monitor', 'monitor')],
            'tables': [make_table('Monitors', ('Name', 'Type', 'Address', 'On', 'State'), rows, buttons=buttons,
                                  ids=sorted(conf.servers, key=str.lower))]}


def show_actions(conf, servers):
    names = sorted(conf.actions, key=str.lower)
    actions = [conf.actions[name] for name in names]
    return {'note': 'They are offered in the menu of the alerts in Nagstamon. Actions which start a program are only changed '
                    'in the window.', 'new': [make_button('form', 'New action', 'action')], 'tables': [
        make_table('Custom actions', ('Name', 'Type', 'Description', 'Monitor type', 'On'), [
            (action.name, action.type, action.description, action.monitor_type or 'all', 'yes' if action.enabled else 'no')
            for action in actions], ids=names,
            buttons=[[] if action.type.lower() == 'command' else make_edits('action', name, copied=True)
                     for name, action in zip(names, actions)])]}


def show_snoozed(conf, servers):
    snoozed = get_marks(conf.configdir).snoozed()
    return {'note': 'Hidden for a while, only in this Nagstamon.', 'tables': [make_table(
        'Snoozed alerts', ('Status', 'Host', 'Service', 'Monitor', 'Until', 'Reason'), [
            (entry['status'], entry['host'], entry['service'], entry['server'], format_time(entry['until']), entry['reason'])
            for entry in snoozed], ids=[[entry['server'], entry['host'], entry['service']] for entry in snoozed],
        buttons=[[make_button('wake', 'Show again')] for _ in snoozed])]}


PAGES = {'monitors': show_monitors, 'actions': show_actions, 'snoozed': show_snoozed, 'relations': show_relations,
         'incidents': show_incidents, 'tree': show_tree, 'maps': show_maps, 'systems': show_systems,
         'triage': show_triage, 'oncall': show_oncall, 'runbooks': show_runbooks, 'runs': show_runs,
         'deliveries': show_deliveries}


# --- history and reports

def read_history(conf):
    history = get_history(conf.configdir)
    # what was collected right before belongs to the answer
    history.flush(1)
    return history


def get_number(query, key):
    try:
        number = float(query[key])
    except (KeyError, ValueError):
        raise Refused(f'{key} has to be a number') from None
    if not 0 <= number < 1e11:
        raise Refused(f'{key} is out of range')
    return number


def search_history(conf, query):
    history = read_history(conf)
    since = history.clock() - get_number(query, 'period') if query.get('period') else None
    before = {'started': get_number(query, 'started'), 'id': query['before']} if query.get('before') else None
    alert = (query['host'], query.get('service', '')) if query.get('host') else None
    found, more = history.search(query.get('text', '')[:MAX_TEXT], query.get('monitor', ''), since, PAGE, before, alert)
    rows = []
    for incident in found:
        server = conf.servers.get(incident['monitor'])
        # nobody knows what became of it if the monitor is not asked anymore
        end = format_time(incident['ended']) if incident['ended'] is not None else \
            'still there' if server and server.enabled and conf.history_enabled is True else 'unknown'
        rows.append((format_time(incident['started']), end, incident['monitor'], incident['host'], incident['service'],
                     incident['worst'], ' '.join(incident['message'].split())[:MAX_MESSAGE]))
    last = found[-1] if found and more else None
    note = 'The history is switched off in the settings, nothing new is added.' if conf.history_enabled is not True \
        else history.problem
    return {'note': note or '', 'next': {'before': str(last['id']), 'started': repr(last['started'])} if last else None,
            'tables': [make_table('Alerts', ('Began', 'Ended', 'Monitor', 'Host', 'Service', 'Worst', 'Message'), rows,
                                  ids=[str(incident['id']) for incident in found])]}


def read_events(conf, query):
    return {'text': '\n'.join(describe(event) for event in read_history(conf).events(query.get('id', ''))) or
            'Nothing is known about this alert anymore.'}


def read_evidence(conf, query):
    now, before = describe_known(read_history(conf), *(query.get(key, '') for key in ('monitor', 'host', 'service')))
    return {'now': now, 'before': before}


def read_report(conf, query):
    kind = query.get('kind', 'shift')
    if kind not in REPORTS:
        raise Refused('unknown report')
    if query.get('period'):
        until = time.time()
        since = until - get_number(query, 'period')
    else:
        since, until = get_number(query, 'since'), get_number(query, 'until')
    if since >= until:
        raise Refused('The end has to be later than the beginning.')
    report = make_report(read_history(conf), kind, since, until, query.get('monitor', ''), conf)
    form = query.get('format', '')
    if form:
        if form not in ('csv', 'json', 'txt'):
            raise Refused('unknown format')
        if form == 'txt':
            return {'name': '', 'text': to_text(report)}
        name = f'nagstamon-{report["title"].lower().replace(" ", "-")}-{report["period"][:10]}.{form}'
        # the page adds the mark for Excel again
        return {'name': name, 'text': (to_csv if form == 'csv' else to_json)(report).decode('utf-8-sig')}
    return {'note': f'{report["title"]}, {report["period"]} ({report["time_zone"]}), {report["monitor"]}. '
                    f'Observed: {report["coverage"]}.', 'notes': list(report['notes']),
            'tables': [make_table(table['title'] + (f' (the first {MAX_ROWS} of {len(table["rows"])}, all of them are in the '
                                                    'exported file)' if len(table['rows']) > MAX_ROWS else ''),
                                  table['headers'], table['rows'][:MAX_ROWS]) for table in report['tables']]}


def read_text(conf, servers, kind, identifier):
    """
    what takes some time, so it is only made if somebody wants to read it
    """
    if kind == 'triage':
        return '\n'.join(triage.describe_preview(conf, agent_api.snapshot(servers)['problems'], triage.load(conf.configdir)))
    catalog = load_catalog(conf.configdir)
    if kind == 'systems':
        return describe_check(catalog, servers, conf.configdir)
    if kind not in ('context', 'review') or conf.incidents_enabled is not True:
        raise Refused('unknown text')
    incidents = get_incidents(conf.configdir)
    try:
        incident = incidents.get(identifier)
    except IncidentError as error:
        raise Refused(str(error)) from error
    if kind == 'context':
        return describe_context(incidents, incident, conf, catalog)
    return to_text(make_review(incident, read_history(conf) if conf.history_enabled is True else None))


def read(conf, servers, path, query):
    """
    None if there is nothing like that
    """
    monitor = query.get('monitor', '')
    if monitor and monitor not in conf.servers:
        raise Refused('unknown monitor')
    if path == '/api/history':
        return search_history(conf, query)
    if path == '/api/events':
        return read_events(conf, query)
    if path == '/api/evidence':
        return read_evidence(conf, query)
    if path == '/api/report':
        return read_report(conf, query)
    if path == '/api/text':
        return {'text': read_text(conf, servers, query.get('kind', ''), query.get('id', ''))}
    if path == '/api/map':
        return read_map(conf, servers, query.get('name', ''))
    if path == '/api/map/picture':
        return read_map_picture(conf, query.get('name', ''))
    if path == '/api/systems':
        return read_systems(conf, servers, query.get('around', ''))
    page = PAGES.get(path.removeprefix('/api/page/'))
    return page(conf, servers) if page else None


# --- what may be done

def act(conf, servers, request):
    """
    one command for a monitor, with the checks and the log every other way has too
    """
    try:
        result = agent_api.run_action(servers, request, agent_api.conf_defaults(conf), source=SOURCE,
                                      config_dir=conf.configdir)
    except agent_api.ActionError as error:
        agent_api.append_action_log(conf.configdir, request, error=str(error), source=SOURCE, sent=error.sent)
        raise Refused(str(error)) from error
    except Exception as error:
        agent_api.append_action_log(conf.configdir, request, error=repr(error), source=SOURCE, outcome='unknown')
        raise
    agent_api.append_action_log(conf.configdir, request, result=result, source=SOURCE)
    return result


def get_alerts(servers, request):
    alerts = request.get('alerts')
    if not isinstance(alerts, list) or not 0 < len(alerts) <= MAX_TARGETS:
        raise Refused(f'between 1 and {MAX_TARGETS} alerts are needed')
    keys = []
    for alert in alerts:
        if not isinstance(alert, list) or len(alert) != 3 or not all(isinstance(part, str) for part in alert):
            raise Refused('invalid alert')
        server = servers.get(alert[0])
        if server is None or alert[1] not in server.hosts:
            raise Refused(f'{alert[1]} has no alert anymore')
        keys.append(tuple(alert))
    return keys


def mark(conf, servers, do, request):
    """
    stage and responsible, which only this Nagstamon knows
    """
    marks, me, keys = get_marks(conf.configdir), getuser(), get_alerts(servers, request)
    value = str(request.get('value') or '')
    if do == 'take':
        marks.set_responsible(keys, me)
        # who takes over something which is waiting or validated does not start again
        marks.set_stage([key for key in keys if marks.get_stage(*key) in (NEW, SEEN)], WORKING, me)
    elif do == 'responsible':
        marks.set_responsible(keys, value)
    elif do == 'pin':
        marks.pin(keys, value == 'yes')
    elif do == 'wake':
        marks.wake(keys)
    elif do == 'priority':
        reason = request.get('reason')
        priority = {f'P{number}': number for number in PRIORITIES}.get(value)
        if value not in ('', 'automatic') and priority is None or not isinstance(reason, str) or len(reason) > MAX_TEXT:
            raise Refused('unknown priority')
        if priority and not reason.strip():
            raise Refused('An adjusted priority needs a reason.')
        marks.set_priority(keys, priority, reason)
    elif do == 'snooze':
        minutes, reason = request.get('minutes'), request.get('reason')
        if type(minutes) is not int or not 0 < minutes * 60 <= MAX_SNOOZE_SECONDS or not isinstance(reason, str) or \
                len(reason) > MAX_TEXT:
            raise Refused(f'between 1 and {MAX_SNOOZE_SECONDS // 60} minutes are possible')
        states = {(problem['server'], problem['host'], problem['service']): problem['status']
                  for problem in agent_api.snapshot(servers)['problems']}
        gone = [key for key in keys if key not in states]
        if gone:
            raise Refused(f'{gone[0][1]} has no alert anymore')
        marks.snooze([(*key, states[key]) for key in keys], minutes * 60, reason.strip())
    elif value in STAGES:
        marks.set_stage(keys, value, me)
    else:
        raise Refused('unknown stage')
    if do in ('snooze', 'wake'):
        # hidden or shown with the next answer of the monitor
        for name in {key[0] for key in keys}:
            servers[name].request_poll()


def change_incident(conf, do, identifier, value):
    if conf.incidents_enabled is not True:
        raise Refused('Incidents are switched off.')
    incidents = get_incidents(conf.configdir)
    if do == 'incident_seen':
        incidents.look_at(identifier)
    elif do == 'incident_stage':
        incidents.set_stage(identifier, value)
    elif do == 'incident_working':
        incidents.change(identifier, working=bool(value))
    else:
        incidents.close(identifier, do == 'incident_close')


def switch_rule(conf, name, enabled):
    rules = triage.load(conf.configdir)
    if rules.problem or name not in [rule['name'] for rule in rules.rules]:
        raise Refused(rules.problem or 'This rule does not exist anymore.')
    triage.save(conf.configdir, {'schema': triage.SCHEMA, 'rules': [
        {**rule, 'enabled': enabled} if rule['name'] == name else rule for rule in rules.rules]})


def wake(conf, servers, key):
    entries = [(entry['server'], entry['host'], entry['service']) for entry in get_marks(conf.configdir).snoozed()]
    if not isinstance(key, list) or tuple(key) not in entries:
        raise Refused('This alert is not snoozed anymore.')
    get_marks(conf.configdir).wake([tuple(key)])
    if key[0] in servers:
        servers[key[0]].request_poll()


def accept_relation(conf, key, accepted):
    relations = get_relations(conf.configdir)
    if key not in [[entry['monitor'], entry['parent'], entry['child']] for entry in relations.all() if not entry['circle']]:
        raise Refused('This relation does not exist anymore.')
    relations.accept(*key, accepted)


def release_runbook(conf, identifier, version):
    library = get_library(conf.configdir)
    if library.get(identifier)['version'] != version:
        raise Refused('The runbook was changed in the meantime, read it again.')
    library.release(identifier, getuser())


def run_test(conf, kind):
    """
    what the buttons beside the settings do, with the stored values - returns what the user reads
    """
    if kind == 'auto_tickets':
        lines = get_auto_tickets(conf.configdir).preview()
        return '\n'.join(lines[-20:]) if lines else 'The simulation would not have opened any yet.'
    if kind in tickets.SYSTEMS:
        try:
            return tickets.get_adapter(conf, kind).check()
        except ItsmError as error:
            return f'This did not work: {error}'
    tests = {'telegram': lambda: telegram_bot.send_test(conf.telegram_bot_token, conf.telegram_chat_ids),
             'webhook': lambda: webhook.send_test(conf.webhook_url, conf.webhook_secret),
             'teams': lambda: teams.send_test(conf.teams_url, notifier.get_monitor_links(conf)),
             'slack': lambda: slack.send_test(conf.slack_token, conf.slack_channels), 'mail': lambda: mail.send_test(conf)}
    if kind not in tests:
        raise Refused('unknown test')
    problem = tests[kind]()
    return f'This did not work: {problem}' if problem else 'Sent, look whether it arrived.'


def do_something(conf, servers, request):
    do, identifier = request.get('do'), request.get('id')
    try:
        if do in ('take', 'responsible', 'stage', 'snooze', 'pin', 'priority'):
            mark(conf, servers, do, request)
        elif do == 'rule_out':
            rule_out(conf, get_alerts(servers, request), str(request.get('value') or ''), str(request.get('reason') or ''),
                     getuser())
        elif do in ('incident_seen', 'incident_stage', 'incident_working', 'incident_open', 'incident_close'):
            change_incident(conf, do, identifier, request.get('value'))
        elif do in ('triage_on', 'triage_off'):
            switch_rule(conf, identifier, do == 'triage_on')
        elif do in ('triage_up', 'triage_down'):
            web_forms.move_triage(conf, identifier, -1 if do == 'triage_up' else 1)
        elif do == 'wake':
            wake(conf, servers, identifier)
        elif do in ('relation_accept', 'relation_refuse'):
            accept_relation(conf, identifier, do == 'relation_accept')
        elif do == 'runbook_release':
            release_runbook(conf, identifier, request.get('value'))
        elif do == 'clear_history':
            get_history(conf.configdir).clear()
        elif do == 'resume':
            engine = get_engine()
            entry = next((entry for entry in engine.runs.paused()
                          if [entry[key] for key in ('rule', 'monitor', 'host', 'service')] == identifier), None)
            if entry is None:
                raise Refused('This rule is not paused anymore.')
            engine.resume(entry, getuser())
        elif do == 'retry':
            if type(identifier) is not int:
                raise Refused('invalid notification')
            get_deliveries(conf.configdir).retry([identifier])
        else:
            raise Refused('unknown request')
    except (EvidenceError, IncidentError, CatalogError, HistoryError, sqlite3.Error, triage.TriageError) as error:
        raise Refused(str(error)) from error
    except OSError as error:
        raise Refused('This could not be stored.') from error
    return {'ok': True}
