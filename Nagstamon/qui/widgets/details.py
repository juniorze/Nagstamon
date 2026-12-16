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
Panel with everything which is already known about the alert selected last
"""

from Nagstamon.config import conf
from Nagstamon.qui.constants import (COLORS,
                                     HEADERS_KEYS_COLUMNS,
                                     ROW_PINNED)
from Nagstamon.qui.qt import (QFormLayout,
                              QGridLayout,
                              QHBoxLayout,
                              QLabel,
                              QPlainTextEdit,
                              QPushButton,
                              Qt,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.table_columns import is_shown

WIDTH = 360
HEIGHT = 420
BUTTONS_PER_ROW = 3
# what the letters in the columns of icons mean
FLAGS = {'A': 'acknowledged', 'D': 'in downtime', 'F': 'flapping', 'P': 'passive checks only'}
SOURCES = {'OK': 'Current, updated at {}', 'STALE': 'Stale, last valid data {}'}


def describe_flags(row):
    texts = []
    for prefix, flags in (('host ' if row[HEADERS_KEYS_COLUMNS['service']] else '', row[1]), ('', row[3])):
        texts.extend(prefix + text for flag, text in FLAGS.items() if flag in flags)
    if row[ROW_PINNED]:
        texts.append('pinned')
    return ', '.join(texts) or '-'


def describe_source(server):
    """
    how far the shown data can be trusted
    """
    state = server.source_state
    if state in SOURCES:
        return SOURCES[state].format(server.get_last_success_text())
    return 'Login failed' if state == 'AUTH ERROR' else state.capitalize()


class DetailsPanel(QWidget):
    """
    never asks the monitor and never takes the focus by itself
    """
    VALUES = ('Monitor', 'Source', 'Duration', 'Last check', 'Attempt', 'Occurrences', 'Flags', 'Comment')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(WIDTH)
        self.setMinimumHeight(0)
        # table, host and service
        self.table = self.alert = None

        layout = QVBoxLayout(self)
        self.hint = QLabel('Select an alert to see its details.')
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.hint)

        self.body = QWidget()
        layout.addWidget(self.body, 1)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)

        self.title = QLabel()
        self.title.setStyleSheet('font-weight: bold;')
        self.status = QLabel()
        self.status.setAccessibleName('Status')
        status_row = QHBoxLayout()
        status_row.addWidget(self.status)
        status_row.addStretch(1)
        body.addWidget(self.title)
        body.addLayout(status_row)

        form = QFormLayout()
        self.values = {}
        for name in self.VALUES:
            self.values[name] = QLabel()
            form.addRow(f'{name}:', self.values[name])
        self.form = form
        body.addLayout(form)
        # texts come from outside, so they must never be taken as markup
        for label in [self.title] + list(self.values.values()):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.message = QPlainTextEdit()
        self.message.setReadOnly(True)
        self.message.setAccessibleName('Status information')
        body.addWidget(self.message, 1)

        self.grid = QGridLayout()
        self.buttons = {}
        body.addLayout(self.grid)

    @Slot(object)
    def show_alert(self, table):
        """
        the selection of a table has changed
        """
        alert = table.get_focused_alert()
        if alert is not None:
            self.table, self.alert = table, alert
            self.refresh()

    def forget(self, table=None):
        """
        a monitor was removed, or all of them
        """
        if table is None or table is self.table:
            self.table = self.alert = None
            self.show_nothing('Select an alert to see its details.')

    def show_nothing(self, text):
        self.hint.setText(text)
        self.hint.show()
        self.body.hide()
        self.message.clear()

    @Slot()
    def refresh(self):
        """
        show what the table knows now, even if the search hides the alert there
        """
        if self.alert is None:
            return
        model = self.table.model()
        row = next((row for row in model.all_rows if (row[0], row[2]) == self.alert), None)
        if row is None:
            self.show_nothing(f'{self.get_name()}\n\nThis alert has recovered or is hidden by a filter.')
            return
        column = HEADERS_KEYS_COLUMNS
        status = row[column['status']]
        color = COLORS[status]
        self.title.setText(self.get_name())
        self.status.setText(status)
        self.status.setStyleSheet(f"""padding: 2px 8px; font-weight: bold;
                                      color: {conf.__dict__[color + 'text']};
                                      background-color: {conf.__dict__[color + 'background']};""")
        self.values['Monitor'].setText(self.table.server.name)
        self.values['Source'].setText(describe_source(self.table.server))
        self.values['Flags'].setText(describe_flags(row))
        for name, key in (('Duration', 'duration'), ('Last check', 'last_check'), ('Attempt', 'attempt'),
                          ('Occurrences', 'alert_occurrences'), ('Comment', 'comment')):
            self.values[name].setText(str(row[column[key]]) or '-')
        # only asked for if the column is shown
        comments = is_shown(conf.table_columns, 'comment')
        self.values['Comment'].setVisible(comments)
        self.form.labelForField(self.values['Comment']).setVisible(comments)
        # keep the position while reading
        message = row[column['status_information']]
        if message != self.message.toPlainText():
            self.message.setPlainText(message)
        self.show_buttons(row in model.data_array)
        self.hint.hide()
        self.body.show()

    def get_name(self):
        return ': '.join(part for part in self.alert if part)

    def show_buttons(self, usable):
        """
        the same actions as in the menu of the table, which needs the alert to be shown
        """
        actions = self.table.get_actions([self.alert])
        for key, text, _ in actions:
            if key not in self.buttons:
                button = QPushButton(text)
                button.clicked.connect(lambda checked=False, name=key: self.run(name))
                self.grid.addWidget(button, len(self.buttons) // BUTTONS_PER_ROW, len(self.buttons) % BUTTONS_PER_ROW)
                self.buttons[key] = button
        texts = {key: text for key, text, _ in actions}
        for key, button in self.buttons.items():
            button.setVisible(key in texts)
            button.setText(texts.get(key, button.text()))
            button.setEnabled(usable)

    def run(self, key):
        """
        an action always belongs to the shown alert and not to whatever else is selected
        """
        method = next((method for name, _, method in self.table.get_actions([self.alert]) if name == key), None)
        if method is not None and self.table.select_alert(self.alert):
            method()
