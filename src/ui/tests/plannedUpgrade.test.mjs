import assert from 'node:assert/strict'
import test from 'node:test'
import { dueLineupUpgrade } from '../src/lib/plannedUpgrade.ts'

test('a missed upgrade plan remains due and advances one target at a time', () => {
  const plan = [{ round: 4, level: 5 }, { round: 6, level: 6 }]
  assert.deepEqual(dueLineupUpgrade(plan, 7, 4), plan[0])
  assert.deepEqual(dueLineupUpgrade(plan, 7, 5), plan[1])
  assert.equal(dueLineupUpgrade(plan, 7, 6), null)
})

test('no level or a future plan cannot produce an actionable upgrade', () => {
  const plan = [{ round: 4, level: 6 }]
  assert.equal(dueLineupUpgrade(plan, 3, 4), null)
  assert.equal(dueLineupUpgrade(plan, 4, null), null)
  assert.equal(dueLineupUpgrade(undefined, 4, 4), null)
})
