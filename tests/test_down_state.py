"""
DOWN is told apart from CRITICAL at a glance: black with white in the table of the window
"""

import os

import pytest

from test_alert_table import run
from test_reports_window import SETUP

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')


def test_down_is_black_with_white_and_as_wide_as_critical(tmp_path):
    run(SETUP + '''
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QStyleOptionViewItem
from Nagstamon.qui import theme
from Nagstamon.qui.widgets import noc_painter

def paint(state, column):
    """
    one cell with the painter of the table
    """
    class Model:
        data_array = [['db01', '', 'disk', '', state, '', '', '', 'x']]
    class Index:
        model, row, column, data = lambda self: Model, lambda self: 0, lambda self: column, lambda self: state
    image = QImage(200, 24, QImage.Format.Format_RGB32)
    image.fill(QColor('magenta'))
    painter = QPainter(image)
    option = QStyleOptionViewItem()
    option.rect, option.font = QRect(0, 0, 200, 24), app.font()
    noc_painter.paint(painter, option, Index(), False, False, False)
    painter.end()
    return image

def pixels(image, y=None):
    return [image.pixelColor(x, line).name() for line in (range(24) if y is None else [y]) for x in range(200)]

def pill(state):
    row = theme.CRITICAL_ROW[0].lower()
    line = [name != row for name in pixels(paint(state, noc_painter.COLUMN_STATUS), 12)]
    return line.index(True), len(line) - line[::-1].index(True)

down, critical = paint('DOWN', noc_painter.COLUMN_STATUS), paint('CRITICAL', noc_painter.COLUMN_STATUS)
assert pixels(down).count('#000000') > 300 and '#ffffff' in pixels(down)
assert theme.CRITICAL_PILL.lower() not in pixels(down) and theme.CRITICAL_PILL.lower() in pixels(critical)
assert pill('DOWN') == pill('CRITICAL')
# nothing gets shorter, and the other ones stay red
assert pill('UNREACHABLE')[1] > pill('CRITICAL')[1]
assert theme.CRITICAL_PILL.lower() in pixels(paint('UNREACHABLE', noc_painter.COLUMN_STATUS))

icon = pixels(paint('DOWN', 0))
assert icon.count('#000000') > 20 and theme.CRITICAL_ICON.lower() not in icon
assert theme.CRITICAL_ICON.lower() in pixels(paint('CRITICAL', 0))

# the column has room for it, also if there is no other alert
collect(('a', 'disk', 'DOWN', 'x'))
statuswindow.update_window()
wait(lambda: table.columnWidth(noc_painter.COLUMN_STATUS) >= noc_painter.pill_width(table.font(), 'CRITICAL'))

# a color of the user still wins
conf.color_down_background = '#123456'
assert '#123456' in pixels(paint('DOWN', noc_painter.COLUMN_STATUS))
''', tmp_path)
