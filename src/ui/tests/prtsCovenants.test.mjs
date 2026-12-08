import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { prtsCovenantId, prtsCovenantIds } from '../src/lib/prtsCovenants.ts'

const reference = JSON.parse(readFileSync(new URL('../../../data/prts_operator_reference.json', import.meta.url)))
const catalog = JSON.parse(readFileSync(new URL('../src/lib/mock/catalog.json', import.meta.url)))
const known = new Set(catalog.covenants.map((c) => c.id))

test('PRTS covenant IDs resolve to the sidebar catalog before display or filtering', () => {
  assert.equal(prtsCovenantId('arcaneShip', known), 'arcane')
  assert.equal(prtsCovenantId('arcane', known), 'arcane')
  assert.deepEqual(prtsCovenantIds(['arcaneShip', 'skillfulShip', 'arcaneShip'], known), ['arcane', 'skillful'])
  assert.equal(prtsCovenantId('unknownShip', known), null)
})

test('every covenant in the bundled PRTS operator reference has a visible catalog match', () => {
  const sourceIds = [...new Set(reference.operators.flatMap((operator) => operator.covenants))]
  assert.ok(sourceIds.length >= 20)
  assert.deepEqual(sourceIds.filter((id) => prtsCovenantId(id, known) === null), [])
})
