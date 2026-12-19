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
window with the metric series of one alert, read from the monitor in the background when asked
"""

import threading
import time

from Nagstamon.metric_series import can_compare, describe, HOURS, read_series
from Nagstamon.qui.qt import (QColor,
                              QComboBox,
                              QDialog,
                              QHBoxLayout,
                              QLabel,
                              QObject,
                              QPainter,
                              QPen,
                              QPointF,
                              Qt,
                              QVBoxLayout,
                              QWidget,
                              Signal,
                              Slot)

# lines differ by pattern too, so color is not the only hint
PENS = ((QColor('#4fc3f7'), Qt.PenStyle.SolidLine), (QColor('#ffb74d'), Qt.PenStyle.DashLine),
        (QColor('#aed581'), Qt.PenStyle.DotLine), (QColor('#ce93d8'), Qt.PenStyle.DashDotLine))
MARGIN = 48


class Chart(QWidget):
    """
    series of one unit over time - gaps stay empty, they are never bridged
    """

    def __init__(self, group, parent=None):
        QWidget.__init__(self, parent)
        self.group = group
        self.setMinimumHeight(180)
        unit = group[0]['unit'] or 'no unit'
        self.setAccessibleName(f'Chart in {unit}')

    def paintEvent(self, event):
        points = [point for series in self.group for point in series['points']]
        painter = QPainter(self)
        painter.setPen(self.palette().text().color())
        unit = self.group[0]['unit'] or 'no unit'
        if not points:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f'No values ({unit})')
            return
        first, last = min(point[0] for point in points), max(point[0] for point in points)
        low, high = min(point[1] for point in points), max(point[1] for point in points)
        span, height = (last - first) or 1, (high - low) or 1
        width, tall = self.width() - 2 * MARGIN, self.height() - 2 * MARGIN // 2 - 20

        def place(point):
            return QPointF(MARGIN + (point[0] - first) / span * width, 10 + (high - point[1]) / height * tall)

        painter.drawText(4, 14, f'{high:g} {unit}')
        painter.drawText(4, 10 + tall, f'{low:g} {unit}')
        painter.drawText(MARGIN, self.height() - 4, time.strftime('%d/%m %H:%M', time.localtime(first)))
        painter.drawText(self.width() - MARGIN - 80, self.height() - 4,
                         time.strftime('%d/%m %H:%M', time.localtime(last)))
        for number, series in enumerate(self.group):
            color, style = PENS[number % len(PENS)]
            pen = QPen(color)
            pen.setStyle(style)
            pen.setWidth(2)
            painter.setPen(pen)
            gaps = {start for start, _ in series['gaps']}
            for earlier, later in zip(series['points'], series['points'][1:]):
                if earlier[0] not in gaps:
                    painter.drawLine(place(earlier), place(later))
            painter.drawText(MARGIN + 8 + number * 160, 24, series['name'][:24])


class MetricWindow(QObject):
    """
    one alert, chosen hours - every change of hours asks the monitor again
    """
    read = Signal(object)

    def __init__(self, server, host, service, parent=None):
        QObject.__init__(self)
        self.server, self.host, self.service = server, host, service
        self.window = QDialog(parent)
        self.window.setWindowTitle(f'Metrics of {host} / {service}')
        self.window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        layout = QVBoxLayout(self.window)
        row = QHBoxLayout()
        row.addWidget(QLabel('Last hours:'))
        self.hours = QComboBox()
        self.hours.addItems([str(hours) for hours in HOURS])
        self.hours.setCurrentIndex(1)
        self.hours.setAccessibleName('Last hours')
        self.hours.currentIndexChanged.connect(self.ask)
        row.addWidget(self.hours)
        row.addStretch()
        layout.addLayout(row)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        layout.addWidget(self.text)
        self.charts = QVBoxLayout()
        layout.addLayout(self.charts, 1)
        self.read.connect(self.show_answer)
        self.window.resize(800, 520)

    def show(self):
        self.window.show()
        self.ask()

    @Slot()
    def ask(self):
        hours = HOURS[self.hours.currentIndex()]
        self.hours.setEnabled(False)
        self.text.setText(f'Reading the last {hours} hours from {self.server.name}...')
        threading.Thread(target=lambda: self.read.emit(read_series(self.server, self.host, self.service, hours)),
                         daemon=True, name='metric-series').start()

    @Slot(object)
    def show_answer(self, answer):
        self.hours.setEnabled(True)
        self.text.setText(describe(answer))
        while self.charts.count():
            widget = self.charts.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        for group in can_compare([series for series in answer['series'] if series['points']]):
            self.charts.addWidget(Chart(group, self.window), 1)
