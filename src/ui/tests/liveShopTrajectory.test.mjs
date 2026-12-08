import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { openShopDecision } from '../src/lib/openShopDecision.ts'

const root = new URL('../../../', import.meta.url)
const rows = Object.fromEntries(readFileSync(new URL('src/StrongholdAssistant.Tests/TestData/live398/truth.tsv', root), 'utf8')
  .replace(/^\uFEFF/, '').trim().split(/\r?\n/).slice(1)
  .map(line => line.split('\t')).map(row => [row[0], row]))
const catalog = JSON.parse(readFileSync(new URL('data/operators.json', root))).operators
const profiles = JSON.parse(readFileSync(new URL('data/operator_profiles.json', root))).operators
const ids = JSON.parse(readFileSync(new URL('data/covenant_ids.json', root)))
const operators = catalog.filter(operator => ['褐果', '烈夏', '拜松', '夏栎', '角峰', '卡达'].includes(operator.name))
  .map(operator => ({ name: operator.name, charId: operator.name,
    position: profiles[operator.name]?.position, blockCount: profiles[operator.name]?.blockCount,
    core: operator.coreCovenants.map(name => ids[name]),
    extra: operator.additionalCovenants.map(name => ids[name]) }))

function observation(frame, held, confirmedOpeningSecond = false) {
  const row = rows[frame]
  assert.ok(row, `missing saved frame ${frame}`)
  const money = Number(row[4])
  const offers = row[8].split(' ').flatMap((label, shopSlot) => {
    if (label === '-') return []
    const match = /^(.*?)(\d+)$/.exec(label)
    assert.ok(match, `unreadable saved shelf label: ${label}`)
    const price = Number(match[2])
    return [{ shopSlot, name: match[1], price, affordable: price <= money }]
  })
  const economy = { round: Number(row[2]), money, level: Number(row[5]),
    upgradeCost: Number(row[6]), rule: null }
  const facts = { round: economy.round, money, targetLineupId: null, freeRefresh: false,
    refreshCost: Number(row[7]), rosterFresh: true, benchFull: false,
    shelfComplete: true, confirmedOpeningSecond, thirdCopies: [], secondCopies: [],
    visibleOffers: offers }
  const field = { round: economy.round, units: held.map(operator =>
    ({ zone: 'bench', operator, elite: false })) }
  return { row, economy, facts, field }
}

test('saved purchase, sale and refresh frames change the next step without carrying old cards forward', () => {
  // Money, level, prices, slot positions and names are human-labeled from one
  // actual MuMu session. Holdings and a complete current read are bounded
  // inputs; this test does not claim that the Windows OCR or host observed them.
  const sequence = [
    ['05', [], false, 'buy'],
    ['06', ['褐果'], true, 'buy'],
    ['07', ['褐果', '烈夏'], false, 'hold'],
    ['11', ['褐果', '烈夏'], false, 'refresh'],
    ['12', ['褐果', '烈夏'], false, 'hold'],
  ]
  const decisions = sequence.map(([frame, held, second, expected]) => {
    const { economy, facts, field } = observation(frame, held, second)
    const result = openShopDecision(economy, facts, field, operators, [], new Set())
    assert.deepEqual(result.missing, [], `frame ${frame}`)
    assert.equal(result.choices[0]?.kind, expected, `frame ${frame}`)
    return { frame, choice: result.choices[0], facts }
  })
  assert.equal(decisions[0].choice.shopSlot, 4, 'initial advice prefers a visible blocker')
  assert.equal(decisions[1].choice.shopSlot, 4, 'after the ranged first pick, buy a visible blocker')
  assert.equal(decisions[1].choice.cost, 2)
  assert.equal(decisions[3].choice.cost, 1, 'the sale funded exactly one paid refresh')
  assert.deepEqual(decisions[4].facts.visibleOffers.map(offer => offer.name),
    ['坚守盾牌', '夏栎', '角峰', '卡达'])
  assert.ok(!decisions[4].facts.visibleOffers.some(offer => offer.name === '盟约之币'))
  assert.ok(!decisions[4].choice.title.includes('烈夏'))
})
