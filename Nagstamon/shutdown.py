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
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA

"""
start and end the services which run beside the collection, with or without a window
"""

import threading

from Nagstamon.log_sanitizer import print_exc


def start_services(mode='desktop'):
    """
    a failure of one of them must never stop Nagstamon
    """
    from Nagstamon import agent_api, inbound, integration_health, notifier, telegram_bot
    from Nagstamon.config import conf
    for step in (lambda: agent_api.apply_agent_api(conf.agent_api_enabled, mode),
                 telegram_bot.apply_telegram,
                 inbound.apply_inbound,
                 notifier.apply_webhook,
                 integration_health.watch_services):
        try:
            step()
        except Exception:
            print_exc()


def stop_services(deadline):
    """
    nothing new is started, running commands and scripts may finish until deadline (time.monotonic())
    """
    from Nagstamon import agent_api, automation, chains, deliveries, health, history, inbound, status_files, \
        telegram_bot
    steps = (health.mark_stopped,
             telegram_bot.stop_telegram,
             inbound.stop_inbound,
             chains.stop_chains,
             lambda: agent_api.begin_shutdown(deadline),
             agent_api.stop_agent_api,
             lambda: automation.stop_engine(deadline),
             lambda: deliveries.stop_deliveries(deadline),
             lambda: status_files.stop_status_files(deadline),
             # last, because the others may still tell it about actions
             lambda: history.stop_histories(deadline))
    for step in steps:
        try:
            step()
        except Exception:
            print_exc()
