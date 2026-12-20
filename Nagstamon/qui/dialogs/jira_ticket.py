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
Jira window of one alert: tickets linked to it, create one, link an existing one, comment

Nothing is written before a button is pressed and confirmed, the work runs in a thread of its own.
"""

from getpass import getuser
import threading

from Nagstamon import jira_tickets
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

STATES = {'confirmed': 'done', 'unknown': 'not known - look in Jira, nothing is sent again',
          'failed': 'refused', 'sending': 'being sent'}


class JiraWindow(QObject):
    answered = Signal(str)

    def __init__(self, server, host, service, item=None, parent=None):
        QObject.__init__(self)
        self.alert = (server.name, host, service)
        self.window = QDialog(parent)
        self.window.setWindowTitle(f'Jira - {host}' + (f' / {service}' if service else ''))
        self.window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        layout = QVBoxLayout(self.window)
        self.linked = QLabel()
        self.linked.setTextFormat(Qt.TextFormat.PlainText)
        self.linked.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.linked.setWordWrap(True)
        layout.addWidget(self.linked)
        form = QFormLayout()
        title, text = jira_tickets.make_draft(server.name, host, service, getattr(item, 'status', ''),
                                              getattr(item, 'status_information', ''), getattr(item, 'duration', ''))
        self.title = QLineEdit(title)
        self.text = QPlainTextEdit(text)
        self.create_button = QPushButton('Create issue...')
        self.create_button.clicked.connect(self.create)
        form.addRow('Title:', self.title)
        form.addRow('Text:', self.text)
        form.addRow('', self.create_button)
        self.issue = QLineEdit()
        self.issue.setPlaceholderText('key of an issue, e.g. OPS-123')
        link_button = QPushButton('Link')
        link_button.clicked.connect(self.link)
        row = QHBoxLayout()
        row.addWidget(self.issue, 1)
        row.addWidget(link_button)
        form.addRow('Existing issue:', row)
        self.tickets = QComboBox()
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText('comment for the chosen linked issue')
        self.note.setMaximumHeight(80)
        self.comment_button = QPushButton('Add comment...')
        self.comment_button.clicked.connect(self.comment)
        form.addRow('Linked issue:', self.tickets)
        form.addRow('Comment:', self.note)
        form.addRow('', self.comment_button)
        layout.addLayout(form)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        self.answered.connect(self.show_answer)
        self.window.resize(620, 560)
        self.show_links()
        if not jira_tickets.is_set_up(conf):
            self.result.setText('Jira is not set up: Settings, Integrations, Jira.')
            for button in (self.create_button, link_button, self.comment_button):
                button.setEnabled(False)

    def show(self):
        self.window.show()

    def show_links(self):
        links = get_links(conf.configdir).get(self.alert)
        self.linked.setText('Linked: ' + (', '.join(f'{TicketRef.from_key(link["ticket"]).id} {link["url"]}'
                                                    for link in links) if links else 'nothing yet'))
        self.tickets.clear()
        for link in links:
            self.tickets.addItem(TicketRef.from_key(link['ticket']).id, link['ticket'])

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
            self.result.setText('The issue needs a title.')
            return
        linked = get_links(conf.configdir).get(self.alert)
        question = f'Create an issue in Jira, project {conf.jira_project}?\n\n{title}'
        if linked:
            question += f'\n\nThis alert has {len(linked)} linked already. Another one will be created.'
        if QMessageBox.question(self.window, 'Jira', question) != QMessageBox.StandardButton.Yes:
            return
        self.run(lambda: self.describe(jira_tickets.create(conf, self.alert, title, text, getuser()), 'Issue'))

    @Slot()
    def link(self):
        issue = self.issue.text().strip()
        if issue:
            def work():
                ticket, added = jira_tickets.link(conf, self.alert, issue, getuser())
                return f'{ticket.ref.id} ({ticket.native_state}) ' + ('linked.' if added else 'was linked already.')
            self.run(work)

    @Slot()
    def comment(self):
        ticket, text = self.tickets.currentData(), self.note.toPlainText().strip()
        if not ticket or not text:
            self.result.setText('Choose a linked issue and write the comment.')
            return
        if QMessageBox.question(self.window, 'Jira', f'Add this comment to {self.tickets.currentText()}?') != \
                QMessageBox.StandardButton.Yes:
            return
        self.run(lambda: self.describe(jira_tickets.comment(conf, ticket, text, getuser()), 'Comment'))
