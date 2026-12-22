import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getParents, getPaths, isShown } from '../src/tree.ts'

const NAMES = ['Shop', 'production', 'web', 'db', 'Bank', 'production'], INDENTS = [0, 1, 2, 2, 0, 1]

test('rows below a closed one are hidden, its neighbours are not', () => {
  const paths = getPaths(NAMES, INDENTS), closed = new Set([paths[1]!])
  assert.deepEqual(paths.map(path => isShown(path, closed)), [true, true, false, false, true, true])
  assert.deepEqual(paths.map(path => isShown(path, new Set([paths[0]!]))), [true, false, false, false, true, true])
  assert.equal(new Set(paths).size, NAMES.length)
})

test('only rows with something below can be closed', () => {
  assert.deepEqual(getParents(INDENTS), [true, true, false, false, true, false])
})
