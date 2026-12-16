"""
pinned alerts stay on top of their table
"""

import os

import pytest

from test_alert_table import run


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
@pytest.mark.parametrize('theme', ['noc', 'classic'])
def test_pinned_alerts_on_top(tmp_path, theme):
    run(f'''
from Nagstamon.qui import theme
theme.enabled = lambda: {theme == 'noc'}
''' + '''
def texts():
    return {key: text for key, text, _ in table.get_actions([model.get_alert(index.row()) for index in table.selectionModel().selectedRows()])}

fill(A, B, C, D)
statuswindow.update_window()
table.header().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
wait(lambda: shown() == [('a', 'disk'), ('b', 'cpu'), ('c', 'disk'), ('d', 'mem')])
select(('d', 'mem'))
assert texts()['pin'] == 'Pin'
table.action_pin()
wait(lambda: shown()[0] == ('d', 'mem'))
assert shown()[1:] == [('a', 'disk'), ('b', 'cpu'), ('c', 'disk')]
# the alert stays selected, its status is the same, and the mark is visible
assert selected() == [('d', 'mem')] and texts()['pin'] == 'Unpin'
assert model.data_array[0][4] == 'CRITICAL'

# whatever it is sorted by
table.header().setSortIndicator(0, Qt.SortOrder.DescendingOrder)
wait(lambda: shown()[1] == ('c', 'disk'))
assert shown() == [('d', 'mem'), ('c', 'disk'), ('b', 'cpu'), ('a', 'disk')]
table.header().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
wait(lambda: shown()[1] == ('a', 'disk'))

# the search may hide it nevertheless
toparea.search.setText('cpu'); toparea.search_now()
assert shown() == [('b', 'cpu')]
toparea.search.clear(); toparea.search_now()

# no ghost after it has recovered, but back on top with the next problem
fill(A, B)
assert shown() == [('a', 'disk'), ('b', 'cpu')]
fill(A, B, D)
assert shown()[0] == ('d', 'mem')

# a restart reads the same file
from Nagstamon.alert_marks import AlertMarks
assert AlertMarks(conf.configdir).is_pinned('fake', 'd', 'mem')

# several at once: all get pinned, then all unpinned
select(('a', 'disk'), ('d', 'mem'))
assert texts()['pin'] == 'Pin'
table.action_pin()
wait(lambda: shown() == [('a', 'disk'), ('d', 'mem'), ('b', 'cpu')])
table.action_pin()
wait(lambda: shown() == [('a', 'disk'), ('b', 'cpu'), ('d', 'mem')])
assert not AlertMarks(conf.configdir).pins

# the mark is drawn in the first column only and needs space
LONG = ('a-rather-long-host-name', 'mem', 'WARNING', 'text')
fill(LONG)
width = table.columnWidth(0)
plain = table.grab().toImage()
select(LONG[:2])
table.action_pin()
wait(lambda: model.is_pinned(0))
table.clearSelection()
app.processEvents()
assert table.columnWidth(0) > width and table.grab().toImage() != plain
''', tmp_path)
