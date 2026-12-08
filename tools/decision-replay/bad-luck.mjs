// Observed inputs: first MAA shop sweep in rounds 5–9, money and maxed shop.
// Controlled inputs: unknown equipment slot treated as sold, roster, bench
// capacity, refresh fee and absence of a tracked route. Each round resets to
// observed money. No combat or alternate income simulation.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {openShopDecision} from '../../src/ui/src/lib/openShopDecision.ts'
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url)))
const rows = read('./speedy-b-172338.json')
const reference = read('../../data/prts_operator_reference.json').operators
const ids = read('../../data/covenant_ids.json')
const operators = read('../../data/operators.json').operators.map(o => ({
  name:o.name, charId:reference.find(r => r.name === o.name)?.gameId,
  core:o.coreCovenants.map(n => ids[n]), extra:o.additionalCovenants.map(n => ids[n]), obtain:o.obtain,
}))
const covenants = read('../../data/covenants.json').covenants.filter(c=>c.bondType === 'SEASON')
  .map(c=>({id:ids[c.name],name:c.name,kind:'core',thresholds:[c.activateCount]}))

function replay(start, moneyCap = Infinity, assumeUnknownEquipmentSold = true) {
  const units = [{operator:start,zone:'board',elite:false}]
  const actions = []
  for (const row of rows) {
    const money = Math.min(row.money, moneyCap)
    const offers = row.cards.flatMap((c,shopSlot) => c.name ? [{...c,shopSlot,affordable:c.price<=money}] : [])
    const copies = offers.map(o => ({shopSlot:o.shopSlot,price:o.price,targetId:operators.find(p=>p.name===o.name)?.charId,
      normalCopies:units.filter(u=>u.operator===o.name && !u.elite).length}))
    const facts = {targetLineupId:null,round:row.round,money,shelfComplete:assumeUnknownEquipmentSold,visibleOffers:offers,
      rosterFresh:true,benchFull:false,thirdCopies:copies.filter(c=>c.normalCopies===2),
      secondCopies:copies.filter(c=>c.normalCopies===1),freeRefresh:false,refreshCost:2}
    const economy = {round:row.round,money,level:6,rule:null}
    const decide = f => openShopDecision(economy,f,{round:row.round,units},operators,covenants,new Set())
    assert.equal(decide({...facts,shelfComplete:false}).choices.length,0)
    if (!assumeUnknownEquipmentSold) { actions.push('unread'); continue }
    const result = decide(facts)
    if (row.round === 8) assert.ok(result.choices.every(c => !c.title.includes('诗怀雅')),
      'PRTS new operator must remain observation-only')
    const choice = result.choices[0]
    assert.ok(choice)
    if(choice.kind==='buy') {
      const card=offers.find(o=>o.shopSlot===choice.shopSlot)
      assert.ok(card && card.price<=money)
      const pair=units.filter(u=>u.operator===card.name && !u.elite)
      if(pair.length===2) {
        pair[0].elite=true
        units.splice(units.indexOf(pair[1]),1)
      } else units.push({operator:card.name,zone:'bench',elite:false})
    }
    actions.push(choice.kind)
    console.log(start,moneyCap,row.round,money,choice.title)
  }
  return actions
}
const holding = replay('夏栎')
const pair = replay('棘刺')
const short = replay('棘刺',2)
assert.deepEqual(replay('棘刺', Infinity, false), Array(rows.length).fill('unread'))
assert.equal(holding[1],'refresh')
assert.deepEqual(pair.slice(1,3),['buy','buy'])
assert.equal(short[1],'refresh')
