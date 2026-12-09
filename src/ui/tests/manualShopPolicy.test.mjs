import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { manualShopStep } from '../src/lib/manualShopPolicy.ts'

const economy = { round: 4, money: 10, level: 2, upgradeCost: 7 }
const due = { round: 4, level: 3 }
const card = (name, relation, price, shopSlot = 0) => ({ name, relation, price, shopSlot })
const facts = (money, cards, thirds = []) => ({ money, freeRefresh: false, rosterFresh: true,
  shelfComplete: true, benchFull: false, routeCards: cards, thirdCopies: thirds,
  visibleOffers: cards.map(card => ({ shopSlot: card.shopSlot, name: card.name, price: card.price, affordable: card.price <= money })) })

test('buys the target key card when the planned upgrade still fits afterward', () => {
  const result = manualShopStep(facts(10, [card('关键卡', 'key', 3)]), economy, due, true, new Set(), new Set(['关键卡']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /买后仍够升本/)
})

test('a level-six plan at level four quotes only the next upgrade click', () => {
  const plan = { round: 4, level: 6 }
  const four = { ...economy, level: 4, money: 10, upgradeCost: 8 }
  const first = manualShopStep(facts(10, []), four, plan, true, new Set(), new Set())
  assert.equal(first?.kind, 'upgrade')
  assert.equal(first.title, '先升到 5 级')
  assert.match(first.note, /目标是 6 级，先升一级.*这次升级需 8，升后余 2/)
  const five = manualShopStep(facts(10, []), { ...four, level: 5 }, plan, true, new Set(), new Set())
  assert.equal(five?.title, '先升到 6 级')
  assert.equal(manualShopStep(facts(10, []), { ...four, level: 6 }, plan, true,
    new Set(), new Set())?.kind, undefined)
})

test('a real low-tier card outside the saved lineup can complete two observed bonds', () => {
  // The three names and prices on this shelf come from the saved regulation-12
  // first-shop frame. 霜叶 and 波登可 on the board are a controlled follow-up,
  // not something that first frame proves.
  const raw = JSON.parse(readFileSync(new URL('../../../data/operators.json', import.meta.url)))
  const ids = JSON.parse(readFileSync(new URL('../../../data/covenant_ids.json', import.meta.url)))
  const rawBonds = JSON.parse(readFileSync(new URL('../../../data/covenants.json', import.meta.url)))
  const operators = raw.operators.filter(op => ['霜叶', '波登可', '陨星', '深靛'].includes(op.name)).map(op => ({
    name: op.name, core: op.coreCovenants.map(name => ids[name]),
    extra: op.additionalCovenants.map(name => ids[name]),
  }))
  const covenants = rawBonds.covenants.filter(c => ['灵巧', '迅捷'].includes(c.name)).map(c => ({
    id: ids[c.name], name: c.name, thresholds: [c.activateCount],
  }))
  const shop = { ...facts(10, [card('深靛', 'tracked', 2, 3)]), round: 4,
    visibleOffers: [
      { shopSlot: 1, name: '霜叶', price: 2, affordable: true },
      { shopSlot: 2, name: '陨星', price: 2, affordable: true },
      { shopSlot: 3, name: '深靛', price: 2, affordable: true },
    ] }
  const context = { deployedNames: new Set(['霜叶', '波登可']), operators, covenants, blockedBonds: new Set() }
  const decide = (offered = shop, bondContext = context, stage = new Set(['深靛'])) =>
    manualShopStep(offered, economy, due, true, new Set(['霜叶', '波登可']), stage,
      new Set(), null, new Set(), bondContext)
  const choice = decide()
  assert.deepEqual([choice?.kind, choice?.reason, choice?.shopSlot], ['buy', 'bond', 2])
  assert.match(choice.note, /所选阵容未列这张.*「灵巧」.*「迅捷」/)
  assert.match(choice.note, /花 2，余 8.*买后仍够升本/)
  assert.match(choice.note, /守线效果未估算/)
  assert.match(choice.alternative.title, /先升到 3 级/)
  assert.equal(decide(shop, null)?.kind, 'upgrade')
  assert.equal(decide(shop, { ...context, blockedBonds: new Set([ids['迅捷']]) })?.kind, 'upgrade')
  assert.equal(decide({ ...shop, rosterFresh: false }), null)
  assert.equal(decide({ ...shop, visibleOffers: shop.visibleOffers.map(offer =>
    offer.shopSlot === 2 ? { ...offer, name: '别的牌' } : offer) })?.kind, 'upgrade')
  const key = { ...shop, routeCards: [card('深靛', 'key', 2, 3)] }
  assert.equal(decide(key, context, new Set(['深靛']))?.shopSlot, 3)
  const shortCash = manualShopStep(shop, { ...economy, upgradeCost: 12 }, due, true,
    new Set(['霜叶', '波登可']), new Set(['深靛']), new Set(), null, new Set(), context)
  assert.match(shortCash.note, /买后还差 4/)
  assert.doesNotMatch(shortCash.note, /仍够升本/)
})

test('PRTS named operating bonds count distinct confirmed reserve members; ordinary bonds still need deployment', () => {
  const operators = [
    { name: '场上甲', core: ['mira', 'visi', 'swift'], extra: [] },
    { name: '整备乙', core: ['mira', 'visi', 'swift'], extra: [] },
    { name: '新卡', core: ['mira', 'visi', 'swift'], extra: [] },
  ]
  const covenants = [
    { id: 'mira', name: '奇迹', thresholds: [3] },
    { id: 'visi', name: '远见', thresholds: [3] },
    { id: 'swift', name: '迅捷', thresholds: [3] },
  ]
  const context = { deployedNames: new Set(['场上甲']), benchNames: new Set(['整备乙']),
    operators, covenants, blockedBonds: new Set() }
  const observed = { ...facts(10, []), visibleOffers: [
    { shopSlot: 2, name: '新卡', price: 2, affordable: true },
  ] }
  const decide = (bonds) => manualShopStep(observed, economy, due, true,
    new Set(['场上甲', '整备乙']), new Set(), new Set(), null, new Set(), bonds)
  const choice = decide(context)
  assert.deepEqual([choice?.kind, choice?.shopSlot], ['buy', 2])
  assert.match(choice.note, /买入整备区即可达到「奇迹」、「远见」的人数门槛/)
  assert.doesNotMatch(choice.note, /迅捷/)
  assert.equal(decide({ ...context, benchNames: new Set() })?.kind, 'upgrade')
  assert.equal(decide({ ...context, blockedBonds: new Set(['visi', 'mira']) })?.kind, 'upgrade')
  assert.equal(decide({ ...context, benchNames: new Set(['场上甲']) })?.kind, 'upgrade')
  const oneImmediate = decide({ ...context, blockedBonds: new Set(['visi', 'swift']) })
  assert.equal(oneImmediate?.kind, 'buy')
  assert.match(oneImmediate.note, /买入整备区即可达到「奇迹」的人数门槛/)
})

test('one reserve-active bond does not outrank a card completing two board bonds', () => {
  const operators = [
    { name: '场上甲', core: ['swift', 'agile'], extra: [] },
    { name: '整备乙', core: ['mira'], extra: [] },
    { name: '运营卡', core: ['mira'], extra: [] },
    { name: '守线卡', core: ['swift', 'agile'], extra: [] },
  ]
  const context = { deployedNames: new Set(['场上甲']), benchNames: new Set(['整备乙']),
    operators, covenants: [
      { id: 'mira', name: '奇迹', thresholds: [2] },
      { id: 'swift', name: '迅捷', thresholds: [2] },
      { id: 'agile', name: '灵巧', thresholds: [2] },
    ], blockedBonds: new Set() }
  const observed = { ...facts(10, []), visibleOffers: [
    { shopSlot: 1, name: '运营卡', price: 1, affordable: true },
    { shopSlot: 2, name: '守线卡', price: 2, affordable: true },
  ] }
  const choice = manualShopStep(observed, economy, due, true,
    new Set(['场上甲', '整备乙']), new Set(), new Set(), null, new Set(), context)
  assert.equal(choice?.shopSlot, 2)
  assert.match(choice.note, /上场后可达到「迅捷」、「灵巧」的人数门槛/)
})

test('follows a due upgrade ahead of an ordinary target card', () => {
  const result = manualShopStep(facts(10, [card('普通目标卡', 'tracked', 4)]), economy, due, true, new Set(), new Set(['普通目标卡']))
  assert.equal(result?.kind, 'upgrade')
  assert.match(result.note, /升后余 3/)
})

test('buys this stage key card despite a funding conflict and shows the upgrade alternative', () => {
  const result = manualShopStep(facts(10, [card('关键卡', 'key', 5)]), economy, due, true, new Set(), new Set(['关键卡']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /升本顺延/)
  assert.match(result.alternative.title, /先升到 3 级/)
  assert.match(result.alternative.note, /还差 2 资金/)
})

test('upgrades ahead of a later-stage key and shows its purchase cost', () => {
  const result = manualShopStep(facts(10, [card('后期关键', 'key', 5)]), economy, due, true, new Set(), new Set(['当前成员']))
  assert.equal(result?.kind, 'upgrade')
  assert.match(result.note, /后期目标/)
  assert.match(result.alternative.note, /买后还差 2 资金/)
})

test('takes a third copy needed in this stage before upgrading', () => {
  const offer = card('晋升位', 'tracked', 5, 1)
  const third = [{ shopSlot: 1, targetId: 'elite', name: '晋升位', price: 5, normalCopies: 2 }]
  const result = manualShopStep(facts(10, [offer], third), economy, due, true, new Set(['晋升位']), new Set(['晋升位']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /可凑第三张/)
})

test('two identical shelf cards keep distinct promotion evidence by slot', () => {
  const offers = [card('晋升位', 'tracked', 5, 1), card('晋升位', 'tracked', 5, 3)]
  const observed = facts(10, offers, [
    { shopSlot: 1, targetId: 'elite', name: '晋升位', price: 5, normalCopies: 2 },
    { shopSlot: 3, targetId: 'elite', name: '晋升位', price: 5, normalCopies: 2 },
  ])
  const result = manualShopStep(observed, economy, due, true,
    new Set(['晋升位']), new Set(['晋升位']))
  assert.deepEqual([result?.kind, result?.shopSlot], ['buy', 1])
  assert.match(result.title, /第 2 格/)
  const refreshed = { ...observed, visibleOffers: observed.visibleOffers.map(offer =>
    offer.shopSlot === 1 ? { ...offer, name: '新干员' } : offer) }
  assert.equal(manualShopStep(refreshed, economy, due, true,
    new Set(['晋升位']), new Set(['晋升位'])), null)
})

test('upgrades before an expensive second copy that still needs a third', () => {
  const offer = card('未晋升主力', 'key', 6, 1)
  const second = [{ shopSlot: 1, targetId: 'x', name: '未晋升主力', price: 6, normalCopies: 1 }]
  const result = manualShopStep({ ...facts(10, [offer]), secondCopies: second }, economy, due, true,
    new Set(['未晋升主力']), new Set(['未晋升主力']))
  assert.equal(result?.kind, 'upgrade')
  assert.match(result.note, /第二张还不能晋升/)
  assert.match(result.alternative.note, /仍差第三张/)
})

test('a second copy that leaves upgrade affordable may be bought with an honest fallback', () => {
  const offer = card('本阶段主力', 'key', 3, 1)
  const second = [{ shopSlot: 1, targetId: 'x', name: '本阶段主力', price: 3, normalCopies: 1 }]
  const result = manualShopStep({ ...facts(10, [offer]), secondCopies: second }, economy, due, true,
    new Set(['本阶段主力']), new Set(['本阶段主力']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /仍差第三张才晋升/)
  assert.match(result.note, /第三张何时刷出未知/)
  assert.match(result.note, /买后仍够升本/)
})

test('carry strategy holds a second copy when it would forfeit next round bonus', () => {
  const offer = card('未晋升主力', 'key', 6, 1)
  const second = [{ shopSlot: 1, targetId: 'x', name: '未晋升主力', price: 6, normalCopies: 1 }]
  const result = manualShopStep({ ...facts(10, [offer]), secondCopies: second },
    { ...economy, rule: 'carry', next: 20 }, null, true,
    new Set(['未晋升主力']), new Set(['未晋升主力']))
  assert.equal(result?.kind, 'hold')
  assert.match(result.note, /买第二张仍需第三张/)
  assert.match(result.alternative.note, /下回合约 13/)
})

test('projects the carry strategy after buying and after the upgrade alternative', () => {
  const carryEconomy = { ...economy, rule: 'carry', next: 20 }
  const result = manualShopStep(facts(10, [card('本阶段关键', 'key', 5)]), carryEconomy, due, true, new Set(), new Set(['本阶段关键']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /下回合约 15/)
  assert.match(result.alternative.note, /下回合约 12/)
})

test('preserves the carry threshold instead of buying a later ordinary card', () => {
  const carryEconomy = { ...economy, rule: 'carry', next: 20 }
  const result = manualShopStep(facts(10, [card('后期普通', 'tracked', 6)]), carryEconomy, null, true, new Set(), new Set(['本阶段成员']))
  assert.equal(result?.kind, 'hold')
  assert.match(result.note, /下回合约 20/)
  assert.match(result.note, /可等下一轮商店/)
  assert.match(result.alternative.note, /下回合约 13/)
  assert.match(manualShopStep({ ...facts(10, [card('后期普通', 'tracked', 6)]), freeRefresh: true }, carryEconomy, null, true, new Set(), new Set(['本阶段成员'])).note, /免费刷新/)
  assert.equal(manualShopStep(facts(10, [card('后期普通', 'tracked', 6)]), economy, null, true, new Set(), new Set(['本阶段成员']))?.kind, 'buy')
})

test('does not recommend an owned card unless the third copy is observed', () => {
  const offer = card('已持有', 'key', 3, 2)
  assert.equal(manualShopStep(facts(10, [offer]), economy, null, true, new Set(['已持有']), new Set(['已持有'])), null)
  const result = manualShopStep(facts(10, [offer], [{ shopSlot: 2, targetId: 'x', name: '已持有', price: 3, normalCopies: 2 }]), economy, null, true, new Set(['已持有']), new Set(['已持有']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /可凑第三张/)
  const wrongCount = { ...facts(10, [offer], [{ shopSlot: 2, targetId: 'x', name: '已持有',
    price: 3, normalCopies: 1 }]) }
  assert.equal(manualShopStep(wrongCount, economy, null, true,
    new Set(['已持有']), new Set(['已持有'])), null)
  const badSecond = { ...facts(10, [offer]), secondCopies: [{ shopSlot: 2, targetId: 'x',
    name: '已持有', price: 3, normalCopies: 2 }] }
  assert.equal(manualShopStep(badSecond, economy, null, true,
    new Set(['已持有']), new Set(['已持有'])), null)
})

test('withholds action when shop money is stale or the chosen lineup is blocked', () => {
  const offer = facts(9, [card('关键卡', 'key', 3)])
  assert.equal(manualShopStep(offer, economy, due, true, new Set(), new Set(['关键卡'])), null)
  assert.equal(manualShopStep(facts(10, offer.routeCards), economy, due, false, new Set(), new Set(['关键卡'])), null)
  assert.equal(manualShopStep(facts(10, offer.routeCards), economy, due, true, null, new Set(['关键卡'])), null)
  assert.equal(manualShopStep({ ...facts(10, offer.routeCards), rosterFresh: false }, economy, due, true, new Set(), new Set(['关键卡'])), null)
  assert.equal(manualShopStep({ ...facts(10, offer.routeCards), shelfComplete: false }, economy, due, true, new Set(), new Set(['关键卡'])), null)
  assert.equal(manualShopStep({ ...facts(10, offer.routeCards), benchFull: null }, economy, due, true, new Set(), new Set(['关键卡']))?.kind, 'upgrade')
  assert.equal(manualShopStep({ ...facts(10, offer.routeCards), visibleOffers: [] }, economy, due, true, new Set(), new Set(['关键卡'])), null)
})

test('unknown bench capacity still allows safe upgrade and confirmed promotion, but not an ordinary buy', () => {
  const key = card('关键卡', 'key', 3)
  const unknown = { ...facts(10, [key]), benchFull: null }
  assert.equal(manualShopStep(unknown, economy, null, true, new Set(), new Set(['关键卡']))?.title,
    '先确认整备区空位')
  const third = { ...unknown, thirdCopies: [{ shopSlot: 0, targetId: 'key', name: '关键卡',
    price: 3, normalCopies: 2 }] }
  assert.equal(manualShopStep(third, { ...economy, level: 5 }, null, true,
    new Set(['关键卡']), new Set(['关键卡']))?.kind, 'buy')
  assert.equal(manualShopStep({ ...facts(10, []), benchFull: null, freeRefresh: true },
    economy, null, true, new Set(), new Set())?.kind, 'refresh')
})

test('withdraws a purchase after a same-balance refresh changes its slot or price', () => {
  const original = facts(10, [card('关键卡', 'key', 3)])
  assert.equal(manualShopStep(original, economy, null, true, new Set(), new Set(['关键卡']))?.kind, 'buy')
  for (const changed of [
    { ...original, visibleOffers: [{ shopSlot: 0, name: '别的牌', price: 3, affordable: true }] },
    { ...original, visibleOffers: [{ shopSlot: 0, name: '关键卡', price: 4, affordable: true }] },
  ]) assert.equal(manualShopStep(changed, economy, null, true, new Set(), new Set(['关键卡'])), null)
})

test('uses a free refresh when the observed shop has no affordable route card', () => {
  const result = manualShopStep({ ...facts(10, []), freeRefresh: true, frozen: true, shelfComplete: true },
    economy, null, true, new Set(), new Set(['目标成员']))
  assert.equal(result?.kind, 'refresh')
  assert.match(result.note, /冻结.*主动刷新/)
  assert.match(result.alternative.title, /免费刷新留到后面/)
})

test('keeps an unaffordable current-stage card rather than spending a refresh', () => {
  // The host keeps unaffordable cards in visibleOffers, never in routeCards.
  const offered = { ...facts(4, []), refreshCost: 1, frozen: false,
    visibleOffers: [{ shopSlot: 2, name: '六阶目标', price: 6, affordable: false }] }
  const result = manualShopStep(offered, { ...economy, money: 4, level: 5, upgradeCost: 9 },
    { round: 4, level: 6 }, true, new Set(), new Set(['六阶目标']))
  assert.equal(result?.kind, 'hold')
  assert.equal(result.target, 'match-shop-advice')
  assert.match(result.title, /先冻结商店，留住六阶目标/)
  assert.match(result.note, /购买还差 2.*刷新能否再找到它未知/)
  assert.match(result.alternative.title, /付费刷新/)
  assert.match(manualShopStep({ ...offered, frozen: true }, { ...economy, money: 4,
    level: 5, upgradeCost: 9 }, null, true, new Set(), new Set(['六阶目标'])).title, /已冻结/)
  assert.match(manualShopStep({ ...offered, frozen: null }, { ...economy, money: 4,
    level: 5, upgradeCost: 9 }, null, true, new Set(), new Set(['六阶目标'])).title, /核对商店冻结状态/)
})

test('uses a paid refresh for an unaffordable card outside the current stage', () => {
  const offered = { ...facts(4, []), refreshCost: 1,
    visibleOffers: [{ shopSlot: 2, name: '后期目标', price: 6, affordable: false }] }
  const result = manualShopStep(offered, { ...economy, money: 4, level: 5, upgradeCost: 9 },
    null, true, new Set(), new Set(['本阶段主力']))
  assert.equal(result?.kind, 'refresh')
  assert.match(result.note, /刷新花 1，余 3/)
})

test('keeps carry interest ahead of a paid refresh but still shows the tradeoff', () => {
  const offered = { ...facts(5, []), refreshCost: 1 }
  const result = manualShopStep(offered, { ...economy, money: 5, level: 5, upgradeCost: 9,
    rule: 'carry', next: 15 }, null, true, new Set(), new Set())
  assert.equal(result?.kind, 'hold')
  assert.match(result.note, /刷新要花 1.*失去下回合额外 \+1/)
  assert.match(result.alternative.title, /付费刷新/)
  assert.equal(manualShopStep({ ...offered, money: 6 }, { ...economy, money: 6, level: 5, upgradeCost: 9,
    rule: 'carry', next: 16 }, null, true, new Set(), new Set())?.kind, 'refresh')
})

test('allows an active paid refresh on a frozen shelf, but never invents an unread price', () => {
  const offered = { ...facts(4, []), frozen: true, refreshCost: 1 }
  const choice = manualShopStep(offered, { ...economy, money: 4 }, null,
    true, new Set(), new Set())
  assert.equal(choice?.kind, 'refresh')
  assert.match(choice.note, /商店已冻结.*仍可主动刷新/)
  assert.equal(manualShopStep({ ...offered, frozen: false, refreshCost: null },
    { ...economy, money: 4 }, null, true, new Set(), new Set()), null)
})

test('upgrades before the free refresh when the lineup plan is due', () => {
  const result = manualShopStep({ ...facts(10, []), freeRefresh: true, shelfComplete: true },
    economy, due, true, new Set(), new Set(['目标成员']))
  assert.equal(result?.kind, 'upgrade')
  assert.match(result.note, /免费刷新可在升本后再看/)
})

test('a free refresh explains its carryover and a verified miracle tier without promising the target', () => {
  const offered = { ...facts(4, []), freeRefresh: true, frozen: true }
  const levelFive = { ...economy, money: 4, level: 5, upgradeCost: 9 }
  const result = manualShopStep(offered, levelFive, null, true, new Set(), new Set(),
    new Set(), null, new Set(), null, 5)
  assert.equal(result?.kind, 'refresh')
  assert.match(result.note, /奇迹二阶段已达 100 层：刷新后最右侧固定为 5 阶干员，具体是谁未知/)
  assert.match(result.alternative.title, /免费刷新留到后面/)
  assert.match(result.alternative.note, /空格仍补新牌.*普通资金在本轮结束时清零/)
  const unconfirmed = manualShopStep(offered, levelFive, null, true, new Set(), new Set())
  assert.doesNotMatch(unconfirmed.note, /奇迹二阶段/)
})

test('does not recommend an ordinary purchase with the bench full', () => {
  const offer = card('目标成员', 'key', 3)
  const result = manualShopStep({ ...facts(10, [offer]), benchFull: true },
    economy, null, true, new Set(), new Set(['目标成员']))
  assert.equal(result?.kind, 'hold')
  assert.equal(result.target, 'match-field-board')
  assert.match(result.title, /整备区已满/)
  assert.equal(manualShopStep({ ...facts(10, []), benchFull: true, freeRefresh: true, shelfComplete: true },
    economy, null, true, new Set(), new Set(['目标成员'])), null)
})

test('a tracked route also clears capacity before a speculative reroll', () => {
  const shop = { ...facts(10, []), benchFull: true, refreshCost: 1 }
  const current = { round: 4, units: Array.from({ length: 10 }, (_, index) =>
    ({ zone: 'bench', operator: `已有干员${index}`, elite: false })) }
  const choose = field => manualShopStep(shop, economy, null, true, new Set(['已有干员']),
    new Set(['目标成员']), new Set(), null, new Set(), null, null, null, field)
  const blocked = choose(current)
  assert.equal(blocked?.kind, 'hold')
  assert.equal(blocked.reason, 'capacity')
  assert.equal(blocked.target, 'match-field-board')
  assert.match(blocked.note, /刷新也不能直接买入/)
  assert.equal(choose({ ...current, units: current.units.map((unit, index) =>
    index === 1 ? { ...unit, operator: current.units[0].operator } : unit) }), null)
  assert.equal(choose({ ...current, units: current.units.map((unit, index) =>
    index === 0 ? { ...unit, elite: null } : unit) }), null)
})

test('does not conclude there are no target cards when the shelf was not read completely', () => {
  assert.equal(manualShopStep({ ...facts(10, []), freeRefresh: true, shelfComplete: false },
    economy, null, true, new Set(), new Set(['目标成员'])), null)
})

test('allows an observed third copy to merge with the bench full', () => {
  const offer = card('可晋升', 'tracked', 3, 2)
  const result = manualShopStep({ ...facts(10, [offer], [{ shopSlot: 2, targetId: 'x', name: '可晋升', price: 3, normalCopies: 2 }]), benchFull: true },
    economy, null, true, new Set(['可晋升']), new Set(['可晋升']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /可凑第三张/)
})

test('shows the guaranteed level-six promotion reward beside a due level-six upgrade', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const third = [{ shopSlot: 2, targetId: 'other', name: '过渡干员', price: 4, normalCopies: 2 }]
  const observed = { ...facts(12, [], third), visibleOffers: [{ shopSlot: 2, name: '过渡干员', price: 4, affordable: true }] }
  const result = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['过渡干员']), new Set(['当前主力']), new Set(['六阶核心']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.title, /先买第 3 格.*凑第三张/)
  assert.match(result.note, /花 4，余 8/)
  assert.match(result.note, /免费六阶三选一/)
  assert.match(result.note, /花 9，余 3/)
  assert.match(result.note, /命中率未核实/)
  assert.match(result.alternative.title, /先升到 6 级/)
})

test('uses an observed free refresh at level five for a stage pair before a due upgrade', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const shelf = { ...facts(12, []), freeRefresh: true, refreshCost: 0, frozen: false }
  const pair = { round: 4, units: [
    { operator: '本阶段主力', elite: false, status: 'sure' },
    { operator: '本阶段主力', elite: false, status: 'auto' },
  ] }
  const args = [levelFive, { round: 4, level: 6 }, true, new Set(['本阶段主力']),
    new Set(['本阶段主力']), new Set(['六阶目标'])]
  const result = manualShopStep(shelf, ...args, null, new Set(), null, null, null, pair)
  assert.equal(result?.kind, 'refresh')
  assert.equal(result.reason, 'promotion_search')
  assert.match(result.title, /免费刷新找本阶段主力的第三张/)
  assert.match(result.note, /刷新花 0.*没刷到仍可花 9 升六本.*刷新率未核实/)
  assert.match(result.alternative.note, /五本与六本刷到本阶段主力的机会尚无可靠出率/)
  assert.equal(manualShopStep({ ...shelf, freeRefresh: false, refreshCost: 1 }, ...args,
    null, new Set(), null, null, null, pair)?.kind, 'upgrade')
  assert.equal(manualShopStep({ ...shelf, frozen: null }, ...args,
    null, new Set(), null, null, null, pair)?.kind, 'upgrade')
  const frozen = manualShopStep({ ...shelf, frozen: true }, ...args,
    null, new Set(), null, null, null, pair)
  assert.equal(frozen?.kind, 'refresh')
  assert.equal(frozen.reason, 'promotion_search')
  assert.equal(manualShopStep(shelf, ...args, null, new Set(), null, null, null,
    { ...pair, round: 3 })?.kind, 'upgrade')
  assert.equal(manualShopStep(shelf, ...args, null, new Set(), null, null, null,
    { ...pair, units: [{ ...pair.units[0], status: 'pending' }, pair.units[1]] })?.kind, 'upgrade')
  const anotherShelf = { ...shelf, routeCards: [card('本阶段关键', 'key', 4)],
    visibleOffers: [{ shopSlot: 0, name: '本阶段关键', price: 4, affordable: true }] }
  const withOtherCard = manualShopStep(anotherShelf, ...args, null, new Set(), null, null, null, pair)
  assert.equal(withOtherCard?.kind, 'upgrade')
  assert.notEqual(withOtherCard.reason, 'promotion_search')
})

test('shows one paid five-shop promotion search only while the upgrade remains affordable', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const shelf = { ...facts(12, []), freeRefresh: false, refreshCost: 1, frozen: false }
  const pair = { round: 4, units: [
    { operator: '本阶段主力', elite: false, status: 'sure' },
    { operator: '本阶段主力', elite: false, status: 'auto' },
  ] }
  const choose = (shop, cash, board = pair) => manualShopStep(shop,
    { ...levelFive, money: cash }, { round: 4, level: 6 }, true,
    new Set(['本阶段主力']), new Set(['本阶段主力']), new Set(),
    null, new Set(), null, null, null, board)
  const result = choose(shelf, 12)
  assert.equal(result?.kind, 'upgrade')
  assert.match(result.alternative?.title ?? '', /先刷新找本阶段主力的第三张/)
  assert.match(result.alternative?.note ?? '', /刷新花 1，余 11；若没刷到，仍够花 9 升六本，升后余 2/)
  assert.match(result.alternative?.note ?? '', /若刷到，先按实际售价确认能否买下/)
  assert.match(result.alternative?.note ?? '', /尚无可靠出率/)
  assert.equal(choose({ ...shelf, money: 10, refreshCost: 2 }, 10)?.alternative, null)
  assert.match(choose({ ...shelf, frozen: true }, 12)?.alternative?.title ?? '',
    /先刷新找本阶段主力的第三张/)
  assert.equal(choose({ ...shelf, frozen: null }, 12)?.alternative, null)
  const star = { round: 4, units: [{ operator: '星极', elite: false, status: 'sure' }] }
  const starResult = manualShopStep(shelf, levelFive, { round: 4, level: 6 }, true,
    new Set(['星极']), new Set(['星极']), new Set(), null, new Set(),
    null, null, null, star)
  assert.match(starResult?.alternative?.title ?? '', /星极的第二张/)
})

test('a catalog-only PRTS operator cannot become a third-copy or freeze recommendation', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const third = [{ shopSlot: 2, targetId: 'new', name: '待验证新卡', price: 4, normalCopies: 2 }]
  const shelf = { ...facts(12, [], third), visibleOffers: [{ shopSlot: 2, name: '待验证新卡', price: 4, affordable: true }] }
  const pending = [{ name: '待验证新卡', obtain: 'PRTS 图鉴已收录，游戏识别待验证' }]
  const args = [levelFive, { round: 4, level: 6 }, true, new Set(['待验证新卡']), new Set(['当前主力']),
    new Set(), null, new Set(), null, null]
  const choice = manualShopStep(shelf, ...args, pending)
  assert.equal(choice?.kind, 'upgrade')
  assert.doesNotMatch(choice.note, /待验证新卡|免费六阶三选一/)
  assert.equal(manualShopStep(shelf, ...args, [{ name: '待验证新卡', obtain: null }])?.kind, 'buy')

  const unaffordable = { ...facts(3, []), visibleOffers: [{ shopSlot: 2, name: '待验证新卡', price: 4, affordable: false }] }
  assert.equal(manualShopStep(unaffordable, { ...levelFive, money: 3 }, null, true,
    new Set(), new Set(['待验证新卡']), new Set(), null, new Set(), null, null, pending), null)
})

test('when two off-route third copies are visible at level five, compares known prices', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const twoThirds = [
    { shopSlot: 1, targetId: 'expensive', name: '昂贵过渡', price: 5, normalCopies: 2 },
    { shopSlot: 3, targetId: 'cheaper', name: '便宜过渡', price: 3, normalCopies: 2 },
  ]
  const observed = { ...facts(12, [], twoThirds), visibleOffers: [
    { shopSlot: 1, name: '昂贵过渡', price: 5, affordable: true },
    { shopSlot: 3, name: '便宜过渡', price: 3, affordable: true },
  ] }
  const result = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['昂贵过渡', '便宜过渡']), new Set())
  assert.deepEqual([result?.kind, result?.shopSlot], ['buy', 3])
  assert.match(result.note, /花费较少.*精锐守线效果还未比较/)
  assert.match(result.note, /免费六阶三选一/)
  const stageChoice = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['昂贵过渡', '便宜过渡']), new Set(['昂贵过渡']))
  assert.deepEqual([stageChoice?.kind, stageChoice?.shopSlot], ['buy', 1])
  assert.match(stageChoice.note, /这张属于当前阶段目标/)
  assert.match(stageChoice.note, /花 5，余 7/)
  const badCount = { ...observed, thirdCopies: twoThirds.map(copy => ({ ...copy, normalCopies: 1 })) }
  assert.equal(manualShopStep(badCount, levelFive, { round: 4, level: 6 }, true,
    new Set(['昂贵过渡', '便宜过渡']), new Set())?.kind, 'upgrade')
})

test('a saved route treats the observed second 星极 as an immediate promotion', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const offer = card('星极', 'tracked', 2, 1)
  const observed = { ...facts(12, [offer]), benchFull: true,
    secondCopies: [{ shopSlot: 1, targetId: 'char_274_astesi', name: '星极', price: 2, normalCopies: 1 }] }
  const field = { round: 4, units: [{ zone: 'bench', operator: '星极', elite: false, status: 'sure' }] }
  const choice = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['星极']), new Set(['星极']), new Set(), null, new Set(), null, null, null, field)
  assert.deepEqual([choice?.kind, choice?.shopSlot], ['buy', 1])
  assert.match(choice.note, /已有一张普通同名卡，买下即可晋升/)
  assert.doesNotMatch(choice.note, /仍差第三张/)
  const noProof = { ...observed, secondCopies: [] }
  assert.notEqual(manualShopStep(noProof, levelFive, { round: 4, level: 6 }, true,
    new Set(['星极']), new Set(['星极']), new Set(), null, new Set(), null, null, null, field)?.kind, 'buy')
  const search = manualShopStep({ ...facts(12, []), benchFull: true, freeRefresh: true, frozen: false },
    levelFive, { round: 4, level: 6 }, true, new Set(['星极']), new Set(['星极']),
    new Set(), null, new Set(), null, null, null, field)
  assert.equal(search?.kind, 'refresh')
  assert.match(search?.title ?? '', /星极的第二张/)
})

test('does not infer a promotion opportunity from a third-copy marker without a matching current offer', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const stale = { ...facts(12, [], [{ shopSlot: 2, targetId: 'other', name: '过渡干员', price: 4, normalCopies: 2 }]),
    visibleOffers: [{ shopSlot: 2, name: '另一张卡', price: 5, affordable: true }] }
  const result = manualShopStep(stale, levelFive, { round: 4, level: 6 }, true,
    new Set(), new Set(['当前主力']), new Set(['六阶核心']))
  assert.equal(result, null)
})

test('withdraws a third-copy hint after a same-price refresh replaces that operator', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const hint = { shopSlot: 2, targetId: 'old', name: '原干员', price: 4, normalCopies: 2 }
  const refreshed = { ...facts(12, [], [hint]),
    visibleOffers: [{ shopSlot: 2, name: '新干员', price: 4, affordable: true }] }
  assert.equal(manualShopStep(refreshed, levelFive, { round: 4, level: 6 }, true,
    new Set(), new Set(['当前主力'])), null)
  assert.equal(manualShopStep({ ...refreshed, thirdCopies: [{ ...hint, name: null }] },
    levelFive, { round: 4, level: 6 }, true, new Set(), new Set(['当前主力'])), null)
})

test('adds the free level-six choice when a desired third copy is already the best observed purchase', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const offer = card('本阶段主力', 'tracked', 4, 2)
  const result = manualShopStep(facts(12, [offer], [{ shopSlot: 2, targetId: 'main', name: '本阶段主力', price: 4, normalCopies: 2 }]),
    levelFive, { round: 4, level: 6 }, true, new Set(['本阶段主力']), new Set(['本阶段主力']), new Set(['六阶核心']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /免费六阶三选一/)
})

test('a third copy explains which acquire trait actually fires after promotion', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const offer = card('叠层手', 'key', 4, 2)
  const shop = facts(12, [offer], [{ shopSlot: 2, targetId: 'stacker', name: '叠层手', price: 4, normalCopies: 2 }])
  const operators = [{ name: '叠层手', obtain: undefined,
    normal: [{ text: '<获得时>盟约层数+2' }], elite: [{ text: '<获得时>盟约层数+4' }] }]
  const result = manualShopStep(shop, levelFive, { round: 4, level: 6 }, true,
    new Set(['叠层手']), new Set(['叠层手']), new Set(), null, new Set(), null, null, operators)
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /第三张初始干员的「获得时」不触发，精锐的「获得时」会触发/)
})

test('compares level-five promotion under double reward even without a six-tier target', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const third = [{ shopSlot: 2, targetId: 'other', name: '过渡干员', price: 4, normalCopies: 2 }]
  const observed = { ...facts(12, [], third), visibleOffers: [{ shopSlot: 2, name: '过渡干员', price: 4, affordable: true }] }
  const result = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['过渡干员']), new Set(['当前主力']), new Set(), 'band_bonus')
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /二重奏.*本轮首次晋升.*多领一次/)
  assert.match(result.note, /首次次数未读到/)
  assert.match(result.alternative.title, /先升到 6 级/)
})

test('compares a verified fifth-level third copy even without a named sixth-tier target', () => {
  const levelFive = { ...economy, level: 5, money: 12, upgradeCost: 9 }
  const third = [{ shopSlot: 2, targetId: 'other', name: '过渡干员', price: 4, normalCopies: 2 }]
  const observed = { ...facts(12, [], third), visibleOffers: [{ shopSlot: 2, name: '过渡干员', price: 4, affordable: true }] }
  const result = manualShopStep(observed, levelFive, { round: 4, level: 6 }, true,
    new Set(['过渡干员']), new Set(['当前主力']))
  assert.equal(result?.kind, 'buy')
  assert.match(result.title, /先买第 3 格 过渡干员/)
  assert.match(result.note, /免费六阶三选一/)
  assert.match(result.note, /当前阵容未列六阶目标/)
  assert.match(result.note, /买后还差 1/)
  assert.match(result.alternative.title, /先升到 6 级/)
})

test('explains known strategy rewards without counting unseen triggers as guaranteed money', () => {
  const target = card('卡西米尔目标', 'key', 3)
  const result = manualShopStep(facts(10, [target]), economy, null, true,
    new Set(), new Set([target.name]), new Set(), 'band_mlynar', new Set([target.name]))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /业务指标.*下回合增加 1 资金/)
  assert.match(result.note, /本轮已触发次数未读到/)
  const unrelated = manualShopStep(facts(10, [target]), economy, null, true,
    new Set(), new Set([target.name]), new Set(), 'band_mlynar', new Set())
  assert.doesNotMatch(unrelated.note, /业务指标/)
})

test('uses the observed discounted price for a Kjerag strategy purchase', () => {
  const target = card('谢拉格目标', 'key', 1)
  const result = manualShopStep(facts(10, [target]), economy, null, true,
    new Set(), new Set([target.name]), new Set(), 'band_kjerag', new Set([target.name]))
  assert.equal(result?.kind, 'buy')
  assert.match(result.note, /花 1 后余 9/)
  assert.match(result.note, /雪域礼赠.*商店当前标价/)
})

test('counts the first Siracusa refresh refund only with a complete round and confirmed field', () => {
  const shelf = { ...facts(5, []), refreshCost: 1, confirmedRoundRefreshes: 0 }
  const field = { deployedNames: new Set(), operators: [], covenants: [], blockedBonds: new Set() }
  const decide = (shop, board = field) => manualShopStep(shop, { ...economy, money: 5 }, null, true,
    new Set(), new Set(), new Set(), 'band_siracusa', new Set(), board)
  const first = decide(shelf)
  assert.equal(first?.kind, 'refresh')
  assert.match(first.note, /刷新花 1，量体裁衣：本轮首次主动刷新返还 1 资金。余 5/)
  assert.match(decide({ ...shelf, confirmedRoundRefreshes: 1 }).note, /刷新花 1，余 4/)
  const missed = decide({ ...shelf, confirmedRoundRefreshes: null })
  assert.match(missed.note, /次数或场上人数未核实，返还未计入余额。余 4/)
  const alreadyUsed = decide({ ...shelf, confirmedRoundRefreshes: null, observedRoundRefreshes: 1 })
  assert.match(alreadyUsed.note, /刷新花 1，余 4/)
  assert.doesNotMatch(alreadyUsed.note, /首次刷新次数或场上人数未核实/)
  const unknownField = decide(shelf, null)
  assert.match(unknownField.note, /返还未计入余额。余 4/)
  const fullSiracusa = { ...field, deployedNames: new Set(Array.from({ length: 6 }, (_, n) => `叙拉古${n}`)),
    operators: Array.from({ length: 6 }, (_, n) => ({ name: `叙拉古${n}`, core: ['siracusa'], extra: [] })) }
  assert.match(decide(shelf, fullSiracusa).note, /刷新花 1，余 4/)
})

test('shows the fourth-refresh reward only with a confirmed round count', () => {
  const decide = count => manualShopStep({ ...facts(5, []), refreshCost: 1, confirmedRoundRefreshes: count },
    { ...economy, money: 5 }, null, true, new Set(), new Set(), new Set(), 'band_bond')
  assert.match(decide(3).note, /团伙行动：这是本轮第 4 次主动刷新.*叙拉古干员；具体是谁未知/)
  assert.doesNotMatch(decide(null).note, /这是本轮第 4 次/)
  assert.doesNotMatch(decide(4).note, /这是本轮第 4 次/)
})
