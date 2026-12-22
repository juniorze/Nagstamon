import assert from 'node:assert/strict'
import { test } from 'node:test'
import { sendConfirmed } from '../src/api.ts'

test('Nagstamon goes on only with the questions which were confirmed', async () => {
  const sent: unknown[] = [], answers = [{ question: 'Sure?' }, { question: 'Really?' }, { note: 'done' }]
  const send = async (_path: string, body: Record<string, unknown>) => { sent.push(structuredClone(body.confirmed)); return answers[sent.length - 1]! }
  assert.deepEqual(await sendConfirmed('/x', { values: 1 }, async () => true, send), { note: 'done' })
  assert.deepEqual(sent, [[], ['Sure?'], ['Sure?', 'Really?']])
})

test('without a yes nothing more is sent', async () => {
  let number = 0
  const send = async () => { number++; return { question: 'Sure?' } }
  assert.equal(await sendConfirmed('/x', {}, async () => false, send), null)
  assert.equal(number, 1)
})
