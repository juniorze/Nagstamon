# Nagstamon Fork by juniorze: Nagios and Zabbix alerts for NOC teams on Windows 11

[![fork-ci](https://github.com/juniorze/Nagstamon/actions/workflows/fork-ci.yml/badge.svg?branch=feature%2Fnagios-zabbix-automation)](https://github.com/juniorze/Nagstamon/actions/workflows/fork-ci.yml)
![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB)
![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)
[![License: GPL v2](https://img.shields.io/badge/License-GPL_v2-blue)](LICENSE)
[![MCP server included](https://img.shields.io/badge/MCP-server_included-4B8BBE)](docs/use-cases/mcp-claude-desktop.md)

**English** | [Português (Brasil)](README.pt-BR.md)

**Nagstamon Fork (juniorze/Nagstamon) is a free desktop status monitor for Windows 11 which brings the alerts of Nagios and Zabbix into one window, with shift reports, approved runbooks and a local Model Context Protocol (MCP) server for AI assistants.**

In numbers: 5 monitor connectors (3 for Nagios and Zabbix, 2 experimental ones for Dynatrace and Nagios XI), priorities P1 to P5, 10 ticket systems (3 supported, 7 experimental), 5 MCP tools and a local web page with 20 sections. History, reports and the web page stay on your computer.

This is an unofficial fork. The [original Nagstamon](https://github.com/HenriWahl/Nagstamon) was created by Henri Wahl and contributors, who do not endorse or support this one.

## Problem and solution

| Problem of a NOC or on-call team | What this fork does |
|---|---|
| Alerts are spread over several Nagios and Zabbix servers | Shows them in one list with search, favorites and workspaces |
| Nobody knows what happened during the last shift | Keeps a local history and makes a shift report as CSV, JSON or PDF |
| Everything looks equally urgent | Gives every alert a priority P1 to P5 and an SLA time by your own rules |
| Planned changes flood the screen | Schedules Nagios downtime for a change (GMUD) by keywords in the service name |
| Everybody handles the same alert in another way | Offers versioned runbooks whose steps have to be approved |
| An AI assistant can not see the monitoring | Answers it through a local MCP server, read only if you want |

## Original Nagstamon or this fork?

| | [Original Nagstamon](https://github.com/HenriWahl/Nagstamon) | This fork (juniorze) |
|---|---|---|
| Monitoring systems | More than 20, among them Icinga, Checkmk, Centreon, Prometheus | Nagios, Zabbix; experimental: Dynatrace, Nagios XI (read only) |
| Platforms | Windows, Linux, macOS | Windows 11 |
| Installer | Yes | Not yet, runs from source |
| MCP server for AI assistants | No | Yes, 5 tools |
| Alert history and shift reports (CSV, JSON, PDF) | No | Yes |
| Priorities P1 to P5 and SLA | No | Yes |
| Runbooks with approval | No | Yes |
| Automatic downtime by time or change (GMUD) | No | Yes, for Nagios |
| Dark NOC theme | No | Yes, Classic can be chosen |
| Telegram, Microsoft Teams, Slack, e-mail | No | Yes, optional |
| Tickets in Jira, GLPI, ServiceNow | No | Yes, optional |
| Local web page | No | Yes, DashManage |

Compared with the source of the original at commit [`c4580e92`](https://github.com/HenriWahl/Nagstamon/commit/c4580e92) (2026-11-22). Choose the original if you need another monitoring system, Linux, macOS or an installer.

## Install on Windows 11

You need Git and Python 3.14. In PowerShell:

```powershell
git clone https://github.com/juniorze/Nagstamon.git
cd Nagstamon
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\build\requirements\windows.txt -c .\build\requirements\windows-lock.txt
.\.venv\Scripts\python.exe .\nagstamon.py
```

Then add a monitor under **Settings → Servers**. Existing Nagstamon profiles can be reused; connectors which are not part of this fork are skipped.

To look at it without any monitor, start the demonstration with made-up alerts: `.\.venv\Scripts\python.exe .\nagstamon_demo.py`

## Use cases

- [Connect Nagios and Zabbix to Claude or another AI assistant by MCP](docs/use-cases/mcp-claude-desktop.md)
- [Schedule Nagios downtime automatically at night or for a change (GMUD)](docs/use-cases/nagios-auto-downtime-gmud.md)
- [Make a shift handover report from Nagios and Zabbix alerts](docs/use-cases/shift-handover-report.md)

The [user guide](docs/fork-user-guide.md) explains every feature.

## Frequently asked questions

### How do I connect Nagios or Zabbix to Claude or another LLM by MCP?
Add the monitors to this fork, keep it open and copy the configuration for your client from **Settings → Integrations → Connect agent**. The assistant then asks the running Nagstamon and never gets the passwords of your monitors. See the [step by step guide](docs/use-cases/mcp-claude-desktop.md).

### Can I export shift handover reports from Nagstamon?
Yes, with this fork. **Windows → Reports... → Shift report** exports CSV, JSON or PDF, and **Hand over...** adds who takes over and the next steps. It only knows what it saw while it was running, and tells how much of the period that was.

### Does this Nagstamon fork work on Windows 11 with existing profiles?
Yes. It reads the same folder, `%USERPROFILE%\.nagstamon`. Work on a copy first if you want to keep the original Nagstamon beside it: the [user guide](docs/fork-user-guide.md#run-on-windows) shows how to choose another folder.

### Which versions of Nagios and Zabbix were tested?
Nagios 4.5.11 and 4.5.15, and Zabbix 7.0 and 7.4, in a local lab. Downtime for a single Zabbix problem needs Zabbix 6.2 or newer.

### Can an AI assistant acknowledge alerts or schedule downtime?
Only if you allow it. Under **Agents may** choose **Read only** or **Read and actions**. Every action is written to `agent_actions.log`.

### Does it send my alerts to the internet?
Not by itself. History, reports, the web page and the API stay on your computer. Data leaves it only through what you set up, such as Telegram, Teams, tickets, a webhook or a cloud AI assistant which you connect.

### Is it free?
Yes, under the [GNU General Public License, version 2](LICENSE).

## Supported monitors

- Nagios
- Zabbix, including the `ZabbixProblemBased` connector
- Dynatrace Problems API v2 (experimental)
- Nagios XI REST API, read only (experimental)
- Client certificates (mutual TLS) per monitor
- Other programs on the same computer, which send their alerts as signed JSON

Existing profiles can be reused. Entries for connectors that are unavailable in this fork are skipped.

## All features

- A dark NOC theme that highlights critical problems, with a Classic theme option.
- A rolling count of alert occurrences with a configurable time window. The count is included when copying alert details.
- A local history of alerts with a timeline in the details, a search, and a mark for changed messages. It stays on your computer and can be switched off.
- Reports out of this history: shift summary, recurrence, response times and availability, exported as CSV, JSON or PDF, or copied as a table and as text.
- A dashboard beside the other windows: active alerts by priority, status and monitor, and when alerts came by weekday and hour.
- Optional columns for a priority P1 to P5 by your own rules and for the time left to acknowledge and resolve.
- Fixed downtime that follows the selected duration when Nagstamon recognizes the monitor's date format.
- Automatic Nagios service downtime for selected WARNING alerts during a configurable time window.
- Up to three GMUDs with keyword-based downtime for WARNING and CRITICAL service alerts.
- `$STATUS$` and `$DURATION$` variables for custom actions.
- Local script automation driven by alert states and transitions, with a simulation mode.
- A form for the automation rules, which keeps the comments of the file.
- Runbooks with versions, a diagnosis which only reads, and steps which have to be approved. Several can be executed one after the other, with a safe stop.
- Optional `status.json` and `events.jsonl` files for other programs on the same computer.
- Optional webhook with every change of an alert as signed JSON. Messages which could not be delivered are tried again, also after a restart.
- Optional reminders of alerts nobody acknowledged, and grouping of bursts.
- Responsible for an alert and shift handover with next steps, kept on this computer.
- The GMUD or deploy which was going on when an alert began, and the hypotheses already ruled out, kept in its history and shown when it comes back.
- Optional catalog of systems with owners, contacts, dependencies, tags and changes, and incidents which put alerts of several monitors together.
- Checklists, reviews and approved messages for incidents, kept on this computer.
- A map of systems and what they depend on, and new versions of services in the timeline.
- Customers, a stage for every alert and incident, and global triage rules which hide, silence or keep scripts and tickets away.
- Host relations read from the monitors, accepted by hand before they hold alerts back, and possible causes of an incident.
- Maps imported from NagVis, with their elements linked to hosts and services.
- A tree of the alerts by customer, environment, system and host, with how much is fine as the monitors tell it.
- Metric series of a Zabbix alert, asked only when wanted.
- A full-screen control room for a wall, which only reads.
- A demonstration with made-up monitors, which never leaves the computer.
- Issues in Jira from the menu of an alert, and cards in Microsoft Teams.
- Asset data of GLPI in the details, jobs of Rundeck and AWX in runbooks, and closing problems in Dynatrace.
- Tickets in Jira, GLPI, ServiceNow and, experimental, Zendesk, Freshdesk, Freshservice, HubSpot, Zoho Desk, Movidesk and OTRS, always confirmed, with their state in the details; automatic tickets by rules, off and simulated first; alerts into Slack and by e-mail (SMTP or Microsoft Graph).
- A table for Grafana and other dashboards, and a task of Windows to run without anybody logged on.
- On-call schedules with a calendar, and optional escalation by Telegram with a simulation mode.
- Telegram notifications and commands, including confirmation for actions that change monitor state.
- A mode without a window, and a documented local API with a token which can only read, also as a stream of numbered events.
- A local MCP integration for querying problems and requesting acknowledgements, downtime, and rechecks.

## State of the project

Used from source with a real Nagios. The integrations were tested against simulations, not yet with every real system. The CI runs the test suite on Windows for every push. Please report security problems as [SECURITY.md](SECURITY.md) tells.

## License and credits

Nagstamon is released under the [GNU General Public License, version 2](LICENSE). Original project: [HenriWahl/Nagstamon](https://github.com/HenriWahl/Nagstamon), by Henri Wahl and contributors. Fork: José Wilson ([juniorze](https://github.com/juniorze)).
