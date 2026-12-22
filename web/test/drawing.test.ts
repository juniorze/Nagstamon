import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getExtent, getScale, makeEdge, tellNumbers, tickEvery } from '../src/drawing.ts'

test('a map is as large as its picture and whatever is beside it', () => {
  assert.deepEqual(getExtent({ width: 40, height: 30 }, [{ x: 900, y: 20 }, { points: [[1, 2], [50, 600]] }]), { width: 1060, height: 640 })
  assert.deepEqual(getExtent({ width: 2000, height: 1000 }, [{ x: 10, y: 10 }]), { width: 2000, height: 1000 })
  assert.deepEqual(getExtent(null, []), { width: 320, height: 160 })
})

test('it fits to the page, but is neither blown up nor too small', () => {
  assert.equal(getScale(null, 500, 1000, 0.1), 0.5)
  assert.equal(getScale(null, 5000, 1000, 0.1), 1)
  assert.equal(getScale(null, 50, 1000, 0.6), 0.6)
  assert.equal(getScale(2, 500, 1000, 0.1), 2)
})

test('an edge goes from the lower side of who needs to the upper side of what is needed', () => {
  assert.match(makeEdge({ x: 0, y: 0 }, { x: 200, y: 100 }, 160, 44), /^M80 44C.* 280 100$/)
  // in a circle it goes back up at the side
  assert.match(makeEdge({ x: 0, y: 100 }, { x: 0, y: 0 }, 160, 44), /^M160 122C.* 160 22$/)
  assert.match(makeEdge({ x: 0, y: 0 }, { x: 200, y: 0 }, 160, 44), /^M80 44C.* 280 44$/)
})

test('a long edge goes through a gap, never behind a card it has nothing to do with', () => {
  const cards = [{ x: 0, y: 100 }, { x: 200, y: 100 }, { x: 400, y: 100 }]
  const path = makeEdge({ x: 200, y: 0 }, { x: 200, y: 200 }, 160, 44, cards), x = Number(path.match(/L(\S+) 144/)![1])
  assert.ok(cards.every(card => x < card.x || x > card.x + 160), path)
  assert.match(path, / 280 200$/)
  // nothing in the way
  assert.match(makeEdge({ x: 200, y: 0 }, { x: 200, y: 200 }, 160, 44, [{ x: 600, y: 100 }]), /L280 144/)
})

test('the axis ends at a round number which is not below the highest one', () => {
  assert.deepEqual([0, 1, 3, 7, 12, 61, 100, 1234].map(tellNumbers), [1, 1, 4, 10, 20, 100, 100, 2000])
})

test('there are never more than some labels', () => {
  for (const number of [1, 7, 24, 28, 85]) assert.ok(Math.ceil(number / tickEvery(number)) <= 8, String(number))
  assert.equal(tickEvery(7), 1)
})
