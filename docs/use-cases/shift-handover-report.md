# Make a shift handover report from Nagios and Zabbix alerts

**Short answer:** Nagstamon Fork ([juniorze/Nagstamon](https://github.com/juniorze/Nagstamon)) records the alerts it sees on your computer. **Windows → Reports... → Shift report** lists what was open, came, was acknowledged and went during the shift, and exports it as CSV, JSON or PDF. **Hand over...** adds the next steps for the colleague who takes over.

## Steps
1. Keep Nagstamon open during the shift. The history is on by default.
2. Choose **Windows → Reports...**, then **Shift report**, the monitor and the period of your shift.
3. Look at **observed**: it tells how much of the period Nagstamon was watching.
4. Choose **Hand over...**. Every open alert is listed with the GMUD or deploy it began with and the hypotheses which were ruled out. Enter who hands over and who takes over, and double-click **Next step** and **Due** where there is something to tell.
5. Choose **Save and export...** and give the file to the next shift.

The report alone can also be copied into an e-mail or a chat with **Copy**.

## Good to know
- Nothing is shared between computers. The next shift only gets what you export.
- The next handover begins with the steps agreed before, as long as the same problem is open.
- Messages and comments of alerts are not part of the file, but names of hosts and services are.
- It is no official SLA report, because only the observed time counts.

Other reports: recurrence, response times by priority and availability. More: [Reports](../fork-user-guide.md#reports).
