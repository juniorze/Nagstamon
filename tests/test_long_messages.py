"""
complete alert messages in the table and its tooltips, and the explained action variables
"""

import os
import re
from pathlib import Path

import pytest

from Nagstamon.alert_text import MAX_TOOLTIP, message_lines, tooltip, wrap
from test_alert_table import run

ROOT = Path(__file__).parent.parent


def test_every_action_variable_is_explained():
    ui = (ROOT / 'Nagstamon/resources/qui/settings_action.ui').read_text(encoding='utf-8')
    explained = set(re.findall(r'^\$([A-Z-]+)\$ - ', ui, re.MULTILINE))
    source = (ROOT / 'Nagstamon/qui/widgets/treeview.py').read_text(encoding='utf-8')
    values = source[source.index("values = {'HOST'"):]
    accepted = set(re.findall(r"'([A-Z-]+)':", values[:values.index('}')]))
    # this one is replaced on its own
    assert explained == accepted | {'TRANSID'}


@pytest.mark.parametrize('text, count, expected', [
    ('', 2, ['']),
    ('short', 3, ['short']),
    ('one two three', 3, ['one two', 'three']),
    ('one\n two\tthree four five', 2, ['one two', 'three fou…']),
    ('x' * 25, 3, ['x' * 10, 'x' * 10, 'x' * 5]),
    ('x' * 45, 2, ['x' * 10, 'x' * 9 + '…']),
])
def test_wrap(text, count, expected):
    assert wrap(text, count, 10, len) == expected


def test_wrap_without_any_space_for_text():
    assert wrap('some text', 3, 0, len) == ['s', 'o', '…']


@pytest.mark.parametrize('width', [63, 64, 65, 128, 129])
def test_long_messages_only_measure_near_the_visible_width(width):
    measured = []

    def measure(part):
        measured.append(len(part))
        return len(part)

    line = 'x' * width
    assert wrap('x' * 10000, 3, width, measure) == [line, line, line[:-1] + '…']
    assert max(measured) <= 2 * width
    assert wrap(line * 3, 3, width, measure) == [line] * 3


@pytest.mark.parametrize('value, expected', [(1, 1), ('3', 3), (5, 5), (99, 5), (0, 1), (-2, 1), ('x', 1), (None, 1)])
def test_broken_configuration_of_lines(value, expected):
    assert message_lines(value) == expected


def test_tooltip_shows_text_and_not_markup():
    text = tooltip('a&b', 'disk', '<img src="file:///c:/x.png"> 5 < 6\nsecond line')
    assert 'a&amp;b: disk' in text
    assert '&lt;img src=' in text and '<img' not in text
    assert '<br>second line' in text


def test_tooltip_of_a_very_long_text_stays_readable():
    text = tooltip('a', 'b', 'x' * 10000)
    assert len(text) < MAX_TOOLTIP + 500
    assert 'Details' in text
    # without a space it would be one endless line
    assert '\u200b' in text


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
@pytest.mark.parametrize('theme', ['noc', 'classic'])
def test_lines_per_message(tmp_path, theme):
    run(f'''
from Nagstamon.qui import theme
theme.enabled = lambda: {theme == 'noc'}
''' + '''
from time import monotonic
from Nagstamon.qui.widgets.treeview import MESSAGE_WIDTH, STATUS_INFORMATION_COLUMN
message = 'word ' * 2000
fill(('a', 'disk', 'CRITICAL', message), B, C)
statuswindow.update_window()
height = table.rowHeight(model.index(1, 0))
single = table.height()
table.grab()

settings = dialogs.settings
settings.initialize()
assert settings.integrations.message_lines.value() == 1
settings.integrations.message_lines.setValue(3)
settings.integrations.ok()
settings.changed.emit()
app.processEvents()
assert conf.message_lines == 3
fill(('a', 'disk', 'CRITICAL', message), B, C)
high = table.rowHeight(model.index(0, 0))
assert high >= height + 2 * table.fontMetrics().height(), (high, height)
assert table.columnWidth(STATUS_INFORMATION_COLUMN) <= MESSAGE_WIDTH
assert table.height() > single
table.grab()
# nothing is cut in what gets copied
select(('a', 'disk'))
table.action_clipboard_action_statusinformation()
from Nagstamon.qui.globals import clipboard
assert clipboard.text() == message

# many long messages without any space
fill(*[(f'h{number}', 'x', 'WARNING', 'y' * 10000) for number in range(300)])
start = monotonic()
table.grab()
assert monotonic() - start < 3

# back to the compact table
conf.message_lines = 1
dialogs.settings.changed.emit()
fill(('a', 'disk', 'CRITICAL', message), B, C)
assert table.rowHeight(model.index(1, 0)) == height
''', tmp_path)
