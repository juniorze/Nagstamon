import assert from 'node:assert/strict'
import { test } from 'node:test'
import { change, getShown, isNeeded, move, type Entry } from '../src/fields.ts'

const make = (more: Partial<Entry>): Entry => ({ name: 'a', kind: 'text', label: 'A', value: 'old', ...more })

test('only what differs is sent', () => {
  const entry = make({}), rows = make({ name: 'r', kind: 'rows', value: [{ x: 1 }] })
  const changes = change({}, [entry], entry, 'new')
  assert.deepEqual(changes, { a: 'new' })
  assert.deepEqual(change(changes, [entry], entry, 'old'), {})
  assert.deepEqual(change({}, [rows], rows, [{ x: 1 }]), {})
  assert.deepEqual(change({}, [rows], rows, []), { r: [] })
})

test('a secret is never known: empty removes it, nothing leaves it', () => {
  const entry = make({ kind: 'secret', value: '', stored: true })
  assert.deepEqual(change({}, [entry], entry, ''), { a: '' })
  assert.deepEqual(change({ a: 'x' }, [entry], entry, undefined), {})
  assert.equal(getShown({}, entry), undefined)
})

test('of radio buttons only the chosen one is sent', () => {
  const [one, two, three] = ['one', 'two', 'three'].map((name, index) => make({ name, kind: 'radio', set: 's', value: index === 0 }))
  const all = [one!, two!, three!]
  const changes = change(change({ other: 1 }, all, two!, true), all, three!, true)
  assert.deepEqual(changes, { other: 1, three: true })
  assert.deepEqual(all.map(entry => getShown(changes, entry, all)), [false, false, true])
  assert.deepEqual(change(changes, all, one!, true), { other: 1 })
  assert.deepEqual(all.map(entry => getShown({}, entry, all)), [true, false, false])
})

test('a field may need others', () => {
  const type = make({ name: 'type', value: 'Nagios' }), field = make({ name: 'f', needs: { type: ['Zabbix'] } })
  assert.equal(isNeeded(field, [type, field], {}), false)
  assert.equal(isNeeded(field, [type, field], { type: 'Zabbix' }), true)
  assert.equal(isNeeded(type, [type, field], {}), true)
})

test('lines change their places', () => {
  const list = [1, 2, 3]
  assert.deepEqual(move(list, 0, 1), [2, 1, 3])
  assert.deepEqual([move(list, 0, -1), move(list, 2, 1), list], [[1, 2, 3], [1, 2, 3], [1, 2, 3]])
})
