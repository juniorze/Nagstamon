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

from pathlib import Path

from Nagstamon.agent_api import snapshot
from Nagstamon.config import conf
from Nagstamon.nagvis_maps import (get_state, import_map, link_element, list_maps, load_map, MapError, MAPS_FOLDER,
                                   remove_map)
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QBrush,
                              QColor,
                              QFileDialog,
                              QHBoxLayout,
                              QInputDialog,
                              QLabel,
                              QListWidget,
                              QMessageBox,
                              QPalette,
                              QPen,
                              QPixmap,
                              QPushButton,
                              Qt,
                              QTimer,
                              QVBoxLayout,
                              QWidget,
                              Slot)
from Nagstamon.qui.widgets.system_map import SystemMap
from Nagstamon.servers import servers

COLORS = {'down': '#d93025', 'problem': '#e8a317', 'ok': '#1e8e3e'}
# the color is not the only sign
SIGNS = {'down': '✖', 'problem': '!', 'ok': '✔', 'missing': '?', 'circle': '↻', 'unknown': '?'}
SIZE = 18
REFRESH = 10000


class MapPicture(SystemMap):
    """
    an imported map with its picture and the current states on it
    """

    def show_picture(self, data, folder, states):
        scene = self.scene()
        scene.clear()
        palette = self.palette()
        text = palette.color(QPalette.ColorRole.Text)
        background = data.get('background')
        if background:
            pixmap = QPixmap(str(folder / background['file']))
            if not pixmap.isNull():
                scene.addPixmap(pixmap).setZValue(0)
        for number, element in enumerate(data['elements']):
            if element['kind'] == 'line':
                for start, end in zip(element['points'], element['points'][1:]):
                    scene.addLine(*start, *end, QPen(text)).setZValue(1)
                continue
            if element['kind'] == 'textbox':
                item = scene.addSimpleText(element['text'])
                item.setBrush(QBrush(text))
                item.setPos(element['x'], element['y'])
                item.setZValue(2)
                continue
            state = states[number]
            color = QColor(COLORS.get(state, '#808080'))
            spot = scene.addEllipse(element['x'], element['y'], SIZE, SIZE, QPen(text), QBrush(color))
            spot.setZValue(3)
            label = element['name'] + (f' / {element["service"]}' if element.get('service') else '')
            spot.setToolTip(f'{element["kind"]}: {label} - {state}' +
                            ('\nDouble click opens it.' if element['kind'] == 'map' else ''))
            sign = scene.addSimpleText(SIGNS.get(state, '?'))
            sign.setBrush(QBrush(QColor('white')))
            sign.setPos(element['x'] + 5, element['y'] + 1)
            sign.setZValue(4)
            name = scene.addSimpleText(label)
            name.setBrush(QBrush(text))
            name.setPos(element['x'] + SIZE + 4, element['y'])
            name.setZValue(4)
            if element.get('linked_from'):
                spot.setToolTip(spot.toolTip() + f'\nLinked by hand, in the NagVis file: {element["linked_from"]}')
            for item in (spot, sign, name):
                item.setData(0, f'map:{element["name"]}' if element['kind'] == 'map' else f'element:{number}')
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self.fit()


class DialogMaps(Dialog):
    """
    maps made with NagVis, with the way back when one map opens another
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_maps')
        page = QWidget()
        row = QHBoxLayout(page)
        side = QVBoxLayout()
        self.list = QListWidget()
        self.list.setAccessibleName('Imported maps')
        self.list.currentTextChanged.connect(self.open_map)
        side.addWidget(self.list)
        for text, method in (('Import...', self.ask_import), ('Remove', self.remove), ('Back', self.go_back),
                             ('Link...', self.ask_link)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, run=method: run())
            side.addWidget(button)
        row.addLayout(side, 1)
        view = QVBoxLayout()
        self.path = QLabel()
        self.path.setTextFormat(Qt.TextFormat.PlainText)
        self.path.setWordWrap(True)
        view.addWidget(self.path)
        self.picture = MapPicture()
        self.picture.opened.connect(self.open_inner)
        self.picture.chosen.connect(self.choose_element)
        self.element = None
        view.addWidget(self.picture, 1)
        self.notes = QLabel()
        self.notes.setTextFormat(Qt.TextFormat.PlainText)
        self.notes.setWordWrap(True)
        view.addWidget(self.notes)
        row.addLayout(view, 4)
        self.window.layout().insertWidget(0, page, 1)
        self.window.resize(1200, 760)
        self.trail = []
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH)
        self.timer.timeout.connect(self.draw)
        self.window.finished.connect(self.timer.stop)

    @Slot()
    def show_all(self):
        self.fill_list()
        self.show()
        self.timer.start()

    def fill_list(self, chosen=''):
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(list_maps(conf.configdir))
        self.list.blockSignals(False)
        names = list_maps(conf.configdir)
        if names:
            self.list.setCurrentRow(names.index(chosen) if chosen in names else 0)
        else:
            self.trail = []
            self.picture.scene().clear()
            self.path.setText('No map yet. Import a .cfg of NagVis with its PNG or JPG picture in the same folder.')
            self.notes.setText('')

    @Slot(str)
    def open_map(self, name):
        if name:
            self.trail = [name]
            self.draw()

    @Slot(str)
    def open_inner(self, node):
        name = node.removeprefix('map:')
        if not node.startswith('map:') or name not in list_maps(conf.configdir):
            return
        if name in self.trail:
            QMessageBox.information(self.window, 'Maps', f'The map {name} is already on the way here.')
            return
        self.trail.append(name)
        self.draw()

    @Slot(str)
    def choose_element(self, node):
        self.element = int(node.removeprefix('element:')) if node.startswith('element:') else None

    def ask_link(self):
        """
        an element whose name is not the one of the monitor gets the right one
        """
        if not self.trail or self.element is None:
            QMessageBox.information(self.window, 'Maps', 'Click on a host or service of the map first.')
            return
        text, done = QInputDialog.getText(self.window, 'Link element', 'Host, or host / service, as the monitor '
                                                                        'names it:')
        if not done or not text.strip():
            return
        host, _, service = text.partition('/')
        try:
            link_element(conf.configdir, self.trail[-1], self.element, host, service)
        except MapError as error:
            QMessageBox.warning(self.window, 'Maps', str(error))
            return
        self.draw()

    def go_back(self):
        if len(self.trail) > 1:
            self.trail.pop()
            self.draw()

    @Slot()
    def draw(self):
        if not self.trail or not self.window.isVisible():
            return
        name = self.trail[-1]
        try:
            data = load_map(conf.configdir, name)
        except MapError as error:
            self.notes.setText(str(error))
            return
        alerts = [(problem['server'], problem['host'], problem['service'], problem['status'])
                  for problem in snapshot(servers)['problems']]
        states = [get_state(element, alerts, conf.configdir) for element in data['elements']]
        fits = self.picture.fits
        self.picture.show_picture(data, Path(conf.configdir) / MAPS_FOLDER / name, states)
        if not fits:
            self.picture.fits = False
        self.path.setText(' > '.join(self.trail) + (f' - {data["alias"]}' if data.get('alias') else ''))
        counts = {state: states.count(state) for state in set(states) if state}
        self.notes.setText('. '.join(filter(None, (
            ', '.join(f'{state} {number}' for state, number in sorted(counts.items())),
            'Not shown: ' + '; '.join(data['unsupported']) if data['unsupported'] else '',
            'Groups have no state here.' if counts.get('unknown') else ''))))

    def ask_import(self):
        path, _ = QFileDialog.getOpenFileName(self.window, 'Import a NagVis map', '', 'NagVis map (*.cfg)')
        if not path:
            return
        try:
            data = import_map(path, conf.configdir)
        except (MapError, OSError) as error:
            QMessageBox.warning(self.window, 'Maps', f'The map was not imported. {error}')
            return
        recognised = len(data['elements'])
        QMessageBox.information(self.window, 'Maps', f'{recognised} elements recognised' + (
            f', not shown: {"; ".join(data["unsupported"])}' if data['unsupported'] else '.'))
        self.fill_list(data['name'])

    def remove(self):
        item = self.list.currentItem()
        if item and QMessageBox.question(self.window, 'Maps', f'Remove the map {item.text()}? The NagVis file is '
                                                              'not touched.') == QMessageBox.StandardButton.Yes:
            remove_map(conf.configdir, item.text())
            self.fill_list()
