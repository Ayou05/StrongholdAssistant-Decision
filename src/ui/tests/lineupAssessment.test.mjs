import assert from 'node:assert/strict'
import test, { after } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({ configFile: fileURLToPath(new URL('../vite.config.ts', import.meta.url)), server: { middlewareMode: true }, appType: 'custom' })
const { assessLineupCandidate, lineupRecommendationReady } = await vite.ssrLoadModule('/src/lib/lineupAssessment.ts')
const { openingRoutes } = await vite.ssrLoadModule('/src/lib/openingRoutes.ts')
const { autoRoutePublished } = await vite.ssrLoadModule('/src/lib/guidePublication.ts')
const { lineupEvidenceKey } = await vite.ssrLoadModule('/src/lib/lineupEvidence.ts')
after(() => vite.close())

const catalog = {
  operators: ['甲', '乙'].map((name) => ({ name, tier: 2, core: ['yan'], extra: [], obtain: undefined })),
  equipment: [],
  covenants: [{ id: 'yan', thresholds: [1, 2] }],
  strategies: [],
}
const match = (overrides = {}) => ({
  source: 'recognized', strategyId: null, covenants: [], bannedOperators: [], banGroups: [],
  bansScanned: false, ...overrides,
})
const lineup = (overrides = {}) => ({
  id: 'test', name: '测试阵容', members: [{ name: '甲' }], groups: [], goals: [],
  equipment: [], stages: [], ...overrides,
})

test('unreviewed PRTS operators stay visible but do not become an opening route', () => {
  const updated = { ...catalog, operators: [...catalog.operators,
    { name: '待验证新卡', tier: 3, core: ['yan'], extra: [], obtain: 'PRTS 图鉴已收录，游戏识别待验证' }] }
  const unreviewed = lineup({ id: 'new', members: [{ name: '待验证新卡', key: true }] })
  const playable = lineup({ id: 'known', members: [{ name: '甲', key: true }] })
  const offers = [{ shopSlot: 1, name: '待验证新卡', price: 3, affordable: true },
    { shopSlot: 2, name: '甲', price: 2, affordable: true }]
  assert.equal(lineupRecommendationReady(unreviewed, updated), false)
  const routes = openingRoutes([unreviewed, playable], updated, match({ bansScanned: true }), 1,
    new Set(), offers, null)
  assert.equal(routes[0].lineup.id, 'known')
  assert.equal(routes.find((route) => route.lineup.id === 'new').recommendable, false)
  assert.deepEqual(routes.find((route) => route.lineup.id === 'new').offers, [])
})

test('an imported guide needs a matching reviewed publication before automatic route selection', () => {
  const selected = lineup({ id: 'guide-1', strategyId: 'strategy-a' })
  selected.origin = { kind: 'skland', id: 'post-1', url: '', author: '', sourceVersion: 'V3_1_1',
    sourceUpdatedAt: null, contentKey: lineupEvidenceKey(selected) }
  const currentMatch = match({ bansScanned: true, strategyId: 'strategy-a', mode: { id: 'N12', name: '规程 12' } })
  const offer = { shopSlot: 0, name: '甲', price: 2, affordable: true }
  const routes = openingRoutes([selected], catalog, currentMatch, 1, new Set(), [offer], null)
  assert.equal(routes[0].recommendable, true)
  assert.equal(routes[0].autoApproved, false)
  const reviewed = { originKind: 'skland', originId: 'post-1', contentKey: selected.origin.contentKey,
    sourceVersion: 'V3_1_1', season: 'act3autochess/V3_1_1', modeId: 'N12', strategyId: 'strategy-a' }
  assert.equal(autoRoutePublished(selected, currentMatch, [reviewed]), true)
  const selfMade = lineup({ id: 'local-plan', strategyId: 'strategy-a' })
  assert.equal(autoRoutePublished(selfMade, currentMatch, [reviewed]), false)
  assert.equal(autoRoutePublished(selfMade, currentMatch, [{ ...reviewed, originKind: 'local',
    originId: 'local-plan', contentKey: lineupEvidenceKey(selfMade), sourceVersion: null }]), true)
  assert.equal(autoRoutePublished(selected, match({ ...currentMatch, mode: { id: 'N16' } }), [reviewed]), false)
  assert.equal(autoRoutePublished(selected, match({ ...currentMatch, strategyId: 'strategy-b' }), [reviewed]), false)
  selected.members[0].key = true
  assert.equal(autoRoutePublished(selected, currentMatch, [reviewed]), false)
})

test('a guide with an unreviewed optional substitute remains recommendable when verified choices suffice', () => {
  const updated = { ...catalog, operators: [...catalog.operators,
    { name: '待验证新卡', tier: 3, core: ['yan'], extra: [], obtain: 'PRTS 图鉴已收录，游戏识别待验证' }] }
  assert.equal(lineupRecommendationReady(lineup({ members: [], groups: [{ need: 1,
    members: [{ name: '甲' }, { name: '待验证新卡' }] }] }), updated), true)
  assert.equal(lineupRecommendationReady(lineup({ members: [], groups: [{ need: 2,
    members: [{ name: '甲' }, { name: '待验证新卡' }] }] }), updated), false)
})

test('partial opening bans do not turn an unconfirmed candidate into a blocked lineup', () => {
  const result = assessLineupCandidate(lineup(), catalog,
    match({ bannedOperators: ['甲'], bansScanned: false }))
  assert.notEqual(result.status, 'blocked')
  assert.notEqual(result.label, '本局不宜照搬')
  assert.equal(result.label, '禁用待确认')
  assert.equal(result.globalOnly, false)
})

test('unread bans shared by every route can be shown once above the list', () => {
  const result = assessLineupCandidate(lineup(), catalog, match())
  assert.equal(result.label, '禁用待确认')
  assert.equal(result.globalOnly, true)
})

test('one shared unread-ban notice does not hide a guide-specific strategy mismatch', () => {
  const local = { ...catalog, strategies: [{ id: 'strategy-a' }, { id: 'strategy-b' }] }
  const result = assessLineupCandidate(lineup({ strategyId: 'strategy-a' }), local,
    match({ strategyId: 'strategy-b', bansScanned: false }))
  assert.equal(result.label, '本局策略不同')
  assert.equal(result.globalOnly, false)
})

test('editing one covenant does not confirm every derived ban', () => {
  const result = assessLineupCandidate(lineup(), catalog,
    match({ source: 'manual', bannedOperators: ['甲'], bansScanned: false }))
  assert.equal(result.status, 'needs_review')
  assert.equal(result.label, '禁用待确认')
})

test('a guessed ban slot waits for confirmation but a read slot can block', () => {
  const guessed = match({ banGroups: [{ slots: [{ name: '甲', inferred: true }] }] })
  assert.equal(assessLineupCandidate(lineup(), catalog, guessed).status, 'needs_review')
  const read = match({ banGroups: [{ slots: [{ name: '甲', inferred: false }] }] })
  assert.equal(assessLineupCandidate(lineup(), catalog, read).label, '甲被禁')
})

test('scan coverage never promotes a covenant deduction into a confirmed ban', () => {
  const result = assessLineupCandidate(lineup(), catalog,
    match({ bansScanned: true, bannedOperators: ['甲'], banGroups: [{ slots: [{ name: '甲', inferred: true }] }] }))
  assert.equal(result.status, 'needs_review')
  assert.equal(result.label, '禁用待确认')
  assert.ok(result.reasons.some((reason) => reason.includes('被推算为禁用')))
})

test('confirmed fixed ban gets a concrete label', () => {
  const result = assessLineupCandidate(lineup(), catalog,
    match({ bannedOperators: ['甲'], confirmedBannedOperators: ['甲'], bansScanned: true }))
  assert.equal(result.status, 'blocked')
  assert.equal(result.label, '甲被禁')
  assert.ok(result.reasons.some((reason) => reason.includes('固定干员本局被禁')))
})

test('a valid substitute keeps the lineup usable when another member is banned', () => {
  const result = assessLineupCandidate(lineup({ members: [], groups: [{ need: 1, members: [{ name: '甲' }, { name: '乙' }] }] }), catalog,
    match({ source: 'manual', bannedOperators: ['甲'], confirmedBannedOperators: ['甲'] }))
  assert.notEqual(result.status, 'blocked')
  assert.notEqual(result.label, '替补凑不齐')
  assert.ok(result.reasons.some((reason) => reason.includes('可从乙中选 1 名')))
})

test('confirmed bans that leave too few substitutes get a concrete label', () => {
  const result = assessLineupCandidate(lineup({ members: [], groups: [{ need: 1, members: [{ name: '甲' }, { name: '乙' }] }] }), catalog,
    match({ source: 'manual', bannedOperators: ['甲', '乙'], confirmedBannedOperators: ['甲', '乙'] }))
  assert.equal(result.status, 'blocked')
  assert.equal(result.label, '替补凑不齐')
  assert.ok(result.reasons.some((reason) => reason.includes('只剩 0 名候选')))
})

test('an unknown substitute is a review item, not proof that the group cannot be formed', () => {
  const guide = lineup({ members: [], groups: [{ need: 2,
    members: [{ name: '甲' }, { name: '乙' }, { name: '新干员' }] }] })
  const result = assessLineupCandidate(guide, catalog,
    match({ bansScanned: true, confirmedBannedOperators: ['甲'] }))
  assert.equal(result.status, 'needs_review')
  assert.equal(result.label, '替补资料待核')
  assert.ok(result.reasons.some((reason) => reason.includes('另有 1 名待确认')))
})

test('an incomplete target covenant gets its own label', () => {
  const result = assessLineupCandidate(lineup({ goals: [{ id: 'yan', level: 1 }] }), catalog,
    match({ covenants: [{ id: 'yan', incomplete: true }] }))
  assert.equal(result.status, 'blocked')
  assert.equal(result.label, '盟约阵容不全')
})

test('an unrecognized or stale empty snapshot does not claim a known ban', () => {
  const result = assessLineupCandidate(lineup(), catalog,
    match({ source: 'none', bannedOperators: ['甲'], bansScanned: false }))
  assert.notEqual(result.status, 'blocked')
  assert.notEqual(result.label, '有固定干员被禁')
})

test('a banned fixed member names a same-goal replacement without claiming equal combat value', () => {
  const result = assessLineupCandidate(lineup({ goals: [{ id: 'yan', level: 1 }] }), catalog,
    match({ source: 'manual', bannedOperators: ['甲'], confirmedBannedOperators: ['甲'] }))
  assert.equal(result.label, '甲被禁')
  assert.match(result.reasons[0], /甲/)
  assert.ok(result.reasons.some((reason) => reason.includes('同目标盟约可考虑乙') && reason.includes('技能和站位仍需另看')))
})

test('a visible ban can suggest a replacement while the rest of the ban list is unread', () => {
  const result = assessLineupCandidate(lineup({ goals: [{ id: 'yan', level: 1 }] }), catalog,
    match({ banGroups: [{ slots: [{ name: '甲' }] }] }))
  assert.equal(result.label, '甲被禁')
  assert.ok(result.reasons.some((reason) => reason.includes('同目标盟约可考虑乙') && reason.includes('完整禁用名单待读')))
})

test('overlapping guide stages are clearly identified as a guide problem', () => {
  const result = assessLineupCandidate(lineup({ stages: [
    { fromRound: 1, toRound: 4, members: [{ name: '甲' }], groups: [], goals: [], equipment: [] },
    { fromRound: 4, toRound: 6, members: [{ name: '乙' }], groups: [], goals: [], equipment: [] },
  ] }), catalog, match())
  assert.equal(result.status, 'blocked')
  assert.equal(result.label, '攻略回合有误')
})

test('new PRTS catalog entry asks for recognition review without calling it unrecruitable', () => {
  const current = { ...catalog, operators: [{ ...catalog.operators[0], obtain: 'PRTS 图鉴已收录，游戏识别待验证' }] }
  const result = assessLineupCandidate(lineup(), current, match({ source: 'manual' }))
  assert.equal(result.label, '新干员待验证')
  assert.ok(result.reasons.some((reason) => reason.includes('识别和推荐待验证')))
  assert.ok(result.reasons.every((reason) => !reason.includes('不能从商店招募')))
})
