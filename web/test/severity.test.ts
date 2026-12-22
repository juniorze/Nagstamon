import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { ROW_HEIGHTS } from '../src/density.ts'
import { getSeverity } from '../src/severity.ts'

test('every status of Nagstamon has its severity', () => {
  const source = readFileSync(new URL('../../Nagstamon/helpers.py', import.meta.url), 'utf8')
  const states = [.../^STATES = \[(.*?)\]/ms.exec(source)![1]!.matchAll(/'(\w+)'/g)].map(found => found[1]!)
  assert.ok(states.includes('DISASTER'))
  const unknown = states.filter(status => getSeverity(status) === 'unknown')
  assert.deepEqual(unknown.filter(status => status !== 'UNKNOWN' && status !== 'PENDING'), [])
})

test('a status which nobody knows never looks fine', () => {
  for (const status of ['', 'NEW ONE', 'constructor', 'ok ']) assert.equal(getSeverity(status), 'unknown')
})

test('the heights of the rows are the same in both places', () => {
  const tokens = readFileSync(new URL('../src/tokens.css', import.meta.url), 'utf8')
  for (const [name, height] of Object.entries(ROW_HEIGHTS)) assert.match(tokens, new RegExp(`'${name}'\\] { --row: ${height}px`))
})
