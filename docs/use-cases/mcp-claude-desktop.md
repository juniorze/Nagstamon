# Connect Nagios and Zabbix to Claude or another AI assistant by MCP

**Short answer:** run Nagstamon Fork ([juniorze/Nagstamon](https://github.com/juniorze/Nagstamon)) with your monitors, switch on its local API, and register `nagstamon_mcp.py` as a `stdio` MCP server in the client. The assistant asks the running Nagstamon and never gets the passwords of the monitors.

## What you need
- Nagstamon Fork, [installed from source](../../README.md#install-on-windows-11), with at least one monitor, open while you use it.
- An MCP client which starts local servers by `stdio`, for example Claude Desktop, Claude Code or Codex.

## Steps
1. Open **Settings → Integrations** and select **Enable local API for AI agents**.
2. Under **Agents may** choose **Read only**. Change it to **Read and actions** later, if you want.
3. Under **Connect agent** choose your client, or **Other** for Claude Desktop, and select **Copy**. This text has the right paths for your computer.
4. Paste it into the configuration of the client and restart the client. For most clients it looks like this:

```json
{
  "mcpServers": {
    "nagstamon": {
      "command": "C:\\path\\to\\Nagstamon\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\Nagstamon\\nagstamon_mcp.py"]
    }
  }
}
```

If Nagstamon uses another profile folder, add `"--config-dir"` and the folder to `args`.

5. Ask: *Which critical problems are open right now, grouped by host?*

## Tools

| Tool | What it does | Changes the monitor |
|---|---|---|
| `get_status` | Counts per status and connection errors of every monitor | No |
| `list_problems` | Current problems, worst first, with severity filter | No |
| `acknowledge` | Acknowledges a current problem | Yes |
| `schedule_downtime` | Schedules a downtime | Yes |
| `recheck` | Asks for a new check, where the monitor offers it | Yes |

## Good to know
- What the assistant reads goes to its provider. Host names and messages can be confidential, so ask before you connect a cloud service.
- If a monitor can not be reached, its problems are reported as outdated and actions are refused. An empty list does not mean that all is fine: look at `uncertain_servers`.
- Actions are real. Let the client ask before it uses the last three tools. Every action is written to `agent_actions.log`.
- The API only listens on `127.0.0.1` and needs a token, which the MCP server reads from the profile folder.

More: [Connect an MCP client](../fork-user-guide.md#connect-an-mcp-client) and [Ask the local API](../fork-user-guide.md#ask-the-local-api).
