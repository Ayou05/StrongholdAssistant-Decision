import test from 'node:test'
import assert from 'node:assert/strict'
import { confirmedAvailableCovenants, freshShopFacts, reviewedVisibleRouteCards, reviewedVisibleThirdCopy, routeFreeShopFacts, shopAdviceContext } from '../src/lib/shopEvidence.ts'
import { openShopDecision } from '../src/lib/openShopDecision.ts'

test('an unusable guide does not block a same-target, observed shop choice', () => {
  const facts = { round: 1, money: 4, targetLineupId: 'banned-guide', freeRefresh: false,
    refreshCost: 1, rosterFresh: true, benchFull: false, shelfComplete: true,
    thirdCopies: [], secondCopies: [], visibleOffers: [
      { shopSlot: 0, name: '守线甲', price: 2, affordable: true },
    ] }
  const economy = { round: 1, money: 4, level: 1, upgradeCost: 5, rule: null }
  const field = { round: 1, units: [] }
  const operators = [{ name: '守线甲', charId: 'guard', obtain: null, position: '近战', blockCount: 2,
    core: [], extra: [] }]
  const fallback = routeFreeShopFacts(facts, 'banned-guide', false)
  assert.equal(fallback?.targetLineupId, null)
  assert.equal(openShopDecision(economy, fallback, field, operators, [], new Set()).choices[0]?.kind, 'buy')
  assert.equal(routeFreeShopFacts(facts, 'banned-guide', true), null)
  assert.equal(routeFreeShopFacts(facts, 'new-guide', false), null)
  assert.equal(facts.targetLineupId, 'banned-guide')
})

test('standard-pool shop does not count a catalog-only or gray covenant as an activation', () => {
  const covenants = ['已选核心', '图鉴里有但本局未出现', '本局灰掉'].map(id => ({
    id, name: id, kind: 'core', thresholds: [2], effects: [],
  }))
  const operators = [
    { name: '场上甲', core: ['已选核心'], extra: ['图鉴里有但本局未出现', '本局灰掉'] },
    { name: '商店乙', core: ['已选核心'], extra: ['图鉴里有但本局未出现', '本局灰掉'] },
  ]
  const economy = { round: 1, money: 4, level: 1, upgradeCost: 5, rule: null }
  const facts = { round: 1, money: 4, targetLineupId: null, freeRefresh: false,
    refreshCost: 1, rosterFresh: true, benchFull: false, shelfComplete: true,
    thirdCopies: [], secondCopies: [], visibleOffers: [
      { shopSlot: 0, name: '商店乙', price: 2, affordable: true },
    ] }
  const field = { round: 1, units: [{ zone: 'board', operator: '场上甲' }] }
  const match = { covenants: [
    { id: '已选核心', incomplete: false }, { id: '本局灰掉', incomplete: true },
  ] }
  const available = confirmedAvailableCovenants(covenants, match)
  assert.deepEqual(available.map(c => c.id), ['已选核心'])
  const pick = openShopDecision(economy, facts, field, operators, available, new Set()).choices[0]
  assert.equal(pick.kind, 'buy')
  assert.match(pick.note, /已选核心/)
  assert.doesNotMatch(pick.note, /图鉴里有但本局未出现|本局灰掉/)

  const unknown = confirmedAvailableCovenants(covenants, { covenants: [] })
  const uncertain = openShopDecision(economy, facts, field, operators, unknown, new Set()).choices[0]
  assert.doesNotMatch(uncertain.note, /可激活/)
})

test('catalog-only and stale shop cards never become purchase-shaped hints', () => {
  const operators = [
    { charId: 'old', name: '已审核', obtain: null },
    { charId: 'new', name: '新图鉴', obtain: 'PRTS 图鉴已收录，游戏识别待验证' },
  ]
  const facts = { rosterFresh: true, shelfComplete: true,
    visibleOffers: [
      { shopSlot: 0, name: '新图鉴', price: 3 },
      { shopSlot: 1, name: '已审核', price: 2 },
    ],
    thirdCopies: [
      { shopSlot: 0, targetId: 'new', name: '新图鉴', price: 3, normalCopies: 2 },
      { shopSlot: 1, targetId: 'old', name: '已审核', price: 2, normalCopies: 2 },
    ],
    routeCards: [
      { shopSlot: 0, name: '新图鉴', price: 3, relation: 'key' },
      { shopSlot: 1, name: '已审核', price: 2, relation: 'tracked' },
    ],
  }
  assert.equal(reviewedVisibleThirdCopy(facts, operators)?.name, '已审核')
  assert.deepEqual(reviewedVisibleRouteCards(facts, operators).map(card => card.name), ['已审核'])
  assert.equal(reviewedVisibleThirdCopy({ ...facts, visibleOffers: [{ shopSlot: 1, name: '已审核', price: 3 }] }, operators), null)
  assert.deepEqual(reviewedVisibleRouteCards({ ...facts, rosterFresh: false }, operators), [])
})

test('shop advice context changes with decision inputs but not a repeated HUD read', () => {
  const base = { source: 'game', recognizedAt: 'start', mode: { id: 'mode_single_12' },
    strategyId: 'strategy-a', bossId: 'boss-a', enemyTypes: [], bannedOperators: [],
    bansScanned: true, covenants: [{ id: 'covenant-a', incomplete: false }],
    customPicks: [], roundEnemies: [], economy: { round: 6, money: 4, level: 2,
      upgradeCost: 5, readAt: 'first-read', rule: null, next: null, incomes: [] } }
  const key = shopAdviceContext(base)
  assert.equal(shopAdviceContext({ ...base, economy: { ...base.economy, readAt: 'second-read' } }), key)
  assert.notEqual(shopAdviceContext({ ...base, strategyId: 'strategy-b' }), key)
  assert.notEqual(shopAdviceContext({ ...base, bannedOperators: ['guard-a'] }), key)
  assert.notEqual(shopAdviceContext({ ...base, economy: { ...base.economy, level: 3 } }), key)
})

test('shop details withdraw purchase hints when the HUD read expires', () => {
  const now = Date.parse('2026-12-09T12:00:00.000Z')
  const advice = { facts: { round: 6, money: 4, visibleOffers: [{ shopSlot: 0, name: '甲', price: 2 }] } }
  const economy = { round: 6, money: 4, readAt: new Date(now - 19_999).toISOString() }
  assert.equal(freshShopFacts(advice, economy, now)?.visibleOffers?.[0].name, '甲')
  assert.equal(freshShopFacts(advice, economy, now + 1), null)
  assert.equal(freshShopFacts(advice, { ...economy, readAt: 'invalid' }, now), null)
})
