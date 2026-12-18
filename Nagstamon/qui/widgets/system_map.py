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

from Nagstamon.qui.qt import (QBrush,
                              QColor,
                              QGraphicsScene,
                              QGraphicsView,
                              QPainter,
                              QPalette,
                              QPen,
                              QPointF,
                              QPolygonF,
                              Qt,
                              Signal)

WIDTH, HEIGHT, SPACE_X, SPACE_Y = 150, 44, 30, 60
COLORS = {'not working': '#d93025', 'has alerts': '#e8a317'}
MIN_SCALE, MAX_SCALE = 0.1, 4


class SystemMap(QGraphicsView):
    """
    picture of make_map(), systems can be chosen by mouse
    """
    chosen = Signal(str)
    opened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setAccessibleName('Map of systems')
        self.fits = True

    def show_map(self, found, states, center=''):
        scene = self.scene()
        scene.clear()
        palette = self.palette()
        text, base = palette.color(QPalette.ColorRole.Text), palette.color(QPalette.ColorRole.Base)
        highlight = palette.color(QPalette.ColorRole.Highlight)
        spots = {node: (entry['x'] * (WIDTH + SPACE_X), entry['y'] * (HEIGHT + SPACE_Y))
                 for node, entry in found['nodes'].items()}
        for edge in found['edges']:
            self.draw_edge(spots[edge['from']], spots[edge['to']], edge, text)
        for node, entry in found['nodes'].items():
            x, y = spots[node]
            state = 'not in the catalog' if entry['missing'] else states.get(node, '')
            pen = QPen(QColor(COLORS[state]) if state in COLORS else highlight if node == center else text)
            pen.setWidth(3 if state in COLORS or node == center else 1)
            if entry['missing']:
                pen.setStyle(Qt.PenStyle.DashLine)
            box = scene.addRect(x, y, WIDTH, HEIGHT, pen, QBrush(base))
            box.setData(0, node)
            box.setZValue(1)
            # the color is not the only sign
            lines = [entry['name'], state or entry['environment']]
            box.setToolTip('\n'.join(filter(None, (entry['name'], entry['environment'], state))))
            for number, line in enumerate(lines):
                item = scene.addSimpleText('')
                item.setBrush(QBrush(text))
                item.setText(item_text(item, line))
                item.setPos(x + (WIDTH - item.boundingRect().width()) / 2, y + 4 + number * 18)
                item.setZValue(2)
                item.setData(0, node)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self.fit()

    def draw_edge(self, source, target, edge, color):
        """
        from the lower side of who needs something to the upper side of what is needed
        """
        pen = QPen(color)
        if not edge['verified']:
            pen.setStyle(Qt.PenStyle.DashLine)
        x1, y1 = source[0] + WIDTH / 2, source[1] + HEIGHT
        x2, y2 = target[0] + WIDTH / 2, target[1]
        if edge['circle']:
            # systems of a circle stand beside each other
            side = 1 if target[0] > source[0] else -1
            x1, y1 = source[0] + WIDTH / 2 + side * WIDTH / 2, source[1] + HEIGHT / 2 + side * 6
            x2, y2 = target[0] + WIDTH / 2 - side * WIDTH / 2, y1
        tip = (f'read from the monitor and accepted: {edge["source"]}' if edge.get('source') else
               'verified' if edge['verified'] else 'only suggested') + (', part of a circle' if edge['circle'] else '')
        if edge.get('source'):
            pen.setStyle(Qt.PenStyle.DotLine)
        line = self.scene().addLine(x1, y1, x2, y2, pen)
        line.setToolTip(tip)
        length = max(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5, 1)
        dx, dy = (x2 - x1) / length * 9, (y2 - y1) / length * 9
        arrow = QPolygonF([QPointF(x2, y2), QPointF(x2 - dx - dy / 2, y2 - dy + dx / 2),
                           QPointF(x2 - dx + dy / 2, y2 - dy - dx / 2)])
        self.scene().addPolygon(arrow, QPen(color), QBrush(color)).setToolTip(tip)

    # --- moving around

    def fit(self):
        self.fits = True
        self.resetTransform()
        wanted, seen = self.sceneRect(), self.viewport().size()
        if wanted.width() > 0 and wanted.height() > 0:
            self.zoom(min(1, seen.width() / wanted.width(), seen.height() / wanted.height()), True)

    def zoom(self, factor, fits=False):
        self.fits = fits
        now = self.transform().m11()
        factor = max(MIN_SCALE, min(MAX_SCALE, now * factor)) / now
        self.scale(factor, factor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fits:
            self.fit()

    def wheelEvent(self, event):
        self.zoom(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)

    def get_node(self, event):
        item = self.itemAt(event.pos())
        return item.data(0) if item else None

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.pressed = event.pos()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        node = self.get_node(event)
        # moving the map is no choice
        if node and (event.pos() - getattr(self, 'pressed', event.pos())).manhattanLength() < 5:
            self.chosen.emit(node)

    def mouseDoubleClickEvent(self, event):
        node = self.get_node(event)
        if node:
            self.opened.emit(node)


def item_text(item, text):
    """
    as much as there is space for
    """
    item.setText(text)
    short = text
    while item.boundingRect().width() > WIDTH - 10 and len(short) > 1:
        short = short[:-1]
        item.setText(f'{short}…')
    return item.text()
