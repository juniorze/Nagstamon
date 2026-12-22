import { follow, type Memory, type Status } from './model.ts'

export const MENU = 'Choose "Open DashManage" in the menu of Nagstamon.'
const SECONDS = 5, LOST_SECONDS = 30, PATIENCE_SECONDS = 20
const HEADERS = { 'X-DashManage': '1' }

class SignedOut extends Error {}

export async function post(path: string, body: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = await fetch(path, {
    method: 'POST', body: JSON.stringify(body), headers: { ...HEADERS, 'Content-Type': 'application/json', 'X-Request-Id': crypto.randomUUID() },
  })
  // it was sent, so half an answer is like none: nobody knows what happened
  const answer = await response.json().catch(() => { throw new TypeError('no answer') })
  if (response.status === 401) throw new Error(`this page is not connected. ${MENU}`)
  if (!response.ok) throw new Error(answer.error)
  return answer
}

async function ask(): Promise<Status> {
  const response = await fetch('/api/status', { headers: HEADERS, signal: AbortSignal.timeout(PATIENCE_SECONDS * 1000) })
  const answer = await response.json()
  if (response.status === 401) throw new SignedOut()
  if (!response.ok) throw new Error(answer.error)
  return answer
}

export type FeedState = {
  status: Status | null, memory: Memory, connection: 'loading' | 'live' | 'reconnecting' | 'disconnected', problem: string,
}

/** Asks Nagstamon every few seconds as long as somebody can see the page. */
export class Feed {
  state: FeedState = { status: null, memory: { states: new Map(), news: new Map(), monitors: new Set() }, connection: 'loading', problem: '' }
  #listeners = new Set<() => void>()
  #timer = 0
  #number = 0
  #failedAt = 0

  subscribe = (listener: () => void) => {
    this.#listeners.add(listener)
    return () => { this.#listeners.delete(listener) }
  }
  read = () => this.state

  start = () => {
    document.addEventListener('visibilitychange', this.refresh)
    void this.refresh()
    return () => {
      document.removeEventListener('visibilitychange', this.refresh)
      clearTimeout(this.#timer)
      this.#number++
    }
  }

  refresh = async () => {
    clearTimeout(this.#timer)
    // only the latest answer counts
    const number = ++this.#number
    if (document.hidden) return
    try {
      const status = await ask()
      if (number !== this.#number) return
      this.#failedAt = 0
      this.#change({ status, memory: follow(this.state.memory, status), connection: 'live', problem: '' })
    } catch (error) {
      if (number !== this.#number) return
      if (error instanceof SignedOut) {
        this.#change({ connection: 'disconnected', problem: `This page is not connected. ${MENU}` })
        return
      }
      this.#failedAt ||= Date.now()
      const isLost = Date.now() - this.#failedAt >= LOST_SECONDS * 1000
      this.#change({
        connection: isLost ? 'disconnected' : 'reconnecting',
        problem: error instanceof TypeError ? `Nagstamon does not answer, maybe it was closed. After a new start: ${MENU}`
          : `No news from Nagstamon: ${(error as Error).message}.`,
      })
    }
    this.#timer = window.setTimeout(this.refresh, SECONDS * 1000)
  }

  /** The user has looked at it, or at everything. */
  see = (key?: string) => {
    const news = new Map(key === undefined ? [] : this.state.memory.news)
    if (key !== undefined && !news.delete(key)) return
    this.#change({ memory: { ...this.state.memory, news } })
  }

  #change(more: Partial<FeedState>) {
    this.state = { ...this.state, ...more }
    for (const listener of this.#listeners) listener()
  }
}
