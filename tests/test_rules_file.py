"""
editor of the automation rules: nothing is lost in the file
"""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from Nagstamon.automation import AutomationEngine
from Nagstamon.rules_file import preview, RulesError, RulesFile
from test_automation import make_hosts

EXAMPLE = Path(__file__).parent.parent / 'Nagstamon/resources/automation_rules.example.yaml'
FILE = '''# my rules
enabled: true   # really
custom: keep
rules:
  # the web
  - name: web       # name
    host: '^web'
    script: C:\\Scripts\\web.ps1
    args:
      - $HOST$
      - "two words"
    # about the time
    timeout_seconds: 60
    owner: ana      # unknown field

  # the database
  - name: db
    script: /opt/db.sh
    args: [a, b]
'''


def write(folder, text=FILE, name='automation_rules.yaml', newline=''):
    with open(folder / name, 'w', encoding='utf-8', newline=newline) as file:
        file.write(text)
    return RulesFile(folder)


def numbered(file):
    return [(number, deepcopy(rule)) for number, rule in enumerate(file.rules)]


@pytest.mark.parametrize('text', (FILE, EXAMPLE.read_text(encoding='utf-8')))
def test_saving_without_a_change_writes_nothing(tmp_path, text):
    file = write(tmp_path, text)
    before = file.path.stat().st_mtime_ns
    assert file.save(numbered(file), dict(file.settings)) is False
    assert file.path.stat().st_mtime_ns == before and file.path.read_text(encoding='utf-8') == text
    assert not (tmp_path / 'automation_rules.yaml.bak').exists()


def test_only_the_changed_value_is_replaced(tmp_path):
    file = write(tmp_path)
    rules = numbered(file)
    rules[0][1].update(timeout_seconds=90, args=['$HOST$', "it's"], cooldown_seconds=5)
    assert file.save(rules, {**file.settings, 'dry_run': True})
    text = file.path.read_text(encoding='utf-8')
    for kept in ('# my rules', '# really', '# the web', '# name', '# about the time', '# unknown field', '# the database',
                 'custom: keep', 'args: [a, b]', 'script: C:\\Scripts\\web.ps1'):
        assert kept in text, text
    assert "args: ['$HOST$', 'it''s']" in text and 'timeout_seconds: 90' in text and file.rules == [r for _, r in rules]
    assert yaml.safe_load(text)['dry_run'] is True
    assert (tmp_path / 'automation_rules.yaml.bak').read_text(encoding='utf-8') == FILE


@pytest.mark.parametrize('newline', ('\n', '\r\n'))
def test_add_remove_and_take_away_a_field(tmp_path, newline):
    file = write(tmp_path, FILE.replace('\n', newline))
    rules = numbered(file)
    del rules[0][1]['timeout_seconds'], rules[1]
    rules.append((None, {'name': 'new', 'script': 'C:\\x y\\a.bat', 'dry_run': True}))
    file.save(rules, dict(file.settings))
    with open(file.path, encoding='utf-8', newline='') as stored:
        text = stored.read()
    assert [rule['name'] for rule in yaml.safe_load(text)['rules']] == ['web', 'new']
    assert '/opt/db.sh' not in text and '# the web' in text and text.count('\n') == text.count(newline)
    assert AutomationEngine(tmp_path).rules == []
    engine = AutomationEngine(tmp_path)
    engine.process('m', {})
    assert [rule.name for rule in engine.rules] == ['web', 'new']
    engine.close()


@pytest.mark.parametrize('text', ('', '# only a comment', 'enabled: true', 'enabled: true\nrules: []\n', 'rules:\n',
                                  'rules:\nenabled: true\n', 'rules:\n- name: a\n  script: a.py\n  args:\n  - x\n',
                                  'rules:\n  - {name: a, script: a.py}\n', '{"rules": []}',
                                  'rules:\n  - name: a\n    status_info: |\n      two\n      lines\n    script: a.py'))
def test_other_ways_to_write_it(tmp_path, text):
    file = write(tmp_path, text)
    rules = numbered(file)
    for _, rule in rules:
        rule.update(args=['y'], host='z')
    wanted = [rule for _, rule in rules] + [{'name': 'n', 'script': 'n.py'}]
    try:
        file.save(rules + [(None, wanted[-1])], dict(file.settings))
    except RulesError as error:
        # refused, but never broken
        assert text.startswith('{') and 'text editor' in str(error) and file.path.read_text(encoding='utf-8') == text
        return
    assert RulesFile(tmp_path).rules == wanted


def test_anchors_are_refused_or_right(tmp_path):
    text = 'rules:\n  - &a\n    name: a\n    script: a.py\n  - <<: *a\n    name: b\n'
    file = write(tmp_path, text)
    rules = numbered(file)
    rules[0][1]['script'] = 'c.py'
    with pytest.raises(RulesError, match='text editor'):
        file.save(rules, {})
    assert file.path.read_text(encoding='utf-8') == text


def test_json_keeps_everything_too(tmp_path):
    file = write(tmp_path, json.dumps({'custom': 1, 'rules': [{'name': 'a', 'script': 'a.py', 'owner': 'x'}]}),
                 'automation_rules.json')
    rules = numbered(file)
    rules[0][1]['host'] = 'h'
    file.save(rules, dict(file.settings))
    assert json.loads(file.path.read_text()) == {'custom': 1, 'rules': [
        {'name': 'a', 'script': 'a.py', 'owner': 'x', 'host': 'h'}]}


@pytest.mark.parametrize('wrong, text', (
    ({'trigger': 'format'}, 'trigger'), ({'host': '('}, 'can not be used'), ({'action': 'x'}, 'unknown fields'),
    ({'name': 'db'}, 'more than one'), ({'name': ''}, 'needs a name'), ({'script': ''}, 'script is missing'),
    ({'timeout_seconds': 0}, 'greater than 0')))
def test_wrong_rules_are_refused(tmp_path, wrong, text):
    file = write(tmp_path)
    rules = numbered(file)
    rules[0][1].update(wrong)
    with pytest.raises(RulesError, match=text):
        file.save(rules, dict(file.settings))
    assert file.path.read_text(encoding='utf-8') == FILE


def test_script_outside_of_the_allowed_folders(tmp_path):
    file = write(tmp_path)
    rules = numbered(file) + [(None, {'name': 'n', 'script': str(tmp_path / 'x.py')})]
    with pytest.raises(RulesError, match='allowed folders'):
        file.save(rules, {**file.settings, 'allowed_paths': [str(tmp_path / 'other')]})


def test_change_of_somebody_else_is_not_overwritten(tmp_path):
    file = write(tmp_path)
    file.path.write_text(FILE + '# other\n', encoding='utf-8')
    rules = numbered(file)
    rules[0][1]['host'] = 'x'
    with pytest.raises(RulesError, match='somebody else'):
        file.save(rules, dict(file.settings))


def test_broken_file(tmp_path):
    with pytest.raises(RulesError, match='can not be read'):
        write(tmp_path, 'rules: [')


def test_preview_runs_nothing(tmp_path):
    server = SimpleNamespace(name='m', hosts=make_hosts(('web1', 'HTTP', 'CRITICAL', 'x'), ('db1', 'HTTP', 'CRITICAL', 'x')))
    content = {'name': 'a', 'host': '^web', 'script': 'nothing.exe', 'args': ['$HOST$']}
    assert preview(content, {}, {'m': server}) == [('m', 'web1', 'HTTP', 'CRITICAL', ['nothing.exe', 'web1'])]
    with pytest.raises(RulesError):
        preview({'name': 'a'}, {}, {})
