import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Alert, Status } from '../src/model.ts'
import { EventReader, patch } from '../src/stream.ts'

const make = (host: string, status = 'WARNING') => ({ monitor: 'm', host, service: 'disk', status }) as Alert
const status = { generated: 1, user: 'me', hidden: 0, alerts: [make('a'), make('b'), make('c')] } as Status

test('events are read however the net cuts them', () => {
  const text = 'id: r-1\nevent: snapshot\ndata: {"a":"x\\ny"}\n\nevent: alive\ndata: {"generated":5}\n\n'
  for (let size = 1; size <= text.length; size++) {
    const reader = new EventReader(), found = []
    for (let at = 0; at < text.length; at += size) found.push(...reader.read(text.slice(at, at + size)))
    assert.deepEqual(found, [{ id: 'r-1', type: 'snapshot', data: { a: 'x\ny' } }, { id: '', type: 'alive', data: { generated: 5 } }], String(size))
  }
})

test('a change keeps what it does not mention', () => {
  const after = patch(status, { generated: 2, hidden: 4, count: 3, parts: [make('new'), [0, 1], make('b', 'CRITICAL')] })
  assert.deepEqual(after.alerts.map(alert => `${alert.host} ${alert.status}`), ['new WARNING', 'a WARNING', 'b CRITICAL'])
  // the same object, so its line is not drawn again
  assert.equal(after.alerts[1], status.alerts[0])
  assert.deepEqual([after.user, after.hidden, after.generated], ['me', 4, 2])
  assert.equal('parts' in after || 'count' in after, false)
  assert.equal(status.alerts.length, 3)
})

test('a change which does not fit is refused, never half used', () => {
  for (const parts of [[[0, 2]], [[2, 3]], [[-1, 3]], [[0, 4]]] as [number, number][][])
    assert.throws(() => patch(status, { generated: 2, count: 3, parts }))
})
