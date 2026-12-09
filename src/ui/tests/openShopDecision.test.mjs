import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { openShopDecision } from '../src/lib/openShopDecision.ts'

// Controlled shop and roster. Round, money and upgrade cost mirror the report.
// Names, slot positions and holdings below are synthetic, never inferred from that screenshot.
const ops = ['甲','乙','丙'].map(name => ({name, charId: name, core: [], extra: []}))
const field = { round: 8, units: [{ zone: 'board', operator: '甲', elite: false }] }
const e = { round: 8, money: 11, level: 4, upgradeCost: 8, rule: null }
const shelf = { round: 8, money: 11, targetLineupId: null, freeRefresh: false, refreshCost: 1,
  rosterFresh: true, benchFull: false, shelfComplete: true, thirdCopies: [], secondCopies: [],
  visibleOffers: [{shopSlot: 3, name:'乙', price: 2, affordable:true}] }
const decide = (economy, facts, board = field) => openShopDecision(economy, facts, board, ops, [], new Set())

test('untracked round compares four legal options and changes when cash alone changes', () => {
  const high = decide(e,shelf)
  assert.deepEqual(high.choices.map(c => c.kind), ['upgrade','refresh','buy','hold'])
  const low = decide({...e,money:7}, {...shelf,money:7})
  assert.equal(low.choices[0].kind,'refresh')
})

test('replacing only the offered operator can make buying its observed slot rank above upgrading', () => {
  const board = {...field,units:[...field.units,{zone:'bench',operator:'甲',elite:false}]}
  const thirdCopies = [{shopSlot:3,targetId:'甲',normalCopies:2,price:2}]
  assert.equal(decide(e,shelf,board).choices[0].kind,'upgrade')
  const facts = {...shelf,thirdCopies,visibleOffers:[{...shelf.visibleOffers[0],name:'甲'}]}
  const best = decide(e,facts,board).choices[0]
  assert.deepEqual([best.kind,best.shopSlot,best.title],['buy',3,'买第 4 格的甲'])
  const atFive = decide({...e,level:5},facts,board).choices[0]
  assert.match(atFive.note,/三名免费六阶干员中选一名/)
  assert.match(atFive.note,/领取前别刷新/)
  assert.match(atFive.note,/若先升六本，花 8、余 3/)
})

test('one normal copy on the bench makes the visible second copy worth buying before a paid refresh', () => {
  const board = { round: 8, units: [{ zone: 'bench', operator: '甲', elite: false }] }
  const observed = { ...shelf, secondCopies: [{ shopSlot: 3, targetId: '甲', normalCopies: 1, price: 2 }],
    visibleOffers: [{ shopSlot: 3, name: '甲', price: 2, affordable: true }] }
  const result = openShopDecision({ ...e, level: 6, upgradeCost: null }, observed, board, ops, [], new Set())
  assert.equal(result.choices[0].kind, 'buy')
  assert.match(result.choices[0].note, /场上或备战区已有一张普通同名/)
  assert.match(result.choices[0].note, /还差一张晋升/)
  const unknown = openShopDecision({ ...e, level: 6, upgradeCost: null },
    { ...observed, secondCopies: [] }, board, ops, [], new Set())
  assert.equal(unknown.choices[0].kind, 'refresh')
})

test('PRTS 星极晋升特例 makes the observed second copy actionable even with a full bench', () => {
  const operators = [{ name: '星极', charId: 'char_274_astesi', core: [], extra: ['mira'] }]
  const board = { round: 8, units: [{ zone: 'bench', operator: '星极', elite: false }] }
  const observed = { ...shelf, benchFull: true,
    secondCopies: [{ shopSlot: 3, targetId: 'char_274_astesi', name: '星极', normalCopies: 1, price: 2 }],
    visibleOffers: [{ shopSlot: 3, name: '星极', price: 2, affordable: true }] }
  const choice = openShopDecision({ ...e, level: 5 }, observed, board, operators, [], new Set()).choices[0]
  assert.deepEqual([choice.kind, choice.shopSlot], ['buy', 3])
  assert.match(choice.note, /两张即可合成精锐.*买入可晋升/)
  assert.match(choice.note, /免费六阶/)
  const stale = { ...observed, visibleOffers: [{ ...observed.visibleOffers[0], name: '另一张' }] }
  assert.equal(openShopDecision({ ...e, level: 5 }, stale, board, operators, [], new Set()).choices[0]?.kind, 'upgrade')
  const impossible = { ...observed, thirdCopies: [{ shopSlot: 3, targetId: 'char_274_astesi',
    name: '星极', normalCopies: 2, price: 2 }], secondCopies: [] }
  const invalid = openShopDecision({ ...e, level: 5 }, impossible,
    { round: 8, units: [...board.units, board.units[0]] }, operators, [], new Set())
  assert.equal(invalid.choices.length, 0)
  assert.match(invalid.missing.join(''), /重读场上与备战区/)
})

test('an untracked third copy uses the promoted acquire trait, not the consumed initial copy', () => {
  const operators = [{ name:'甲', charId:'甲', core:[], extra:[],
    normal:[{ text:'<获得时>获得一件装备' }], elite:[{ text:'<获得时>获得两件装备' }] }]
  const board = { ...field, units:[...field.units, { zone:'bench', operator:'甲', elite:false }] }
  const observed = { ...shelf, thirdCopies:[{ shopSlot:3, targetId:'甲', normalCopies:2, price:2 }],
    visibleOffers:[{ shopSlot:3, name:'甲', price:2, affordable:true }] }
  const result = openShopDecision({ ...e, level:5 }, observed, board, operators, [], new Set())
  assert.equal(result.choices[0].kind, 'buy')
  assert.match(result.choices[0].note, /第三张初始干员的「获得时」不触发，精锐的「获得时」会触发/)
})

test('a reviewed duet strategy explains the extra promotion reward as conditional', () => {
  const board = { ...field, units: [
    { zone: 'board', operator: '甲', elite: false },
    { zone: 'bench', operator: '甲', elite: false },
  ] }
  const observed = { ...shelf, thirdCopies: [{ shopSlot: 3, targetId: '甲', normalCopies: 2, price: 2 }],
    visibleOffers: [{ shopSlot: 3, name: '甲', price: 2, affordable: true }] }
  const choice = openShopDecision({ ...e, level: 5 }, observed, board, ops, [], new Set(),
    null, null, 'band_bonus').choices[0]
  assert.equal(choice.kind, 'buy')
  assert.match(choice.note, /若这是本轮首次晋升，还可多领一次晋升奖励；首次次数未读到/)
})

test('a visibly discounted Kjerag card leads a paid refresh without inventing a discount', () => {
  const operators = [ops[0], { name: '乙', charId: '乙', core: ['kjerag'], extra: [] }]
  const maxed = { ...e, level: 6, upgradeCost: null }
  const one = { ...shelf, visibleOffers: [{ shopSlot: 3, name: '乙', price: 1, affordable: true }] }
  const discounted = openShopDecision(maxed, one, field, operators, [], new Set(),
    null, null, 'band_kjerag').choices[0]
  assert.deepEqual([discounted.kind, discounted.shopSlot], ['buy', 3])
  assert.match(discounted.note, /当前标价 1，按货架价格购买.*花 1，余 10/)
  assert.equal(openShopDecision(maxed, one, field, operators, [], new Set()).choices[0].kind, 'refresh')
  const fullPrice = { ...one, visibleOffers: [{ ...one.visibleOffers[0], price: 2 }] }
  assert.equal(openShopDecision(maxed, fullPrice, field, operators, [], new Set(),
    null, null, 'band_kjerag').choices[0].kind, 'refresh')
})

test('free reroll can lead, carry threshold and full bench affect choice', () => {
  const economy = {...e,level:6,upgradeCost:null}
  assert.equal(decide(economy,{...shelf,freeRefresh:true,refreshCost:0}).choices[0].kind,'refresh')
  assert.equal(decide(economy,{...shelf,freeRefresh:true,refreshCost:0,benchFull:true}).choices[0].kind,'hold')
  assert.equal(decide({...e,rule:'carry'},shelf).choices[0].kind,'hold')
})

test('ten occupied bench seats need room before rerolling without a confirmed pair', () => {
  // This is a controlled ten-seat bench state. The game's separate
  // "remaining placeable operators: 0" counter is not bench capacity.
  const economy = { ...e, round: 12, level: 5, money: 11, upgradeCost: 12 }
  const observed = { ...shelf, round: 12, money: 11, refreshCost: 1, benchFull: true,
    visibleOffers: [{ shopSlot: 1, name: '乙', price: 3, affordable: true }] }
  const board = { round: 12, units: Array.from({ length: 10 }, (_, index) =>
    ({ zone: 'bench', operator: `持有${index}`, elite: false })) }
  const full = decide(economy, observed, board)
  assert.equal(full.choices[0].kind, 'hold')
  assert.match(full.choices[0].title, /先安排空位/)
  assert.match(full.choices[0].note, /没有两张普通同名卡/)
  assert.equal(decide(economy, observed, { ...board, units: board.units.map((unit, index) =>
    index === 1 ? { ...unit, operator: board.units[0].operator } : unit) }).choices[0].kind, 'refresh')
  assert.equal(decide({ ...economy, money: 12 }, { ...observed, money: 12 }, board).choices[0].kind, 'upgrade')
  assert.equal(decide(economy, observed, { ...board, units: board.units.map((unit, index) =>
    index === 0 ? { ...unit, elite: null } : unit) }).choices[0].kind, 'refresh')
})

test('untracked opening uses the same confirmed refresh strategy ledger', () => {
  const observed = { ...shelf, confirmedRoundRefreshes: 0 }
  const refresh = openShopDecision(e, observed, field, ops, [], new Set(), null, null, 'band_siracusa')
    .choices.find(choice => choice.kind === 'refresh')
  assert.match(refresh.note, /量体裁衣：本轮首次主动刷新返还 1 资金。余 11/)
  const unknown = openShopDecision(e, { ...observed, confirmedRoundRefreshes: null }, field, ops,
    [], new Set(), null, null, 'band_siracusa').choices.find(choice => choice.kind === 'refresh')
  assert.match(unknown.note, /返还未计入余额。余 10/)
  const unknownMember = openShopDecision(e, observed,
    { ...field, units: [{ zone: 'board', operator: '图鉴未收录', elite: false }] }, ops,
    [], new Set(), null, null, 'band_siracusa').choices.find(choice => choice.kind === 'refresh')
  assert.match(unknownMember.note, /返还未计入余额。余 10/)
  const fourth = openShopDecision(e, { ...observed, confirmedRoundRefreshes: 3 }, field, ops,
    [], new Set(), null, null, 'band_bond').choices.find(choice => choice.kind === 'refresh')
  assert.match(fourth.note, /团伙行动：这是本轮第 4 次主动刷新/)
})

test('untracked shop distinguishes reserve-active operating bonds from board-only bonds', () => {
  const operators = [
    { name: '甲', charId: '甲', core: ['mira', 'swift'], extra: [] },
    { name: '乙', charId: '乙', core: ['mira', 'swift'], extra: [] },
  ]
  const covenants = [
    { id: 'mira', name: '奇迹', thresholds: [2] },
    { id: 'swift', name: '迅捷', thresholds: [2] },
  ]
  const reserve = { ...field, units: [{ zone: 'bench', operator: '甲', elite: false }] }
  const observed = { ...shelf, visibleOffers: [{ shopSlot: 3, name: '乙', price: 2, affordable: true }] }
  const result = openShopDecision(e, observed, reserve, operators, covenants, new Set())
  const buy = result.choices.find(choice => choice.kind === 'buy')
  assert.match(buy.note, /买入整备区即可补足「奇迹」的人数门槛/)
  assert.match(buy.note, /若能与已持有的成员一同部署，可补足「迅捷」的人数门槛/)
  const pending = openShopDecision(e, observed,
    { ...reserve, units: [{ ...reserve.units[0], status: 'pending' }] }, operators, covenants, new Set())
  assert.equal(pending.choices.length, 0)
  assert.match(pending.missing.join(' '), /场上与备战区的干员身份/)
})

test('an observed miracle tier changes only refresh evidence, not the chosen action', () => {
  const shop = { ...shelf, freeRefresh: true, refreshCost: 0 }
  const plain = openShopDecision(e, shop, field, ops, [], new Set(), null, null)
  const observed = openShopDecision(e, shop, field, ops, [], new Set(), null, 4)
  assert.deepEqual(observed.choices.map(choice => choice.kind), plain.choices.map(choice => choice.kind))
  const refresh = observed.choices.find(choice => choice.kind === 'refresh')
  assert.match(refresh.note, /奇迹二阶段已达 100 层：刷新后最右侧固定为 4 阶干员，具体是谁未知/)
  assert.match(refresh.note, /免费刷新次数可留到后续回合/)
  assert.doesNotMatch(plain.choices.find(choice => choice.kind === 'refresh').note, /奇迹二阶段/)
})

test('ordinary leftover funds expire, so a legal buy outranks doing nothing when refresh is unavailable', () => {
  const economy = {...e,level:6,upgradeCost:null,money:3}
  const facts = {...shelf,money:3,refreshCost:null}
  const result = decide(economy,facts)
  assert.equal(result.choices[0].kind,'buy')
  assert.equal(result.choices.at(-1).kind,'hold')
  assert.match(result.choices.at(-1).note,/清零/)
  const carry = decide({...economy,rule:'carry'},facts)
  assert.equal(carry.choices[0].kind,'hold')
  assert.match(carry.choices[0].note,/带到下回合/)
})

test('missing shelf, uncertain roster or mismatched snapshot yields only a specific request', () => {
  for (const [facts,expected] of [[null,'打开本回合商店'],[{...shelf,shelfComplete:false},'读全本店'],
    [{...shelf,rosterFresh:false},'干员身份'],[{...shelf,money:12},'资金读数']]) {
    const result = decide(e,facts)
    assert.deepEqual(result.choices,[])
    assert.match(result.missing.join(''),new RegExp(expected))
  }
})

test('missing refresh fee keeps verified buy and upgrade choices, with a visible caveat', () => {
  const facts = {...shelf,refreshCost:null}
  const result = decide(e,facts)
  assert.equal(result.choices[0].kind,'upgrade')
  assert.equal(result.choices.some(c => c.kind === 'refresh'),false)
  assert.match(result.choices[0].note,/刷新费用未读到/)
  assert.match(result.missing.join(''),/未比较付费刷新/)
})

test('distinct deployed members one below a covenant threshold can favor a new card', () => {
  const operators = ops.map(o => ({...o, core:['合成盟约']}))
  const bonds = [{id:'合成盟约',kind:'core',name:'合成盟约',thresholds:[2]}]
  const result = openShopDecision(e,shelf,field,operators,bonds,new Set())
  assert.equal(result.choices[0].kind,'buy')
  assert.match(result.choices[0].note,/若能与已持有的成员一同部署/)
  assert.equal(openShopDecision(e,shelf,field,operators,bonds,new Set(['合成盟约'])).choices[0].kind,'upgrade')
})

test('without a saved lineup, one affordable card completing two bonds leads a one-bond card', () => {
  const operators = [
    { name: '现有甲', core: ['甲盟'], extra: [] },
    { name: '现有乙', core: ['乙盟'], extra: [] },
    { name: '双盟候选', core: ['甲盟'], extra: ['乙盟'] },
    { name: '单盟候选', core: ['甲盟'], extra: [] },
  ]
  const bonds = ['甲盟', '乙盟'].map(id => ({ id, name: id, thresholds: [2] }))
  const observed = { ...shelf, visibleOffers: [
    { shopSlot: 0, name: '单盟候选', price: 2, affordable: true },
    { shopSlot: 1, name: '双盟候选', price: 3, affordable: true },
  ] }
  const board = { round: 8, units: [
    { zone: 'board', operator: '现有甲' }, { zone: 'board', operator: '现有乙' },
  ] }
  const result = openShopDecision(e, observed, board, operators, bonds, new Set())
  assert.equal(result.choices[0].shopSlot, 1)
  assert.match(result.choices[0].note, /甲盟.*乙盟/)
  const blocked = openShopDecision(e, observed, board, operators, bonds, new Set(['乙盟']))
  assert.equal(blocked.choices[0].shopSlot, 0)
  assert.doesNotMatch(blocked.choices[0].note, /乙盟/)
})

test('a newly seen PRTS card can be read without receiving an unreviewed buy recommendation', () => {
  const operators = [...ops, {name:'镜匠', charId:'', core:[], extra:[],
    obtain:'PRTS 图鉴已收录，游戏识别待验证', recognitionEnabled:true}]
  const facts = {...shelf, visibleOffers:[{shopSlot:3,name:'镜匠',price:2,affordable:true}]}
  const result = openShopDecision(e,facts,field,operators,[],new Set())
  assert.equal(result.choices.some(choice => choice.kind === 'buy'),false)
  assert.equal(result.choices[0].kind,'upgrade')
})

test('special-source cards never enter an untracked first-shop pair or later purchase', () => {
  const operators = [
    { name:'常规甲', charId:'a', core:['盟约'], extra:[] },
    { name:'特殊乙', charId:'b', core:['盟约'], extra:[], obtain:'已出商店卡池' },
  ]
  const observed = { ...shelf, round:1, money:4, visibleOffers:[
    { shopSlot:0, name:'特殊乙', price:2, affordable:true },
    { shopSlot:1, name:'常规甲', price:2, affordable:true },
  ] }
  const economy = { ...e, round:1, money:4, level:1, upgradeCost:5 }
  const bonds = [{ id:'盟约', name:'盟约', thresholds:[2] }]
  for (const units of [[], [{ zone:'board', operator:'常规甲', elite:false }]]) {
    const result = openShopDecision(economy, observed, { round:1, units }, operators, bonds, new Set())
    assert.equal(result.choices.some(choice => choice.kind === 'buy' && choice.shopSlot === 0), false)
    assert.equal(result.choices.some(choice => /特殊乙/.test(choice.note)), false)
  }
})

test('regulation 12 first shop compares two affordable distinct cards before choosing the first buy', () => {
  // Real screenshot: round 1, money 4, upgrade 5, refresh 1; three operator names and prices.
  // Empty board/bench and confirmed full shelf are controlled follow-up inputs, not screenshot proof.
  const raw = JSON.parse(readFileSync(new URL('../../../data/operators.json', import.meta.url)))
  const profiles = JSON.parse(readFileSync(new URL('../../../data/operator_profiles.json', import.meta.url))).operators
  const ids = JSON.parse(readFileSync(new URL('../../../data/covenant_ids.json', import.meta.url)))
  const bonds = JSON.parse(readFileSync(new URL('../../../data/covenants.json', import.meta.url)))
  const names = ['霜叶', '陨星', '深靛']
  const members = raw.operators.filter(op => names.includes(op.name)).map(op => ({
    name: op.name, charId: op.name, position: profiles[op.name]?.position,
    blockCount: profiles[op.name]?.blockCount, core: op.coreCovenants.map(name => ids[name]),
    extra: op.additionalCovenants.map(name => ids[name]),
  }))
  const covs = bonds.covenants.map(c => ({ id: ids[c.name], name: c.name,
    kind: c.bondType === 'SEASON' ? 'core' : 'extra', thresholds: [c.activateCount] }))
  const shop = { round: 1, money: 4, targetLineupId: null, freeRefresh: false, refreshCost: 1,
    rosterFresh: true, benchFull: false, shelfComplete: true, thirdCopies: [], secondCopies: [],
    visibleOffers: [
      { shopSlot: 1, name: '霜叶', price: 2, affordable: true },
      { shopSlot: 2, name: '陨星', price: 2, affordable: true },
      { shopSlot: 3, name: '深靛', price: 2, affordable: true },
    ] }
  const economy = { round: 1, money: 4, level: 1, upgradeCost: 5, rule: null }
  const empty = { round: 1, units: [] }
  const pick = openShopDecision(economy, shop, empty, members, covs, new Set()).choices[0]
  assert.deepEqual([pick.kind, pick.shopSlot, pick.cost], ['buy', 1, 2])
  assert.match(pick.note, /陨星.*两张共花 4，余 0.*灵巧.*霜叶可在近战位阻挡/)
  const after = openShopDecision({ ...economy, money: 2 },
    { ...shop, money: 2, visibleOffers: shop.visibleOffers.filter(o => o.name !== '陨星') },
    { round: 1, units: [{ zone: 'bench', operator: '陨星', elite: false }] }, members, covs, new Set())
  assert.equal(after.choices[0].shopSlot, 1)
  assert.match(after.choices[0].note, /灵巧/)
  const banned = openShopDecision(economy, shop, empty, members, covs, new Set([ids['灵巧']]))
  assert.equal(banned.choices[0].shopSlot, 1)
  assert.doesNotMatch(banned.choices[0].note, /激活灵巧/)
})

test('empty board buys a known blocker before a ranged card when both can form the same pair', () => {
  const operators = [
    { name: '前排', charId: 'front', position: '近战', blockCount: 2, core: ['bond'], extra: [] },
    { name: '后排', charId: 'back', position: '远程', blockCount: 1, core: ['bond'], extra: ['other'] },
  ]
  const bonds = [{ id: 'bond', name: '本局盟约', thresholds: [2] }]
  const shop = { ...shelf, round: 1, money: 4, visibleOffers: [
    { shopSlot: 1, name: '后排', price: 2, affordable: true },
    { shopSlot: 2, name: '前排', price: 2, affordable: true },
  ] }
  const economy = { ...e, round: 1, money: 4, level: 1, upgradeCost: 5 }
  const decision = openShopDecision(economy, shop, { round: 1, units: [] }, operators, bonds, new Set())
  assert.equal(decision.choices[0].shopSlot, 2)
  assert.match(decision.choices[0].note, /前排可在近战位阻挡/)
  assert.match(decision.choices[0].note, /守线效果尚未估算/)
})

test('an all-ranged pair does not outrank a separately available blocker on an empty board', () => {
  const operators = [
    { name: '前排', charId: 'front', position: '近战', blockCount: 2, core: [], extra: [] },
    { name: '后排甲', charId: 'a', position: '远程', blockCount: 1, core: ['bond'], extra: [] },
    { name: '后排乙', charId: 'b', position: '远程', blockCount: 1, core: ['bond'], extra: [] },
  ]
  const shop = { ...shelf, round: 1, money: 6, visibleOffers: operators.map((op, shopSlot) =>
    ({ shopSlot, name: op.name, price: 2, affordable: true })) }
  const decision = openShopDecision({ ...e, round: 1, money: 6, level: 1, upgradeCost: 7 }, shop,
    { round: 1, units: [] }, operators, [{ id: 'bond', name: '本局盟约', thresholds: [2] }], new Set())
  assert.equal(decision.choices[0].shopSlot, 0)
  assert.match(decision.choices[0].note, /先买一名能在近战位阻挡的干员/)
})

test('a confirmed second opening pick fills the missing frontline and skips the first name', () => {
  const operators = [
    { name: '后排', charId: 'back', position: '远程', blockCount: 1, core: ['bond'], extra: [] },
    { name: '前排', charId: 'front', position: '近战', blockCount: 2, core: [], extra: [] },
    { name: '后排乙', charId: 'other', position: '远程', blockCount: 1, core: ['bond'], extra: [] },
  ]
  const economy = { ...e, round: 1, money: 4, level: 1, upgradeCost: 3 }
  const facts = { ...shelf, round: 1, money: 4, confirmedOpeningSecond: true,
    visibleOffers: operators.map((op, shopSlot) => ({ shopSlot: shopSlot + 1, name: op.name,
      price: 2, affordable: true })) }
  const decision = openShopDecision(economy, facts,
    { round: 1, units: [{ zone: 'bench', operator: '后排', elite: false }] }, operators,
    [{ id: 'bond', name: '本局盟约', thresholds: [2] }], new Set())
  assert.equal(decision.choices[0].shopSlot, 2)
  assert.match(decision.choices[0].note, /第二张先补能在近战位阻挡的干员/)
  assert.equal(decision.choices.some(choice => choice.kind === 'buy' && choice.shopSlot === 1), false)
})

test('a confirmed second opening pick with no known blocker returns control to the game picker', () => {
  const operators = [
    { name: '后排甲', charId: 'a', position: '远程', blockCount: 1, core: [], extra: [] },
    { name: '后排乙', charId: 'b', position: '远程', blockCount: 1, core: [], extra: [] },
  ]
  const facts = { ...shelf, round: 1, money: 4, confirmedOpeningSecond: true,
    visibleOffers: [{ shopSlot: 2, name: '后排乙', price: 2, affordable: true }] }
  const decision = openShopDecision({ ...e, round: 1, money: 4, level: 1, upgradeCost: 3 }, facts,
    { round: 1, units: [{ zone: 'bench', operator: '后排甲', elite: false }] }, operators, [], new Set())
  assert.equal(decision.choices.length, 0)
  assert.match(decision.missing.join(' '), /交回游戏原有选牌流程/)
})

test('speedy opening does not count two copies of the same operator as a covenant pair', () => {
  const operators = [{ name: '拜松', charId: 'b', core: ['炎'], extra: ['坚守'] },
    { name: '灰喉', charId: 'g', core: [], extra: ['精准'] }]
  const bonds = [{ id: '坚守', name: '坚守', kind: 'extra', thresholds: [2] }]
  const shop = { round: 1, money: 6, targetLineupId: null, freeRefresh: false, refreshCost: 1,
    rosterFresh: true, benchFull: false, shelfComplete: true, thirdCopies: [], secondCopies: [],
    visibleOffers: [0, 1].map(shopSlot => ({ shopSlot, name: '拜松', price: 2, affordable: true }))
      .concat({ shopSlot: 2, name: '灰喉', price: 2, affordable: true }) }
  const result = openShopDecision({ round: 1, money: 6, level: 1, upgradeCost: 1, rule: null },
    shop, { round: 1, units: [] }, operators, bonds, new Set())
  assert.equal(result.choices[0].shopSlot, 0)
  assert.doesNotMatch(result.choices[0].note, /可激活/)
})

test('saved speedy first shops keep an actionable first buy with duplicate offers', () => {
  // Only the current shelf, cost and first purchase are real observations.
  // The empty roster and absence of blocked bonds are bounded comparison inputs;
  // this helper is still withheld from the player in speedy mode.
  const fixture = JSON.parse(readFileSync(new URL('../../../docs/testing/evidence/speedy-first-shop-crosscheck-20261207.json', import.meta.url)))
  const raw = JSON.parse(readFileSync(new URL('../../../data/operators.json', import.meta.url)))
  const profiles = JSON.parse(readFileSync(new URL('../../../data/operator_profiles.json', import.meta.url))).operators
  const ids = JSON.parse(readFileSync(new URL('../../../data/covenant_ids.json', import.meta.url)))
  for (const sample of fixture.cases) {
    const names = new Set(sample.offers.map(offer => offer.name))
    const members = raw.operators.filter(op => names.has(op.name)).map(op => ({
      name: op.name, charId: op.name, position: profiles[op.name]?.position,
      blockCount: profiles[op.name]?.blockCount, core: op.coreCovenants.map(name => ids[name]),
      extra: op.additionalCovenants.map(name => ids[name]),
    }))
    const facts = { round: sample.round, money: sample.money, targetLineupId: null,
      freeRefresh: false, refreshCost: sample.refreshCost, rosterFresh: true,
      benchFull: false, shelfComplete: true, thirdCopies: [], secondCopies: [],
      visibleOffers: sample.offers.map(offer => ({ ...offer, affordable: true })) }
    const economy = { round: sample.round, money: sample.money, level: sample.level,
      upgradeCost: sample.upgradeCost, rule: null }
    const result = openShopDecision(economy, facts, { round: sample.round, units: [] },
      members, [], new Set())
    assert.equal(result.choices[0]?.kind, 'buy', sample.run)
    assert.equal(sample.offers.find(offer => offer.shopSlot === result.choices[0].shopSlot)?.name,
      sample.maaActualPurchases[0], sample.run)
    assert.doesNotMatch(result.choices[0].note, /可激活/, sample.run)
  }
})

test('archived round-five shelf changes direction when a new ally completes a live covenant', () => {
  // The shelf, prices, money and original three units are labeled from the
  // 2026-12-02 speedy round-five capture. Adding 烛煌 and the ban alternative
  // are controlled continuations, not observed later frames of that run.
  const raw = JSON.parse(readFileSync(new URL('../../../data/operators.json', import.meta.url))).operators
  const ids = JSON.parse(readFileSync(new URL('../../../data/covenant_ids.json', import.meta.url)))
  const catalog = JSON.parse(readFileSync(new URL('../../../data/covenants.json', import.meta.url))).covenants
  const names = new Set(['陨星', '缪尔赛思', '褐果', '寒檀', '海沫', '拜松', '深靛', '风丸', '烛煌'])
  const operators = raw.filter(op => names.has(op.name)).map(op => ({
    name: op.name, charId: op.name,
    core: op.coreCovenants.map(name => ids[name]),
    extra: op.additionalCovenants.map(name => ids[name]),
  }))
  const covenants = catalog.map(c => ({
    id: ids[c.name], name: c.name, kind: c.bondType === 'SEASON' ? 'core' : 'extra',
    thresholds: [c.activateCount],
  }))
  const visibleOffers = [['陨星', 2], ['缪尔赛思', 4], ['褐果', 2], ['寒檀', 3], ['海沫', 3]]
    .map(([name, price], index) => ({ shopSlot: index + 1, name, price, affordable: true }))
  const facts = { round: 5, money: 10, targetLineupId: null, freeRefresh: false, refreshCost: 1,
    rosterFresh: true, benchFull: false, shelfComplete: true, thirdCopies: [], secondCopies: [], visibleOffers }
  const economy = { round: 5, money: 10, level: 6, upgradeCost: null, rule: null }
  const board = names => ({ round: 5,
    units: names.map(operator => ({ zone: 'board', operator, elite: false, status: 'sure' })) })
  const original = openShopDecision(economy, facts, board(['拜松', '深靛', '风丸']),
    operators, covenants, new Set()).choices[0]
  assert.equal(original.kind, 'refresh')
  const afterBlaze = openShopDecision(economy, facts, board(['拜松', '深靛', '风丸', '烛煌']),
    operators, covenants, new Set()).choices[0]
  assert.equal(afterBlaze.kind, 'buy')
  assert.equal(afterBlaze.shopSlot, 1)
  assert.match(afterBlaze.note, /迅捷/)
  const blocked = openShopDecision(economy, facts, board(['拜松', '深靛', '风丸', '烛煌']),
    operators, covenants, new Set([ids['迅捷']])).choices[0]
  assert.equal(blocked.kind, 'refresh')
})
