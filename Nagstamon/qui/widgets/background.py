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

from threading import Thread

from Nagstamon.qui.qt import (QObject,
                              Signal)


class Background(QObject):
    """
    does something which may take a while without freezing the window, everything asked for is done
    """
    # question, answer - which is an exception if it did not work
    answered = Signal(object, object)

    def run(self, question, method):
        Thread(target=self.work, args=(question, method), name='background', daemon=True).start()

    def work(self, question, method):
        try:
            answer = method()
        except Exception as error:
            answer = error
        try:
            self.answered.emit(question, answer)
        except RuntimeError:
            # the window is gone already
            pass
