import type { Alert, Status } from './model.ts'

// what web_events.py sends
export type StreamEvent = { id: string, type: string, data: any }
/** Alerts are new ones or [first, number] of those which are the same as before. */
export type Change = Partial<Omit<Status, 'alerts'>> & { count: number, parts: (Alert | [number, number])[] }

/** The net cuts events anywhere, so half of one waits here for the rest. */
export class EventReader {
  #rest: string[] = []

  read(text: string): StreamEvent[] {
    // a large event comes in many pieces, joining them only once is enough
    const isEnd = text.includes('\n\n') || text.startsWith('\n') && this.#rest.at(-1)?.endsWith('\n')
    this.#rest.push(text)
    if (!isEnd) return []
    const blocks = this.#rest.join('').split('\n\n')
    this.#rest = [blocks.pop()!].filter(Boolean)
    return blocks.map(block => {
      const fields = new Map(block.split('\n').map(line => {
        const end = line.indexOf(': ')
        return [line.slice(0, end), line.slice(end + 2)] as const
      }))
      return { id: fields.get('id') ?? '', type: fields.get('event') ?? '', data: JSON.parse(fields.get('data') ?? 'null') }
    })
  }
}

export function patch(status: Status, { parts, count, ...more }: Change): Status {
  const alerts = parts.flatMap(part => {
    if (!Array.isArray(part)) return [part]
    const [first, number] = part
    if (first < 0 || first + number > status.alerts.length) throw new Error('the change does not fit')
    return status.alerts.slice(first, first + number)
  })
  if (alerts.length !== count) throw new Error('the change does not fit')
  return { ...status, ...more, alerts }
}
