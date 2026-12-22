// what web_forms.py, web_settings.py and web_monitors.py tell about a field, and what becomes of it; no React here

export type Choices = [string, string][]
export type Column = { name: string, label: string, kind: string, choices?: Choices, fixed?: boolean, min?: number, max?: number, hint?: string }
export type Entry = {
  name: string, kind: string, label: string, value: unknown, help?: string, group?: string, needs?: Record<string, unknown[]>, unit?: string,
  hint?: string, choices?: Choices, min?: number, max?: number, set?: string, stored?: boolean, generate?: boolean, default?: unknown,
  titles?: Record<string, string>, columns?: Column[], limit?: number, ordered?: boolean, closed?: boolean, do?: string, confirm?: string,
}
export type Changes = Record<string, unknown>
export type Line = Record<string, unknown>

export const isSame = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other)

/** What is sent when it is saved. Without a value the field stays as it is. */
export function change(changes: Changes, entries: Entry[], entry: Entry, value: unknown): Changes {
  const after = { ...changes }
  if (entry.kind === 'radio') {
    // only the chosen one is sent, Nagstamon switches the others off
    for (const other of entries) if (other.kind === 'radio' && other.set === entry.set) delete after[other.name]
    if (!entry.value) after[entry.name] = true
  } else if (value === undefined || entry.kind !== 'secret' && isSame(value, entry.value)) delete after[entry.name]
  else after[entry.name] = value
  return after
}

export function getShown(changes: Changes, entry: Entry, entries: Entry[] = []): unknown {
  if (entry.name in changes) return changes[entry.name]
  if (entry.kind === 'secret') return undefined
  if (entry.kind === 'radio' && entries.some(other => other.kind === 'radio' && other.set === entry.set && other.name in changes)) return false
  return entry.value
}

/** Some fields only make sense together with others. */
export function isNeeded(entry: Entry, entries: Entry[], changes: Changes) {
  return Object.entries(entry.needs ?? {}).every(([name, wanted]) => {
    const other = entries.find(one => one.name === name)
    return wanted.includes(other && getShown(changes, other, entries))
  })
}

export function move<T>(list: T[], index: number, step: number): T[] {
  const after = [...list], place = index + step
  if (place >= 0 && place < list.length) [after[index], after[place]] = [after[place]!, after[index]!]
  return after
}

export const makeLine = (columns: Column[]): Line => Object.fromEntries(columns.map(({ name, kind, choices }) =>
  [name, kind === 'check' ? false : kind === 'number' ? 0 : kind === 'choice' ? choices?.[0]?.[0] ?? '' : '']))
