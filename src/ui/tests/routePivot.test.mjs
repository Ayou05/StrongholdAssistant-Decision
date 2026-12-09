import assert from 'node:assert/strict'
import test from 'node:test'
import { advanceRouteMemory, consecutiveRouteMisses, recordRouteShop, routeMemoryAfterMatch, routePivot } from '../src/lib/routePivot.ts'

const route = (id, { owned = 0, needed = 4, keyOwned = 0, keyVisible = 0, keyOffers = 0, offers = [], keyOfferSlots = [], status = 'candidate', globalOnly = false } = {}) => ({
  lineup: { id, name: id }, assessment: { status, globalOnly }, autoApproved: true,
  owned, needed, keyOwned, keyVisible, keyOffers, keyOfferSlots, offers,
})
const offer = (shopSlot, name, price, affordable = true) => ({ shopSlot, name, price, affordable })
const facts = (offers, overrides = {}) => ({
  targetLineupId: '原路线', money: 6, rosterFresh: true, shelfComplete: true,
  visibleOffers: offers, thirdCopies: [], routeCards: [], ...overrides,
})

test('a core in the next complete shop keeps the original route', () => {
  const first = [offer(0, '拜松', 2), offer(1, '灰喉', 3)]
  const second = [offer(0, '原路线核心', 4), offer(1, '灰喉', 3)]
  const routes = [route('原路线', { owned: 1, keyOwned: 1, keyOffers: 1, offers: [second[0]] }),
    route('备选路线', { owned: 2, keyOwned: 1, keyOffers: 1, keyOfferSlots: [1], offers: [second[1]] })]
  let seen = recordRouteShop([], 1, first, 0)
  seen = recordRouteShop(seen, 2, second, 1)
  assert.equal(consecutiveRouteMisses(seen), 0)
  assert.equal(routePivot(routes, '原路线', facts(second), 6, 0), null)
})

test('two fully read shops without a core can suggest an evidenced alternative', () => {
  // Names and slots come from the regulation-12 screenshot; route, holdings,
  // cash in the pivot check and second shelf are controlled continuations.
  const first = [offer(1, '霜叶', 2), offer(2, '陨星', 2), offer(3, '深靛', 2)]
  const second = [offer(0, '灰喉', 3), offer(1, '备选核心', 4)]
  const routes = [route('原路线', { owned: 1, needed: 4, keyOwned: 0 }),
    route('备选路线', { owned: 2, needed: 4, keyOwned: 0, keyOffers: 1, keyOfferSlots: [1], offers: [second[1]] })]
  let seen = recordRouteShop([], 1, first, 0)
  assert.equal(routePivot(routes, '原路线', facts(first), 6, consecutiveRouteMisses(seen)), null)
  seen = recordRouteShop(seen, 2, second, 0)
  assert.equal(consecutiveRouteMisses(seen), 2)
  const result = routePivot(routes, '原路线', facts(second), 6, consecutiveRouteMisses(seen))
  assert.equal(result?.route.lineup.id, '备选路线')
  assert.equal(result?.offer?.name, '备选核心')
  assert.equal(result?.reason, 'stalled')
  assert.equal(recordRouteShop(seen, 2, [...second].reverse(), 0).length, 2)
})

test('a route requiring an unreviewed PRTS operator can pivot only to a verified alternative', () => {
  const key = offer(1, '备选核心', 3)
  const original = { ...route('原路线', { owned: 1 }), recommendable: false }
  const unsafe = { ...route('另一待验证路线', { owned: 3, keyOffers: 1, keyOfferSlots: [1], offers: [key] }),
    recommendable: false }
  const verified = { ...route('备选路线', { owned: 2, keyOffers: 1, keyOfferSlots: [1], offers: [key] }),
    recommendable: true }
  const result = routePivot([original, unsafe, verified], '原路线', facts([key], { benchFull: false }), 6, 0)
  assert.equal(result?.route.lineup.id, '备选路线')
  assert.equal(result?.reason, 'unreviewed')
})

test('a replacement guide with its own review problem is not a one-click pivot', () => {
  const key = offer(1, '备选核心', 3)
  const original = route('原路线', { status: 'blocked' })
  const questionable = route('本局策略不同', { owned: 3, keyOfferSlots: [1], offers: [key], status: 'needs_review' })
  assert.equal(routePivot([original, questionable], '原路线', facts([key], { benchFull: false }), 6, 0), null)
  const unreadBansOnly = route('禁用待确认', { owned: 2, keyOfferSlots: [1], offers: [key],
    status: 'needs_review', globalOnly: true })
  const provisional = routePivot([original, questionable, unreadBansOnly], '原路线',
    facts([key], { benchFull: false }), 6, 0)
  assert.equal(provisional?.route.lineup.id, '禁用待确认')
  assert.equal(provisional?.reason, 'blocked')
  assert.equal(provisional?.route.assessment.globalOnly, true)
})

test('an unpublished imported guide stays available to inspect but never becomes an automatic pivot', () => {
  const key = offer(1, '攻略核心', 3)
  const original = route('原路线', { status: 'blocked' })
  const imported = { ...route('森空岛攻略', { owned: 3, keyOfferSlots: [1], offers: [key] }),
    autoApproved: false }
  assert.equal(routePivot([original, imported], '原路线', facts([key], { benchFull: false }), 6, 0), null)
  const published = { ...imported, autoApproved: true }
  assert.equal(routePivot([original, published], '原路线', facts([key], { benchFull: false }), 6, 0)?.route.lineup.id,
    '森空岛攻略')
})

test('a visible but unaffordable original key is not counted as a missed shop', () => {
  const first = [offer(1, '霜叶', 2), offer(2, '陨星', 2), offer(3, '深靛', 2)]
  const second = [offer(0, '备选核心', 3)]
  const third = [offer(0, '原路线核心', 7, false), offer(1, '备选核心', 3)]
  let memory = { id: '', keyOwned: null, observations: [] }
  memory = advanceRouteMemory(memory, '规程12|原路线', 1, first, 0, 0)
  memory = advanceRouteMemory(memory, '规程12|原路线', 2, second, 0, 0)
  assert.equal(consecutiveRouteMisses(memory.observations), 2)
  memory = advanceRouteMemory(memory, '规程12|原路线', 3, third, 0, 1)
  assert.equal(consecutiveRouteMisses(memory.observations), 0)
  const routes = [route('原路线', { owned: 1, keyVisible: 1, offers: [third[0]] }),
    route('备选路线', { owned: 2, keyVisible: 1, keyOffers: 1, keyOfferSlots: [1], offers: [third[1]] })]
  assert.equal(routePivot(routes, '原路线', facts(third), 6, 2), null)
  assert.equal(routePivot(routes, '原路线', facts(third), 6, 0), null)
})

test('a known third copy or incomplete shelf prevents a premature pivot', () => {
  const current = [offer(1, '第三张', 3), offer(2, '备选核心', 4)]
  const routes = [route('原路线', { owned: 1 }),
    route('备选路线', { owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [current[1]] })]
  assert.equal(routePivot(routes, '原路线', facts(current, { shelfComplete: false }), 6, 3), null)
  assert.equal(routePivot(routes, '原路线', facts(current, { money: 5 }), 6, 3), null)
  assert.equal(routePivot(routes, '原路线', facts(current, {
    thirdCopies: [{ shopSlot: 1, name: '第三张', price: 3 }], routeCards: [{ shopSlot: 1, name: '第三张', price: 3 }],
  }), 6, 3), null)
})

test('same-slot same-price old copy hint does not suppress a pivot or claim bench space', () => {
  const key = offer(2, '备选关键卡', 4)
  const routes = [route('原路线'), route('备选路线', { owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [key] })]
  const stale = facts([key], { benchFull: true, thirdCopies: [{ shopSlot: 2, name: '旧牌', price: 4, normalCopies: 2 }],
    routeCards: [{ shopSlot: 2, name: '备选关键卡', price: 4 }] })
  const result = routePivot(routes, '原路线', stale, 6, 2)
  assert.equal(result?.step.kind, 'hold')
  assert.equal(result?.step.title, '先处理整备区空位')
  assert.match(result?.step.note ?? '', /剩余资金在本轮结束时清零/)
})

test('a route pivot that would block an affordable upgrade says to upgrade now', () => {
  const key = offer(2, '备选关键卡', 4)
  const routes = [route('原路线'), route('备选路线', {
    owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [key],
  })]
  const result = routePivot(routes, '原路线', facts([key], { benchFull: false }), 6, 2,
    { upgrade: { level: 4, cost: 5 }, sharedBonds: () => [] })
  assert.equal(result?.step.kind, 'upgrade')
  assert.equal(result?.step.title, '先升到 4 级')
  assert.match(result?.step.note ?? '', /买备选关键卡后只余 2/)
})

test('a banned or unreviewed target takes a visible replacement key before its old upgrade plan', () => {
  const key = offer(2, '备选关键卡', 4)
  const replacement = route('备选路线', {
    owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [key],
  })
  for (const original of [route('原路线', { status: 'blocked' }),
    { ...route('原路线'), recommendable: false }]) {
    const result = routePivot([original, replacement], '原路线', facts([key], { benchFull: false }), 6, 0,
      { upgrade: { level: 4, cost: 5 }, sharedBonds: () => [] })
    assert.equal(result?.step.kind, 'buy')
    assert.equal(result?.step.title, '买第 3 格的备选关键卡')
    assert.match(result?.step.note ?? '', /升本需 5.*升本顺延/)
  }
  const active = routePivot([route('原路线'), replacement], '原路线', facts([key], { benchFull: false }), 6, 2,
    { upgrade: { level: 4, cost: 5 }, sharedBonds: () => [] })
  assert.equal(active?.step.kind, 'upgrade')
})

test('an unaffordable upgrade never makes ordinary cash a reserve', () => {
  const key = offer(2, '备选关键卡', 4)
  const routes = [route('原路线'), route('备选路线', {
    owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [key],
  })]
  const result = routePivot(routes, '原路线', facts([key], { benchFull: false }), 6, 2,
    { upgrade: { level: 5, cost: 8 }, sharedBonds: () => [] })
  assert.equal(result?.step.kind, 'buy')
})

test('carry money is described only for a carry strategy', () => {
  const key = offer(2, '备选关键卡', 2)
  const routes = [route('原路线'), route('备选路线', {
    owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [key],
  })]
  const result = routePivot(routes, '原路线', facts([key], { benchFull: false }), 6, 2,
    { carryFunds: true, sharedBonds: () => [] })
  assert.equal(result?.step.kind, 'hold')
  assert.equal(result?.step.title, '先留住利滚利资金')
  assert.match(result?.step.note ?? '', /继承到下回合/)
})

test('a pivot points at the alternative key card, not the first ordinary member', () => {
  const ordinary = offer(0, '备选普通成员', 2)
  const key = offer(2, '备选关键卡', 4)
  const routes = [route('原路线', { owned: 1 }),
    route('备选路线', { owned: 2, keyOffers: 1, keyOfferSlots: [2], offers: [ordinary, key] })]
  const result = routePivot(routes, '原路线', facts([ordinary, key]), 6, 2)
  assert.equal(result?.offer?.shopSlot, 2)
  assert.equal(result?.offer?.name, '备选关键卡')
})

test('the route memory ignores repeated frames and clears when a key is acquired or the round resets', () => {
  const first = [offer(0, '拜松', 2)]
  const second = [offer(0, '灰喉', 3)]
  let memory = { id: '', keyOwned: null, observations: [] }
  memory = advanceRouteMemory(memory, 'run|原路线', 1, first, 0, 0)
  assert.equal(advanceRouteMemory(memory, 'run|原路线', 1, first, 0, 0), memory)
  memory = advanceRouteMemory(memory, 'run|原路线', 2, second, 0, 0)
  assert.equal(consecutiveRouteMisses(memory.observations), 2)
  memory = advanceRouteMemory(memory, 'run|原路线', 2, null, null, 0)
  assert.equal(consecutiveRouteMisses(memory.observations), 2)
  memory = advanceRouteMemory(memory, 'run|原路线', 2, second, 1, 0)
  assert.equal(consecutiveRouteMisses(memory.observations), 1)
  memory = advanceRouteMemory(memory, 'run|原路线', 1, first, 1, 0)
  assert.equal(consecutiveRouteMisses(memory.observations), 1)
})

test('buying from a bad shelf does not count twice towards switching routes', () => {
  const cards = [offer(1, '烛煌', 4), offer(2, '棘刺', 4), offer(3, '引星棘刺', 4)]
  const initial = recordRouteShop([], 6, cards, 0)
  const afterPurchase = recordRouteShop(initial, 6, cards.slice(1), 0)
  assert.equal(consecutiveRouteMisses(afterPurchase), 1)
  const refreshed = recordRouteShop(afterPurchase, 6, [offer(1, '灰喉', 2), ...cards.slice(1)], 0)
  assert.equal(consecutiveRouteMisses(refreshed), 2)
})

test('a new match with the same conditions starts with no missed shops', () => {
  const old = advanceRouteMemory({ id: '', keyOwned: null, observations: [] },
    '规程12|同样的首领与策略|原路线', 1, [offer(1, '非核心', 2)], 0, 0)
  assert.equal(consecutiveRouteMisses(old.observations), 1)
  const cleared = routeMemoryAfterMatch(old, 1, null)
  assert.deepEqual(cleared, { id: '', keyOwned: null, observations: [] })
  const fresh = advanceRouteMemory(cleared, '规程12|同样的首领与策略|原路线',
    1, [offer(2, '另一张非核心', 3)], 0, 0)
  assert.equal(consecutiveRouteMisses(fresh.observations), 1)
  assert.equal(routeMemoryAfterMatch(old, 1, 1), old)
  assert.equal(routeMemoryAfterMatch(cleared, null, null), cleared)
})

test('an unchanged frozen shelf across rounds is one miss, but a changed shelf is another', () => {
  const shelf = [offer(1, '非核心', 2), offer(2, '另一张', 3)]
  let memory = recordRouteShop([], 4, shelf, 0)
  memory = recordRouteShop(memory, 5, [...shelf].reverse(), 0)
  assert.equal(consecutiveRouteMisses(memory), 1)
  memory = recordRouteShop(memory, 5, [shelf[0], offer(2, '新刷到的牌', 3)], 0)
  assert.equal(consecutiveRouteMisses(memory), 2)
})

test('a verified defense step wins over a bench-only bridge purchase', () => {
  const key = offer(2, '备选核心', 4)
  const routes = [route('原路线'), route('备选路线', { owned: 1, keyOffers: 1, keyOfferSlots: [2], offers: [key] })]
  const defense = { ready: true, title: '测试调位', note: '测试推演 2 → 1' }
  const decide = option => routePivot(routes, '原路线', facts([key], { benchFull: false }), 6, 2,
    { sharedBonds: () => [], defense: option })
  assert.equal(decide(defense).step.kind, 'move')
  assert.equal(decide({ ...defense, ready: false }).step.kind, 'buy')
  assert.equal(decide(null).step.kind, 'buy')
})
