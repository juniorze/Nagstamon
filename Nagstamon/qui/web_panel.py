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
Gives the page in the browser (web_panel.py) what the window shows, only while somebody asks for it
"""

from getpass import getuser
from threading import Event, Lock
from time import monotonic

from Nagstamon.config import conf
from Nagstamon.dashboard import make_overview
from Nagstamon.helpers import webbrowser_open
from Nagstamon.history import get_history
from Nagstamon.qui.constants import HEADERS_KEYS_COLUMNS
from Nagstamon.qui.dialogs import dialogs
from Nagstamon.qui.dialogs.dashboard import DialogDashboard
from Nagstamon.qui.qt import (QMessageBox,
                              QObject,
                              Qt,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.details import describe_source
from Nagstamon.web_panel import make_status, prepare_overview, WebPanel

# seconds: several tabs share an answer, and a blocked window must not keep the page waiting
SHARED, PATIENCE = 1, 10
TEXTS = {'info': 'status_information', 'last_check': 'last_check', 'duration': 'duration', 'attempt': 'attempt',
         'comment': 'comment'}


class WebBridge(QObject):
    # only the thread of the window may look at its tables
    wanted = Signal(object)

    def __init__(self):
        super().__init__()
        self.panel = None
        self.lock, self.lock_overview = Lock(), Lock()
        self.status, self.read_at = None, 0
        self.wanted.connect(self.answer, Qt.ConnectionType.QueuedConnection)

    @Slot()
    def open(self):
        try:
            if self.panel is None:
                self.panel = WebPanel(self.get_status, self.get_overview).start()
            webbrowser_open(self.panel.make_link())
        except Exception as error:
            QMessageBox.warning(None, 'DashManage', f'DashManage could not be opened: {error}')

    def stop(self):
        panel, self.panel = self.panel, None
        if panel:
            panel.stop()

    # --- threads of the server

    def get_status(self):
        with self.lock:
            if self.status is None or monotonic() - self.read_at > SHARED:
                question = {'done': Event()}
                self.wanted.emit(question)
                if not question['done'].wait(PATIENCE):
                    raise TimeoutError
                if 'error' in question:
                    raise question['error']
                self.status, self.read_at = question['status'], monotonic()
            return self.status

    def get_overview(self, monitor, period):
        if monitor and not (monitor in conf.servers and conf.servers[monitor].enabled):
            raise ValueError('unknown monitor')
        # one after the other, a long period takes its time
        with self.lock_overview:
            history = get_history(conf.configdir)
            # what was collected right before belongs to the answer
            history.flush(1)
            until = history.clock()
            overview = make_overview(history, until - period, until, monitor, conf)
            overview['automation'] = DialogDashboard.get_automation(until - period, until, monitor)
            overview['enabled'] = conf.history_enabled is True
            return prepare_overview(overview)

    # --- thread of the window

    @Slot(object)
    def answer(self, question):
        try:
            question['status'] = self.read()
        except Exception as error:
            question['error'] = error
        question['done'].set()

    @staticmethod
    def read():
        """
        the same alerts the tables have, so filters, snoozes and triage rules count here too
        """
        tables = dialogs.shift_panel.get_tables()
        # both come from the same rows in the same order
        rows = [row for table in tables for row in table.model().all_rows]
        alerts = [(entry, {name: str(row[HEADERS_KEYS_COLUMNS[key]] or '') for name, key in TEXTS.items()})
                  for entry, row in zip(dialogs.shift_panel.read(), rows, strict=True)]
        monitors = [{'name': table.server.name, 'type': table.server.TYPE, 'source': describe_source(table.server),
                     'known': table.server.last_success is not None,
                     'current': table.server.last_success is not None and table.server.source_state == 'OK'}
                    for table in tables]
        return make_status(alerts, monitors, getuser(),
                           sum(getattr(table.server, 'triage_hidden', 0) for table in tables))


web = WebBridge()
