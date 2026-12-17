"""
named filters and workspaces
"""

import json
import os
import re

import pytest

from Nagstamon.config import Config, conf
from Nagstamon.saved_views import FILTERS, WORKSPACES, SavedViews, hidden_monitors
from test_alert_table import run


class Profile:
    """
    the part of the configuration which is needed here
    """

    def __init__(self):
        self.saved_filters = self.workspaces = ''
        for key, (default, _) in WORKSPACES.items():
            if key != 'search':
                setattr(self, key, default)


@pytest.fixture
def profile():
    return Profile()


def test_every_editable_filter_is_known():
    keys = {key for key in conf.__dict__
            if key.startswith('filter_') or re.fullmatch(r're_(?!criticality).+_(enabled|pattern|reverse)', key)}
    assert keys == set(FILTERS) - {'search'}
    # credentials and connections have nothing to do with a view
    assert not [key for key in WORKSPACES if re.search('password|token|user|url|server|proxy', key)]
    assert all(key == 'search' or key in conf.__dict__ for key in WORKSPACES)


def test_save_and_apply(profile):
    filters = SavedViews(profile, 'saved_filters', FILTERS)
    profile.re_host_enabled, profile.re_host_pattern = True, r'^db\d+ "100%"'
    profile.filter_duration_value = '7'
    filters.save('Banco de dados – ção', filters.current('disk'))
    profile.re_host_enabled, profile.re_host_pattern, profile.filter_duration_value = False, '', 5
    assert filters.names() == ['Banco de dados – ção'] and not filters.problem('Banco de dados – ção')
    # like after a restart
    profile.saved_filters = str(profile.saved_filters)
    again = SavedViews(profile, 'saved_filters', FILTERS)
    assert again.apply('Banco de dados – ção')['search'] == 'disk'
    assert (profile.re_host_enabled, profile.re_host_pattern, profile.filter_duration_value) == \
        (True, r'^db\d+ "100%"', 7)
    assert again.matching('disk') == 'Banco de dados – ção' and again.matching('') == ''
    assert not hasattr(profile, 'search')


def test_rename_and_remove(profile):
    filters = SavedViews(profile, 'saved_filters', FILTERS)
    filters.save('b', filters.current())
    filters.save('A', filters.current())
    assert filters.names() == ['A', 'b']
    filters.rename('b', 'c')
    assert filters.names() == ['A', 'c']
    with pytest.raises(ValueError):
        filters.rename('c', 'A')
    for name in ('', '   ', 'x' * 41, 'new\nline'):
        with pytest.raises(ValueError):
            filters.save(name, filters.current())
    filters.remove('A')
    assert filters.names() == ['c']


@pytest.mark.parametrize('key, value', [('re_host_pattern', '(['), ('re_host_pattern', 5), ('re_host_enabled', 'yes'),
                                        ('filter_duration_operator', 'equal'), ('filter_duration_value', -1),
                                        ('filter_duration_unit', None), ('search', [])])
def test_invalid_filter_is_told_and_ignored(profile, key, value):
    profile.saved_filters = json.dumps({'good': {'filter_all_down_hosts': True}, 'bad': {key: value}, 'worse': 5})
    filters = SavedViews(profile, 'saved_filters', FILTERS)
    assert filters.names() == ['bad', 'good', 'worse']
    assert key in filters.problem('bad') and filters.problem('worse') and not filters.problem('good')
    with pytest.raises(ValueError):
        filters.apply('bad')
    assert profile.re_host_pattern == '' and profile.re_host_enabled is False
    # other ones can still be changed without losing anything
    filters.remove('worse')
    assert set(json.loads(profile.saved_filters)) == {'good', 'bad'}


def test_missing_and_unknown_settings(profile):
    profile.saved_filters = json.dumps({'old': {'filter_all_down_hosts': True, 'password': 'x', 'no_such': 1}})
    profile.filter_all_unknown_hosts = True
    SavedViews(profile, 'saved_filters', FILTERS).apply('old')
    assert profile.filter_all_down_hosts is True and profile.filter_all_unknown_hosts is False
    assert not hasattr(profile, 'password') and not hasattr(profile, 'no_such')


@pytest.mark.parametrize('text', ['x{', '[]', '5', 5, None])
def test_unreadable_storage(profile, text):
    profile.saved_filters = text
    filters = SavedViews(profile, 'saved_filters', FILTERS)
    assert filters.names() == [] and filters.unreadable()
    filters.save('a', filters.current())
    assert filters.names() == ['a'] and not filters.unreadable()


def test_hidden_monitors():
    assert hidden_monitors('["a", "b, c"]') == {'a', 'b, c'}
    for broken in ('', 'x', '5', 5, '{}', '[1]', None):
        assert hidden_monitors(broken) == set()


def test_names_survive_the_configuration_file(tmp_path, monkeypatch):
    """
    a name or text which looks like something else stays a text
    """
    import sys
    monkeypatch.setattr(sys, 'argv', ['nagstamon', str(tmp_path)])
    first = Config()
    first.workspace = '007'
    first.saved_filters = '{"True": {}}'
    first.use_system_keyring = False
    first.save_config()
    second = Config()
    assert second.workspace == '007' and second.saved_filters == '{"True": {}}'


gui = pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')

HELPERS = '''
from Nagstamon.qui.widgets import saved_views
answers = []
saved_views.QInputDialog.getText = lambda *args, **kwargs: (answers.pop(0), True)
saved_views.QMessageBox.question = lambda *args, **kwargs: saved_views.QMessageBox.StandardButton.Yes
warnings = []
saved_views.QMessageBox.warning = lambda *args, **kwargs: warnings.append(args[-1])


def choose(menu, *path):
    """
    click an entry of a menu like the user does
    """
    menu.aboutToShow.emit()
    for text in path:
        found = [action for action in menu.actions() if action.text() == text]
        assert found, (text, [action.text() for action in menu.actions()])
        action = found[0]
        if action.menu():
            menu = action.menu()
    assert action.isEnabled()
    action.trigger()
    app.processEvents()
    return action


def entries(menu):
    menu.aboutToShow.emit()
    return [action.text() for action in menu.actions() if not action.isSeparator()]
'''


@gui
def test_favorites_menu(tmp_path):
    run(HELPERS + '''
menu, button = toparea.favorites, toparea.button_favorites
assert button.text() == 'Favorites'
conf.re_host_enabled, conf.re_host_pattern = True, '^db'
toparea.search.setText('disk'); toparea.search_now()
answers.append('R&D disks')
choose(menu, 'Save current filters...')
assert button.text() == 'Favorites: R&&D disks'
assert menu.actions() and 'R&&D disks' in entries(menu)

# something else by hand, then back
conf.re_host_enabled, conf.re_host_pattern = False, ''
toparea.search.clear(); toparea.search_now()
dialogs.settings.changed.emit()
assert button.text() == 'Favorites'
changed = []
dialogs.settings.changed.connect(lambda: changed.append(True))
choose(menu, 'R&&D disks')
assert changed == [True] and conf.re_host_enabled is True and conf.re_host_pattern == '^db'
assert toparea.search.text() == 'disk' and toparea.search_words == ('disk',)
assert 'R&D disks' in conf.saved_filters

# the settings show the same, so their OK does not bring back old filters
dialogs.settings.show_filters()
assert dialogs.settings.window.input_checkbox_re_host_enabled.isChecked()
assert dialogs.settings.window.input_lineedit_re_host_pattern.text() == '^db'
dialogs.settings.window.close()

# what was there before is not lost
choose(menu, 'Previous filters')
assert conf.re_host_enabled is False and toparea.search.text() == '' and button.text() == 'Favorites'

conf.filter_all_down_hosts = True
choose(menu, 'Update with current filters', 'R&&D disks')
assert button.text() == 'Favorites: R&&D disks'
answers.append('Hosts')
choose(menu, 'Rename', 'R&&D disks')
assert button.text() == 'Favorites: Hosts'
answers.append('')
choose(menu, 'Save current filters...')
assert len(warnings) == 1
choose(menu, 'Remove', 'Hosts')
assert button.text() == 'Favorites' and conf.filter_all_down_hosts is True

import json
conf.saved_filters = json.dumps({'bad': {'re_host_pattern': '(['}})
bad = [action for action in (menu.aboutToShow.emit(), menu.actions())[1] if action.text().startswith('bad')][0]
assert not bad.isEnabled() and 're_host_pattern' in bad.text()
conf.saved_filters = 'broken'
assert any('unreadable' in text for text in entries(menu))
''', tmp_path)


@gui
def test_workspaces_menu(tmp_path):
    run(HELPERS + '''
conf.servers['fake'].password = 'geheim'
menu, button = toparea.workspaces, toparea.button_workspaces
fill(A, B)
fill(C, on='other')
statuswindow.show_window()
app.processEvents()
assert button.text() == 'Workspace: Default' and entries(menu)[0] == 'Default'

answers.append('Night')
choose(menu, 'New workspace...')
assert button.text() == 'Workspace: Night' and conf.workspace == 'Night'
conf.filter_all_down_hosts = True
conf.table_columns = 'status,host,service'
conf.default_sort_field, conf.default_sort_order = 'host', 'Descending'
dialogs.settings.changed.emit()
toparea.button_details.click()
toparea.search.setText('a'); toparea.search_now()

# a hidden monitor keeps working, and the window tells that there is something
choose(menu, 'Monitors', 'other')
assert vboxes['other'].table.isHidden() and not vboxes['fake'].table.isHidden()
assert button.text() == 'Workspace: Night · 1 monitor hidden, 1 with problems'
fill(C, D, on='other')
statuswindow.update_window()
assert vboxes['other'].table.isHidden() and vboxes['other'].server.enabled and conf.servers['other'].enabled
assert len(vboxes['other'].table.model().all_rows) == 2
assert button.text() == 'Workspace: Night · 1 monitor hidden, 1 with problems'
import datetime
vboxes['other'].server.last_success = datetime.datetime.now()
fill(on='other')
assert button.text() == 'Workspace: Night · 1 monitor hidden'
fill(C, on='other')
statuswindow.resize(900, 400)

# back to the settings from before
choose(menu, 'Default')
assert button.text() == 'Workspace: Default' and conf.filter_all_down_hosts is False and conf.table_columns == ''
assert conf.default_sort_field == 'status' and conf.details_panel is False and statuswindow.details.isHidden()
assert toparea.search.text() == '' and not vboxes['other'].table.isHidden()
assert not toparea.button_details.isChecked()

choose(menu, 'Night')
assert conf.filter_all_down_hosts is True and conf.table_columns == 'status,host,service'
assert conf.default_sort_order == 'descending' and toparea.search.text() == 'a'
assert not statuswindow.details.isHidden() and vboxes['other'].table.isHidden()
wait(lambda: table.header().sortIndicatorSection() == 0)
dialogs.settings.show_filters()
assert dialogs.settings.window.input_combobox_default_sort_field.currentText() == 'Host'
assert dialogs.settings.window.input_checkbox_filter_all_down_hosts.isChecked()
dialogs.settings.window.close()

# no secrets, nothing about connections
assert 'geheim' not in conf.workspaces and '127.0.0.1' not in conf.workspaces

answers.append('Nacht')
choose(menu, 'Rename', 'Night')
assert conf.workspace == 'Nacht' and button.text().startswith('Workspace: Nacht')
# the one in use stays
menu.aboutToShow.emit()
assert [action.text() for action in menu.menu_remove.actions()] == ['Default']
choose(menu, 'Remove', 'Default')
assert [text for text in entries(menu)[:1]] == ['Nacht']
answers.append('Nacht')
choose(menu, 'New workspace...')
assert len(warnings) == 1

import json
data = json.loads(conf.workspaces)
data['bad'] = {'hidden_monitors': 5}
conf.workspaces = json.dumps(data)
menu.aboutToShow.emit()
assert not [action for action in menu.actions() if action.text().startswith('bad')][0].isEnabled()
''', tmp_path)


@gui
def test_narrow_window_keeps_all_buttons(tmp_path):
    run('''
fill(A)
statuswindow.show_window()
statuswindow.resize(3000, 400)
app.processEvents()
assert toparea.logo.isVisible() and toparea.label_version.isVisible()
# depends on the font
needed = toparea.hbox.minimumSize().width()
statuswindow.resize(needed - 10, 400)
app.processEvents()
assert not toparea.label_author.isVisible() and toparea.label_version.isVisible()
for button in (toparea.button_settings, toparea.button_hamburger_menu, toparea.button_workspaces):
    wait(lambda: button.isVisible() and button.mapTo(statuswindow, button.rect().topRight()).x() < needed - 10)
# longer texts need the space too
statuswindow.resize(needed, 400)
app.processEvents()
assert toparea.logo.isVisible() and toparea.label_author.isVisible()
conf.workspace = 'a really long name of it, which needs a lot more space'
toparea.workspaces.toggle_monitor('other')
app.processEvents()
assert not toparea.logo.isVisible()
statuswindow.resize(3000, 400)
app.processEvents()
assert toparea.logo.isVisible() and toparea.label_version.isVisible()
''', tmp_path)
