// what Nagstamon tells (web_panel.py) and everything which is made of it, without any React here

export type Alert = {
  monitor: string, host: string, service: string, status: string, priority: number, seconds: number | null, sla: string,
  remaining: number | null, responsible: string, stage: string, handled: boolean, tickets: string[], incident: number | string | null,
  filters: string[], info: string, last_check: string, duration: string, attempt: string, comment: string,
}
export type Monitor = { name: string, type: string, source: string, actions: string[], known: boolean, current: boolean }
export type Status = {
  generated: number, user: string, monitors: Monitor[], alerts: Alert[], hidden: number, defaults: Record<string, unknown>,
  stages: [string, string][], entries: string[],
}

// the worst one first
export const STATES = ['DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL', 'HIGH', 'AVERAGE', 'WARNING', 'UNKNOWN', 'INFORMATION']
export const FILTERS = { '': 'All alerts', mine: 'Mine', nobody: 'Nobody responsible', risk: 'SLA at risk', ticket: 'With ticket' }
export const GROUPS = { '': 'None', host: 'Host', monitor: 'Monitor', status: 'Status', incident: 'Incident' }

export type Question = { words: string, monitor: string, filter: string, unhandled: boolean, states: string[] }
export const EVERYTHING: Question = { words: '', monitor: '', filter: '', unhandled: false, states: [] }
export type Sorting = { column: string, down: boolean }
export type Group = { kind: 'group', key: string, name: string, alerts: Alert[], worst: string, open: boolean }
export type Item = Group | { kind: 'alert', key: string, alert: Alert }

export const getKey = (alert: Alert) => JSON.stringify([alert.monitor, alert.host, alert.service])
export const getName = (alert: Alert) => `${[alert.host, alert.service].filter(Boolean).join(' - ')} (${alert.monitor})`

/** The two biggest parts are enough for a list, the details tell what the monitor said. */
export function getAge(seconds: number | null) {
  if (seconds === null) return ''
  const parts = [[Math.floor(seconds / 86400), 'd'], [Math.floor(seconds % 86400 / 3600), 'h'], [Math.floor(seconds % 3600 / 60), 'm']] as const
  const first = parts.findIndex(([number]) => number > 0)
  return first < 0 ? '0m' : parts.slice(first, first + 2).map(([number, unit]) => `${number}${unit}`).join(' ')
}

/** A state which nobody knows here is as important as UNKNOWN. */
function getRank(status: string) {
  const rank = STATES.indexOf(status)
  return rank < 0 ? STATES.indexOf('UNKNOWN') : rank
}

const getWorst = (alerts: Alert[]) => alerts.reduce((one, other) => getRank(other.status) < getRank(one.status) ? other : one).status

export function search(alerts: Alert[], { words, monitor, filter, unhandled, states }: Question) {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean)
  return alerts.filter(alert => (!monitor || alert.monitor === monitor) && (!filter || alert.filters.includes(filter))
    && !(unhandled && alert.handled) && (!states.length || states.includes(alert.status))
    && (!wanted.length || fits([alert.host, alert.service, alert.info, alert.status, alert.comment, alert.responsible], wanted)))
}

export function fits(texts: string[], words: string[]) {
  const text = texts.join('\n').toLowerCase()
  return words.every(word => text.includes(word))
}

export function countStates(alerts: Alert[], chosen: string[]): [string, number][] {
  const numbers = new Map(chosen.map(status => [status, 0]))
  for (const { status } of alerts) numbers.set(status, (numbers.get(status) ?? 0) + 1)
  const others = [...numbers.keys()].filter(status => !STATES.includes(status)).sort()
  return [...STATES, ...others].filter(status => numbers.has(status)).map(status => [status, numbers.get(status)!])
}

const { compare: compareTexts } = new Intl.Collator('en', { numeric: true, sensitivity: 'base' })
// null is not known and comes last in both directions
const VALUES: Record<string, (alert: Alert) => string | number | null> = {
  status: alert => getRank(alert.status), priority: alert => alert.priority, host: alert => alert.host, service: alert => alert.service,
  info: alert => alert.info || null, duration: alert => alert.seconds, sla: alert => alert.remaining, responsible: alert => alert.responsible || null,
  stage: alert => alert.stage, tickets: alert => alert.tickets.join(', ') || null, monitor: alert => alert.monitor,
}
export const isSortable = (column: string) => column in VALUES

export function arrange(alerts: Alert[], { column, down }: Sorting, group: string, folded: ReadonlySet<string>): Item[] {
  const value = VALUES[column]
  // equal ones stay in the order of Nagstamon
  const sorted = value ? alerts.map(alert => ({ alert, value: value(alert) })).sort((one, other) => {
    if (one.value === null || other.value === null) return Number(one.value === null) - Number(other.value === null)
    const order = typeof one.value === 'number' && typeof other.value === 'number' ? one.value - other.value
      : compareTexts(String(one.value), String(other.value))
    return down ? -order : order
  }).map(({ alert }) => alert) : alerts
  const show = (alert: Alert): Item => ({ kind: 'alert', key: getKey(alert), alert })
  if (!group) return sorted.map(show)
  // a group stands at the place of its first alert
  const groups = new Map<string, Alert[]>()
  for (const alert of sorted) {
    const name = String(alert[group as 'host' | 'monitor' | 'status' | 'incident'] ?? '')
    if (groups.has(name)) groups.get(name)!.push(alert)
    else groups.set(name, [alert])
  }
  return [...groups].flatMap(([key, members]) => {
    const open = !folded.has(key)
    const worst = getWorst(members)
    const name = group !== 'incident' ? key : key ? `Incident ${key}` : 'Without incident'
    return [{ kind: 'group' as const, key, name, alerts: members, worst, open }, ...open ? members.map(show) : []]
  })
}

export type ShiftQuestion = { stages: string[], filters: string[] }

export function searchShift(alerts: Alert[], { stages, filters }: ShiftQuestion) {
  return alerts.filter(alert => (!stages.length || stages.includes(alert.stage)) && filters.every(filter => alert.filters.includes(filter)))
}

/** In the order of Nagstamon, an incident stands at the place of its most important alert. */
export function arrangeShift(alerts: Alert[], folded: ReadonlySet<string>): Item[] {
  const groups = Map.groupBy(alerts, alert => alert.incident === null ? getKey(alert) : String(alert.incident))
  return [...groups].flatMap(([key, members]) => {
    const items = members.map((alert): Item => ({ kind: 'alert', key: getKey(alert), alert }))
    if (members.length < 2) return items
    const open = !folded.has(key), worst = getWorst(members)
    const name = `P${Math.min(...members.map(alert => alert.priority))}, incident of ${members.length} alerts`
    return [{ kind: 'group' as const, key, name, alerts: members, worst, open }, ...open ? items : []]
  })
}

/** What this page has seen so far. News is what came or got worse since then, until the user looks at it. */
export type Memory = { states: ReadonlyMap<string, string>, news: ReadonlyMap<string, string>, monitors: ReadonlySet<string> }

export function follow(memory: Memory, status: Status): Memory {
  const states = new Map(status.alerts.map(alert => [getKey(alert), alert.status]))
  const news = new Map<string, string>()
  for (const [key, text] of memory.news) {
    const now = states.get(key), before = memory.states.get(key)
    const isBetter = now !== undefined && before !== undefined && getRank(now) > getRank(before)
    if (now !== undefined && !(isBetter && text !== 'New')) news.set(key, text)
  }
  for (const alert of status.alerts) {
    const key = getKey(alert), before = memory.states.get(key)
    if (before === undefined) {
      // everything is new to this page when a monitor answers for the first time, that is no news
      if (memory.monitors.has(alert.monitor)) news.set(key, 'New')
    } else if (getRank(alert.status) < getRank(before) && news.get(key) !== 'New') news.set(key, `Was ${before}`)
  }
  return { states, news, monitors: new Set([...memory.monitors, ...status.monitors.filter(monitor => monitor.known).map(monitor => monitor.name)]) }
}

export function compare(before: Alert[], now: Alert[]) {
  const old = new Map(before.map(alert => [getKey(alert), alert.status]))
  let added = 0, changed = 0
  for (const alert of now) {
    const status = old.get(getKey(alert))
    if (status === undefined) added++
    else if (status !== alert.status) changed++
  }
  return { added, changed, gone: old.size - (now.length - added) }
}
