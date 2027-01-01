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
Row painter for the dark 'NOC' theme, see Nagstamon/qui/theme.py

Only paints - row height stays exactly what the style computes, so the table is as compact
as the classic one.
"""

try:
    from PyQt6.QtCore import QPointF, QRectF, QSize
    from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
except ImportError:
    from PyQt5.QtCore import QPointF, QRectF, QSize
    from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF

from Nagstamon.alert_text import message_lines, wrap
from Nagstamon.config import conf
from Nagstamon.qui import theme

try:
    from PyQt6.QtCore import Qt
    _ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    _ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
    _ELIDE_RIGHT = Qt.TextElideMode.ElideRight
    _NO_PEN = Qt.PenStyle.NoPen
    _ANTIALIAS = QPainter.RenderHint.Antialiasing
    _WEIGHT_STRONG = QFont.Weight.DemiBold
    _WEIGHT_BOLD = QFont.Weight.Bold
except ImportError:
    from PyQt5.QtCore import Qt
    _ALIGN_LEFT = Qt.AlignLeft | Qt.AlignVCenter
    _ALIGN_CENTER = Qt.AlignCenter
    _ELIDE_RIGHT = Qt.ElideRight
    _NO_PEN = Qt.NoPen
    _ANTIALIAS = QPainter.Antialiasing
    _WEIGHT_STRONG = QFont.DemiBold
    _WEIGHT_BOLD = QFont.Bold

# model columns, see HEADERS in Nagstamon/qui/constants.py
COLUMN_HOST = 0
COLUMN_HOST_FLAGS = 1
COLUMN_SERVICE_FLAGS = 3
COLUMN_STATUS = 4
COLUMN_STATUS_INFORMATION = 8

TEXT_PADDING = 3
PILL_PADDING = 6
PILL_HEIGHT = 16
PIN_WIDTH = 12
UPDATED_WIDTH = 14


def row_values(model, row):
    try:
        return model.data_array[row]
    except (AttributeError, IndexError):
        return None


def is_new(values):
    """
    'N' in host or service flags marks an event the user has not seen yet
    """
    return 'N' in str(values[COLUMN_HOST_FLAGS]) or 'N' in str(values[COLUMN_SERVICE_FLAGS])


def has_blinking_rows(model):
    for values in getattr(model, 'data_array', ()):
        if theme.is_critical(values[COLUMN_STATUS]) and is_new(values):
            return True
    return False


def pill_width(font, state):
    """
    DOWN gets the pill of CRITICAL, its short name would make the worse state the smaller one
    """
    font = QFont(font)
    font.setWeight(_WEIGHT_STRONG)
    return QFontMetrics(font).horizontalAdvance('CRITICAL' if state == 'DOWN' else state) + 2 * PILL_PADDING


def draw_shape(painter, shape, x, y, size, color, mark=theme.WINDOW):
    painter.save()
    painter.setRenderHint(_ANTIALIAS, True)
    painter.setBrush(QColor(color))
    painter.setPen(_NO_PEN)
    s = float(size)
    if shape == 'octagon':
        k = s * 0.29
        points = [(k, 0), (s - k, 0), (s, k), (s, s - k), (s - k, s), (k, s), (0, s - k), (0, k)]
        painter.drawPolygon(QPolygonF([QPointF(x + px, y + py) for px, py in points]))
    elif shape == 'diamond':
        painter.drawPolygon(QPolygonF([QPointF(x + s / 2, y - 0.5), QPointF(x + s + 0.5, y + s / 2),
                                       QPointF(x + s / 2, y + s + 0.5), QPointF(x - 0.5, y + s / 2)]))
    elif shape == 'triangle':
        painter.drawPolygon(QPolygonF([QPointF(x + s / 2, y), QPointF(x + s, y + s), QPointF(x, y + s)]))
    elif shape == 'square_x':
        painter.drawRoundedRect(QRectF(x, y, s, s), 2, 2)
        pen = QPen(QColor(mark))
        pen.setWidthF(1.6)
        painter.setPen(pen)
        painter.drawLine(QPointF(x + 2.5, y + 2.5), QPointF(x + s - 2.5, y + s - 2.5))
        painter.drawLine(QPointF(x + s - 2.5, y + 2.5), QPointF(x + 2.5, y + s - 2.5))
    elif shape == 'ring':
        # hollow, so it can not be mistaken for the filled critical octagon
        pen = QPen(QColor(color))
        pen.setWidthF(2.0)
        painter.setPen(pen)
        painter.setBrush(QColor(0, 0, 0, 0))
        painter.drawEllipse(QRectF(x + 1, y + 1, s - 2, s - 2))
    else:
        painter.drawEllipse(QRectF(x, y, s, s))
    painter.restore()


def draw_pin(painter, rect, color):
    """
    a drawing pin at the right end of a cell, the same in all themes
    """
    painter.save()
    painter.setRenderHint(_ANTIALIAS, True)
    x, y = rect.right() - PIN_WIDTH / 2, rect.center().y()
    pen = QPen(QColor(color))
    pen.setWidthF(1.6)
    painter.setPen(pen)
    painter.drawLine(QPointF(x, y), QPointF(x, y + 5.5))
    painter.setPen(_NO_PEN)
    painter.setBrush(QColor(color))
    painter.drawEllipse(QRectF(x - 3, y - 5.5, 6, 6))
    painter.restore()


def draw_updated(painter, rect, color, offset):
    """
    an arrow in a circle for a changed message, offset is the space needed at the right end
    """
    painter.save()
    painter.setRenderHint(_ANTIALIAS, True)
    x, y = rect.right() - offset - UPDATED_WIDTH / 2, rect.center().y()
    pen = QPen(QColor(color))
    pen.setWidthF(1.6)
    painter.setPen(pen)
    # angles are 1/16 degrees, the gap is at the upper right
    painter.drawArc(QRectF(x - 4, y - 4, 8, 8), 75 * 16, 270 * 16)
    painter.drawLine(QPointF(x + 4.5, y - 5), QPointF(x + 4, y - 1))
    painter.drawLine(QPointF(x + 4, y - 1), QPointF(x + 0.5, y - 1.5))
    painter.restore()


def paint(painter, option, index, hovered, selected, blink_on, first_column=COLUMN_HOST):
    values = row_values(index.model(), index.row())
    if values is None:
        return False

    state = str(values[COLUMN_STATUS])
    critical = theme.is_critical(state)
    column = index.column()
    row = index.row()
    rect = option.rect

    # background
    if critical:
        background = QColor(theme.CRITICAL_ROW_BLINK if blink_on and is_new(values) else theme.CRITICAL_ROW[row % 2])
    else:
        background = QColor(theme.ROW[row % 2])
    if selected:
        background = background.lighter(150)
    elif hovered:
        background = background.lighter(125)

    painter.save()
    painter.fillRect(rect, background)

    # 1px separator at the bottom, inside the row - height is untouched
    painter.fillRect(rect.left(), rect.bottom(), rect.width(), 1,
                     QColor(theme.WINDOW if critical else '#22242A'))

    font = QFont(option.font)
    if critical:
        font.setWeight(_WEIGHT_STRONG)
    painter.setFont(font)

    text = index.data()
    text = '' if text is None else str(text)
    left = rect.left() + TEXT_PADDING

    # band and icon belong to the row, so they sit in whatever column is displayed first
    if column == first_column:
        band = QColor(theme.accent(state) if critical else theme.BORDER)
        painter.fillRect(rect.left(), rect.top(), theme.BAND_WIDTH, rect.height(), band)
        shape = theme.SHAPES.get(state)
        if shape:
            icon_x = rect.left() + theme.BAND_WIDTH + 4
            icon_y = rect.top() + (rect.height() - theme.ICON_SIZE) / 2
            if state == 'DOWN':
                draw_shape(painter, shape, icon_x, icon_y, theme.ICON_SIZE, theme.table_pill(state), theme.DOWN_WHITE)
            else:
                draw_shape(painter, shape, icon_x, icon_y, theme.ICON_SIZE,
                           theme.CRITICAL_ICON if critical else theme.accent(state))
        left = rect.left() + theme.FIRST_COLUMN_INDENT

    if column == COLUMN_STATUS and critical and text:
        width = pill_width(font, text)
        pill = QRectF(left, rect.top() + (rect.height() - PILL_HEIGHT) / 2, width, PILL_HEIGHT)
        painter.setRenderHint(_ANTIALIAS, True)
        painter.setPen(_NO_PEN)
        painter.setBrush(QColor(theme.table_pill(state)))
        painter.drawRoundedRect(pill, PILL_HEIGHT / 2, PILL_HEIGHT / 2)
        painter.setPen(QColor(theme.CRITICAL_PILL_TEXT))
        if state == 'DOWN':
            font.setWeight(_WEIGHT_BOLD)
            painter.setFont(font)
        painter.drawText(pill, _ALIGN_CENTER, text)
        painter.restore()
        return True

    if column in (COLUMN_HOST_FLAGS, COLUMN_SERVICE_FLAGS):
        flags_font = index.data(Qt.ItemDataRole.FontRole if hasattr(Qt, 'ItemDataRole') else Qt.FontRole)
        if isinstance(flags_font, QFont):
            painter.setFont(flags_font)

    if column == COLUMN_STATUS:
        color = theme.accent(state)
    elif critical:
        color = theme.TEXT
    else:
        color = theme.TEXT_MUTED
    painter.setPen(QColor(color))

    width = rect.right() - left - TEXT_PADDING
    lines = message_lines(conf.message_lines)
    if lines > 1 and column == COLUMN_STATUS_INFORMATION:
        # break the lines where the visible part of the table ends
        width = min(width, option.widget.viewport().width() - left - TEXT_PADDING)
        painter.drawText(QRectF(left, rect.top(), width, rect.height()), _ALIGN_LEFT,
                         '\n'.join(wrap(text, lines, width, painter.fontMetrics().horizontalAdvance)))
    elif width > 0 and text:
        elided = painter.fontMetrics().elidedText(text, _ELIDE_RIGHT, width)
        painter.drawText(QRectF(left, rect.top(), width, rect.height()), _ALIGN_LEFT, elided)

    painter.restore()
    return True


def size_hint(base, index, first_column=COLUMN_HOST, font=None):
    """
    extra width for band, icon and pill - height stays as computed by the style
    """
    column = index.column()
    extra = 0
    if column == first_column:
        extra = theme.FIRST_COLUMN_INDENT - TEXT_PADDING
    if column == COLUMN_STATUS:
        extra += 2 * PILL_PADDING + 4
    width = base.width() + extra
    if column == COLUMN_STATUS and font is not None and index.data() == 'DOWN':
        width = max(width, pill_width(font, 'DOWN') + 2 * TEXT_PADDING)
    return QSize(width, base.height())
