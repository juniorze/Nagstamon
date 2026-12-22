import { getName, type Alert, type Monitor } from './model.ts'

export type Send = (path: string, body: Record<string, unknown>) => Promise<Record<string, unknown>>
export const MAX_TARGETS = 200

/** The monitor is told, everybody sees it. */
export const COMMANDS = {
  acknowledge: ['Acknowledge', 'The monitor is told that somebody takes care of it, for everybody.'],
  downtime: ['Downtime', 'The monitor is told not to notify about it for a while, for everybody.'],
  recheck: ['Recheck', 'The monitor checks it again as soon as possible.'],
} as const
/** Only this Nagstamon knows them. */
export const NOTES = {
  take: ['Take over', 'You get responsible and the stage gets "Working on it". Only this Nagstamon knows it.'],
  responsible: ['Responsible', 'Without a name nobody is responsible anymore. Only this Nagstamon knows it.'],
  stage: ['Stage', 'Only this Nagstamon knows it, nothing is sent to the monitor.'],
  snooze: ['Snooze', 'Hidden for a while, only in this Nagstamon. You are not notified about it meanwhile, critical ones too.'],
  pin: ['Pin', 'Pinned alerts stay at the top, only in this Nagstamon.'],
  rule_out: ['Ruled out', 'Kept in the history of the alert, shown again when it comes back, and part of the shift handover. Only this Nagstamon knows it.'],
  priority: ['Priority', 'Without an adjusted priority the rules decide again. Only this Nagstamon knows it.'],
} as const
export type Command = keyof typeof COMMANDS
export type Action = Command | keyof typeof NOTES
export const ACTIONS: Record<Action, readonly [string, string]> = { ...COMMANDS, ...NOTES }
export const isCommand = (name: Action): name is Command => name in COMMANDS

export function getPossible(name: Action, alerts: Alert[], monitors: Monitor[]) {
  if (!isCommand(name)) return alerts
  const offers = new Set(monitors.filter(monitor => monitor.actions.includes(name)).map(monitor => monitor.name))
  return alerts.filter(alert => offers.has(alert.monitor))
}

/** One after the other: a monitor must not be overrun, and every answer counts for its own alert. Nothing is sent twice. */
export async function sendCommands(name: Command, alerts: Alert[], values: Record<string, unknown>, send: Send, tell: (text: string) => void) {
  const problems: string[] = []
  let done = 0
  for (const alert of alerts) {
    tell(`${done + problems.length + 1} of ${alerts.length}...`)
    try {
      const answer = await send('/api/action', { ...values, action: name, server: alert.monitor, host: alert.host, service: alert.service })
      if (answer.ok) done++
      else problems.push(`${getName(alert)}: the result is not known, ${answer.message || 'look at the monitor before you repeat it'}`)
    } catch (error) {
      problems.push(`${getName(alert)}: ${error instanceof TypeError ? 'no answer, look at the monitor before you repeat it' : (error as Error).message}`)
    }
  }
  return { done, problems }
}
