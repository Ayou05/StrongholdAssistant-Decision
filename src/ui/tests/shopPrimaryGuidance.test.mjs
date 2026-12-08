import assert from 'node:assert/strict'
import test from 'node:test'
import { shopPrimaryGuidance } from '../src/lib/shopPrimaryGuidance.ts'

const step = (kind, reason) => ({ kind, reason })
const action = kind => ({ kind, shopSlot: kind === 'buy' ? 1 : null, targetId: kind === 'buy' ? 'known' : null })
const ledger = moneyAfter => ({ moneyBefore: 10, moneyAfter, actionCost: 10 - moneyAfter, upgradeCost: 7, heldCopies: null })

test('planned upgrade leads when a model purchase would spend its budget', () => {
  assert.equal(shopPrimaryGuidance(step('upgrade'), action('buy'), ledger(6), 7), 'manual')
  assert.equal(shopPrimaryGuidance(step('upgrade'), action('refresh'), ledger(10), 7), 'manual')
  assert.equal(shopPrimaryGuidance(step('upgrade'), action('buy'), null, 7), 'manual')
  assert.equal(shopPrimaryGuidance(step('upgrade'), action('buy'), ledger(7), 7), 'model')
})

test('carry reserve and bench capacity override only the conflicting model action', () => {
  assert.equal(shopPrimaryGuidance(step('hold', 'carry'), action('buy'), ledger(4), null), 'manual')
  assert.equal(shopPrimaryGuidance(step('hold', 'carry'), action('buy'), ledger(6), null), 'model')
  assert.equal(shopPrimaryGuidance(step('hold', 'carry'), action('refresh'), ledger(10), null), 'model')
  assert.equal(shopPrimaryGuidance(step('hold', 'carry'), action('buy'), null, null), 'manual')
  assert.equal(shopPrimaryGuidance(step('hold', 'bench'), action('buy'), ledger(6), null), 'manual')
  assert.equal(shopPrimaryGuidance(step('hold', 'bench'), action('upgrade'), ledger(3), null), 'model')
  assert.equal(shopPrimaryGuidance(step('hold', 'capacity'), action('refresh'), ledger(9), null), 'manual')
  assert.equal(shopPrimaryGuidance(step('hold', 'capacity'), action('buy'), ledger(8), null), 'manual')
  assert.equal(shopPrimaryGuidance(step('hold', 'capacity'), action('upgrade'), ledger(3), null), 'model')
})

test('model remains the main recommendation for ordinary choices', () => {
  assert.equal(shopPrimaryGuidance(step('buy'), action('buy'), ledger(7), null), 'model')
  assert.equal(shopPrimaryGuidance(step('refresh'), action('buy'), ledger(7), null), 'model')
  assert.equal(shopPrimaryGuidance(step('buy'), null, null, null), 'manual')
  assert.equal(shopPrimaryGuidance(null, action('buy'), ledger(7), null), 'model')
})

test('a confirmed level-five promotion search can lead over an immediate model upgrade', () => {
  assert.equal(shopPrimaryGuidance(step('refresh', 'promotion_search'), action('upgrade'), ledger(1), 9), 'manual')
  assert.equal(shopPrimaryGuidance(step('refresh', 'promotion_search'), action('buy'), ledger(7), 9), 'model')
})
