import test from 'node:test'
import assert from 'node:assert/strict'
import { prtsReferenceCheckDue } from '../src/lib/prtsReferenceSchedule.ts'

test('catalog checks again while the assistant remains open', () => {
  const checkedAt = Date.parse('2026-12-09T12:00:00Z')
  assert.equal(prtsReferenceCheckDue(false, 0, null, checkedAt), true)
  assert.equal(prtsReferenceCheckDue(true, checkedAt, 'current', checkedAt + 60 * 60_000), false)
  assert.equal(prtsReferenceCheckDue(true, checkedAt, 'current', checkedAt + 2 * 60 * 60_000), true)
  assert.equal(prtsReferenceCheckDue(true, checkedAt, 'unavailable', checkedAt + 9 * 60_000), false)
  assert.equal(prtsReferenceCheckDue(true, checkedAt, 'unavailable', checkedAt + 10 * 60_000), true)
  assert.equal(prtsReferenceCheckDue(true, checkedAt, 'current', checkedAt + 1, true), true)
})
