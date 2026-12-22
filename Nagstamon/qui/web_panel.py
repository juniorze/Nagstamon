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

from Nagstamon.agent_api import ACTIONS, conf_defaults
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
                              QTimer,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.details import describe_source
from Nagstamon.qui import web_monitors, web_settings
from Nagstamon.servers import servers
from Nagstamon import web_forms, web_pages, web_view
from Nagstamon.web_panel import make_status, prepare_overview, WebPanel

# seconds: several tabs share an answer, and a blocked window must not keep the page waiting
SHARED, PATIENCE = 1, 10
TEXTS = {'info': 'status_information', 'last_check': 'last_check', 'duration': 'duration', 'attempt': 'attempt',
         'comment': 'comment'}

# windows which are no entry of the menu, and what has to choose a file there
WINDOWS = {'automation_rules': lambda: dialogs.show_rules(),
           'check_version': lambda: dialogs.settings.button_check_for_new_version_clicked(),
           'history_backup': lambda: dialogs.settings.integrations.backup_history(),
           'history_restore': lambda: dialogs.settings.integrations.restore_history(),
           **{f'settings {number}': lambda number=number: dialogs.settings.show(tab=number) for number in range(20)}}


class WebBridge(QObject):
    # only the thread of the window may look at its tables
    wanted = Signal(object)
    # something was changed by the page, or it wants an entry of the menu
    changed = Signal()
    entry_wanted = Signal(str)

    def __init__(self):
        super().__init__()
        self.panel = None
        self.lock, self.lock_overview = Lock(), Lock()
        self.status, self.read_at = None, 0
        # another object whenever an answer from before is too old
        self.news = self.news_read = None
        self.wanted.connect(self.answer, Qt.ConnectionType.QueuedConnection)
        self.changed.connect(self.tell_change, Qt.ConnectionType.QueuedConnection)
        self.entry_wanted.connect(self.trigger, Qt.ConnectionType.QueuedConnection)
        # name -> entry of the menu, set by the menu
        self.entries = {}

    @Slot()
    def open(self):
        try:
            if self.panel is None:
                self.panel = WebPanel(self.get_status, self.get_overview,
                                      self.get_page,
                                      self.write).start()
                dialogs.shift_panel.news.connect(self.expect_news)
            webbrowser_open(self.panel.make_link())
        except Exception as error:
            QMessageBox.warning(None, 'DashManage', f'DashManage could not be opened: {error}')

    def stop(self):
        panel, self.panel = self.panel, None
        if panel:
            dialogs.shift_panel.news.disconnect(self.expect_news)
            panel.stop()

    # --- threads of the server

    def get_status(self):
        with self.lock:
            # news which come while the window is read are for the next time
            news = self.news
            if self.status is None or news is not self.news_read or monotonic() - self.read_at > SHARED:
                self.status = self.do_in_window(self.read)
                self.read_at, self.news_read = monotonic(), news
            return self.status

    def do_in_window(self, work):
        question = {'done': Event(), 'work': work}
        self.wanted.emit(question)
        if not question['done'].wait(PATIENCE):
            # nothing is done later which the page believes to have failed
            question['late'] = True
            raise TimeoutError
        if 'error' in question:
            raise question['error']
        return question['answer']

    def get_page(self, path, query):
        if path == '/api/view':
            return web_view.read(conf)
        if path == '/api/settings':
            return self.do_in_window(web_settings.read)
        if path.startswith('/api/form/'):
            kind, copied = path.removeprefix('/api/form/'), query.get('copy') == '1'
            if kind in web_monitors.FORMS:
                return self.do_in_window(lambda: web_monitors.FORMS[kind][0](query.get('id', ''), copied))
            if kind not in web_forms.FORMS:
                return None
            return web_forms.read(conf, kind, self.get_identifier(kind, query.get('id', '')))
        return web_pages.read(conf, servers, path, query)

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

    def write(self, path, request):
        if path == '/api/action':
            return web_pages.act(conf, servers, request)
        if path == '/api/do':
            answer = web_pages.do_something(conf, servers, request)
            self.changed.emit()
            # what was just changed has to be in the next answer
            self.news = object()
            return answer
        if path == '/api/settings':
            return self.ask_first(lambda: {'note': self.do_in_window(
                lambda: web_settings.change(request.get('values'), self.get_confirmed(request)))})
        if path == '/api/view':
            return self.do_in_window(lambda: web_view.change(conf, request.get('view')))
        if path == '/api/form':
            return self.ask_first(lambda: self.save_form(request))
        if path == '/api/delete':
            return self.delete(request)
        if path == '/api/test':
            return {'ok': True, 'text': web_pages.run_test(conf, request.get('kind'))}
        if path == '/api/entry':
            name = request.get('name')
            if not isinstance(name, str) or name not in self.entries and name not in WINDOWS:
                raise ValueError('unknown entry')
            self.entry_wanted.emit(name)
            return {'ok': True}
        return None

    @staticmethod
    def get_confirmed(request):
        confirmed = request.get('confirmed')
        return [text for text in confirmed if isinstance(text, str)] if isinstance(confirmed, list) else []

    @staticmethod
    def ask_first(method):
        """
        what needs a yes is done when the same request comes again with the text of the question
        """
        try:
            return {'ok': True, **method()}
        except web_forms.Question as question:
            return {'question': str(question)}

    @staticmethod
    def get_identifier(kind, text):
        if kind != 'handover':
            return text
        period, _, monitor = text.partition(' ')
        return [int(period) if period.isdecimal() else 0, monitor]

    def save_form(self, request):
        kind, identifier, values = request.get('kind'), request.get('id') or '', request.get('values')
        if not isinstance(kind, str) or not isinstance(identifier, str):
            raise ValueError('invalid request')
        if kind in web_monitors.FORMS:
            return {'note': self.do_in_window(lambda: web_monitors.FORMS[kind][1](
                identifier, request.get('copy') is True, values, self.get_confirmed(request)))}
        if kind not in web_forms.FORMS:
            raise ValueError('unknown form')
        answer = web_forms.save(conf, kind, self.get_identifier(kind, identifier), values, self.get_confirmed(request))
        self.changed.emit()
        return answer

    def delete(self, request):
        kind, identifier = request.get('kind'), request.get('id')
        if not isinstance(kind, str) or not isinstance(identifier, str) or not identifier:
            raise ValueError('invalid request')
        if kind in web_monitors.FORMS:
            self.do_in_window(lambda: web_monitors.FORMS[kind][2](identifier))
        elif kind in web_forms.FORMS:
            web_forms.delete(conf, kind, identifier)
            self.changed.emit()
        else:
            raise ValueError('unknown form')
        return {'ok': True}

    # --- thread of the window

    @Slot()
    def expect_news(self):
        self.news = object()
        if self.panel:
            self.panel.log.expect_news()

    @Slot()
    def tell_change(self):
        dialogs.shift_panel.changed.emit()
        dialogs.snoozed.changed.emit()
        dialogs.shift_panel.expect_news()

    @Slot(str)
    def trigger(self, name):
        method = self.entries[name].trigger if name in self.entries else WINDOWS.get(name)
        if method:
            # some windows only come back when they are closed
            QTimer.singleShot(0, method)

    @Slot(object)
    def answer(self, question):
        if question.get('late'):
            return
        try:
            question['answer'] = question['work']()
        except Exception as error:
            question['error'] = error
        question['done'].set()

    def read(self):
        """
        the same alerts the tables have, so filters, snoozes and triage rules count here too
        """
        tables = dialogs.shift_panel.get_tables()
        # both come from the same rows in the same order
        rows = [row for table in tables for row in table.model().all_rows]
        alerts = [(entry, {name: str(row[HEADERS_KEYS_COLUMNS[key]] or '') for name, key in TEXTS.items()})
                  for entry, row in zip(dialogs.shift_panel.read(), rows, strict=True)]
        monitors = [{'name': table.server.name, 'type': table.server.TYPE, 'source': describe_source(table.server),
                     'actions': [action for action in ACTIONS if action.capitalize() in table.server.MENU_ACTIONS],
                     'known': table.server.last_success is not None,
                     'current': table.server.last_success is not None and table.server.source_state == 'OK'}
                    for table in tables]
        return make_status(alerts, monitors, getuser(),
                           sum(getattr(table.server, 'triage_hidden', 0) for table in tables), conf_defaults(conf),
                           list(self.entries))


web = WebBridge()
