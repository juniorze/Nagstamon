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
Answers of the local history, which may take a while and must not freeze the window
"""

import sqlite3
from threading import Lock, Thread

from Nagstamon.config import conf
from Nagstamon.history import get_history, HistoryError
from Nagstamon.qui.qt import (QObject,
                              Signal)


class HistoryReader(QObject):
    """
    only the latest question matters
    """
    # question, answer - which is an exception if it did not work
    answered = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lock = Lock()
        self.waiting = None
        self.running = False

    def ask(self, question, method):
        """
        method gets the history as argument
        """
        with self.lock:
            self.waiting = question, method
            if self.running:
                return
            self.running = True
        Thread(target=self.work, name='history-reader', daemon=True).start()

    def work(self):
        while True:
            with self.lock:
                if self.waiting is None:
                    self.running = False
                    return
                (question, method), self.waiting = self.waiting, None
            try:
                history = get_history(conf.configdir)
                # what was collected right before belongs to the answer
                history.flush(1)
                answer = method(history)
            except (sqlite3.Error, HistoryError, OSError) as error:
                answer = error
            try:
                self.answered.emit(question, answer)
            except RuntimeError:
                # the window is gone already
                return
