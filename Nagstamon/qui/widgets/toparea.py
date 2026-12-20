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
from base64 import b64encode
from os import sep

from Nagstamon.alert_search import split_words
from Nagstamon.config import AppInfo, conf, RESOURCES
from Nagstamon.helpers import webbrowser_open
from Nagstamon.qui.constants import SPACE
from Nagstamon.qui.globals import app
from Nagstamon.qui.qt import (QAction,
                              QByteArray,
                              QHBoxLayout,
                              QIcon,
                              QLabel,
                              QLineEdit,
                              QPainter,
                              QPixmap,
                              QPalette,
                              QSizePolicy,
                              QSvgRenderer,
                              Qt,
                              QTimer,
                              QToolButton,
                              QXmlStreamReader,
                              QWidget,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.buttons import (Button,
                                           CSS_CLOSE_BUTTON,
                                           PushButtonHamburger)
from Nagstamon.qui.widgets.combobox_servers import (ComboBoxServers)
from Nagstamon.qui.widgets.draggables import DraggableLabel
from Nagstamon.qui.widgets.layout import HBoxLayout
from Nagstamon.qui.widgets.menu import MenuAtCursor
from Nagstamon.qui.widgets.nagstamon_logo import NagstamonLogo
from Nagstamon.qui.widgets.saved_views import MenuFavorites, MenuWorkspaces


# milliseconds without a key pressed before the tables are searched
SEARCH_DELAY = 200


class SearchField(QLineEdit):
    """
    search in all tables
    """

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.clear()
        else:
            super().keyPressEvent(event)


class TopArea(QWidget):
    """
    top area of status window
    """

    mouse_entered = Signal()

    # words to be found in all tables
    search_changed = Signal(tuple)

    def __init__(self, parent=None):
        QWidget.__init__(self)

        self.hbox = HBoxLayout(spacing=SPACE, parent=self)  # top HBox containing buttons
        self.hbox.setSizeConstraint(QHBoxLayout.SizeConstraint.SetMinimumSize)

        self.icons = dict()
        self.create_icons()

        # top button box
        self.logo = NagstamonLogo(self.icons['nagstamon_logo_toparea'], width=150, height=42, parent=self)
        self.label_version = DraggableLabel(text=f'Fork · {AppInfo.VERSION}', parent=self)
        self.label_author = QLabel(f'by: <a href="{AppInfo.FORK_REPOSITORY}">{AppInfo.FORK_AUTHOR}</a>', self)
        self.label_author.setToolTip(AppInfo.FORK_REPOSITORY)
        self.label_author.linkActivated.connect(lambda url: webbrowser_open(url))
        self.label_empty_space = DraggableLabel(text='', parent=self)
        self.label_empty_space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.combobox_servers = ComboBoxServers(parent=self)
        # named filters and workspaces
        self.button_favorites = Button('Favorites', parent=self)
        self.button_favorites.setToolTip('Use, save and edit named filters')
        self.favorites = MenuFavorites(self)
        self.button_workspaces = Button('', parent=self)
        self.button_workspaces.setToolTip('Switch between arrangements of monitors, filters, columns, sorting and details')
        self.workspaces = MenuWorkspaces(self)
        for button, menu in ((self.button_favorites, self.favorites), (self.button_workspaces, self.workspaces)):
            button.setMenu(menu)
            if isinstance(button, QToolButton):
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        # always tells how many alerts are hidden by the user
        self.button_snoozed = Button('', parent=self)
        self.button_snoozed.setToolTip('Show the snoozed alerts and bring them back')
        self.button_snoozed.hide()
        self.button_triage = Button('', parent=self)
        self.button_triage.setToolTip('Alerts hidden by triage rules - show the rules')
        self.button_triage.hide()
        # tells about a storm of alerts
        self.button_storm = Button('', parent=self)
        self.button_storm.setToolTip('Many new alerts of the same system, show the incidents')
        self.button_storm.hide()
        self.button_details = Button("Details", parent=self)
        self.button_details.setCheckable(True)
        self.button_details.setChecked(conf.details_panel is True)
        self.button_details.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button_details.setToolTip('Show everything known about the selected alert beside the tables')
        self.button_filters = Button("Filters", parent=self)
        self.button_recheck_all = Button("Recheck all", parent=self)
        self.button_refresh = Button("Refresh", parent=self)
        self.button_settings = Button("Settings", parent=self)

        # search field and what it hides
        self.search_words = ()
        self.search = SearchField(self)
        self.search.setPlaceholderText('Search')
        self.search.setToolTip('Search monitor, host, service, status, status information and shown comments of all alerts')
        self.search.setAccessibleName('Search alerts')
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(180)
        self.search_count = QLabel(self)
        self.search_count.hide()
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_DELAY)
        self.search_timer.timeout.connect(self.search_now)
        self.search.textChanged.connect(self.search_timer.start)
        self.search.returnPressed.connect(self.search_now)

        # fill default order fields combobox with server names
        self.combobox_servers.fill()

        # hamburger menu
        self.button_hamburger_menu = PushButtonHamburger()
        self.button_hamburger_menu.setIcon(self.icons['menu'])
        self.hamburger_menu = MenuAtCursor()
        self.action_exit = QAction("Exit", self)
        self.hamburger_menu.addAction(self.action_exit)
        self.button_hamburger_menu.setMenu(self.hamburger_menu)

        # X
        self.button_close = Button()
        self.button_close.setIcon(self.icons['close'])
        self.button_close.setStyleSheet(CSS_CLOSE_BUTTON)

        self.hbox.addWidget(self.logo)
        self.hbox.addWidget(self.label_version)
        # a demonstration says so all the time, see Nagstamon/demo.py
        from Nagstamon import demo
        if demo.ACTIVE:
            self.label_demo = QLabel('DEMONSTRATION - synthetic data, nothing is sent')
            self.label_demo.setAccessibleName('Demonstration')
            self.label_demo.setStyleSheet('background: #ffb300; color: #000000; font-weight: bold; padding: 2px 6px;')
            self.hbox.addWidget(self.label_demo)
        self.hbox.addWidget(self.label_author)
        self.hbox.addWidget(self.search)
        self.hbox.addWidget(self.search_count)
        self.hbox.addWidget(self.button_favorites)
        self.hbox.addWidget(self.button_snoozed)
        self.hbox.addWidget(self.button_triage)
        self.hbox.addWidget(self.button_storm)
        self.hbox.addWidget(self.label_empty_space)
        self.hbox.addWidget(self.button_workspaces)
        self.hbox.addWidget(self.combobox_servers)
        self.hbox.addWidget(self.button_details)
        self.hbox.addWidget(self.button_filters)
        self.hbox.addWidget(self.button_recheck_all)
        self.hbox.addWidget(self.button_refresh)
        self.hbox.addWidget(self.button_settings)
        self.hbox.addWidget(self.button_hamburger_menu)
        self.hbox.addWidget(self.button_close)

        self.setLayout(self.hbox)

    def enterEvent(self, event):
        # unlock statuswindow if pointer touches statusbar
        self.mouse_entered.emit()

    @Slot()
    def focus_search(self):
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    def fit(self):
        """
        a narrow window rather does without author, version and logo than without buttons - a popup gets as wide as needed
        """
        optional = self.label_author, self.label_version, self.logo
        for widget in optional:
            widget.show()
        if conf.windowed or conf.fullscreen:
            for widget in optional:
                if self.hbox.minimumSize().width() <= self.window().width():
                    break
                widget.hide()

    def show_search_shortcut(self, keys):
        self.search.setPlaceholderText(f'Search ({keys})' if keys else 'Search')

    @Slot()
    def search_now(self):
        self.search_timer.stop()
        words = split_words(self.search.text())
        if words != self.search_words:
            self.search_words = words
            self.search_changed.emit(words)

    def show_search_count(self, found, total):
        """
        never hide an alert without telling it
        """
        self.search_count.setText(f'{found} of {total}, {total - found} hidden' if self.search_words else '')
        self.search_count.setVisible(bool(self.search_words))
        self.fit()

    def show_storms(self, storms):
        self.button_storm.setText(f'⚠ Storm: {storms[0]["scope"]}' + (
            f' and {len(storms) - 1} more' if len(storms) > 1 else '') if storms else '')
        self.button_storm.setVisible(bool(storms))
        self.fit()

    def show_snoozed_count(self, number):
        self.button_snoozed.setText(f'{number} snoozed')
        self.button_snoozed.setVisible(number > 0)
        self.fit()

    def show_triage_count(self, number):
        self.button_triage.setText(f'{number} hidden by triage')
        self.button_triage.setVisible(number > 0)
        self.fit()

    @Slot()
    def create_icons(self):
        """
        create icons from template, applying colors
        """
        # get rgb values of current foreground color to be used for SVG icons (menu)
        r, g, b, a = app.palette().color(QPalette.ColorRole.Text).getRgb()

        for icon in 'nagstamon_logo_toparea', 'close', 'menu':
            # get template from file
            svg_template_file = open(f'{RESOURCES}{sep}{icon}_template.svg')
            svg_template_xml = svg_template_file.readlines()

            # current SVG XML for state icon, derived from svg_template_cml
            svg_icon_xml = list()

            # replace dummy text and background colors with configured ones
            for line in svg_template_xml:
                line = line.replace('fill:#ff00ff', 'fill:#{0:x}{1:x}{2:x}'.format(r, g, b))
                svg_icon_xml.append(line)

            # create XML stream of SVG
            svg_xml_stream = QXmlStreamReader(''.join(svg_icon_xml))

            # create renderer for SVG and put SVG XML into renderer
            svg_renderer = QSvgRenderer(svg_xml_stream)
            # pixmap to be painted on - arbitrarily choosen 128x128 px
            svg_pixmap = QPixmap(128, 128)
            # fill transparent backgound
            svg_pixmap.fill(Qt.GlobalColor.transparent)
            # initiate painter which paints onto paintdevice pixmap
            svg_painter = QPainter(svg_pixmap)
            # render svg to pixmap
            svg_renderer.render(svg_painter)
            # close painting
            svg_painter.end()

            # two ways...
            if icon == 'nagstamon_logo_toparea':
                # first get a base64 version of the SVG
                svg_base64 = b64encode(bytes(''.join(svg_icon_xml), 'utf8'))
                # create a QByteArray for NagstamonLogo aka QSvgWidget
                svg_bytes = QByteArray.fromBase64(svg_base64)
                self.icons[icon] = svg_bytes
            else:
                # put pixmap into icon
                self.icons[icon] = QIcon(svg_pixmap)
