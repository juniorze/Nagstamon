import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getPossible, sendCommands } from '../src/commands.ts'
import type { Alert, Monitor } from '../src/model.ts'

const alerts = ['a', 'b', 'c'].map(host => ({ monitor: host === 'c' ? 'zabbix' : 'nagios', host, service: 'disk' }) as Alert)

test('what a monitor does not offer is left out', () => {
  const monitors = [{ name: 'nagios', actions: ['recheck'] }, { name: 'zabbix', actions: [] as string[] }] as Monitor[]
  assert.deepEqual(getPossible('recheck', alerts, monitors).map(alert => alert.host), ['a', 'b'])
  // only this Nagstamon knows these
  assert.equal(getPossible('stage', alerts, monitors).length, 3)
})

test('commands go one after the other, once, and every problem is told', async () => {
  const sent: string[] = []
  let running = 0
  const outcome = await sendCommands('recheck', alerts, { sticky: true }, async (path, body) => {
    assert.equal(++running, 1)
    sent.push(`${path} ${body.action} ${body.server} ${body.host} ${body.sticky}`)
    await null
    running--
    if (body.host === 'b') throw new TypeError('network')
    if (body.host === 'c') return { ok: false }
    return { ok: true }
  }, () => {})
  assert.deepEqual(sent, ['/api/action recheck nagios a true', '/api/action recheck nagios b true', '/api/action recheck zabbix c true'])
  assert.equal(outcome.done, 1)
  // neither may look as if nothing had happened
  assert.equal(outcome.problems.length, 2)
  for (const problem of outcome.problems) assert.match(problem, /look at the monitor before you repeat it/)
})

test('a refusal is told in the words of Nagstamon', async () => {
  const outcome = await sendCommands('acknowledge', alerts.slice(0, 1), {}, async () => { throw new Error('not allowed') }, () => {})
  assert.deepEqual(outcome, { done: 0, problems: ['a - disk (nagios): not allowed'] })
})
