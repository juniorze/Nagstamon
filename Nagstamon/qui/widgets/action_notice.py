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
Commands which a monitor did not accept, shown above the tables until somebody closes it
"""

from html import escape

from Nagstamon.qui.constants import COLOR_STATUS_LABEL
from Nagstamon.qui.qt import (QHBoxLayout,
                              QLabel,
                              QPushButton,
                              QSizePolicy,
                              Qt,
                              QWidget,
                              Signal,
                              Slot)

# a monitor which is not reachable may refuse hundreds
MAX_LISTED = 20


class ActionNotice(QWidget):
    # shown, closed or another text
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texts = []
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        # dark text, the color is light in every theme
        self.setStyleSheet(f'background: {COLOR_STATUS_LABEL["error"]}; color: #1A1A1A;')
        self.label = QLabel()
        # names come from the monitor and must never be taken as markup
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.button = QPushButton('Close')
        self.button.setAccessibleName('Close the notice')
        self.button.clicked.connect(self.close_notice)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.button)
        # only what the text needs, the rest belongs to the alerts
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.hide()

    @Slot(str)
    def add(self, text):
        self.texts.append(text)
        more = len(self.texts) - 1
        self.label.setText(f'{text} ({more} more before)' if more else text)
        self.label.setAccessibleName(self.label.text())
        listed = self.texts[:-MAX_LISTED - 1:-1]
        lines = [escape(entry) for entry in listed]
        if len(self.texts) > len(listed):
            lines.append(f'and {len(self.texts) - len(listed)} more')
        self.setToolTip(f'<p>{"<br>".join(lines)}</p>')
        self.show()
        self.changed.emit()

    @Slot()
    def close_notice(self):
        self.texts = []
        self.hide()
        self.changed.emit()

    def get_real_height(self, width):
        if self.isHidden():
            return 0
        return max(self.heightForWidth(width), self.sizeHint().height())
