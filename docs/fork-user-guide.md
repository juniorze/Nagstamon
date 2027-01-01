# Nagstamon fork user guide

The alert window identifies this build as **Nagstamon Fork**. Use **Fork on GitHub** in the application menu to open the fork repository. **About Nagstamon Fork** credits Henri Wahl and contributors and links to the fork, the official repository, and the official website. The version check reports releases of the official project.

## Run on Windows

This fork has no installer or packaged version yet. Run it from source with Python 3.14: open PowerShell in the repository root and run these commands.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\build\requirements\windows.txt -c .\build\requirements\windows-lock.txt
.\.venv\Scripts\python.exe .\nagstamon.py
```

The default profile folder is `%USERPROFILE%\.nagstamon`. If `nagstamon.config` exists in the working directory, Nagstamon uses it instead. To try the fork with a separate profile, pass a folder as the first argument:

```powershell
.\.venv\Scripts\python.exe .\nagstamon.py "$env:USERPROFILE\.nagstamon-fork"
```

On Windows, Nagstamon shows a warning if another instance is already using the same profile. Close that instance before reopening the profile, or choose another profile folder.

## Add a monitor

Open **Settings → Servers**, add a server, and select `Nagios`, `Zabbix`, `ZabbixProblemBased`, or `Dynatrace`. Fill in the monitor URL and authentication fields for that server. For Nagios, also fill in **Monitor CGI URL**.

For Zabbix 5.4 or newer, an API token can replace username and password. Choose **Authentication**, **Bearer** under **Show more options** and enter the token as **API token**. Create it in Zabbix under **Users**, **API tokens**. Its user needs read permission for the host groups to be shown; acknowledgements and downtimes also need write permission and the matching actions in the user role. Nagstamon tells whether a token is missing, not valid, expired or lacks a permission.

If one Zabbix trigger has several open problems, `Zabbix` shows one line for the newest problem nobody has acknowledged, and how many others are open. Actions only affect the displayed problem. `ZabbixProblemBased` shows every problem on its own line, without actions.

For the experimental Dynatrace connector, enter the environment URL as **Monitor URL** and an access token as **Password**. The token needs `problems.read` to list problems. Acknowledging a Dynatrace problem posts a comment and requires `problems.write`. Select bearer authentication for a bearer token. The other authentication choices send the token as `Api-Token`. Downtime and recheck are unavailable for this connector.

For the experimental `Nagios XI` connector, enter the address of Nagios XI (`https://xi.example.com/nagiosxi`) as **Monitor URL** and the API key of a user who may only read as **Password**. It only reads: actions come later.

### Client certificate (mutual TLS)

If a monitor wants a certificate of the client, give **Client certificate** and **Client key** under **Show more options**, both as PEM files; the key has to be without password. A missing, ended or wrong certificate is not sent, and the dialog tells why when you save. From 30 days before it ends, the dialog warns, so it can be renewed in time.

### If a monitor does not answer

The other monitors keep updating, and the last known alerts stay visible and marked as stale. Nagstamon asks a failing monitor less and less often, at most five minutes apart unless your update interval is longer, and returns to the normal interval after the first success. Use **Refresh** to ask at once. If a monitor is overloaded and asks to wait, Nagstamon waits for up to 15 minutes, even if you refresh.

If the message says that the monitor redirects to another server, check that the new address is correct and enter it in the monitor settings. Nagstamon does not follow such redirects by itself, because they could send your password elsewhere. Web login, ECP, and Kerberos are exceptions.

### Health of Nagstamon itself
In **Settings**, **Integrations**, **Health**:
- **Restart a collection without progress** is on by default. A monitor whose refresh has not finished for 5 minutes gets a new collection, without freezing the window, up to 3 times with growing patience. After that the monitor only shows a warning.
- **Write heartbeat.json** is off by default. Every 30 seconds, `heartbeat.json` in the config folder tells an external monitor whether Nagstamon is running and, for each monitor, its state, last attempt and last success. It contains no problems, addresses or error texts. When Nagstamon is closed, it says `"running": false`; a file that stops changing means Nagstamon or its window stopped.

If the answer to an acknowledgement or downtime gets lost, the result is *unknown* and the command is not sent again by agents, Telegram or automatic downtime. The next refresh checks the monitor and writes the outcome to `agent_actions.log`: `confirmed_later`, `not_applied` or `unverifiable`.

## Theme, downtime, and custom actions

- **Theme.** Open **Settings → Display → Appearance → Theme** and choose **NOC (dark)** or **Classic**. NOC is the default. Restart Nagstamon after saving to apply the theme throughout the app.
- **Fixed downtime.** Open the **Downtime** dialog for a problem, select **Fixed**, and enter the duration. You can also edit the end time instead: when the monitor's date format is recognized, the end time and the duration follow each other, and changing the start time moves the end time. Check the displayed end time before submitting. On Zabbix, downtime suppresses only the selected problem, starts at once and needs Zabbix 6.2 or newer.
- **Custom actions.** Add `$STATUS$` or `$DURATION$` to a custom action. Nagstamon replaces them with the selected item's current state and the time spent in that state when the action runs. An action of type URL sends the login of the monitor only to the host of the monitor, and never over HTTP if the monitor uses HTTPS. Other addresses are called without a login.
- **Alert text in commands.** In actions of the type *Command* and in notification actions, shell characters such as `&`, `|`, `%` or quotes in values that come from the monitor are replaced by `_`. Put `$SERVICE$` and `$STATUS-INFO$` into double quotes because they often contain spaces. Nagstamon asks before saving a command that contains `$PASSWORD$` or lacks these quotes.

Opening the alert window from the tray, a notification, or the taskbar keeps any open dialog in front. **Change acknowledgement defaults...** in the Acknowledge dialog and **Change downtime defaults...** in the Downtime dialog open Settings after closing the current dialog.

## Search alerts

Type into **Search** in the top bar, or press `Ctrl+F`. The search covers the alerts of all monitors: monitor name, host, service, status, status information, and comments while their column is shown. Every word has to be found; upper case and accents do not matter. Next to the field, a text such as `3 of 41, 38 hidden` always tells how many alerts the search hides. `Esc` or the clear button shows all alerts again.

The search only changes what the tables display. Counters, notifications, sounds and saved filters stay as they are.

## Hide alerts by duration or attempt

**Settings → Filters** has two filters which compare numbers, for example **Hide by duration** *less than 5 minutes* or **Hide by attempt** *less than 2*. Like the other filters, they apply to hosts and services in the tables, counters and notifications, and can be combined with the regular expressions.

- An alert without a known duration or attempt is always shown.
- The attempt filter works for Nagios only, because Zabbix and Dynatrace do not count attempts.
- *Less than 3* also hides the alerts of checks which Nagios tries only once or twice, as long as they last. To skip unconfirmed problems, use **Services in soft state** instead.

## Save filters as favorites

**Favorites**, next to the search, keeps combinations of filters and search text under a name. Choose **Save current filters...** to store what you see now, and a name to use it again. The button shows the name as long as the filters are exactly the saved ones. **Previous filters** returns to what was set before the last favorite.

Favorites change the same settings as **Settings → Filters**, so they also apply to counters and notifications. A favorite with an invalid setting is shown as ignored and changes nothing.

## Switch between workspaces

A workspace is a named arrangement of the window: shown monitors, filters, search, columns, sorting and the details panel. Your existing settings are the workspace **Default**. **New workspace...** starts with a copy of the current one, and every workspace remembers the changes you make while it is active.

Under **Monitors** you choose which monitors the window shows. A hidden monitor is still asked, counted and notified about; the top bar tells how many are hidden and how many of them have problems. Workspaces never contain credentials.

## See all details of an alert

**Details** in the top bar opens a panel beside the tables with the complete message, all known values and the available actions of the selected alert. While it is open, a left click only selects an alert; a right click opens the menu. The panel only shows what has been loaded already.

To see more of long messages in the table itself, raise **Lines per alert** under **Settings → Display → Appearance**.

The **Timeline** tells what happened to the alert: when it was first seen, changes of status and message, acknowledgements, downtimes and what was done in Nagstamon, with author and result as far as known. *Sent* means the monitor got the command; the next refresh shows whether it followed. Times "according to the monitor" come from the monitor, all others are the moment Nagstamon noticed it. If Nagstamon did not look for a while, the timeline says so. Linked tickets are part of it too: who linked or changed them here, and changes of state and assignee read from the ticket system while the alert exists.

## When a monitor does not accept an action

If a monitor refuses an acknowledgement, a downtime, a recheck or a submitted result, a bar above the tables tells which one and why, for example *not authorized*. It stays until you choose **Close**; the newest one is shown, and the tooltip has the others.

If it says that the monitor **did not confirm** the command, nobody knows whether it worked: look at the monitor before you try again. No bar means that the monitor accepted the command; the table shows the result after the next refresh.

## Search the history

Choose **Windows → History...** in the main menu, or **History** in the menu of an alert. Search by text, monitor and period; the lower part shows the timeline of the selected alert. *Recovered or not reported anymore* is meant literally: the monitor does not tell why an alert is gone. A monitor which does not answer never ends an alert in the history.

**Settings → History** has the options:

- **Keep a history of alerts:** on by default. Switching it off keeps what is stored.
- **Keep for** and **Maximum size:** 90 days and 200 MB by default. The oldest finished alerts go first.
- **Notify also if only the message of an alert has changed:** off by default. Without it, a changed message only gets a small circular arrow next to the first column for one hour. Messages which only differ in numbers do not count.
- **Save copy**, **Restore copy** and **Delete history**.

The history is the file `alert_history.sqlite3` in the configuration folder and never leaves your computer. Passwords and tokens found in messages are masked, but host names and messages are stored as they are, so treat copies accordingly. It does not work if the configuration folder is on a network drive.

### Where an alert comes from, and what it is not

When an alert begins, Nagstamon looks for a GMUD, a change of the catalog of systems or a deploy which was going on or ended up to two hours before. It writes *From GMUD: ...* or *From deploy: ...* into the history of the alert, where it stays even if the change is deleted later. Both only fit in time, so they are a hint and **no proof**.

- Changes and deploys need the system of the alert in **Windows → Systems...**. The GMUDs of the settings count for alerts which fit to their monitor and keywords.
- Search the history for the number of a GMUD to see every alert which began with it.

Choose **Ruled out...** in the menu of an alert, or on the page of DashManage, to tell which hypothesis is wrong and how you found out. It can not be changed afterwards, and passwords and tokens in it are masked.

When the alert comes back, the timeline of the details begins with **When it was there before**: the origin and the ruled out hypotheses of the earlier times. Only this computer knows them, and only while the history keeps the earlier alerts.

## Reports

Choose **Windows → Reports...** in the main menu, then the report, the monitor and the period.

- **Shift report:** what was open at the beginning, what came, was acknowledged and went, what is still open, and what was done.
- **Recurrence:** which alerts, hosts and services came again most often. Alerts which already existed when Nagstamon began to observe are not counted.
- **Response times:** mean and median time to acknowledge and to recover for every priority, and how many met the SLA. Times which are not known well enough are left out and counted as *Not measurable*.
- **Availability:** the part of the observed time in which a host or service was not `DOWN`, `UNREACHABLE`, `DISASTER`, `CRITICAL` or `HIGH`. Downtimes and `UNKNOWN` are not counted. Only hosts and services with an alert in the period are listed.

Nagstamon only knows what it has seen while it was running. Every report tells how much of the period was **observed**; do not use it as an official SLA. Click on a host to see the events of an alert.

**Export...** writes CSV, JSON or PDF. **Copy** puts the whole report on the clipboard: as a table where tables can be pasted (e-mail, documents) and as text separated by tabs elsewhere (spreadsheets, chats). Messages and comments are never part of a report, but host and service names are.

### Hand over a shift

Choose the **Shift report**, the period of your shift, and **Hand over...**. The window lists every alert which is open now with its responsible, the last action, its origin and what was ruled out. Tell who hands over and who takes over, double-click **Next step** and **Due** where there is something to tell, and choose **Save and export...**.

The handover is kept in `handovers.json` in the configuration folder. The next one begins with the steps agreed before, as long as the same problem is open. Other computers do not see it, so give the exported file to the next shift. Comments of actions are not part of it, but ruled out hypotheses are.

## Dashboard

Choose **Dashboard window** in DashManage under **More**. It is a window of its own which can stay open beside the others.

- **Now** counts the same alerts as the main window, after every refresh. Click on a priority or a status to list only these alerts, click again to list all, and click on an alert to see its events. *Not handled* are alerts which are neither acknowledged nor in a downtime. A `?` means that the monitor did not deliver any valid data yet.
- **History** summarizes the chosen period with the same numbers as the reports. It is updated every 5 minutes and with **Refresh**.
- **By weekday and hour** shows when new alerts were seen or acknowledged, in local time or UTC. `-` means that Nagstamon was not observing at that time, which is not the same as no alert; `*` means that it observed only a part of it.

## Priority and SLA

Both columns are off by default. Switch on **Priority** and **SLA** in **Settings → Columns**, and define them in **Settings → Priority and SLA**.

The priority comes from impact and urgency. The status itself never changes.

| Impact | `DISASTER`, `CRITICAL`, `HIGH`, `DOWN`, `UNREACHABLE` | `WARNING`, `AVERAGE`, `UNKNOWN` | `INFORMATION` |
|---|---|---|---|
| high | P1 | P2 | P3 |
| medium | P2 | P3 | P4 |
| low | P3 | P4 | P5 |

- **Rules** give the impact. Monitor, host and service are regular expressions, empty ones fit to everything. The first rule which fits counts; without one the impact is medium. A rule with a service never fits to a host alert.
- **Priority...** in the menu of an alert sets another priority by hand. It needs a reason, is marked with `*`, and ends when the alert is over.
- **Targets** are minutes to acknowledge and to resolve. There are none until you enter them. Every priority counts always or only in the service hours, which are local time.
- **Do not count downtimes** stops the clock during a downtime. It is off by default.

The column **SLA** shows the target with the least time left and is updated with every refresh. `⚠` means that a quarter of the time or less is left, `~` that the alert may be older than Nagstamon knows, and *(paused)* that the time does not count at the moment. The SLA needs the history. Neither of the columns causes notifications.

## Snooze an alert

Right-click one or more alerts and choose **Snooze...**, then a time of up to 7 days and a reason. The alerts disappear from tables, counters, sounds, notifications, Telegram and AI agents of this Nagstamon. The monitor is not told; use acknowledge or downtime for that.

An alert comes back

- when the time is over,
- as soon as its status gets worse or unknown,
- as a new alert if the problem returns after it has recovered.

The top bar always shows how many alerts are snoozed. Click it to see them with their reason and to choose **Show again**. Every start and end is written to `agent_actions.log` in the configuration folder.

## Pin an alert

**Pin** in the context menu keeps an alert on top of the table of its monitor, whatever the table is sorted by. A pinned alert which recovers disappears like any other, and is pinned again if it returns within 30 days.

## Tell who takes care of an alert

Switch on the column **Responsible** in **Settings → Columns**. Then right-click one or more alerts and choose **Responsible...**. Your own name is suggested; another name hands the alert over, an empty one releases it. Every change is written to `agent_actions.log` and to the history.

### Stage of the team and customers

Switch on the column **Stage** in **Settings → Columns**, then right-click alerts and choose **Stage...**: new, seen, working on it, waiting, validating or done. Who saw an alert first is kept. Going back to new needs a reason. The stage is only known in this Nagstamon: the monitor is never told, nothing is acknowledged, and *done* does not end the problem. When the problem is over, the stage is forgotten, so the next occurrence is new again.

Customers are kept in **Systems → Customers**. A system can belong to one customer, and a customer can take whole monitors. An alert whose customer is not clear belongs to none, and the reason is shown. The column **Customer** shows it, the search finds it, and the dashboard counts alerts by stage and customer. It also shows how many alerts nobody has taken yet (still *New*, neither acknowledged nor in downtime) for each priority, and for how long the oldest one has been waiting. With more than one monitor, each stage is split by monitor, for example *New 3 (zbx 2, nag 1)*. Incidents have a stage of their own too, shown and changed in the **Incidents** window; it sits beside the incident state and does not change the stages of its alerts.

### Relations from the monitors

With **Read parents and dependencies from the monitors** switched on in the settings, Nagstamon asks each monitor once an hour for the parents of its hosts (Nagios 4) or the dependencies of its triggers (Zabbix). Nothing is written to the monitor. **Relations...** in the **Incidents** window lists them with their source, age and any error. A relation does nothing until you **Accept** it; from then on, while the parent is down, notices of the child wait the same way as for a known cause. Relations in a circle are never used. Accepted relations between hosts of different systems also show in the map of **Systems...** as dotted lines.

### Maps from NagVis

**Windows → Maps...** in the menu imports a NagVis map: choose its `.cfg` file; the PNG or JPG background must be in the same folder. Hosts and services show their current state with a color and a sign (✖ down, ! problem, ✔ fine), refreshed every 10 seconds. A map placed on another map opens with a double click, and **Back** returns. Whatever is not understood is listed below the map instead of being dropped. SVG pictures are not imported. If a name in the map differs from the monitor, click the element and use **Link...** to tell which host or service it stands for.

### Tree of alerts

**Windows → Tree of alerts...** in the menu shows the current alerts by customer, environment, system, host and service, with the worst state and the number of alerts at each level. Alerts which are not in the catalog have their own branch, and a monitor whose data is not current shows as UNKNOWN. Only problems are in the tree: nothing is shown as fine because it has no alert. With **Read how much is fine from the monitors** switched on in the settings, the top of the window also tells how many hosts are up and services OK (Nagios 4), or how many triggers are OK (Zabbix), read at most every 15 minutes. **List what is fine...** asks one monitor, only when clicked, for the names of its hosts up and services OK (Nagios 4) or triggers OK (Zabbix); at most 5000 are shown, and the window says when the list is cut.

### Metrics of an alert

**Metrics...** in the menu of an alert asks Zabbix, only then and in the background, for the values of the items behind the trigger, for the last 1 to 72 hours. The window tells the monitor, the unit, the time zone and the gaps; only series of the same unit share a chart, and gaps stay empty. Nothing is stored. Nagios and Dynatrace say that they have no series which Nagstamon can read.

### DashManage

**Open DashManage** in the menu opens a page in your browser with everything the menu offers. Its alerts are the ones of the tables, so filters, snoozes and triage rules count here too, and it is kept up to date while its tab is visible. Click an alert to see its details and what can be done with it, or tick several ones. It tells when a monitor or Nagstamon itself does not answer.

- **Acknowledge**, **Downtime** and **Recheck** go to the monitor, for everybody. The page shows the alerts and asks first; every command is written to `agent_actions.log`. If the result is not known, look at the monitor before you repeat it. **Take over**, **Responsible** and **Stage** are only known in this Nagstamon.
- **History** and **Reports** search and count what was observed; reports can be copied or exported as CSV and JSON.
- **Incidents**, **Systems**, **On call**, **Runbooks**, **Triage rules**, **Tree of alerts**, **Maps**, **Automation runs** and **Sent notifications** show what is known. What can be entered in the windows can be entered here too, with **New...** and **Edit**: systems, customers, checklists, changes, people, schedules, escalations, runbooks, triage rules and the review of an incident. Importing and linking maps, files to import or export, tickets and running runbook steps are in the windows, **Open the window** leads there.
- **Systems** draws what each system needs; choose one to see only what is around it. **Maps** shows an imported map with the current states; choose an element to see its alerts, or an inner map to open it. Branches of the **Tree of alerts** can be closed. The **Dashboard** has a chart of new alerts and acknowledgements per day; hatched means that nobody observed. Drawings and chart have the same as a table.
- **Snoozed alerts** and **Relations** have their own pages. Snooze, pin and change the priority of alerts with the buttons of the alerts.
- **Settings** has every tab of the window. **Search all settings** finds an option without knowing its tab. Nothing is stored before **Save**, and nothing at all if one value can not be used. Each tab names the few options which are only in the window, because they start a program or need a file of this computer.
- **Monitors** and **Custom actions** can be added, copied, changed and deleted. Actions which start a program are only changed in the window.
- Passwords, keys and tokens can be replaced or removed, but the page never shows them. If you change an address, enter its password or token again.
- **More** has the rest: refresh, recheck all, control room, the windows of the dashboard and the shift panel, and exit.

This is how **Alerts** works:
- **List and details** are side by side. Click a column to sort, choose states, a monitor or a group, and which columns are shown under **View**, together with theme, density and fewer effects. The themes are **Dark**, **Light**, **Night shift** with less light and **High contrast**. Nagstamon keeps the look, the columns, the order and the group for the next time; **Back to the defaults** resets them. The search and the filters always start empty, so no alert is hidden by a choice of yesterday.
- **Changes come at once** instead of every 5 seconds. When that does not work, the page asks every 5 seconds again by itself. Up to 4 visible pages get changes at once.
- **Nothing moves while you use the list**, for up to 30 seconds. An alert which ended meanwhile is shown as *Over*. **Pause view** stops the list until you resume it and tells what is waiting.
- **New** and **Worse** mark what came or got worse while the page was open, until you select it.
- **Keyboard:** arrows, Page Up/Down, Home and End move, Space selects, Shift+Space selects a range, Ctrl+A selects all listed ones, Enter goes to the details and Ctrl+K searches alerts, pages and settings.

The menu itself is short now: the other windows are under **Windows** and the web pages of the monitors under **Monitors**. The dashboard and the shift panel windows are opened in DashManage under **More**.

The page works on this computer only and while Nagstamon is open. The link works once and for one minute, so its copy does not open the page in another browser; choose the menu entry again there or after a new start of Nagstamon.

### Shift panel

**Shift panel window** in DashManage under **More** shows the open alerts as a queue: the most important first, by priority, then not yet handled ones, then the least time left for the SLA. Alerts of the same incident are one group, which can be folded; choosing it means all of its alerts. It has the same alerts as the tables, so filters, snoozes and triage rules count here too, and it tells which monitors do not answer.

The buttons at the top count the alerts and filter them. Several stages add up; **Mine**, **Nobody**, **SLA at risk** (missed or less than 15 minutes left, needs targets) and **With ticket** narrow it down.

**Take** makes you responsible and moves new or seen alerts to *Working on it*; it asks first if somebody else is responsible. **Responsible...**, **Stage...**, **Tickets...** and **History...** open the known windows; a double click opens the history. Nothing here is sent to a monitor: acknowledge, downtime and recheck stay in the table.

### Control room

**Windows → Control room...** in the menu fills a screen (you choose which one when there are several) with a summary, the customers, the open critical incidents, the integrations and the last valid collection of every monitor. Nothing can be done from it; **Esc** closes it. A monitor without current data is always told, so the wall never looks fine with old data. Under **Integrations** in the settings you choose how long each view stays (or no turning at all) and whether a new critical alert stops it on the first view for 5 minutes.

### Triage rules

**Windows → Triage rules...** in the menu keeps one list of rules. Each rule has one effect: hide in the table, no notices (webhook, Telegram, reminders, escalation), no automatic ticket, or no automatic script. One effect never brings another, and the monitor is never told anything. Rules are read from top to bottom; the first one that fits decides, and an *allow* rule above makes an exception. Every rule needs a reason and may end at a given time. A new rule is off until **On** is ticked and works from the next collection on.

**Preview with the current alerts** shows what the rules would do without changing anything. The details panel tells which rule decided something for an alert, and the top bar and the dashboard show how many alerts are hidden by rules.

This is only known in this Nagstamon. Neither the monitor nor your colleagues see it. It ends when the alert is over.

## Tell which alerts belong to a system

Choose **Windows → Systems...** in the main menu and **New**. Under **Alerts**, every line has regular expressions for monitor, host and service; one line which fits is enough, empty fields fit to everything. So one system can have alerts of several monitors.

- An alert which fits to several systems belongs to none of them. **Check** lists these, and open alerts without a system.
- **Depends on** takes the names of other systems. Only those marked as **Verified** are used for more than information.
- **Contacts** are personal data, so keep them short. Expired ones are not shown. Contacts and owners are never exported.
- **Changes** are planned works with begin and end. They are shown in incidents and never cause a downtime.
- **Checklists** are for systems, for tags, or for every incident if both are empty.

**Import...** replaces everything in the window by a JSON file, and nothing is stored before **OK**. **Export...** shows how such a file looks.

The columns **System** and **Tags** are off by default, see **Settings → Columns**. Both are found by the search. The prefix tells where a tag comes from: `local:` is yours, `zabbix:` comes from Zabbix.

**Map** draws the systems. Arrows point to what a system needs; dashed ones are only suggested, and so are boxes of systems which are not in the catalog. Click a system to see only what is around it, double-click to edit it, and use the mouse wheel to zoom. The state is the one of its own alerts.

## Work with incidents

Switch on **Put alerts of the same system together** in **Settings → Notifications → Systems and incidents**. Alerts of one system which begin within 15 minutes after each other become one incident. Choose **Incidents...** in the main menu or in the menu of an alert. The tables of alerts do not change.

- **Alerts** tells why each one belongs to the incident. **Split** and **Merge** correct it, which stays so.
- **Context** shows contacts, who is on call, dependencies, new versions, processes, changes at the same time and similar incidents before. A change at the same time is no proof, and the state of a process is an estimate.
- **Checklist** keeps who did what, with evidence. An incident can not be closed while a required step is open. Checking a step executes nothing.
- **Review** has cause, impact, solution and actions. A cause which is not confirmed is exported as a hypothesis. Versions before are kept.
- **Message** drafts a text for customers, management or technicians. It can only be approved if nothing is missing and it has no host names, addresses or passwords. Approved messages are copied or sent by Telegram, and written to `agent_actions.log`.

An incident is resolved when all of its alerts are over. A monitor which can not be asked never resolves anything, and closing an incident does not tell the monitor.

Two more options are off by default:

- **Storm of alerts from:** so many new alerts of a system within 5 minutes are told in the top bar. Meanwhile messages of Telegram and the webhook are grouped, except P1.
- **Telegram and webhook wait if a system it depends on does not work:** for one hour at most, never for P1, and not if the alert gets worse. **Tell it anyway** in the incident ends it. The tables and the notifications on your desktop do not change.

Everything is only known in this Nagstamon.

## Use the keyboard

| Keys | Action |
|---|---|
| `Ctrl+F` | Search |
| `F5` | Refresh |
| `F6` | Go to the next monitor |
| `Ctrl+I` | Show or hide details |
| `Ctrl+O` | Open alert in monitor |
| `Ctrl+M` | Show comments |
| `Ctrl+K` | Acknowledge |
| `Ctrl+D` | Downtime |
| `Ctrl+R` | Recheck, after a confirmation |
| `Ctrl+S` | Snooze |
| `Ctrl+P` | Pin or unpin |

Alert actions work on the selected alerts of the table with the focus, or of the only table with a selection. Change the keys under **Settings → Shortcuts**; keys which are reserved or used twice are refused.

## Read comments of the monitor

Right-click an alert of Nagios or Zabbix and choose **Comments** to see who wrote what and when, newest first. **Copy** copies the list as plain text and **Open in monitor** opens the alert in the browser. Nagstamon only reads comments here; to write one, acknowledge the alert.

To see the latest comment in the table, check **Comment** under **Settings → Columns**. It is off by default because it needs additional requests at every refresh. The table is updated first and the comments follow.

- `-`: there is no comment.
- `(unavailable)`: the monitor did not answer the question for comments.
- `(not supported)`: the connector cannot read comments, such as Dynatrace.
- `(unknown)`: the monitor does not tell who wrote it. Zabbix hides the names of other users from ordinary users.

Dates are shown as the Nagios server writes them; for Zabbix they are in local time.

## Count recent alert occurrences

The **Occurrences** column shows how often Nagstamon observed the current alert in the last **5 hours** by default. Change the window under **Settings → Display → Appearance → Alert occurrence window** (1–720 hours).

To find alerts which come and go or change their status all the time, switch on **Settings → Display → Appearance → Mark unstable alerts**. Their status information then begins with `[UNSTABLE, 5 changes]`. By default this needs 4 changes within 60 minutes. It works for all monitors, hides nothing, and is independent of the flapping icon, which shows what the monitor itself reports. Counting starts again when Nagstamon is restarted.

Alerts are sorted by status, worst first, and by duration, newest first, within the same status. Change both levels under **Settings → Display** (**Default sort field** and **Then sort by**). Choose and arrange the visible columns under **Settings → Columns**. **Copy to clipboard → All information** and `Ctrl+C` always include hidden columns, except comments.

A continuous alert counts once. If a service leaves `WARNING` and later returns to `WARNING`, the new occurrence is counted separately. `CRITICAL` has its own count. The history stays in the local profile and survives restarts. Nagstamon counts alerts it observes during successful polls, starting when this feature is first run. Events that age out of the selected window disappear from the count, even while an alert remains open.

Select one or more alerts and press `Ctrl+C` or choose **Copy to clipboard → All information**. Each copied alert includes its displayed count on a line such as `Occurrences: 3`. A count of zero is included as well.

## Schedule automatic downtime for warnings

1. Open **Settings → Automation → Automatic downtime** and choose a Nagios monitor.
2. Enter one exact service name per line, as listed in Nagstamon. A name matches on any host on the selected monitor. Use names such as `Sample device count` without wildcard patterns.
3. Set the local start and end times. A window such as `22:00` to `06:00` crosses midnight.
4. Select **Schedule downtime for WARNING alerts** and save. The feature starts disabled in new profiles.

The first successful poll within the window checks matching warnings that are already open, including after the rule is saved or Nagstamon restarts. New warnings during the window are also checked. Fixed downtime runs from detection until the configured end time. A warning detected at `23:30` in a `22:00`–`06:00` window gets downtime until `06:00` the next day. Nagios may send its initial notification before the poll. Acknowledged warnings are eligible, and the acknowledgement is preserved. Services already in downtime are skipped. Continued warnings do not renew downtime. Nagstamon records the attempt before submitting it so restarting during the same window does not repeat a request whose outcome is unknown.

The nightly rule uses the default comment `Alertas comuns no turno noturno ou fins de semana, motivo: baixa movimentação.` The configured time window applies daily.

During downtime, Nagios suppresses normal notifications for the selected service even if it becomes `CRITICAL`. Nagstamon makes up for this while it is running: the critical alert is shown with the note `[CRITICAL during automatic downtime]`, even if services in maintenance are hidden, and it triggers the notifications and Telegram alerts you enabled for `CRITICAL`. The downtime itself is not changed. This does not apply while an active GMUD covers the service.

If a request fails before it reaches Nagios, Nagstamon tries again at the next polls, up to three times per window. A request that was sent is never repeated. Review command submissions and failures in `agent_actions.log` under `automatic_downtime`, and check the Nagios downtime list to confirm when a submitted command takes effect. [Nagios notification behavior](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/notifications.html)

## Schedule automatic downtime for a GMUD

1. Open **Settings → GMUD** and choose one of the three slots.
2. Select the Nagios monitor and enter the GMUD number exactly as it should appear in the downtime comment.
3. Enter one keyword or phrase per line. Any match in a service name qualifies, ignoring letter case. For example, `message queue` matches `Message queue backlog`.
4. Set **End date and time (local)**. An empty slot starts with the current local date and time when opened for editing. Select a future end time, enable the GMUD, and save.

Nagstamon checks both existing and new `WARNING` and `CRITICAL` alerts. Fixed downtime can begin after the rule is saved and ends at the specified date and time, including seconds. Expired or disabled GMUDs submit no new commands. An active GMUD takes priority over the nightly rule for the same alert. If several GMUDs match, Nagstamon uses the latest end time and the first slot in a tie. A service that already has downtime keeps its current schedule. Nagstamon records requests under `gmud_downtime` in `agent_actions.log`.

**Current alerts in scope** lists the open alerts that match the slot while you edit it. Services that have no problem right now are not listed, but are included if they match later. Nagstamon asks for confirmation if a GMUD lasts longer than seven days.

For either downtime rule, Nagios may acknowledge receipt before the downtime becomes active. Check the service's downtime status in Nagios. If the profile hides services in maintenance, an active downtime can also remove that service from the Nagstamon table and MCP results.

## Use runbooks

A runbook is a procedure for certain alerts. Choose **Windows → Runbooks...** in the main menu to write them, or **Runbook...** in the menu of an alert to use one for it. Opening, importing or choosing a runbook never executes anything.

- **Use** shows the steps. **Diagnose** collects the state, other alerts of the host, comments, the history and the system, as far as the runbook declares it. It only reads. With incidents switched on, the latest one is kept there.
- **Edit** has the alerts a runbook is offered for, its parameters, the actions it may use, and the steps: `manual`, `acknowledge`, `downtime`, `recheck`, `script` or `job`. `$PARAM-name$` in a comment or in the arguments of a script is replaced by the parameter.
- Another content is a new version. Somebody has to read and **Release** it before any of its steps can be approved. Imported runbooks have to be released too.

Runbooks are only read by default. Choose **Also execute single steps after approval** in **Settings → Automation** to change that. **Approve step...** then shows exactly what would be done. An approval is valid once, for 5 minutes, and is refused if the alert, the script or the runbook changed meanwhile. Everything is written to `agent_actions.log`.

**Approve from here on...** shows the selected step and all the next ones until a manual one. After one confirmation they are executed one after the other, and every step is checked again when its time has come. It stops if the alert is over, if something changed, or if a result is not known. **Stop** starts nothing else and asks Rundeck or AWX to cancel a job which runs; other steps already running are not ended. Closing Nagstamon does the same.

These columns of the steps tell how they behave then:

| Column | Meaning |
|---|---|
| Needs steps | Numbers of earlier steps, the one before if empty |
| After | `success`, or `failure` to run only if a needed step failed; that one has to `continue` on failure |
| Wait, seconds | How long to wait for the result, 600 if empty. Without a result everything stops |
| On failure | `stop`, `continue`, or `undo` what was done before |
| Undoes step | This step only runs to undo the given one |

A parameter can be a `text`, a `number`, or `yes/no`.

A `job` step starts a job of Rundeck (`rundeck:<id>`) or a job template of AWX (`awx:<id>`). It has to be in **Allowed jobs** under **Settings → Integrations**, with the address and a token. The job gets the parameters of the runbook and `monitor`, `host`, `service` and `status`. If the answer of Rundeck or AWX is lost, the job may run: it is shown as unknown and never started again.

## Tickets in Jira, GLPI or ServiceNow

Under **Settings → Integrations** set up one or more systems, each with **Check login**:

- **Jira:** the address of your Jira Cloud (`https://yours.atlassian.net`), the e-mail of the account, an API token of it, the key of the project and the type of issue.
- **GLPI (tickets):** the address of the API (`https://glpi/apirest.php`), the App-Token and the token of a user who may create tickets; entity, category and group are optional. These are not the tokens of the CMDB, which only reads.
- **ServiceNow:** the address of the instance, a user of the integration with rights only on incidents, its password and optionally the sys_id of the assignment group.

**Tickets...** in the menu of an alert shows the tickets linked to it, with their state, and offers, in the system you choose:

- **Create ticket...** with a title and a text already filled in, which you can change. Known password and token patterns are masked. It asks before anything is created and warns if the alert has a ticket already. If the answer gets lost, Nagstamon looks for the ticket before it would ever create it again.
- **Link** a ticket which exists already, by its key or number.
- **Add comment...** to a linked ticket. In GLPI it is private, in ServiceNow a work note.
- **Resolve...**, **Close...** and **Reopen...**, only for GLPI, and **New related ticket...**, always after you confirm it. A closed ticket is never opened again; if the problem is back, Nagstamon proposes a new ticket which names the old one.

Zendesk, Freshdesk, Freshservice, HubSpot, Zoho Desk, Movidesk and OTRS/Znuny/OTOBO can be set up there too. They are experimental: they read, link, create and comment, with internal comments, and were only tested against simulations.

Linked tickets stay known after the alert is over. Every 5 minutes their state is read again and shown in the details as **Tickets**; if reading fails, the last state stays and the kind of failure is shown. Nagstamon never closes an alert because of a ticket. If a ticket is resolved or closed while the alert is still a problem, the alert goes back to the stage **New**, with the reason.

### Automatic tickets

**Settings → Integrations → Automatic tickets** is off. Switched on, it first only simulates: **Show simulation** tells what it would have opened. It opens a ticket only for the states of the list which last at least the given minutes, and at most so many per hour. Never for acknowledged alerts, alerts in downtime, flapping ones, ones waiting for a known cause, ones with a ticket already, or ones which were there when the rules saw the monitor the first time; never while the monitor fails or its data is old. If a ticket cannot be opened, Nagstamon tries again while the alert lasts: after five minutes, then at longer intervals of up to four hours. Every try counts for the limit per hour.

With a list of priorities, like `P1,P2`, or of customers of the catalog, only these alerts get tickets. An alert of an incident which has a ticket already joins that ticket. An automatic ticket gets one comment each when its alert gets worse, when an automation or runbook for it ends, and when it is acknowledged or in downtime.

**Propose to resolve** shows *Ready to resolve* in **Tickets...** once the alert was OK long enough, counting only valid collections. Nagstamon never resolves by itself: somebody has to click and confirm.

## Post alerts into Microsoft Teams

In a channel of Teams, create a flow with **Workflows** that starts with *When a Teams webhook request is received* and posts into the channel. Copy its address into **Settings → Integrations → Microsoft Teams** and switch it on; **Send test card** tries it. The same changes as for the webhook are posted as cards, without acknowledgements and downtimes. The address contains its key, so it is kept like a password. Addresses of the old Office 365 connectors are refused, because Microsoft retired them.

## Post alerts into Slack or by e-mail

**Slack:** create a Slack app with the scope `chat:write`, install it, invite it into the channels and put its bot token (`xoxb-...`) and the ids of the channels (like `C012AB3CD`) into **Settings → Integrations → Slack**. Changes come as one message per group, which gets longer while the group lasts. **Send test message** tries it.

**E-mail:** under **Settings → Integrations → E-mail** choose the way:

- **SMTP with TLS:** server, port, STARTTLS or TLS from the start, user and password. Mail is never sent without TLS.
- **Microsoft Graph:** an app in Entra ID with the application permission *Mail.Send*, its tenant, id and client secret, and the mailbox which sends as **Sender**.

**Show names of operators from Microsoft Graph** puts the name instead of the login where Nagstamon writes who did something, like in tickets. It uses the same app, which then also needs the permission *User.Read.All*, and asks `login@domain`.

Only the **Recipients** of the list get mail, one per group of changes. **Send test e-mail** tries it. Passwords, tokens and secrets are kept in the keyring.

## Show the CMDB in the details

Under **Settings → Integrations → CMDB (GLPI)** give the address of the API of GLPI (`https://glpi/apirest.php`) and the API token of a user who may only read. Once an hour Nagstamon reads the computers, in the background, and the details of an alert show serial, state, location and the technical responsibles of the host with the same name. If GLPI can not be reached, what was read before stays, and after a day it is shown as **OLD DATA**.

## Close a problem in Dynatrace

**Close in Dynatrace...** in the menu of a Dynatrace alert ends the problem there for everybody. It asks for a message, which Dynatrace keeps as comment, and once more whether you are sure. The token needs the scope `problems.write`.

A `script` step names an automation rule, usually one with `trigger: manual`, which never runs by itself. The rules file needs `allowed_paths` for it.

## Run scripts when alerts change

**Settings → Automation → Edit automation rules...** opens a form for the rules. It only changes what you change and keeps your comments; the file before is kept with the ending `.bak`. **Preview** shows which open alerts would fit now. New rules only simulate until you switch that off. The file can be edited by hand too:

Copy the [example rules](../Nagstamon/resources/automation_rules.example.yaml) to the active profile folder as `automation_rules.yaml`. Nagstamon also accepts `automation_rules.yml` or `automation_rules.json`. The sample rules are disabled individually. Edit the script path and matching fields before enabling a rule.

Rules can match the server, host, service, status, or status text with regular expressions. For example, `^CRITICAL$` matches the exact `CRITICAL` status. The default trigger runs on a state transition. Set `cooldown_seconds` to limit repeat runs. Nagstamon reloads changed rules on the next poll and records script executions in `automation.log` in the active profile folder.

Scripts can receive alert fields as arguments or through `NAGSTAMON_*` environment variables. For example, `args: ['$HOST$', '$SERVICE$', '$STATUS$']` passes the host, service, and status to the script.

Two optional settings at the top level of the rules file limit what rules can do. `allowed_paths` is a list of folders scripts may be started from, and `minimal_environment: true` keeps other environment variables of your session away from scripts. A rule with an invalid value is not run. Misspelled fields are ignored. Both are reported in `automation.log`. When a script exceeds `timeout_seconds`, the programs it started are ended too.

To try a rule without running anything, set `dry_run: true` in the rule, or at the top level for all rules. Nagstamon then only writes the command it would run to `automation.log`, as event `simulation`. It does not tell whether the script would succeed. No rule can switch off `dry_run` of the top level.

Choose **Windows → Automation runs...** in the main menu to see every started script with its state, its steps, and its output. Known credentials are masked. Runs are kept for 90 days, at most 10,000. If Nagstamon was closed while a script was running, its state is *unknown*.

An exit code of 0 does not mean that the alert is over. These optional settings can be used in a rule, or at the top level for all rules:

| Setting | Effect |
|---|---|
| `verify_seconds: 600` | Waits up to 10 minutes for the monitor to report that the alert is over. Otherwise the run is shown as not recovered, or as unknown if the monitor did not answer. |
| `recheck_after: true` | Asks the monitor for a new check after the script. Needs `verify_seconds`. This changes the schedule in the monitor. |
| `breaker_failures: 3` | Pauses the rule for this alert after 3 failures in a row. Other alerts are not affected. |
| `breaker_seconds: 1800` | Length of the pause. One attempt follows; if it fails, the pause starts again. **End pause** in the window ends it earlier. |

At the top level only: `max_per_server` and `max_per_target` limit how many scripts run at the same time for one monitor or one alert, and `max_wait_seconds` cancels scripts which had to wait too long. The dashboard sums up the runs of the chosen period.

## Show Nagstamon without real monitors

```powershell
.\.venv\Scripts\python.exe .\nagstamon_demo.py
```

opens Nagstamon with two made-up monitors whose alerts change every few minutes, in a throwaway profile. **DEMONSTRATION** stays at the top of the window. Nothing leaves the computer: connections to other addresses, programs, scripts and the browser are refused, and your own profile and keyring are never read. Closing removes the profile. It is meant for training, screenshots and trying things out.

## Run without a window

Nagstamon can collect without a desktop, and Qt does not have to be installed for that:

```powershell
.\.venv\Scripts\python.exe .\nagstamon_headless.py "$env:USERPROFILE\.nagstamon-fork"
```

Set up the profile folder with the window first; without an argument it is `%USERPROFILE%\.nagstamon`. The window and this mode can not use the same folder at the same time. Automation, Telegram, the webhook, escalation, the local API and the files for other programs work as they are configured. **Ctrl+C** ends it.

Only changes of the state of a monitor are printed. Nobody can be asked for a password here, so a monitor which needs a new one is shown as `AUTH ERROR` until you change it with the window. Run it as the same user, otherwise the passwords in the system keyring are not found.

To run it from the start of the computer on, without anybody logged on, register it as a task of Windows (Windows asks for the password of your account and keeps it):

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\windows\headless-task.ps1 -ConfigDir "$env:USERPROFILE\.nagstamon-fork"
```

The task is started again up to 3 times if it ends unexpectedly and never runs twice. What it prints goes to `headless.log` in the config folder; `/v1/health` tells whether it collects. `-Remove` removes the task.

## Read the state from files

Other programs on the same computer can follow the alerts without using the network. Switch on **Settings**, **Integrations**, **Write status.json and events.jsonl in the config folder**. It is off by default. The files contain the names and messages of all alerts, including those hidden by your filters, so anybody who can read the folder can read them. Known password and token patterns are masked.

`status.json` is replaced after every collection:
- `schema`: version of the format, currently `1`. Stop if you do not know it.
- `written`, `running`: when it was written, and `false` after Nagstamon was closed or the option was switched off. If `written` stops changing, do not trust the rest.
- `cursor`: number of the last event the state includes.
- `monitors`: `name`, `type`, `state`, `error`, `last_success`, `last_attempt` and `alerts`. Only `OK` means that the last collection succeeded. With `STALE` or `AUTH ERROR` the alerts are those of the last success. `null` instead of a list means that nothing is known.
- Each alert has `id`, `host`, `service`, `status`, `text`, `acknowledged`, `downtime`, `hidden`, `first_seen`, and `native`, the event number in Zabbix.

`events.jsonl` gets one JSON object per line for every change: `opened`, `status`, `revision`, `replaced`, `acknowledged`, `unacknowledged`, `downtime`, `downtime_end`, `resolved`, `collection_failed` and `collection_ok`. `alert` is the `id` of the alert. At 10 MB it is renamed to `events.1.jsonl`; five files are kept.

Remember the highest `cursor` you have read and go on from there. A missing number means that events were lost. After a crash a change may be reported a second time with a new `cursor`, and an alert may then get a new `id`.

## Send changes to another program

Nagstamon can send every change of an alert as an HTTP POST, for example to n8n, Power Automate or a ticket system. Switch it on in **Settings → Integrations → Webhook**. The address has to begin with `https://`; `http://` is only possible for this computer. **Send test event** tries what is entered.

Only alerts which are shown and have one of the states chosen in **Settings → Notifications** are told. From then on you get everything about them until they are over, also if they get hidden meanwhile. Alerts which are there when the webhook is switched on are not told as new. The message leaves your computer with the names of hosts and services and the text of the alert; known password and token patterns are masked.

```json
{"schema": 1, "id": "…", "events": [
  {"schema": 1, "id": "…", "time": "2026-12-16T12:00:00.000+00:00", "event": "opened", "monitor": "Production",
   "alert": "…", "host": "srv-db01", "service": "Disk", "status": "CRITICAL", "previous": "", "priority": "P2",
   "text": "97 % used", "site": "", "native": "", "not_before": "2026-12-16T11:59:00.000+00:00"}]}
```

- `event` is `opened`, `status`, `replaced`, `acknowledged`, `unacknowledged`, `downtime`, `downtime_end`, `resolved`, `reminder` or `test`. `alert` stays the same as long as the alert exists.
- Answer with any `2xx` within 10 seconds. `408`, `425`, `429` and `5xx` are tried again, other answers are not. Redirects are not followed, and the content of the answer is ignored.
- An event may arrive twice if your answer got lost. Its `id` stays the same, so remember the ones you have seen.
- With a secret, `X-Nagstamon-Signature` is `sha256=` and the HMAC-SHA256 of the value of `X-Nagstamon-Timestamp`, a dot, and the body. Refuse messages with a wrong signature or a timestamp which is too old.

Address and secret are stored like passwords.

## Receive alerts from another program

Programs on the same computer, such as a backup script, can send their alerts to Nagstamon:

1. Add a monitor of the type **External** and enter a secret of at least 16 characters. Every source needs its own monitor with its own secret. The monitor URL is only opened in the browser.
2. Switch on **Settings → Integrations → Receive signed messages**. It is off by default and can only be reached from this computer.
3. Send `POST http://127.0.0.1:8642/v1/alerts` with `Content-Type: application/json`:

```json
{"schema": 1, "id": "2026-12-17-0001", "source": "Backup", "next_within": 3600, "alerts": [
  {"id": "job-7", "host": "srv-db01", "service": "Backup", "status": "CRITICAL", "message": "Disk full",
   "time": "2026-12-17T08:00:00+00:00"}]}
```

- `source` is the name of the monitor. `id` of the message has to be new every time; use the same one only to repeat the same message. `id` of an alert stays the same as long as the alert exists.
- `status` of a service is `OK`, `INFORMATION`, `UNKNOWN`, `WARNING`, `AVERAGE`, `HIGH`, `CRITICAL` or `DISASTER`. Without `service` it is an alert of the host: `UP`, `UNKNOWN`, `UNREACHABLE` or `DOWN`. `OK` and `UP` end the alert.
- Optional: `message`, `time`, `started`, `acknowledged`, `tags` and `url`. Something older than what is already known changes nothing.
- `"full": true` tells that these are all alerts, so the others are over. Use it when your program starts, because nothing is received while Nagstamon is closed.
- `next_within` promises the next message within so many seconds, even without alerts. If it does not come, the monitor is shown as failed and its alerts stay. Without it, silence is not noticed.

Sign it like the webhook: `X-Nagstamon-Timestamp` has the current Unix time, and `X-Nagstamon-Signature` is `sha256=` and the HMAC-SHA256 of this time, a dot, and the body. In Python:

```python
import hashlib, hmac, json, time, urllib.request

body = json.dumps(message).encode()
now = str(int(time.time()))
signature = hmac.new(secret.encode(), now.encode() + b'.' + body, hashlib.sha256).hexdigest()
urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8642/v1/alerts', body, {
    'Content-Type': 'application/json', 'X-Nagstamon-Timestamp': now, 'X-Nagstamon-Signature': f'sha256={signature}'}))
```

`200` means that it is stored. `400` tells what is wrong with the message. Try again after `429` and `500`. Automation rules also apply to these alerts; nothing sent this way acknowledges or closes anything in other monitors.

To have another monitor asked earlier, send `{"schema": 1, "monitor": "Production"}` to `/v1/refresh`, signed with the **Secret for events** of the settings. Many events cause one collection every 15 seconds at most, and the regular collections go on. `live` in the header of the monitor tells that an event came within the last 5 minutes.

To tell about a new version of a service, send this to `/v1/deploys`, signed with the same **Secret for events**:

```json
{"schema": 1, "id": "build-512", "source": "CI", "service": "Shop", "version": "2.4.1", "environment": "production"}
```

`service` is the name, id or alias of a system in **Systems...** with the same environment; **Check** lists those which are not known. `time` and `url` are optional. Without `environment` it is `production`. New versions are shown in the timeline of an alert and in the context of incidents which began up to 2 hours later. That is no proof of a cause.

## Control the messages of Telegram and the webhook

A message which can not be sent is tried again, later and later, up to 8 times. It is also sent after a restart of Nagstamon. **Settings → Notifications → Telegram and webhook** has the options, which are off except for the time limit:

- **Try to send for:** older messages are dropped, 60 minutes by default.
- **Group messages for:** after a message was sent, others within this time are added to it (Telegram) or sent together at its end (webhook). `CRITICAL`, `DOWN`, `HIGH` and worse are always sent at once. Telegram makes no sound when a message is extended.
- **Remind:** repeats an alert which is neither acknowledged nor in downtime, for every priority with its own interval and limit. Snoozed and filtered alerts are not repeated. The notifications on your desktop do not change.

**Windows → Sent notifications...** in the main menu lists what was sent in the last 7 days, what is waiting, and what failed and why. **Send again** repeats failed ones.

## Connect Telegram

1. Open **Settings → Integrations** and select **Enable Telegram bot**.
2. Enter the bot token from `@BotFather` and the permitted numeric chat IDs under **Allowed chats**, separated by commas. Open the chat with the bot before sending a test message.
   To let only some people in these chats send commands, add their numeric user IDs under **Users for commands**. If it is empty, everybody in the allowed chats can.
3. Choose **Send alerts** to forward new problems that match the configured notification states, **Accept commands** for interactive use, or both. Alerts skip problems that are already acknowledged or in scheduled downtime.
4. Select **Send test message** to check delivery, then save your settings.

| Command | What it does |
| --- | --- |
| `/status` | Summarizes each enabled monitor. |
| `/problems` or `/problemas` | Shows a numbered list of current problems. |
| `/ack 2 Investigating` | Requests acknowledgement for item 2 from the last list in that chat. |
| `/recheck 2` | Requests a new check for item 2. |
| `/downtime 2 30 Maintenance` | Requests 30 minutes of downtime for item 2. |

Refresh the list before using a problem number. State-changing commands ask for confirmation in the chat within five minutes, and only the person who sent the command can confirm it. The results of confirmed actions are recorded in `agent_actions.log` with the chat and user ID. The bot token is stored in the system keyring when available and enabled, with an obfuscated profile value as a fallback. Nagstamon shows a warning when it has to use that fallback. Keep the profile folder private.

After a confirmed command, the bot answers `Done` if the monitor accepted it, `Error` if it was refused or is not supported by that type of monitor, or `Unknown result` if the monitor did not answer clearly. In that case, check the monitor before sending the command again.

## Plan who is on call

Choose **Windows → On call...** in the main menu. Everything is only known in this Nagstamon.

1. Add **People**. Their Telegram chat is a number, and they have to write to your bot first. Absences are added below.
2. Add **Schedules** with the people in the order of their turns, when the first turn begins and how many days each one has. Optional are a time zone, a reserve, hours such as `mon-fri` from `08:00` to `18:00`, and stand-ins. The day `holiday` means the calendar of **Settings → Priority and SLA**.
3. Look at **Calendar**. It shows 14 days in the time of this computer. Days on which nobody is on call for some time are bold.

Names in **Systems** show who is on call in the incidents of these systems.

### Tell somebody if nobody cares

**Escalation** tells the next level if an alert is neither acknowledged nor in a downtime, and nobody is responsible for it. A policy has priorities, systems, and levels such as *after 10 minutes tell N1*, *after 30 minutes tell N2*.

It is off by default. Begin with **Only simulate** and compare **Told** with what you expect. **Tell by Telegram** needs the bot, see [Connect Telegram](#connect-telegram).

- Who can not be reached is skipped, and the next level is told at once. If that was the last one, the usual chats are told.
- Time in which Nagstamon is closed does not count. Several Nagstamons with the same schedule tell it several times.
- **Export...** leaves out chats and absences, and **Import...** never switches the escalation on.

## Ask the local API

Programs on the same computer can ask the running Nagstamon, with or without a window. **Settings → Integrations → Enable local API for AI agents** switches it on. Address and token are in `agent_api_read.json` of the profile folder. Read the file again after every start, because both change.

```python
import json, pathlib, urllib.request

info = json.loads((pathlib.Path.home() / '.nagstamon' / 'agent_api_read.json').read_text())
request = urllib.request.Request(info['url'] + '/v1/problems?min_severity=CRITICAL&limit=100',
                                 headers={'Authorization': 'Bearer ' + info['token']})
print(json.load(urllib.request.urlopen(request)))
```

- `/v1` tells version, limits and what is going to vanish, `/v1/health` if all monitors are collected, `/v1/status` everything, and `/v1/problems` has filters and pages. `/v1/events` sends what changes as Server-Sent Events: first a `snapshot`, then numbered `problem.new`, `problem.changed`, `problem.gone` and `source.changed`. Send the number of the last event as `Last-Event-ID` when you come back: you get what you missed, or a new `snapshot` when it is gone. At most 8 streams at once; a stream which is not read in time is closed. For dashboards like Grafana, `/v1/grafana` gives one row per monitor with its state, whether the data is current, its age in seconds, the error and the number of problems. Under **Integrations** you can fix the port and create a **token for dashboards**, kept in the keyring, which can only read that table. [nagstamon-dashboard.json](grafana/nagstamon-dashboard.json) is an example for the Infinity data source; put the token into the data source as `Authorization: Bearer <token>`, never into the dashboard. The complete contract is in [openapi.json](openapi.json) and at `/v1/openapi.json`.
- Nothing is asked from the monitors for it. A list is only up to date for monitors with the state `OK`, so always look at `uncertain_servers`.
- With `limit`, ask again with `cursor` set to `next_cursor` until it is `null`. Problems which change their status meanwhile may be missed or come twice.
- Errors have a `code` for programs and an `error` for humans. After `429` wait a minute.
- This token can only read. Acting needs the one in `agent_api.json`, **Read and actions**, and a new `X-Request-Id` for every action.
- New fields may be added to `/v1` at any time, so ignore those you do not know. Nothing is removed there.

## Connect an MCP client

1. Keep Nagstamon open. Under **Settings → Integrations**, select **Enable local API for AI agents**. Under **Agents may**, choose **Read only** or **Read and actions**, then save. The choice applies to all agents immediately.
2. Choose **Claude Code**, **Codex**, **Antigravity**, or **Other** under **Connect agent** and select **Copy**. Apply the generated command or configuration in the client.
3. Ask the client to list current critical problems to check the connection.

The generated configuration uses `nagstamon.exe --mcp` for a packaged build or runs `nagstamon_mcp.py` with Python for a source checkout. For manual setup, configure the command as a `stdio` server. Add `--config-dir PATH` to the arguments if the Nagstamon window uses a different profile folder.

The MCP tools include `get_status` and `list_problems` for reading status, plus `acknowledge`, `schedule_downtime`, and `recheck` for current problems. Available actions depend on the monitor. While a monitor cannot be reached, its last known problems are reported as outdated and actions are refused. The local API listens on `127.0.0.1`, uses the token in `agent_api.json`, and records action results in `agent_actions.log`. Keep `agent_api.json` private and configure the client to ask for confirmation before using tools that change monitor state.

After updating Nagstamon, restart the MCP client. A client that is still running from before the update can read alerts but not send actions.

If the client lists its tools but cannot fetch alerts, confirm that Nagstamon is running with the same profile as the MCP client and that the local API is enabled. An `agent_api.json` file can remain after Nagstamon closes. Generate the client configuration again from **Settings → Integrations** if the profile path has changed.
