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
Ticket window of one alert: tickets linked to it, create one, link an existing one, comment - in Jira, GLPI or
ServiceNow, whichever are set up

Nothing is written before a button is pressed and confirmed, the work runs in a thread of its own.
"""

from getpass import getuser
import threading

from Nagstamon import tickets
from Nagstamon.auto_tickets import get_auto_tickets
from Nagstamon.config import conf
from Nagstamon.itsm import ItsmError, TicketRef
from Nagstamon.itsm_writes import WriteError
from Nagstamon.qui.qt import (QComboBox,
                              QDialog,
                              QFormLayout,
                              QHBoxLayout,
                              QLabel,
                              QLineEdit,
                              QMessageBox,
                              QObject,
                              QPlainTextEdit,
                              QPushButton,
                              Qt,
                              QVBoxLayout,
                              Signal,
                              Slot)
from Nagstamon.ticket_links import get_links

STATES = {'confirmed': 'done', 'unknown': 'not known - look in the ticket system, nothing is sent again',
          'failed': 'refused', 'sending': 'being sent'}


def operator():
    """
    B-156 the name from Graph if it is known, else the login
    """
    from Nagstamon.graph_names import operator_name
    return operator_name(conf, getuser())


class TicketWindow(QObject):
    answered = Signal(str)

    def __init__(self, server, host, service, item=None, parent=None):
        QObject.__init__(self)
        self.alert = (server.name, host, service)
        self.window = QDialog(parent)
        self.window.setWindowTitle(f'Tickets - {host}' + (f' / {service}' if service else ''))
        self.window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        layout = QVBoxLayout(self.window)
        self.linked = QLabel()
        self.linked.setTextFormat(Qt.TextFormat.PlainText)
        self.linked.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.linked.setWordWrap(True)
        layout.addWidget(self.linked)
        form = QFormLayout()
        self.system = QComboBox()
        for platform in tickets.available(conf):
            self.system.addItem(tickets.SYSTEMS[platform][0], platform)
        form.addRow('System:', self.system)
        title, text = tickets.make_draft(server.name, host, service, getattr(item, 'status', ''),
                                              getattr(item, 'status_information', ''), getattr(item, 'duration', ''))
        self.title = QLineEdit(title)
        self.text = QPlainTextEdit(text)
        self.create_button = QPushButton('Create ticket...')
        self.create_button.clicked.connect(self.create)
        form.addRow('Title:', self.title)
        form.addRow('Text:', self.text)
        form.addRow('', self.create_button)
        self.issue = QLineEdit()
        self.issue.setPlaceholderText('key or number of a ticket, e.g. OPS-123, 4711 or INC0010001')
        link_button = QPushButton('Link')
        link_button.clicked.connect(self.link)
        row = QHBoxLayout()
        row.addWidget(self.issue, 1)
        row.addWidget(link_button)
        form.addRow('Existing ticket:', row)
        self.tickets = QComboBox()
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText('comment for the chosen linked ticket, internal where the system knows that')
        self.note.setMaximumHeight(80)
        self.comment_button = QPushButton('Add comment...')
        self.comment_button.clicked.connect(self.comment)
        form.addRow('Linked ticket:', self.tickets)
        form.addRow('Comment:', self.note)
        form.addRow('', self.comment_button)
        # B-144 only proposed by the policy, resolving is a confirmed click
        self.ready = QLabel()
        self.ready.setWordWrap(True)
        self.actions = {}
        buttons = QHBoxLayout()
        for operation, title in (('resolve', 'Resolve...'), ('close', 'Close...'), ('reopen', 'Reopen...'),
                                 ('new', 'New related ticket...')):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, operation=operation: self.act(operation))
            buttons.addWidget(button)
            self.actions[operation] = button
        form.addRow('Proposal:', self.ready)
        form.addRow('', buttons)
        self.tickets.currentIndexChanged.connect(self.show_ready)
        layout.addLayout(form)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        self.answered.connect(self.show_answer)
        self.window.resize(620, 560)
        self.show_links()
        if not tickets.available(conf):
            self.result.setText('No ticket system is set up: Settings, Integrations.')
            for button in (self.create_button, link_button, self.comment_button):
                button.setEnabled(False)

    def show(self):
        self.window.show()

    def show_links(self):
        links = get_links(conf.configdir).get(self.alert)
        self.linked.setText('Linked:\n' + get_links(conf.configdir).describe(self.alert) if links else
                            'Linked: nothing yet')
        self.tickets.clear()
        for link in links:
            self.tickets.addItem(TicketRef.from_key(link['ticket']).id, link['ticket'])
        self.show_ready()

    @Slot()
    def show_ready(self):
        ticket = self.tickets.currentData()
        proposed, reason = get_auto_tickets(conf.configdir).proposal(ticket) if ticket else ('', '')
        self.ready.setText({'resolve': 'Ready to resolve', 'reopen': 'Reopen proposed',
                            'new': 'New related ticket proposed'}.get(proposed, 'Nothing proposed') +
                           (f': {reason}' if reason else '.'))
        state = next((link.get('state', '') for link in get_links(conf.configdir).get(self.alert)
                      if link['ticket'] == ticket), '')
        for operation, button in self.actions.items():
            if operation == 'new':
                button.setEnabled(bool(ticket) and state == 'closed')
            else:
                # a closed ticket is never opened again, only a new one
                allowed = {'resolve': state not in ('resolved', 'closed'), 'close': state != 'closed',
                           'reopen': state == 'resolved'}[operation]
                button.setEnabled(bool(ticket) and allowed and tickets.can(conf, ticket, operation))

    @Slot()
    def act(self, operation):
        ticket = self.tickets.currentData()
        if not ticket:
            return
        proposed, reason = get_auto_tickets(conf.configdir).proposal(ticket)
        name = self.tickets.currentText()
        question = {'resolve': f'Resolve {name}?', 'close': f'Close {name}? It can not be opened again.',
                    'reopen': f'Reopen {name}?',
                    'new': f'Create a new ticket in {self.system.currentText()}, related to {name}?'}[operation]
        if proposed != operation:
            question += '\n\nNagstamon has not proposed this.'
        if QMessageBox.question(self.window, 'Tickets', question) != QMessageBox.StandardButton.Yes:
            return
        user = operator()
        if operation == 'new':
            title, text = self.title.text().strip(), self.text.toPlainText()
            self.run(lambda: self.describe(tickets.create_related(conf, self.alert, ticket, title, text, user),
                                           'Ticket'))
            return
        text = f'{operation.capitalize()} from Nagstamon by {user}.' + (f' {reason}.' if reason else '')
        self.run(lambda: self.describe(tickets.transition(conf, ticket, operation, text, user),
                                       operation.capitalize()))

    def run(self, work):
        self.result.setText('Working...')

        def go():
            try:
                self.answered.emit(work())
            except (ItsmError, WriteError, OSError) as error:
                self.answered.emit(f'Not done: {error}')
        threading.Thread(target=go, daemon=True, name='jira').start()

    @Slot(str)
    def show_answer(self, text):
        self.result.setText(text)
        self.show_links()

    def describe(self, result, what):
        ticket = f' {result.ticket.id}' if result.ticket else ''
        return f'{what}{ticket}: {STATES.get(result.state, result.state)}.' + (f' {result.error}' if result.error else '')

    @Slot()
    def create(self):
        title, text = self.title.text().strip(), self.text.toPlainText()
        if not title:
            self.result.setText('The ticket needs a title.')
            return
        linked = get_links(conf.configdir).get(self.alert)
        platform = self.system.currentData()
        question = f'Create a ticket in {self.system.currentText()}?\n\n{title}'
        if linked:
            question += f'\n\nThis alert has {len(linked)} linked already. Another one will be created.'
        if QMessageBox.question(self.window, 'Tickets', question) != QMessageBox.StandardButton.Yes:
            return
        self.run(lambda: self.describe(tickets.create(conf, self.alert, title, text, operator(), platform),
                                       'Ticket'))

    @Slot()
    def link(self):
        issue = self.issue.text().strip()
        platform = self.system.currentData()
        if issue and platform:
            def work():
                ticket, added = tickets.link(conf, self.alert, issue, operator(), platform)
                return f'{ticket.ref.id} ({ticket.native_state}) ' + ('linked.' if added else 'was linked already.')
            self.run(work)

    @Slot()
    def comment(self):
        ticket, text = self.tickets.currentData(), self.note.toPlainText().strip()
        if not ticket or not text:
            self.result.setText('Choose a linked ticket and write the comment.')
            return
        if QMessageBox.question(self.window, 'Tickets', f'Add this comment to {self.tickets.currentText()}?') != \
                QMessageBox.StandardButton.Yes:
            return
        self.run(lambda: self.describe(tickets.comment(conf, ticket, text, operator()), 'Comment'))
