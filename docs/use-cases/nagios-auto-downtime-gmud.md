# Schedule Nagios downtime automatically at night or for a change (GMUD)

**Short answer:** in Nagstamon Fork ([juniorze/Nagstamon](https://github.com/juniorze/Nagstamon)), **Settings → GMUD** schedules a fixed downtime for every `WARNING` or `CRITICAL` service whose name has your keywords, until the end of the change. **Settings → Automation** does it for known `WARNING` alerts during a daily time window. Both work with Nagios and are off until you switch them on.

*GMUD* (*gestão de mudanças*) is the Brazilian name for a planned change under change management.

## Example 1: a change until 04:00
A database is moved, and its services will alert until 04:00.

1. Open **Settings → GMUD** and choose one of the three slots.
2. Select the monitor and enter the number of the change, for example `GMUD 12345`. It becomes the comment of the downtime.
3. Enter one keyword per line, for example `database` and `backup`. Upper and lower case do not matter.
4. Set the end, look at **Current alerts in scope**, enable the slot and save.

## Example 2: known warnings between 22:00 and 06:00
1. Open **Settings → Automation → Automatic downtime** and choose the monitor.
2. Enter the exact names of the services, one per line, and the times `22:00` and `06:00`.
3. Select **Schedule downtime for WARNING alerts** and save.

A warning which comes at 23:30 gets a downtime until 06:00. If the service becomes `CRITICAL` meanwhile, Nagstamon still shows and notifies it, as long as no active GMUD covers it.

## Good to know
- Nagstamon has to be running: it acts when it sees the alert, so Nagios may already have sent its first notification.
- Switch it on **on one computer only**, or several of them may send the same downtime.
- Short keywords match a lot. A service without a problem now is included if it matches later.
- A command which was sent is never repeated, even if the answer was lost. Check the downtimes in Nagios; requests are written to `agent_actions.log`.

More: [Schedule automatic downtime for a GMUD](../fork-user-guide.md#schedule-automatic-downtime-for-a-gmud) and [for warnings](../fork-user-guide.md#schedule-automatic-downtime-for-warnings).
