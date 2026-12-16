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

import json

from Nagstamon.config import conf
from Nagstamon.qui.qt import (QAction,
                              QInputDialog,
                              QMenu,
                              QMessageBox,
                              Signal,
                              Slot)
from Nagstamon.saved_views import (FILTERS,
                                   hidden_monitors,
                                   SavedViews,
                                   WORKSPACES)
from Nagstamon.servers import servers

MAX_BUTTON_LENGTH = 20


def escape(name):
    """
    an ampersand would become a shortcut
    """
    return name.replace('&', '&&')


def shorten(name):
    """
    the top area has not much space, the menu tells the whole name
    """
    return escape(name if len(name) <= MAX_BUTTON_LENGTH else f'{name[:MAX_BUTTON_LENGTH - 1]}…')


class MenuViews(QMenu):
    """
    base of the menus for favorites and workspaces
    """
    # settings to be used now
    applied = Signal(dict)
    # names have changed
    changed = Signal()
    # a dialog is going to be shown
    asking = Signal()

    title = ''
    views = None

    def __init__(self, parent):
        QMenu.__init__(self, parent=parent)
        self.toparea = parent
        self.aboutToShow.connect(self.fill)

    @Slot()
    def fill(self):
        raise NotImplementedError

    def add_action(self, menu, text, method, *arguments):
        action = QAction(text, menu)
        # the signal tells the checked state, which is of no interest
        action.triggered.connect(lambda _=False: method(*arguments))
        menu.addAction(action)
        return action

    def add_names(self, names, active, method):
        for name in names:
            problem = self.views.problem(name)
            action = self.add_action(self, escape(name) + (f' (ignored, {problem})' if problem else ''), method, name)
            action.setEnabled(not problem)
            action.setCheckable(True)
            action.setChecked(name == active)
        if self.views.unreadable():
            self.add_action(self, 'The stored ones are unreadable', lambda: None).setEnabled(False)

    def add_submenu(self, text, names, method):
        menu = QMenu(text, self)
        for name in names:
            self.add_action(menu, escape(name), method, name)
        menu.setEnabled(bool(names))
        self.addMenu(menu)
        return menu

    def get_window(self):
        return self.toparea.window()

    def ask_name(self, label, name=''):
        """
        empty if the user does not want to
        """
        self.asking.emit()
        text, confirmed = QInputDialog.getText(self.get_window(), self.title, label, text=name)
        return text.strip() if confirmed else None

    def confirm(self, question):
        self.asking.emit()
        return QMessageBox.question(self.get_window(), self.title, question) == QMessageBox.StandardButton.Yes

    def change(self, method, *arguments):
        """
        change the stored ones, returns if it was possible
        """
        try:
            method(*arguments)
        except ValueError as error:
            QMessageBox.warning(self.get_window(), self.title, str(error))
            return False
        conf.save_config()
        self.changed.emit()
        return True

    def get_search(self):
        return self.toparea.search.text().strip()


class MenuFavorites(MenuViews):
    """
    named filters
    """
    title = 'Favorites'

    def __init__(self, parent):
        MenuViews.__init__(self, parent)
        self.views = SavedViews(conf, 'saved_filters', FILTERS)
        self.previous = None

    @Slot()
    def fill(self):
        self.clear()
        names = self.views.names()
        self.add_names(names, self.get_active(), self.use)
        self.addSeparator()
        self.add_action(self, 'Previous filters', self.restore).setEnabled(self.previous is not None)
        self.add_action(self, 'Save current filters...', self.save)
        self.add_submenu('Update with current filters', names, self.update_favorite)
        self.add_submenu('Rename', names, self.rename)
        self.add_submenu('Remove', names, self.remove)

    def get_active(self):
        return self.views.matching(self.get_search())

    def get_text(self):
        active = self.get_active()
        return f'Favorites: {shorten(active)}' if active else 'Favorites'

    def use(self, name):
        previous = self.views.current(self.get_search())
        values = self.views.apply(name)
        if values != previous:
            self.previous = previous
        self.applied.emit(values)

    def restore(self):
        values, self.previous = self.previous, self.views.current(self.get_search())
        self.views.use(values)
        self.applied.emit(values)

    def save(self):
        name = self.ask_name('Name of the current filters and search:')
        if name is not None and (name not in self.views.names() or self.confirm(f'Replace "{name}"?')):
            self.change(self.views.save, name, self.views.current(self.get_search()))

    def update_favorite(self, name):
        self.change(self.views.save, name, self.views.current(self.get_search()))

    def rename(self, name):
        new_name = self.ask_name('New name:', name)
        if new_name is not None and new_name != name:
            self.change(self.views.rename, name, new_name)

    def remove(self, name):
        if self.confirm(f'Remove "{name}"? The current filters stay as they are.'):
            self.change(self.views.remove, name)


class MenuWorkspaces(MenuViews):
    """
    named arrangements of the window - the active one always follows the current settings
    """
    title = 'Workspaces'
    menu_remove = None

    def __init__(self, parent):
        MenuViews.__init__(self, parent)
        self.views = SavedViews(conf, 'workspaces', WORKSPACES)

    def get_names(self):
        return sorted({conf.workspace, *self.views.names()}, key=str.lower)

    @Slot()
    def fill(self):
        self.clear()
        names = self.get_names()
        self.add_names(names, conf.workspace, self.use)
        self.addSeparator()
        monitors = QMenu('Monitors', self)
        hidden = hidden_monitors(conf.hidden_monitors)
        for server in servers.values():
            if server.enabled:
                action = self.add_action(monitors, escape(server.name), self.toggle_monitor, server.name)
                action.setCheckable(True)
                action.setChecked(server.name not in hidden)
        self.addMenu(monitors)
        self.add_action(self, 'New workspace...', self.create_workspace)
        self.add_submenu('Rename', names, self.rename)
        self.menu_remove = self.add_submenu('Remove', [name for name in names if name != conf.workspace], self.remove)

    def add_names(self, names, active, method):
        # the active one may not be stored yet or only with old settings
        if active not in self.views.names() or self.views.problem(active):
            self.store_active()
        super().add_names(names, active, method)

    def store_active(self):
        try:
            self.views.save(conf.workspace, self.views.current(self.get_search()))
        except ValueError:
            # told as soon as the workspace gets changed
            pass

    def get_text(self, hidden, problems):
        text = f'Workspace: {shorten(conf.workspace)}'
        if hidden:
            text += f' · {hidden} monitor{"s" if hidden > 1 else ""} hidden'
            if problems:
                text += f', {problems} with problems'
        return text

    def leave(self):
        self.views.save(conf.workspace, self.views.current(self.get_search()))

    def use(self, name):
        if name != conf.workspace and self.change(self.enter, name):
            self.applied.emit(self.views.get(name))

    def enter(self, name):
        # nothing changes if one of them is not usable
        self.views.get(name)
        self.leave()
        self.views.apply(name)
        conf.workspace = name

    def create_workspace(self):
        name = self.ask_name('Name of the new workspace, which starts with the current settings:')
        if name is not None:
            self.change(self.add_workspace, name)

    def add_workspace(self, name):
        self.views.check_name(name, new=True)
        self.leave()
        self.views.save(name, self.views.current(self.get_search()))
        conf.workspace = name

    def rename(self, name):
        new_name = self.ask_name('New name:', name)
        if new_name is not None and new_name != name and self.change(self.views.rename, name, new_name) and \
                name == conf.workspace:
            conf.workspace = new_name
            conf.save_config()
            self.changed.emit()

    def remove(self, name):
        if self.confirm(f'Remove "{name}"? Monitors and their settings stay.'):
            self.change(self.views.remove, name)

    def toggle_monitor(self, name):
        """
        only the window changes, the monitor is still asked, counted and notified about
        """
        hidden = hidden_monitors(conf.hidden_monitors) ^ {name}
        # forget the ones which do not exist anymore
        conf.hidden_monitors = json.dumps(sorted(hidden & set(conf.servers)))
        conf.save_config()
        self.changed.emit()
