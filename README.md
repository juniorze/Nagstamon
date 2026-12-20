# Nagstamon Fork

This [unofficial Nagstamon fork](https://github.com/juniorze/Nagstamon) is a desktop status monitor focused on Nagios and Zabbix, with Windows 11 as its primary platform. It shows monitoring problems in the system tray, a floating status bar, or a full-screen view.

The [original Nagstamon project](https://github.com/HenriWahl/Nagstamon) was created by Henri Wahl and contributors.

## Supported monitors

- Nagios
- Zabbix, including the `ZabbixProblemBased` connector
- Dynatrace Problems API v2 (experimental)
- Nagios XI REST API, read only (experimental)
- Client certificates (mutual TLS) per monitor
- Other programs on the same computer, which send their alerts as signed JSON

Existing profiles can be reused. Entries for connectors that are unavailable in this fork are skipped.

## Getting started

This fork has no installer yet: run it from source with Python, then add a monitor under **Settings → Servers**. See the [user guide](docs/fork-user-guide.md) for instructions on running from source and configuring each feature.

## Features in this fork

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

Nagstamon is released under the [GNU General Public License, version 2](LICENSE).
