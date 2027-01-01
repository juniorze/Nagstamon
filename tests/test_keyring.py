"""
passwords in a simulated keyring - never the real one
"""
import configparser
import os

import pytest

from Nagstamon import config as config_module
from Nagstamon.config import Config, Server


class FakeKeyring:
    def __init__(self):
        self.entries, self.writes, self.broken = {}, [], False

    def get_password(self, service, account):
        return self.entries.get(account)

    def set_password(self, service, account, password):
        if self.broken:
            raise RuntimeError('refused')
        self.writes.append(account)
        self.entries[account] = password

    def delete_password(self, service, account):
        if account not in self.entries:
            raise RuntimeError('not found')
        del self.entries[account]


@pytest.fixture
def keyring(monkeypatch):
    fake = FakeKeyring()
    monkeypatch.setattr(config_module, 'keyring', fake, raising=False)
    monkeypatch.setattr(config_module, 'OS', 'Windows')
    monkeypatch.setattr(Config, 'is_keyring_available', lambda self: True)
    return fake


def make_config(tmp_path, *servers):
    config = Config.__new__(Config)
    config.configdir = str(tmp_path)
    config.use_system_keyring = config.keyring_available = True
    config.telegram_bot_token = ''
    config.servers = {server.name: server for server in servers}
    return config


def make_server(name, **settings):
    server = Server()
    server.name, server.monitor_url, server.username, server.password = name, f'https://{name}', 'bob', f'pw-{name}'
    server.save_password = True
    server.proxy_password = ''
    for key, value in settings.items():
        setattr(server, key, value)
    return server


def stored(tmp_path, name, option='password'):
    parser = configparser.ConfigParser(allow_no_value=True, interpolation=None)
    parser.read(tmp_path / 'servers' / f'server_{name}.conf')
    return parser[f'server_{name}'][option]


def reload(tmp_path):
    config = make_config(tmp_path)
    config.servers = config._load_servers_multiple_config()
    return config


def test_unchanged_passwords_are_not_written_again(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one', proxy_password='proxy', proxy_username='p'))
    config.telegram_bot_token = 'fictitious'
    config.save_multiple_config('servers', 'server')
    config._save_telegram_token()
    assert len(keyring.writes) == 3
    config.save_multiple_config('servers', 'server')
    config._save_telegram_token()
    assert len(keyring.writes) == 3
    # changed by the user in Nagstamon or removed outside of it
    config.servers['one'].password = 'new'
    del keyring.entries['telegram_bot_token']
    config.save_multiple_config('servers', 'server')
    config._save_telegram_token()
    assert keyring.writes[3:] == ['bob@https://one', 'telegram_bot_token']
    assert reload(tmp_path).servers['one'].password == 'new'


def test_old_profile_is_migrated_once(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'))
    config.use_system_keyring = False
    config.save_multiple_config('servers', 'server')
    assert keyring.writes == [] and 'pw-one' not in stored(tmp_path, 'one') != ''
    config = reload(tmp_path)
    assert config.servers['one'].password == 'pw-one'
    config.save_multiple_config('servers', 'server')
    config.save_multiple_config('servers', 'server')
    assert keyring.writes == ['bob@https://one'] and stored(tmp_path, 'one') == ''
    assert reload(tmp_path).servers['one'].password == 'pw-one'


def test_removed_and_renamed_accounts_leave_the_keyring(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'), make_server('two'), make_server('three'))
    config.save_multiple_config('servers', 'server')
    config = reload(tmp_path)
    keyring.entries['somebody@else'] = 'not ours'
    del config.servers['one']
    config.servers['two'].username = 'alice'
    config.servers['three'].save_password = False
    config.save_multiple_config('servers', 'server')
    assert keyring.entries == {'alice@https://two': 'pw-two', 'somebody@else': 'not ours'}


def test_shared_account_stays_until_its_last_server_is_gone(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'), make_server('two', monitor_url='https://one', password='pw-one'))
    config.save_multiple_config('servers', 'server')
    del config.servers['one']
    config.save_multiple_config('servers', 'server')
    assert keyring.entries == {'bob@https://one': 'pw-one'}


def test_password_missing_in_keyring_removes_nothing_else(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'), make_server('two'))
    config.save_multiple_config('servers', 'server')
    del keyring.entries['bob@https://one']
    config = reload(tmp_path)
    assert config.servers['one'].password == ''
    config.save_multiple_config('servers', 'server')
    assert keyring.entries == {'bob@https://two': 'pw-two'}


@pytest.mark.parametrize('system', ['Windows', 'Linux', 'Darwin'])
def test_refusing_keyring_loses_no_password(keyring, tmp_path, monkeypatch, system):
    monkeypatch.setattr(config_module, 'OS', system)
    config = make_config(tmp_path, make_server('one'))
    config.save_multiple_config('servers', 'server')
    assert not config.__dict__.get('keyring_failed')
    keyring.broken = True
    config.servers['two'] = make_server('two')
    config.save_multiple_config('servers', 'server')
    assert config.keyring_failed and config.use_system_keyring
    assert 'pw-two' not in stored(tmp_path, 'two') != ''
    after = reload(tmp_path)
    assert [after.servers[name].password for name in ('one', 'two')] == ['pw-one', 'pw-two']


def test_refused_new_password_wins_over_the_old_one(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'))
    config.save_multiple_config('servers', 'server')
    keyring.broken = True
    config.servers['one'].password = 'rotated'
    config.save_multiple_config('servers', 'server')
    assert reload(tmp_path).servers['one'].password == 'rotated'


def test_internal_state_is_not_saved(keyring, tmp_path):
    config = make_config(tmp_path, make_server('one'))
    config.configfile, config.actions, config.debug_mode = str(tmp_path / 'nagstamon.conf'), {}, False
    config.save_config()
    text = (tmp_path / 'nagstamon.conf').read_text()
    assert 'keyring_accounts' not in text and 'keyring_failed' not in text and 'bob' not in text


@pytest.mark.skipif(os.name == 'nt', reason='Windows protects the user profile by inherited permissions')
def test_files_are_private(keyring, tmp_path):
    make_config(tmp_path, make_server('one')).save_multiple_config('servers', 'server')
    assert (tmp_path / 'servers' / 'server_one.conf').stat().st_mode & 0o077 == 0


def refuse_reading(monkeypatch, keyring):
    def refused(service, account):
        raise RuntimeError('locked')
    monkeypatch.setattr(keyring, 'get_password', refused)


def test_secret_which_could_not_be_read_is_not_removed(keyring, tmp_path, monkeypatch):
    keyring.entries['jira_token'] = 'fictitious'
    config = make_config(tmp_path)
    with monkeypatch.context() as patch:
        refuse_reading(patch, keyring)
        config.jira_token = config._load_secret('jira_token', '')
    assert config.jira_token == ''
    config._save_secret('jira_token')
    assert keyring.entries['jira_token'] == 'fictitious'
    # a new one replaces it, and from then on it can be removed
    config.jira_token = 'new'
    config._save_secret('jira_token')
    assert keyring.entries['jira_token'] == 'new'
    config.jira_token = ''
    config._save_secret('jira_token')
    assert 'jira_token' not in keyring.entries


def test_monitors_are_loaded_if_the_keyring_can_not_be_read(keyring, tmp_path, monkeypatch):
    make_config(tmp_path, make_server('one'), make_server('two')).save_multiple_config('servers', 'server')
    with monkeypatch.context() as patch:
        refuse_reading(patch, keyring)
        config = reload(tmp_path)
    assert [server.username for server in config.servers.values()] == ['bob', 'bob']
    config.save_multiple_config('servers', 'server')
    assert [server.password for server in reload(tmp_path).servers.values()] == ['pw-one', 'pw-two']
