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

from Nagstamon.comments import author_of, clean, plain_text
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.globals import clipboard
from Nagstamon.qui.qt import (QHeaderView,
                              QTableWidgetItem,
                              Slot)


class DialogComments(Dialog):
    """
    all comments the monitor has about one host or service
    """
    server = None
    host = service = ''
    comments = ()

    def __init__(self):
        Dialog.__init__(self, 'dialog_comments')
        header = self.window.table_comments.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.window.table_comments.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.window.button_copy.clicked.connect(self.copy)
        self.window.button_monitor.clicked.connect(self.open_monitor)

    def initialize(self, server, host, service):
        self.server, self.host, self.service = server, host, service
        self.window.setWindowTitle(f'Comments - {host}: {service}' if service else f'Comments - {host}')
        self.fill([], 'Loading comments...')

    @Slot(str, str, str, object)
    def show_comments(self, server, host, service, comments):
        """
        answer of the monitor - None if it did not tell any
        """
        # might be the late answer to a question asked before
        if self.server is None or (server, host, service) != (self.server.name, self.host, self.service):
            return
        if comments is None:
            self.fill([], 'The comments of this monitor are not available at the moment.')
        else:
            self.fill(comments, '' if comments else 'There are no comments.')

    def fill(self, comments, state):
        self.comments = comments
        table = self.window.table_comments
        table.setRowCount(len(comments))
        for row, comment in enumerate(comments):
            for column, text in enumerate((clean(comment.date), author_of(comment), clean(comment.text))):
                table.setItem(row, column, QTableWidgetItem(text))
        self.window.label_state.setText(state)
        self.window.label_state.setVisible(bool(state))
        self.window.button_copy.setEnabled(bool(comments))

    @Slot()
    def copy(self):
        clipboard.setText(plain_text(self.comments))

    @Slot()
    def open_monitor(self):
        self.server.open_monitor(self.host, self.service)
