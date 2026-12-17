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
Table whose rows can be added, removed and edited
"""

from Nagstamon.qui.qt import (QComboBox,
                              QHBoxLayout,
                              QHeaderView,
                              QPushButton,
                              Qt,
                              QTableWidget,
                              QTableWidgetItem,
                              QVBoxLayout,
                              QWidget)


class EditTable(QWidget):
    """
    columns are (key, title), the ones in checks have a checkbox instead of a text,
    choices is {key: values} for those with a list - the first value is the usual one and counts as no text
    """

    def __init__(self, name, columns, checks=(), parent=None, choices=None):
        super().__init__(parent)
        self.columns, self.checks, self.choices = columns, checks, choices or {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(columns))
        self.table.setAccessibleName(name)
        self.table.setHorizontalHeaderLabels([title for _, title in columns])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setMinimumHeight(80)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.add, self.remove = QPushButton('Add'), QPushButton('Remove')
        for button, method in ((self.add, self.add_row), (self.remove, self.remove_row)):
            button.setAutoDefault(False)
            button.setAccessibleName(f'{button.text()}: {name}')
            button.clicked.connect(lambda checked=False, run=method: run())
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

    def add_row(self, entry=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, (key, _) in enumerate(self.columns):
            value = (entry or {}).get(key, '')
            item = QTableWidgetItem('' if key in self.checks else str(value))
            if key in self.checks:
                item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                item.setCheckState(Qt.CheckState.Checked if value else Qt.CheckState.Unchecked)
            self.table.setItem(row, column, item)
            if key in self.choices:
                # what is not known stays to be seen and gets refused later
                known = list(self.choices[key])
                box = QComboBox()
                box.setAccessibleName(self.columns[column][1])
                box.addItems(known + ([str(value)] if value and value not in known else []))
                box.setCurrentText(str(value) if value else known[0])
                item.setText('')
                self.table.setCellWidget(row, column, box)
        if entry is None:
            self.table.setCurrentCell(row, 0)

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def load(self, entries):
        self.table.setRowCount(0)
        for entry in entries:
            self.add_row(entry)

    def get(self):
        """
        rows without any text are left out
        """
        # a cell which is still edited
        self.table.setCurrentItem(None)
        entries = []
        for row in range(self.table.rowCount()):
            entry = {key: self.table.item(row, column).checkState() == Qt.CheckState.Checked if key in self.checks
                     else self.table.cellWidget(row, column).currentText() if key in self.choices
                     else self.table.item(row, column).text().strip() for column, (key, _) in enumerate(self.columns)}
            if any(entry[key] and (key not in self.choices or entry[key] != self.choices[key][0])
                   for key, _ in self.columns if key not in self.checks):
                entries.append(entry)
        return entries
