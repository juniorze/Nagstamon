import assert from 'node:assert/strict'
import { afterEach, beforeEach, test } from 'node:test'
import { Feed } from '../src/feed.ts'
import { makeView } from '../src/view.ts'

const settle = async () => { for (let i = 0; i < 30; i++) await new Promise(setImmediate) }
const status = (...hosts: string[]) => ({
  generated: 1, monitors: [{ name: 'm', known: true }], alerts: hosts.map(host => ({ monitor: 'm', host, service: '', status: 'WARNING' })),
})
const event = (type: string, data: unknown, id = '') => `${id && `id: ${id}\n`}event: ${type}\ndata: ${JSON.stringify(data)}\n\n`

/** A server as web_panel.py is one: what it answers is set by each test. */
let asked: string[], streams: ReadableStreamDefaultController<Uint8Array>[], streamCode: number, answer: () => Response, stop: () => void, feed: Feed
const say = (text: string) => { streams.at(-1)!.enqueue(new TextEncoder().encode(text)) }
const hosts = () => feed.state.status?.alerts.map(alert => alert.host).join(' ')
const open = async () => {
  stop = feed.start()
  await settle()
}
const page = Object.assign(new EventTarget(), { hidden: false })

beforeEach(context => {
  asked = [], streams = [], streamCode = 200, answer = () => Response.json(status('polled'))
  page.hidden = false
  Object.assign(globalThis, {
    document: page, fetch: async (path: string, { signal }: { signal: AbortSignal }) => {
      asked.push(path)
      if (!path.startsWith('/api/events')) return answer()
      if (streamCode !== 200) return Response.json({ error: 'no' }, { status: streamCode })
      return new Response(new ReadableStream({
        start(controller) {
          streams.push(controller)
          signal.addEventListener('abort', () => { try { controller.error(signal.reason) } catch { /* closed already */ } })
        },
      }))
    },
  })
  ;(context as unknown as { mock: typeof import('node:test').mock }).mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1e6 })
  feed = new Feed()
})
afterEach(() => stop?.())

test('changes come by the stream, nothing is asked', async () => {
  await open()
  say(event('snapshot', status('a', 'b'), 'r-1'))
  await settle()
  assert.deepEqual([hosts(), feed.state.connection], ['a b', 'live'])
  say(event('change', { generated: 2, count: 1, parts: [[1, 1]] }, 'r-2') + event('alive', { generated: 9 }))
  await settle()
  assert.deepEqual([hosts(), feed.state.status!.generated], ['b', 9])
  await feed.refresh()
  assert.deepEqual(asked, ['/api/events?last='])
})

test('a hidden page lets go and goes on where it was', async () => {
  await open()
  say(event('snapshot', status('a'), 'r-1'))
  await settle()
  page.hidden = true
  page.dispatchEvent(new Event('visibilitychange'))
  await settle()
  assert.equal(asked.length, 1)
  page.hidden = false
  page.dispatchEvent(new Event('visibilitychange'))
  await settle()
  assert.deepEqual(asked, ['/api/events?last=', '/api/events?last=r-1'])
  assert.deepEqual([hosts(), feed.state.connection], ['a', 'live'])
})

test('without a stream it asks every 5 seconds and tries again later', async context => {
  streamCode = 503
  await open()
  assert.deepEqual([hosts(), feed.state.connection], ['polled', 'live'])
  for (let i = 0; i < 3; i++) {
    context.mock.timers.tick(5000)
    await settle()
  }
  assert.deepEqual(asked, ['/api/events?last=', ...Array(4).fill('/api/status')])
  streamCode = 200
  for (let i = 0; i < 4; i++) {
    context.mock.timers.tick(5000)
    await settle()
  }
  assert.equal(asked.at(-1), '/api/events?last=')
})

test('a silent stream is given up', async context => {
  await open()
  say(event('snapshot', status('a'), 'r-1'))
  await settle()
  context.mock.timers.tick(25000)
  await settle()
  assert.deepEqual([asked.at(-1), hosts(), feed.state.connection], ['/api/status', 'polled', 'live'])
})

test('a change which does not fit is not shown, everything is asked instead', async () => {
  await open()
  say(event('snapshot', status('a'), 'r-1') + event('change', { generated: 2, count: 5, parts: [[0, 5]] }, 'r-2'))
  await settle()
  assert.deepEqual([hosts(), feed.state.connection], ['polled', 'live'])
})

test('a busy or closed Nagstamon is told and the list stays', async context => {
  await open()
  say(event('snapshot', status('a'), 'r-1') + event('busy', { error: 'Nagstamon is busy' }))
  await settle()
  assert.deepEqual([hosts(), feed.state.connection], ['a', 'reconnecting'])
  assert.match(feed.state.problem, /busy/)
  say(event('alive', { generated: 3 }))
  await settle()
  assert.deepEqual([feed.state.connection, feed.state.problem], ['live', ''])
  answer = () => { throw new TypeError('refused') }
  streamCode = 500
  streams.at(-1)!.close()
  await settle()
  assert.deepEqual([hosts(), feed.state.connection], ['a', 'reconnecting'])
  for (let i = 0; i < 6; i++) {
    context.mock.timers.tick(5000)
    await settle()
  }
  assert.deepEqual([hosts(), feed.state.connection], ['a', 'disconnected'])
})

test('without a session it stops', async context => {
  streamCode = 401
  await open()
  assert.equal(feed.state.connection, 'disconnected')
  context.mock.timers.tick(60000)
  await settle()
  assert.equal(asked.length, 1)
})

test('only what is not as usual is kept', () => {
  const usual = { theme: 'dark', density: 'comfortable', reduced: false, columns: ['status', 'host'], sorting: { column: '', down: false }, group: '' } as const
  const same = { ...usual, columns: [...usual.columns] }
  assert.deepEqual(makeView(same, same), {})
  assert.deepEqual(makeView({ ...same, group: 'host', columns: ['host', 'status'] }, same), { group: 'host', columns: ['host', 'status'] })
})
