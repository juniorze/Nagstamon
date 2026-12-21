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

from Nagstamon.config import (AppInfo,
                              conf,
                              OS,
                              OS_MACOS)
from Nagstamon.helpers import webbrowser_open
from Nagstamon.qui.qt import (QAction,
                              QMenu, \
                              QCursor,
                              QPoint,
                              Signal,
                              Slot)
from Nagstamon.qui.web_panel import web
from Nagstamon.servers import servers

# entries which DashManage offers too
ENTRIES = ('refresh', 'recheck', 'dashboard', 'shift_panel', 'incidents', 'systems', 'tree', 'control_room', 'maps',
           'triage', 'oncall', 'runbooks', 'history', 'reports', 'automation_runs', 'deliveries', 'settings',
           'save_position', 'fork', 'about', 'exit')


class MenuAtCursor(QMenu):
    """
    Displays the menu at the current mouse pointer position.

    Signals:
        is_shown (bool): Emitted with True when the menu is shown, and with False when it is closed.

    Args:
        parent (QWidget, optional): The parent widget of the menu.

    Methods:
        show_at_cursor(): Shows the menu at the current mouse pointer position and emits is_shown signals.
    """
    # flag to avoid too fast popping up menus
    # available = True

    is_shown = Signal(bool)

    def __init__(self, parent=None):
        QMenu.__init__(self, parent=parent)

    @Slot()
    def show_at_cursor(self):
        """
        Pop up at mouse pointer position, lock itself to avoid constantly popping menus on Windows
        """
        # get cursor coordinates and decrease them to show menu under mouse pointer
        x = QCursor.pos().x() - 10
        y = QCursor.pos().y() - 10
        # tell the world that the menu will be shown
        self.is_shown.emit(True)
        # show menu
        self.exec(QPoint(x, y))
        # tell world that menu will be closed
        self.is_shown.emit(False)
        del x, y

class MenuContext(MenuAtCursor):
    """
    class for universal context menu, used at systray icon and hamburger menu
    """

    menu_ready = Signal(QMenu)

    def __init__(self, parent=None):
        MenuAtCursor.__init__(self, parent=parent)

        self.parent_statuswindow = self.parentWidget()

        # connect all relevant widgets which should show the context menu
        for widget in [self.parent_statuswindow.toparea.button_hamburger_menu,
                       self.parent_statuswindow.toparea.label_version,
                       self.parent_statuswindow.toparea.label_empty_space,
                       self.parent_statuswindow.toparea.logo,
                       self.parent_statuswindow.statusbar.logo,
                       self.parent_statuswindow.statusbar.label_message]:
            self.menu_ready.connect(widget.set_menu)

        for color_label in self.parent_statuswindow.statusbar.color_labels.values():
            self.menu_ready.connect(color_label.set_menu)

        self.initialize()

    @Slot()
    def initialize(self):
        """
        add actions and servers to menu
        """

        # first clear to get rid of old servers
        self.clear()
        # the submenus and what is in them are not deleted by this
        for submenu in self.findChildren(QMenu):
            for action in submenu.actions():
                action.deleteLater()
            submenu.deleteLater()

        self.action_refresh = QAction('Refresh', self)
        self.action_refresh.triggered.connect(self.parent_statuswindow.refresh)
        self.addAction(self.action_refresh)

        self.action_recheck = QAction('Recheck all', self)
        self.action_recheck.triggered.connect(self.parent_statuswindow.recheck_all)
        self.addAction(self.action_recheck)

        # everything in the browser, step by step
        self.action_dashmanage = QAction('Open DashManage', self)
        self.action_dashmanage.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_dashmanage.triggered.connect(web.open)
        self.addAction(self.action_dashmanage)

        # the windows are still there, DashManage opens them too
        self.menu_windows = QMenu('Windows', self)

        self.action_dashboard = QAction('Dashboard...', self.menu_windows)
        self.action_dashboard.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_dashboard.triggered.connect(self.parent_statuswindow.injected_dialogs.dashboard.show_all)

        self.action_shift_panel = QAction('Shift panel...', self.menu_windows)
        self.action_shift_panel.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_shift_panel.triggered.connect(self.parent_statuswindow.injected_dialogs.shift_panel.show_all)

        self.action_incidents = QAction('Incidents...', self)
        self.action_incidents.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_incidents.triggered.connect(self.parent_statuswindow.injected_dialogs.incidents.show_all)
        self.menu_windows.addAction(self.action_incidents)

        self.action_systems = QAction('Systems...', self)
        self.action_systems.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_systems.triggered.connect(self.parent_statuswindow.injected_dialogs.systems.show_all)
        self.menu_windows.addAction(self.action_systems)

        self.action_tree = QAction('Tree of alerts...', self)
        self.action_tree.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_tree.triggered.connect(self.parent_statuswindow.injected_dialogs.tree.show_all)
        self.menu_windows.addAction(self.action_tree)
        self.action_control_room = QAction('Control room...', self)
        self.action_control_room.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_control_room.triggered.connect(self.parent_statuswindow.injected_dialogs.control_room.show_all)
        self.menu_windows.addAction(self.action_control_room)

        self.action_maps = QAction('Maps...', self)
        self.action_maps.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_maps.triggered.connect(self.parent_statuswindow.injected_dialogs.maps.show_all)
        self.menu_windows.addAction(self.action_maps)

        self.action_triage = QAction('Triage rules...', self)
        self.action_triage.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_triage.triggered.connect(self.parent_statuswindow.injected_dialogs.triage.show_all)
        self.menu_windows.addAction(self.action_triage)

        self.action_oncall = QAction('On call...', self)
        self.action_oncall.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_oncall.triggered.connect(self.parent_statuswindow.injected_dialogs.oncall.show_all)
        self.menu_windows.addAction(self.action_oncall)

        self.action_runbooks = QAction('Runbooks...', self)
        self.action_runbooks.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_runbooks.triggered.connect(self.parent_statuswindow.injected_dialogs.runbooks.show_all)
        self.menu_windows.addAction(self.action_runbooks)

        self.action_history = QAction('History...', self)
        self.action_history.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_history.triggered.connect(self.parent_statuswindow.injected_dialogs.history.show_all)
        self.menu_windows.addAction(self.action_history)

        self.action_reports = QAction('Reports...', self)
        self.action_reports.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_reports.triggered.connect(self.parent_statuswindow.injected_dialogs.reports.show_all)
        self.menu_windows.addAction(self.action_reports)

        self.action_automation_runs = QAction('Automation runs...', self)
        self.action_automation_runs.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_automation_runs.triggered.connect(
            self.parent_statuswindow.injected_dialogs.automation_runs.show_all)
        self.menu_windows.addAction(self.action_automation_runs)

        self.action_deliveries = QAction('Sent notifications...', self)
        self.action_deliveries.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_deliveries.triggered.connect(self.parent_statuswindow.injected_dialogs.deliveries.show_all)
        self.menu_windows.addAction(self.action_deliveries)

        # dict to hold all servers - more flexible this way
        self.action_servers = dict()
        menu_monitors = QMenu('Monitors', self)

        # connect every server to its monitoring webpage
        for server in sorted([x.name for x in conf.servers.values() if x.enabled], key=str.lower):
            self.action_servers[server] = QAction(server, self)
            self.action_servers[server].triggered.connect(servers[server].open_monitor_webpage)
            menu_monitors.addAction(self.action_servers[server])

        self.action_settings = QAction('Settings...', self)
        self.action_settings.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_settings.triggered.connect(self.parent_statuswindow.injected_dialogs.settings.show)
        self.addAction(self.action_settings)

        self.action_save_position = QAction('Save position', self)
        # TODO: remove action from menu if not needed aka not floating
        if conf.statusbar_floating:
            self.addAction(self.action_save_position)
        self.action_save_position.triggered.connect(self.parent_statuswindow.save_position_to_conf)

        self.menu_windows.addSeparator()
        self.addMenu(self.menu_windows)
        self.addMenu(menu_monitors)
        self.addSeparator()

        self.action_fork = QAction('Fork on GitHub', self)
        self.action_fork.triggered.connect(lambda: webbrowser_open(AppInfo.FORK_REPOSITORY))
        self.menu_windows.addAction(self.action_fork)

        self.action_about = QAction(f'About {AppInfo.DISPLAY_NAME}...', self)
        self.action_about.triggered.connect(self.parent_statuswindow.hide_window)
        self.action_about.triggered.connect(self.parent_statuswindow.injected_dialogs.about.show)
        self.menu_windows.addAction(self.action_about)

        self.action_exit = QAction('Exit', self)
        self.action_exit.triggered.connect(self.parent_statuswindow.exit)
        self.addAction(self.action_exit)

        # what the page may trigger
        web.entries = {name: getattr(self, f'action_{name}') for name in ENTRIES} | {
            f'monitor {name}': action for name, action in self.action_servers.items()}

        # tell all widgets to use the new menu
        self.menu_ready.emit(self)


class MenuContextSystrayicon(MenuContext):
    """
    Necessary for Ubuntu 16.04 new Qt5-Systray-AppIndicator meltdown
    Maybe in general a good idea to offer status window popup here
    """

    action_status = None

    def __init__(self, parent=None):
        """
        clone of normal MenuContext which serves well in all other places
        but no need of signal/slots initialization
        """
        QMenu.__init__(self, parent=parent)

        self.parent_statuswindow = self.parentWidget()

        # initialize as default + extra
        self.initialize()


    def initialize(self):
        """
        initialize as inherited + a popup menu entry mostly useful in Ubuntu Unity
        """
        MenuContext.initialize(self)
        # makes even less sense on OSX
        if OS != OS_MACOS:
            self.action_status = QAction('Show status window', self)
            self.action_status.triggered.connect(self.parent_statuswindow.show_window_systrayicon)
            self.insertAction(self.action_refresh, self.action_status)
            self.insertSeparator(self.action_refresh)
