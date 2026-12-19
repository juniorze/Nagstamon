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
full screen view for a wall - only reads, Esc closes it, nothing else reacts
"""

from Nagstamon.agent_api import snapshot
from Nagstamon.catalog import load
from Nagstamon.config import conf
from Nagstamon.control_room import is_critical, make_views, Rotation, summarize
from Nagstamon.incidents import get_incidents
from Nagstamon.integration_health import tracker
from Nagstamon.qui.qt import (QApplication,
                              QInputDialog,
                              QLabel,
                              QObject,
                              Qt,
                              QTimer,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.servers import servers

REFRESH = 5000
# the state is written beside the color, so color is never the only hint
COLORS = {'': '#e0e0e0', 'UNKNOWN': '#ffb74d', 'WARNING': '#ffd54f', 'AVERAGE': '#ffb74d'}
CRITICAL_COLOR = '#ff5252'


class Wall(QWidget):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()


class ControlRoom(QObject):
    def __init__(self):
        QObject.__init__(self)
        self.window = Wall()
        self.window.setWindowTitle('Control room')
        self.window.setStyleSheet('background: #101418; color: #e0e0e0;')
        layout = QVBoxLayout(self.window)
        layout.setContentsMargins(48, 32, 48, 32)
        self.header = QLabel()
        self.title = QLabel()
        self.body = QLabel()
        for label, size in ((self.header, 30), (self.title, 44), (self.body, 34)):
            label.setTextFormat(Qt.TextFormat.RichText if label is self.body else Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setStyleSheet(f'font-size: {size}px;')
            layout.addWidget(label)
        self.title.setStyleSheet('font-size: 44px; font-weight: bold;')
        layout.addStretch()
        self.rotation = None
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH)
        self.timer.timeout.connect(self.refresh)

    @Slot()
    def show_all(self):
        screens = QApplication.screens()
        screen = screens[0]
        if len(screens) > 1:
            names = [f'{number + 1}: {one.name()}' for number, one in enumerate(screens)]
            name, chosen = QInputDialog.getItem(None, 'Control room', 'Screen:', names, 0, False)
            if not chosen:
                return
            screen = screens[names.index(name)]
        self.rotation = Rotation(4, int(conf.control_room_seconds), conf.control_room_pause is True)
        self.window.setGeometry(screen.geometry())
        self.window.showFullScreen()
        self.window.activateWindow()
        self.refresh()
        self.timer.start()

    @Slot()
    def refresh(self):
        if not self.window.isVisible():
            self.timer.stop()
            return
        problems = snapshot(servers)['problems']
        sources = {name: (server.source_state, server.get_last_success_text())
                   for name, server in servers.items() if server.enabled}
        incidents = get_incidents(conf.configdir)
        views = make_views(problems, sources, load(conf.configdir),
                           incidents.all() if conf.incidents_enabled is True else [],
                           tracker.snapshot())
        number = self.rotation.step({(one['server'], one['host'], one['service']) for one in problems
                                     if is_critical(one['status'])})
        view = views[number]
        pause = ' - stopped for a new critical alert' if self.rotation.paused else ''
        self.header.setText(f'{summarize(problems, sources)}   View {number + 1} of {len(views)}{pause}')
        self.title.setText(view['title'])
        rows = []
        for text, status in view['lines']:
            color = CRITICAL_COLOR if is_critical(status) else COLORS.get(status, '#e0e0e0')
            mark = '&#9650; ' if is_critical(status) else ('&#9679; ' if status else '')
            safe = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            rows.append(f'<div style="color: {color};">{mark}{safe}</div>')
        self.body.setText(''.join(rows))
