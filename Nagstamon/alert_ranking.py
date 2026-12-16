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
What the columns Priority and SLA tell about the alerts of the table

No GUI imports here: this module must stay importable without Qt.
"""

from collections import namedtuple
import time

from Nagstamon.alert_marks import get_marks
from Nagstamon.history import get_history
from Nagstamon.priority import decide, load_rules
from Nagstamon.sla import evaluate, explain, get_settings, most_urgent

Ranked = namedtuple('Ranked', ('priority', 'sla', 'remaining', 'reason'))
# without a target there is all the time of the world
NOT_RANKED = Ranked('', '', float('inf'), '')


class Ranking:
    """
    the settings as they are while a table gets filled
    """

    def __init__(self, conf):
        self.rules = load_rules(conf.priority_rules)
        self.settings = get_settings(conf)
        self.marks = get_marks(conf.configdir)
        self.history = get_history(conf.configdir) if conf.history_enabled is True else None

    def rank(self, monitor, item):
        host, service = item.get_host_name(), '' if item.is_host() else item.get_service_name()
        priority, reason = decide(self.rules, monitor, host, service, item.status)
        adjusted = self.marks.get_priority(monitor, host, service)
        text = f'P{priority}'
        if adjusted:
            priority = adjusted['priority']
            # the star tells that somebody has a reason for it
            text, reason = f'P{priority}*', f'P{priority}, adjusted: {adjusted["reason"]}\nBy the rules {reason}'
        if not self.settings.targets.get(priority):
            return Ranked(text, '', float('inf'), reason)
        if self.history is None:
            return Ranked(text, '', float('inf'), f'{reason}\nThe SLA needs the history, which is switched off.')
        state = most_urgent(evaluate(self.history.live_case(monitor, str(item.site), host, service), priority,
                                     self.settings, time.time()))
        if not state:
            return Ranked(text, '', float('inf'), reason)
        return Ranked(text, state['text'], state['remaining'], f'{reason}\n{explain(state)}')
