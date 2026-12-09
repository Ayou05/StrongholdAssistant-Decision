import assert from 'node:assert/strict'
import test from 'node:test'
import { miracleRefreshTier } from '../src/lib/shopRuleContext.ts'

const economy = { round: 8, level: 5 }
const miracle = { id: 'mira', level: 2, layers: 100, round: 8, at: '2026-12-08T00:00:00Z' }

test('only current-round, stage-two 100-layer miracle promises the current shop tier', () => {
  assert.equal(miracleRefreshTier([miracle], economy), 5)
  assert.equal(miracleRefreshTier([{ ...miracle, level: 1 }], economy), null)
  assert.equal(miracleRefreshTier([{ ...miracle, layers: 99 }], economy), null)
  assert.equal(miracleRefreshTier([{ ...miracle, round: 7 }], economy), null)
  assert.equal(miracleRefreshTier([{ ...miracle, level: null }], economy), null)
  assert.equal(miracleRefreshTier([{ ...miracle, id: 'other' }], economy), null)
  assert.equal(miracleRefreshTier([miracle], { ...economy, level: 6 }), 6)
})
