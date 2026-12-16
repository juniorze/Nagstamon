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

from Nagstamon.config import conf
from Nagstamon.alert_occurrences import window_hours
from Nagstamon.alert_search import find_rows, simplify
from Nagstamon.alert_text import tooltip
from Nagstamon.history import format_time
from Nagstamon.qui.constants import (HEADERS_HEADERS,
                                     OCCURRENCES_COLUMN,
                                     PRIORITY_COLUMN,
                                     ROW_BACKGROUND_COLOR,
                                     ROW_PINNED,
                                     ROW_REASON,
                                     ROW_UPDATED,
                                     ROW_TEXT_COLOR,
                                     SEARCH_COLUMNS,
                                     SLA_COLUMN)
from Nagstamon.qui.globals import font_icons, qbrushes
from Nagstamon.qui.qt import (QAbstractTableModel,
                              Qt,
                              QVariant,
                              Signal,
                              Slot)


class Model(QAbstractTableModel):
    """
    model for storing status data to be presented in Treeview-table
    """

    model_data_array_filled = Signal()

    # list of lists for storage of status data - only the rows found by the search
    data_array = list()

    # the rows of all alerts and their texts to be searched, which are only made if needed
    all_rows = list()
    search_texts = None
    search_words = ()
    # the last change only picked other rows out of the same data
    just_searched = False

    # cache row and column count
    row_count = 0
    column_count = len(HEADERS_HEADERS)

    # tell treeview if flags columns should be hidden or not
    hosts_flags_column_needed = Signal(bool)
    services_flags_column_needed = Signal(bool)

    def __init__(self, server, parent=None):
        QAbstractTableModel.__init__(self, parent=parent)
        self.server = server

    def rowCount(self, parent):
        """
        overridden method to get number of rows
        """
        return self.row_count

    def columnCount(self, parent):
        """
        overridden method to get number of columns
        """
        return self.column_count

    def has_flags(self, column):
        """
        tell if any row has icons in the given hosts or services flags column
        """
        return any(row[column] != '' for row in self.data_array)

    def get_alert(self, row):
        """
        host and service of a row - what an alert is, no matter where it moves to
        """
        return self.data_array[row][0], self.data_array[row][2]

    def is_pinned(self, row):
        return self.data_array[row][ROW_PINNED]

    def is_updated(self, row):
        """
        the message has changed not long ago while the status stayed the same
        """
        return bool(self.data_array[row][ROW_UPDATED])

    def headerData(self, column, orientation, role):
        """
        overridden method to get headers of columns
        """
        if role == Qt.ItemDataRole.DisplayRole:
            return HEADERS_HEADERS[column]
        return None

    @Slot(list, dict)
    # @Slot(list)
    def fill_data_array(self, data_array, info):
        """
        fill data_array for model
        """
        # tell treeview that model is about to change - necessary because
        # otherwise new number of rows would not be applied
        self.beginResetModel()

        # use delivered data array
        self.all_rows = data_array
        self.search_texts = None
        self.just_searched = False
        self.find_rows()

        # tell treeview if flags columns are needed
        self.hosts_flags_column_needed.emit(info['hosts_flags_column_needed'])
        self.services_flags_column_needed.emit(info['services_flags_column_needed'])

        # new model applied
        self.endResetModel()

        self.model_data_array_filled.emit()

    def set_search(self, words):
        """
        show only alerts which contain all of these words
        """
        if words != self.search_words:
            self.beginResetModel()
            self.search_words = words
            self.just_searched = True
            self.find_rows()
            self.endResetModel()
            self.model_data_array_filled.emit()

    def find_rows(self):
        """
        take the rows to be displayed out of all rows
        """
        if self.search_words:
            if self.search_texts is None:
                # separated by something nobody can search for
                self.search_texts = [simplify('\n'.join([self.server.name] + [row[column] for column in SEARCH_COLUMNS]))
                                     for row in self.all_rows]
            self.data_array = [self.all_rows[number] for number in find_rows(self.search_words, self.search_texts)]
        else:
            self.data_array = self.all_rows
        # cache row_count
        self.row_count = len(self.data_array)

    def data(self, index, role):
        """
        overridden method for data delivery for treeview
        """
        if role == Qt.ItemDataRole.DisplayRole:
            return self.data_array[index.row()][index.column()]

        elif role == Qt.ItemDataRole.ForegroundRole:
            # alternating colors
            return qbrushes[index.row() % 2][self.data_array[index.row()][ROW_TEXT_COLOR]]

        elif role == Qt.ItemDataRole.BackgroundRole:
            return qbrushes[index.row() % 2][self.data_array[index.row()][ROW_BACKGROUND_COLOR]]

        elif role == Qt.ItemDataRole.FontRole:
            if index.column() == 1:
                return font_icons
            elif index.column() == 3:
                return font_icons
            else:
                return QVariant
        elif role == Qt.ItemDataRole.ToolTipRole:
            # only if tooltips are wanted show them, combining host + service + status_info
            if conf.show_tooltips:
                if index.column() == OCCURRENCES_COLUMN:
                    hours = window_hours(conf.alert_occurrence_hours)
                    return f'Occurrences in the last {hours} h'
                row = self.data_array[index.row()]
                if index.column() in (PRIORITY_COLUMN, SLA_COLUMN) and row[ROW_REASON]:
                    return tooltip(row[0], row[2], row[ROW_REASON])
                note = f'Message changed at {format_time(row[ROW_UPDATED])}' if row[ROW_UPDATED] else ''
                return tooltip(row[0], row[2], row[8], note)
            else:
                return QVariant
        return None
