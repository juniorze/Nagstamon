import { follow, type Memory, type Status } from './model.ts'
import type { View } from './view.ts'
import { EventReader, patch, type StreamEvent } from './stream.ts'

export const MENU = 'Choose "Open DashManage" in the menu of Nagstamon.'
const SECONDS = 5, LOST_SECONDS = 30, PATIENCE_SECONDS = 20
// the stream tells every 10 seconds that it lives; after a failure it is left alone for a while
const SILENT_SECONDS = 25, STREAM_AGAIN_SECONDS = 30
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

/** What a page asks for once, without the alerts. */
export async function read<T>(path: string): Promise<T> {
  try {
    return await get(path)
  } catch (error) {
    throw error instanceof SignedOut ? new Error(`this page is not connected. ${MENU}`) : error
  }
}

/** The key works only once. The answer sets a cookie which no script can read. */
export async function signIn(key: string) {
  await fetch('/session', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key }) })
}

async function get(path: string) {
  const response = await fetch(path, { headers: HEADERS, signal: AbortSignal.timeout(PATIENCE_SECONDS * 1000) })
  const answer = await response.json()
  if (response.status === 401) throw new SignedOut()
  if (!response.ok) throw new Error(answer.error)
  return answer
}
/** With the header of the page like everything else, an <img> would not send it. */
export async function readPicture(path: string, kind: string) {
  const response = await fetch(path, { headers: HEADERS, signal: AbortSignal.timeout(PATIENCE_SECONDS * 1000) })
  if (!response.ok) throw new Error('no picture')
  return new Blob([await response.arrayBuffer()], { type: kind })
}
const ask = (): Promise<Status> => get('/api/status')
/** How the page looked the last time, see web_view.py. */
export const getView = (): Promise<View> => get('/api/view')

export type FeedState = {
  status: Status | null, memory: Memory, connection: 'loading' | 'live' | 'reconnecting' | 'disconnected', problem: string,
}

/**
 * Gets told by Nagstamon what changed, as long as somebody can see the page. When that does not work it asks every few
 * seconds instead and tries the stream again later.
 */
export class Feed {
  state: FeedState = { status: null, memory: { states: new Map(), news: new Map(), monitors: new Set() }, connection: 'loading', problem: '' }
  #listeners = new Set<() => void>()
  #timer: ReturnType<typeof setTimeout> | undefined
  #number = 0
  #failedAt = 0
  #stream: AbortController | null = null
  // place in the stream where the list on the screen is from, empty when it came from a question
  #last = ''
  #streamAt = 0

  subscribe = (listener: () => void) => {
    this.#listeners.add(listener)
    return () => { this.#listeners.delete(listener) }
  }
  read = () => this.state

  start = () => {
    document.addEventListener('visibilitychange', this.#restart)
    this.#restart()
    return () => {
      document.removeEventListener('visibilitychange', this.#restart)
      this.#stop()
    }
  }

  /** After another login. */
  connect = () => this.#restart()

  /** Something was just changed here. The stream tells it by itself. */
  refresh = async () => {
    if (!this.#stream) await this.#ask(this.#stop())
  }

  #stop() {
    clearTimeout(this.#timer)
    this.#stream?.abort()
    this.#stream = null
    // only the latest one counts
    return ++this.#number
  }

  #restart = () => {
    const number = this.#stop()
    if (!document.hidden) void this.#listen(number)
  }

  async #listen(number: number): Promise<void> {
    if (Date.now() < this.#streamAt) return this.#ask(number)
    const stream = this.#stream = new AbortController(), startedAt = Date.now()
    let timer = setTimeout(() => stream.abort(), SILENT_SECONDS * 1000)
    try {
      const response = await fetch(`/api/stream?last=${encodeURIComponent(this.#last)}`, { headers: HEADERS, signal: stream.signal })
      if (response.status === 401) throw new SignedOut()
      if (!response.ok || !response.body) throw new Error('no stream')
      const reader = new EventReader(), decoder = new TextDecoder(), body = response.body.getReader()
      for (;;) {
        const { done, value } = await body.read()
        if (number !== this.#number) return
        if (done) break
        clearTimeout(timer)
        timer = setTimeout(() => stream.abort(), SILENT_SECONDS * 1000)
        for (const event of reader.read(decoder.decode(value, { stream: true }))) this.#hear(event)
      }
    } catch (error) {
      if (number !== this.#number) return
      if (error instanceof SignedOut) return this.#leave()
      // whatever it was, the question below finds out how Nagstamon is
      if (!(error instanceof TypeError) && !stream.signal.aborted) this.#last = ''
    } finally {
      clearTimeout(timer)
      stream.abort()
    }
    this.#stream = null
    // one which worked for a while may go on where it was
    if (Date.now() - startedAt < STREAM_AGAIN_SECONDS * 1000) this.#streamAt = Date.now() + STREAM_AGAIN_SECONDS * 1000
    return this.#listen(number)
  }

  #hear({ id, type, data }: StreamEvent) {
    const before = this.state.status
    if (type === 'busy') return this.#fail(new Error(data.error))
    if (type === 'snapshot') this.#show(data)
    else if (type === 'change' && before) this.#show(patch(before, data))
    // nothing changed, but Nagstamon has looked again
    else if (type === 'alive' && before) this.#change({ status: { ...before, generated: data.generated }, connection: 'live', problem: '' })
    else throw new Error('unknown event')
    this.#failedAt = 0
    if (id) this.#last = id
  }

  async #ask(number: number): Promise<void> {
    try {
      const status = await ask()
      if (number !== this.#number) return
      this.#last = ''
      this.#failedAt = 0
      this.#show(status)
    } catch (error) {
      if (number !== this.#number) return
      if (error instanceof SignedOut) return this.#leave()
      this.#fail(error as Error)
    }
    this.#timer = setTimeout(() => void this.#listen(number), SECONDS * 1000)
  }

  #show(status: Status) {
    this.#change({ status, memory: follow(this.state.memory, status), connection: 'live', problem: '' })
  }

  #leave() {
    this.#stop()
    this.#change({ connection: 'disconnected', problem: `This page is not connected. ${MENU}` })
  }

  #fail(error: Error) {
    this.#failedAt ||= Date.now()
    const isLost = Date.now() - this.#failedAt >= LOST_SECONDS * 1000
    this.#change({
      connection: isLost ? 'disconnected' : 'reconnecting',
      problem: error instanceof TypeError ? `Nagstamon does not answer, maybe it was closed. After a new start: ${MENU}`
        : `No news from Nagstamon: ${error.message}.`,
    })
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
