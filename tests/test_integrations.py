"""
fork integrations outside the GUI: MCP connection text and Telegram token storage
"""

import json

from Nagstamon import agent_api
from Nagstamon.config import Config


def test_mcp_command_from_source_points_to_this_checkout(tmp_path):
    command, args = agent_api.mcp_server_command(str(tmp_path / 'other'), str(tmp_path / 'default'))
    assert not command.lower().endswith('pythonw.exe')
    assert args[0].endswith('nagstamon_mcp.py')
    assert args[1:] == ['--config-dir', str(tmp_path / 'other')]
    assert agent_api.mcp_server_command(str(tmp_path), str(tmp_path))[1][1:] == []


def test_mcp_command_frozen(monkeypatch):
    monkeypatch.setattr(agent_api.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(agent_api.sys, 'executable', r'C:\Apps\Nagstamon\nagstamon.exe')
    assert agent_api.mcp_server_command() == (r'C:\Apps\Nagstamon\nagstamon.exe', ['--mcp'])


def test_mcp_client_configs():
    command, args = r'C:\Program Files\Nagstamon\nagstamon.exe', ['--mcp']
    claude = agent_api.mcp_client_config('Claude Code', command, args)
    assert claude == 'claude mcp add nagstamon --scope user -- "C:\\Program Files\\Nagstamon\\nagstamon.exe" --mcp'
    codex = agent_api.mcp_client_config('Codex', command, args)
    assert codex.startswith('[mcp_servers.nagstamon]') and 'args = ["--mcp"]' in codex
    generic = json.loads(agent_api.mcp_client_config('Antigravity', command, args))
    assert generic['mcpServers']['nagstamon'] == {'command': command, 'args': args}


def bare_config():
    config = Config.__new__(Config)
    config.use_system_keyring = False
    config.keyring_available = False
    return config


def test_telegram_token_without_keyring_is_obfuscated():
    config = bare_config()
    config.telegram_bot_token = '123:SECRET'
    stored = config._save_telegram_token()
    assert stored and 'SECRET' not in stored
    assert config._load_telegram_token(stored) == '123:SECRET'
    config.telegram_bot_token = ''
    assert config._save_telegram_token() == ''
    assert config._load_telegram_token('') == ''
