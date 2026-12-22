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
What became of a command of the window, judged like the ones of agents, Telegram and the web page

No GUI imports here: this module must stay importable without Qt.
"""

from Nagstamon.agent_api import action_outcome, ActionError, UNKNOWN_MESSAGE
from Nagstamon.history import ACTIONS
from Nagstamon.log_sanitizer import sanitize


def judge(server, response):
    """
    (outcome for the history, problem for the user), no problem if the monitor accepted the command
    """
    # nothing was told, so there is nothing to judge
    if response is None:
        return 'sent', ''
    try:
        return ('sent', '') if action_outcome(server, response) == 'confirmed' else ('result unknown', UNKNOWN_MESSAGE)
    except ActionError as error:
        return 'failed', str(error)


def describe(action, monitor, host, service, problem):
    alert = f'{host}: {service}' if service else host
    return f'{ACTIONS.get(action, action)} of {alert} on {monitor}: {" ".join(sanitize(problem).split())}'
