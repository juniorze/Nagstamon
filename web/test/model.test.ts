import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { arrange, arrangeShift, compare, countStates, EVERYTHING, follow, getAge, getKey, search, searchShift, type Alert, type Memory, type Status } from '../src/model.ts'

function make(host: string, status = 'WARNING', more: Partial<Alert> = {}): Alert {
  return {
    monitor: 'm', host, service: 'disk', status, priority: 3, seconds: 60, sla: '', remaining: null, responsible: '', stage: 'new', handled: false,
    tickets: [], incident: null, filters: ['nobody'], info: '', last_check: '', duration: '', attempt: '', comment: '', ...more,
  }
}
function tell(alerts: Alert[], known = true): Status {
  return { generated: 1, user: 'me', monitors: [{ name: 'm', type: 'Nagios', source: 'OK', actions: [], known, current: known }], alerts, hidden: 0, defaults: {}, stages: [], entries: [] }
}
const names = (alerts: Alert[]) => alerts.map(alert => alert.host)
const empty: Memory = { states: new Map(), news: new Map(), monitors: new Set() }

test('the search needs every word, the filters fit together', () => {
  const alerts = [make('web-1', 'CRITICAL', { info: 'Disk full' }), make('web-2', 'WARNING', { handled: true }), make('db', 'CRITICAL', { monitor: 'other', filters: ['mine'] })]
  assert.deepEqual(names(search(alerts, { ...EVERYTHING, words: 'WEB full' })), ['web-1'])
  assert.deepEqual(names(search(alerts, { ...EVERYTHING, unhandled: true })), ['web-1', 'db'])
  assert.deepEqual(names(search(alerts, { ...EVERYTHING, monitor: 'other' })), ['db'])
  assert.deepEqual(names(search(alerts, { ...EVERYTHING, filter: 'mine' })), ['db'])
  assert.deepEqual(names(search(alerts, { ...EVERYTHING, states: ['WARNING'] })), ['web-2'])
})

test('a chosen state keeps its button without any alert, unknown states have one too', () => {
  assert.deepEqual(countStates([make('a', 'WARNING'), make('b', 'ODD'), make('c', 'DOWN')], ['CRITICAL']),
    [['DOWN', 1], ['CRITICAL', 0], ['WARNING', 1], ['ODD', 1]])
})

test('sorting keeps the order of Nagstamon for equal ones, what is not known comes last', () => {
  const alerts = [make('b10', 'WARNING', { remaining: null }), make('b9', 'CRITICAL', { remaining: 50 }), make('a', 'WARNING', { remaining: -5 })]
  const order = (column: string, down = false) => arrange(alerts, { column, down }, '', new Set()).map(item => item.kind === 'alert' && item.alert.host)
  assert.deepEqual(order(''), ['b10', 'b9', 'a'])
  assert.deepEqual(order('host'), ['a', 'b9', 'b10'])
  assert.deepEqual(order('status'), ['b9', 'b10', 'a'])
  assert.deepEqual(order('sla'), ['a', 'b9', 'b10'])
  assert.deepEqual(order('sla', true), ['b9', 'a', 'b10'])
})

test('a folded group still tells how many alerts and which severity it has', () => {
  const alerts = [make('a'), make('b', 'UNKNOWN'), make('a', 'CRITICAL', { service: 'cpu' })]
  const items = arrange(alerts, { column: '', down: false }, 'host', new Set(['a']))
  assert.deepEqual(items.map(item => item.kind === 'group' ? [item.name, item.alerts.length, item.worst, item.open] : item.alert.host),
    [['a', 2, 'CRITICAL', false], ['b', 1, 'UNKNOWN', true], 'b'])
})

test('alerts without an incident are never put together', () => {
  const items = arrange([make('a', 'DOWN', { incident: 7 }), make('b'), make('c', 'DOWN', { incident: 7 }), make('d')], { column: '', down: false }, 'incident', new Set())
  assert.deepEqual(items.map(item => item.kind === 'group' ? item.name : item.alert.host), ['Incident 7', 'a', 'c', 'Without incident', 'b', 'd'])
})

test('only what came or got worse while the page was open is news', () => {
  const [a, b] = [make('a'), make('b')]
  let memory = follow(empty, tell([a]))
  assert.equal(memory.news.size, 0)
  memory = follow(memory, tell([a, b]))
  assert.deepEqual([...memory.news], [[getKey(b), 'New']])
  // still news with the next answer, but not anymore after it is over
  memory = follow(memory, tell([make('a', 'CRITICAL'), b]))
  assert.deepEqual([...memory.news], [[getKey(b), 'New'], [getKey(a), 'Was WARNING']])
  memory = follow(memory, tell([make('a', 'WARNING')]))
  assert.deepEqual([...memory.news], [])
})

test('the first answer of a monitor is no news', () => {
  const memory = follow(follow(empty, tell([], false)), tell([make('a')]))
  assert.equal(memory.news.size, 0)
})

test('a paused view knows what is waiting', () => {
  const before = [make('a'), make('b'), make('c')], now = [make('a', 'CRITICAL'), make('c'), make('d'), make('e')]
  assert.deepEqual(compare(before, now), { added: 2, gone: 1, changed: 1 })
})

test('the order of the states is the one of the other page', () => {
  const source = readFileSync(new URL('../../Nagstamon/resources/web/app.js', import.meta.url), 'utf8')
  const states = [.../^const STATES = \[(.*?)\]/ms.exec(source)![1]!.matchAll(/'(\w+)'/g)].map(found => found[1]!)
  const shuffled = [...states].reverse().map(state => make(state, state))
  assert.deepEqual(countStates(shuffled, []).map(([state]) => state), states)
})

test('the age is short and never made up', () => {
  assert.deepEqual([null, 0, 59, 300, 3600, 90061, 864000].map(getAge), ['', '0m', '0m', '5m', '1h 0m', '1d 1h', '10d 0h'])
})

test('the shift panel: every chosen filter has to fit, one of the chosen stages', () => {
  const alerts = [make('a', 'CRITICAL', { stage: 'new', filters: ['nobody', 'risk'] }), make('b', 'CRITICAL', { stage: 'working', filters: ['nobody'] }), make('c', 'CRITICAL', { stage: 'new', filters: [] })]
  const hosts = (stages: string[], filters: string[]) => searchShift(alerts, { stages, filters }).map(alert => alert.host).join('')
  assert.deepEqual([hosts([], []), hosts(['new'], []), hosts(['new', 'working'], ['nobody']), hosts([], ['nobody', 'risk'])], ['abc', 'ac', 'ab', 'a'])
})

test('the shift panel only groups incidents of several alerts', () => {
  const alerts = [make('a', 'WARNING', { incident: 7, priority: 3 }), make('b'), make('c', 'DOWN', { incident: 7, priority: 1 }), make('d', 'DOWN', { incident: 8 })]
  const show = (folded: string[]) => arrangeShift(alerts, new Set(folded)).map(item => item.kind === 'group' ? `[${item.name} ${item.worst}]` : item.alert.host).join(' ')
  assert.equal(show([]), '[P1, incident of 2 alerts DOWN] a c b d')
  assert.equal(show(['7']), '[P1, incident of 2 alerts DOWN] b d')
})
