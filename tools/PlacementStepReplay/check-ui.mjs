// From the repo root: dotnet run --project tools/PlacementStepReplay -- data | node tools/PlacementStepReplay/check-ui.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { placementStep } from '../../src/ui/src/lib/placementStep.ts'

const { previousHp, plan, field, board, mode, enemyTypes } = JSON.parse(readFileSync(0, 'utf8'))
const match = { economy: { round: field.round }, mode: { id: mode }, solo: true, bossId: null, enemyTypes }
const hint = placementStep(plan, field, board, match)
assert.equal(hint.ready, true)
assert.match(hint.title, /银灰从 B5 移到 D3，朝右/)
assert.match(hint.note, /14.7 降至 13.5/)
for (const blocked of [
  placementStep(plan, field, { ...board, mapId: null }, match),
  placementStep(plan, field, { ...board, routes: [] }, match),
  placementStep(plan, field, board, { ...match, economy: { round: 9 } }),
  placementStep(plan, field, board, { ...match, enemyTypes: [] }),
  placementStep(plan, { ...field, updatedAt: 'later' }, board, match),
  placementStep(plan, { ...field, summons: [plan.step.move.to] }, board, match),
]) assert.equal(blocked.ready, false)
console.log(hint.title + '。' + hint.note)

// Same real round-eight shelf throughout. The m10 board, HP, mode, refresh
// price and inventory are counterfactual inputs, not a reconstruction of that run.
const {openShopDecision} = await import('../../src/ui/src/lib/openShopDecision.ts')
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url)))
const shelf = read('../decision-replay/speedy-b-172338.json').find(r => r.round === 8)
const visibleOffers = shelf.cards.flatMap((c, shopSlot) => c.name ? [{...c, shopSlot, affordable:true}] : [])
const operators = read('../../data/operators.json').operators.map(o => ({name:o.name,core:o.coreCovenants}))
const bonds = read('../../data/covenants.json').covenants.filter(c => c.bondType === 'SEASON')
  .map(c => ({id:c.name,name:c.name,kind:'core',thresholds:[c.activateCount]}))
const facts = {round:8,money:shelf.money,targetLineupId:null,shelfComplete:true,rosterFresh:true,
  visibleOffers,thirdCopies:[],secondCopies:[],refreshCost:2,benchFull:false}
const decide = (prior, move = hint) => openShopDecision({round:8,money:shelf.money,level:6,rule:null},
  {...facts, previousHp:prior}, field, operators, bonds, new Set(), move).choices[0]
for (const prior of [null, {...previousHp,round:6}, {...previousHp,before:8}, {...previousHp,after:13}])
  assert.equal(decide(prior).kind,'hold')
assert.equal(decide(previousHp,placementStep(plan,field,{...board,routes:[]},match)).kind,'hold')
assert.equal(decide(previousHp).kind,'move')
assert.equal(decide(previousHp).title,hint.title)
console.log(decide(previousHp).note)

// Independent 20261202-184704 ledger rows. Only rounds and starting cash
// below are observed. The ledger does not certify six slots, HP, or occupancy.
const { advanceRouteMemory, consecutiveRouteMisses, routePivot } = await import('../../src/ui/src/lib/routePivot.ts')
const { pressureMove } = await import('../../src/ui/src/lib/openShopDecision.ts')
let memory = { id: 'review', keyOwned: null, observations: [] }
for (const [round, money] of [[1, 6], [2, 7]]) {
  memory = advanceRouteMemory(memory, 'review', round, null, null, 0)
  const partial = { round, money, targetLineupId: 'review', shelfComplete: false }
  assert.equal(consecutiveRouteMisses(memory.observations), 0)
  assert.equal(routePivot([], 'review', partial, money, 0), null)
  assert.equal(pressureMove(round, partial, null), null)
}
// Counterfactual round 8: keep the production-verified move, withdraw shop evidence.
const incomplete = { ...facts, shelfComplete: false, previousHp }
assert.equal(routePivot([], 'review', incomplete, shelf.money, 2), null)
assert.deepEqual(openShopDecision({round:8,money:shelf.money,level:6}, incomplete, field, operators, bonds, new Set()).choices, [])
assert.equal(pressureMove(8, incomplete, hint)?.title, hint.title)
assert.equal(pressureMove(9, incomplete, hint), null)
assert.equal(pressureMove(8, {...incomplete,previousHp:{...previousHp,round:6}}, hint), null)
assert.equal(pressureMove(8, incomplete, placementStep(plan,{...field,updatedAt:'newer'},board,match)),null)
console.log('Partial real ledger: 2 rounds, 0 recorded misses. Synthetic incomplete shelf: '+pressureMove(8,incomplete,hint).title)
