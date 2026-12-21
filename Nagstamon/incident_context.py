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
What is known around an incident: its system, people, dependencies, possible causes, changes and similar ones

No GUI imports: this module must stay importable without Qt.
"""

from datetime import date
import time

from Nagstamon.catalog import describe
from Nagstamon.diagnostics import describe_results
from Nagstamon.history import format_time
from Nagstamon.oncall import describe_system, get_holidays, get_oncall


def find_causes(incidents, incident, conf, catalog):
    """
    possible causes which can be judged
    """
    return [entry['cause'] for entry in incidents.hypotheses(incident['id'], conf, catalog)
            if entry['strength'] != 'no evidence']


def describe_context(incidents, incident, conf, catalog):
    lines = []
    system = catalog.by_id.get(incident['system'])
    if system:
        lines += [describe(system), f'    Criticality: {system["criticality"]}',
                  f'    Owners: {", ".join(system["owners"]) or "not told"}', 'Contacts']
        lines += [f'    {text}' for text in catalog.contacts(system['id'], date.today())]
        oncall = describe_system(get_oncall(conf.configdir).load(), system['id'], time.time(),
                                 get_holidays(conf))
        if oncall:
            lines += ['On call now'] + [f'    {text}' for text in oncall]
        for title, found in (('Depends on', catalog.causes(system['id'])),
                             ('May be affected', catalog.affected(system['id']))):
            lines += [title] + ([f'    {" > ".join(describe(catalog.by_id[step]) for step in way)}'
                                 for way in found.values()] or ['    nothing which is verified'])
        suggested = set(catalog.causes(system['id'], verified=False)) - set(catalog.causes(system['id']))
        if suggested:
            lines.append('    only suggested: ' + ', '.join(describe(catalog.by_id[name]) for name in suggested))
        processes = {name['process'] for name in catalog.systems
                     if name['process'] and name['id'] in {system['id'], *catalog.affected(system['id'])}}
        lines.append('Processes, estimated out of the open alerts')
        lines += [f'    {entry["process"]}: {entry["state"]}' + ''.join(
                      f'\n        {text}' for text in entry['evidence'][:5])
                  for entry in catalog.processes(incidents.alerts(), incidents.healthy(),
                                                 set(incidents.monitors))
                  if entry['process'] in processes] or ['    none']
    else:
        lines.append('The system is not in the catalog anymore.')
    diagnosis = incident.get('diagnosis')
    if diagnosis:
        lines.append(f'Diagnosis of {" ".join(filter(None, diagnosis["alert"][1:]))} with the runbook '
                     f'"{diagnosis["runbook"]}" by {diagnosis["by"]}')
        lines += [f'    {text}' for text in describe_results(diagnosis['results']).split('\n')]
    hypotheses = incidents.hypotheses(incident['id'], conf, catalog)
    lines.append('Possible causes, by fixed rules - never certain, nothing is done by them')
    for entry in hypotheses:
        verdict = entry['verdict']
        judged = f' - judged {"right" if verdict["right"] else "wrong"} by {verdict["by"]}' + (
            f': {verdict["note"]}' if verdict['note'] else '') if verdict else ''
        lines.append(f'    {entry["strength"]}: {entry["cause"]}{judged}')
        lines += [f'        + {text}' for text in entry['signals']]
        lines += [f'        - {text}' for text in entry['against']]
    lines.append('Changes')
    lines += [f'    {text}' for text in incidents.find_changes(incident['id'], conf, catalog)] or \
             ['    none at this time']
    lines.append('Similar incidents before, which need not have the same cause')
    similar = incidents.find_similar(incident['id'], catalog)
    if not similar:
        lines.append('    none')
    for entry in similar:
        cause = entry['cause'] and f'{"cause" if entry["confirmed"] else "presumed cause"}: {entry["cause"]}'
        lines.append(f'    {format_time(entry["created"])} {entry["name"]}, {entry["relevance"]}%: {entry["why"]}')
        lines += [f'        {text}' for text in (cause, entry['solution'] and f'solution: {entry["solution"]}')
                  if text]
    return '\n'.join(lines)
