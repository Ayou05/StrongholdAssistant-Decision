// Archived round/price/card inputs. Routes below are counterfactual covenant pools,
// not a reconstruction of the player's unknown lineup, holdings or bans.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { advanceRouteMemory, consecutiveRouteMisses, routePivot } from '../../src/ui/src/lib/routePivot.ts'
const read = p => JSON.parse(readFileSync(new URL(p, import.meta.url)))
const shelves = read('./speedy-b-172338.json')
const catalog = read('../../data/operators.json').operators
const target = '谢拉格'
const alternative = '伊比利亚'
const pools = [target, alternative].map(id => ({
  id, members: catalog.filter(op => !op.obtain && op.coreCovenants.includes(id)).map(op => op.name),
}))

function replay(assumeUnknownSlotSold, held, { moneyCap = Infinity, carryFunds = false, benchFull = false, defense = null } = {}) {
  let memory = { id: target, keyOwned: null, observations: [] }
  const choices = []
  for (const row of shelves) {
    const money = Math.min(row.money, moneyCap)
    const complete = assumeUnknownSlotSold || row.cards.every(c => c.name != null)
    const offers = row.cards.flatMap((c, shopSlot) => c.name ? [{ ...c, shopSlot, affordable: c.price <= money }] : [])
    // Treat every member as a route key for this comparison only. Keep slot numbers intact.
    const routes = pools.map(({ id, members }) => {
      const matches = offers.filter(o => members.includes(o.name))
      const affordable = matches.filter(o => o.affordable)
      const owned = members.filter(n => held.includes(n)).length
      return { lineup: { id }, assessment: { status: 'available' }, autoApproved: true, recommendable: true,
        needed: members.length,
        owned, keyOwned: owned, offers: matches, keyVisible: matches.length,
        keyOffers: affordable.length, keyOfferSlots: affordable.map(o => o.shopSlot) }
    })
    memory = advanceRouteMemory(memory, target, row.round, complete ? offers : null, routes[0].keyOwned, routes[0].keyVisible)
    const missed = consecutiveRouteMisses(memory.observations)
    const union = new Set(catalog.filter(op => held.includes(op.name)).flatMap(op => op.coreCovenants))
    const pivot = routePivot(routes, target, { targetLineupId: target, money, rosterFresh: true,
      shelfComplete: complete, visibleOffers: offers, thirdCopies: [], benchFull }, money, missed, {
        carryFunds, defense, sharedBonds: name => catalog.find(op => op.name === name)?.coreCovenants.filter(c => union.has(c)) ?? [],
      })
    console.log(row.round, complete ? 'assumed sold' : 'unread slot', held, missed, pivot?.offer?.name ?? null)
    choices.push(pivot?.step ?? null)
  }
  return choices
}
assert.ok(replay(false, ['瑰盐']).every(x => x == null))
const bridge = replay(true, ['瑰盐'])[2]
assert.equal(bridge.title, '买第 3 格的棘刺')
assert.match(bridge.note, /花 4，余 7.*伊比利亚/)
assert.ok(replay(true, ['初雪']).every(x => x == null))

// Identical five shelves. Only the explicitly controlled context changes.
assert.equal(replay(true, ['瑰盐'], { carryFunds: true, moneyCap: 6 })[2].kind, 'hold')
assert.equal(replay(true, ['瑰盐'], { carryFunds: false, moneyCap: 6 })[2].kind, 'buy')
assert.equal(replay(true, ['瑰盐'], { benchFull: true })[2].kind, 'hold')
assert.equal(replay(true, ['瑰盐'], { benchFull: null })[2].kind, 'hold')
