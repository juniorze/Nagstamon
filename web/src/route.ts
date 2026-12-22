// every page of DashManage, in the order of the menu

export const PAGES = [
  { id: 'alerts', name: 'Alerts', group: 'Operation' }, { id: 'dashboard', name: 'Dashboard', group: 'Operation' },
  { id: 'shift', name: 'Shift panel', group: 'Operation' }, { id: 'snoozed', name: 'Snoozed alerts', group: 'Operation' },
  { id: 'incidents', name: 'Incidents', group: 'Operation' },
  { id: 'history', name: 'History', group: 'Analysis' }, { id: 'reports', name: 'Reports', group: 'Analysis' },
  { id: 'tree', name: 'Tree of alerts', group: 'Analysis' }, { id: 'maps', name: 'Maps', group: 'Analysis' },
  { id: 'relations', name: 'Relations', group: 'Analysis' },
  { id: 'systems', name: 'Systems', group: 'Knowledge' }, { id: 'oncall', name: 'On call', group: 'Knowledge' },
  { id: 'runbooks', name: 'Runbooks', group: 'Knowledge' }, { id: 'triage', name: 'Triage rules', group: 'Knowledge' },
  { id: 'runs', name: 'Automation runs', group: 'Nagstamon' }, { id: 'deliveries', name: 'Sent notifications', group: 'Nagstamon' },
  { id: 'monitors', name: 'Monitors', group: 'Nagstamon' }, { id: 'actions', name: 'Custom actions', group: 'Nagstamon' },
  { id: 'settings', name: 'Settings', group: 'Nagstamon' }, { id: 'nagstamon', name: 'More', group: 'Nagstamon' },
] as const
export type Page = typeof PAGES[number]['id']

/** Pages which are only a note and some tables, with the entry of the menu which opens their window. */
export const LISTINGS: Partial<Record<Page, string>> = {
  incidents: 'incidents', tree: 'tree', maps: 'maps', systems: 'systems', oncall: 'oncall', runbooks: 'runbooks', triage: 'triage',
  runs: 'automation_runs', deliveries: 'deliveries', monitors: 'settings', actions: 'settings 3', snoozed: '', relations: 'incidents',
}

export const getPage = (hash: string): Page => PAGES.find(({ id }) => `#${id}` === hash)?.id ?? 'alerts'
/** What the menu of Nagstamon puts into the address. */
export const getKeyOf = (hash: string) => new URLSearchParams(hash.slice(1)).get('key')
