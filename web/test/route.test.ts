import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getKeyOf, getPage, PAGES } from '../src/route.ts'

test('an address leads to its page, an unknown one to the alerts', () => {
  for (const { id } of PAGES) assert.equal(getPage(`#${id}`), id)
  for (const hash of ['', '#', '#nothing', '#key=abc', '#toString']) assert.equal(getPage(hash), 'alerts')
})

test('the key of the menu is found', () => {
  assert.equal(getKeyOf('#key=a_b-c'), 'a_b-c')
  assert.equal(getKeyOf('#history'), null)
})
