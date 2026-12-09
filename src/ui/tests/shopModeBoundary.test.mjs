import assert from 'node:assert/strict'
import test from 'node:test'
import { actionableShopStep, standardSoloShopMode } from '../src/lib/shopEvidence.ts'

test('only reviewed single-player regulations allow current shop action guidance', () => {
  for (const id of ['mode_single_1', 'mode_single_12', 'mode_single_20'])
    assert.equal(standardSoloShopMode(id), true, id)
  for (const id of [null, '', 'mode_single_funny', 'mode_single_0', 'mode_single_21',
    'mode_multi_funny', 'mode_multi_normal', 'mode_multi_hard', 'mode_multi_abyss',
    'mode_single_12_other'])
    assert.equal(standardSoloShopMode(id), false, String(id))
})

test('direct shop action stops when the route or operator is no longer verified', () => {
  const known = { charId: 'char_1', name: '甲' }
  const displayOnly = { charId: 'char_2', name: '乙', obtain: 'PRTS 图鉴已收录，游戏识别待验证' }
  const buy = { kind: 'buy', shopSlot: 2, targetId: 'char_1' }
  const facts = { shelfComplete: true, rosterFresh: true, benchFull: false,
    visibleOffers: [{ shopSlot: 2, name: '甲', price: 3 }], thirdCopies: [], secondCopies: [] }
  assert.equal(actionableShopStep(buy, true, [known, displayOnly], facts), buy)
  assert.equal(actionableShopStep(buy, false, [known, displayOnly], facts), null)
  assert.equal(actionableShopStep({ ...buy, targetId: 'char_2' }, true, [known, displayOnly], facts), null)
  assert.equal(actionableShopStep({ ...buy, targetId: 'missing' }, true, [known, displayOnly], facts), null)
  assert.equal(actionableShopStep({ ...buy, shopSlot: null }, true, [known], facts), null)
  assert.equal(actionableShopStep({ ...buy, shopSlot: 6 }, true, [known], facts), null)
  assert.equal(actionableShopStep(buy, true, [known], null), null)
  const upgrade = { kind: 'upgrade', shopSlot: null, targetId: null }
  assert.equal(actionableShopStep(upgrade, true, [known], null), upgrade)
})

test('a live model purchase needs an open slot or a matching immediate promotion', () => {
  const known = { charId: 'char_1', name: '甲' }
  const buy = { kind: 'buy', shopSlot: 2, targetId: 'char_1' }
  const facts = { shelfComplete: true, rosterFresh: true, benchFull: null,
    visibleOffers: [{ shopSlot: 2, name: '甲', price: 3 }], thirdCopies: [], secondCopies: [] }
  assert.equal(actionableShopStep(buy, true, [known], facts), null)
  assert.equal(actionableShopStep(buy, true, [known], { ...facts, benchFull: false }), buy)
  assert.equal(actionableShopStep(buy, true, [known], { ...facts, benchFull: true }), null)
  const third = { ...facts, thirdCopies: [{ shopSlot: 2, targetId: 'char_1', name: '甲',
    price: 3, normalCopies: 2 }] }
  assert.equal(actionableShopStep(buy, true, [known], third), buy)
  assert.equal(actionableShopStep(buy, true, [known], { ...third,
    visibleOffers: [{ shopSlot: 2, name: '甲', price: 4 }] }), null)
})
