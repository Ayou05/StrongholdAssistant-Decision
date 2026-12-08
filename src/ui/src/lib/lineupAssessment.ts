import type { Catalog, Lineup, LineupGroup, LineupMember, MatchInfo, PrtsReferenceDocument } from './api/types'
import { ELITE_COVENANT } from './opconfig'
import { isPrtsDisplayOnly } from './operatorAvailability'
import { allStages } from './stages'
import strategyData from '../../../../data/strategies.json'

const currentGuideVersion = strategyData.season.split('/').at(-1) ?? ''

export type CandidateAssessment = {
  status: 'blocked' | 'needs_review' | 'candidate'
  label: string
  reasons: string[]
  /** The only uncertainty belongs to the whole match, so show it once above the list. */
  globalOnly: boolean
  /** 排序只表示本局可用性，不表示通关概率或实战验证。 */
  rank: number
}

/** Keep unreviewed catalog additions visible in guides without selecting a route that depends on them. */
export function lineupRecommendationReady(lineup: Lineup, catalog: Catalog): boolean {
  const operators = new Map(catalog.operators.map((operator) => [operator.name, operator]))
  const verified = (name: string) => {
    const operator = operators.get(name)
    return !!operator && !isPrtsDisplayOnly(operator)
  }
  return allStages(lineup).every((stage) => stage.members.every((member) => verified(member.name))
    && (stage.groups ?? []).every((group) => group.members.filter((member) => verified(member.name)).length >= group.need))
}

/** 来源无关的静态核验。通关证据须另行绑定版本、本局条件和实战记录。 */
export function assessLineupCandidate(
  lineup: Lineup,
  catalog: Catalog,
  match: MatchInfo,
  missing: { operators: number; equipment: number } = { operators: 0, equipment: 0 },
  prts: PrtsReferenceDocument | null = null,
  sourceVersionId?: string,
): CandidateAssessment {
  const operators = new Map(catalog.operators.map((op) => [op.name, op]))
  const equipment = new Set(catalog.equipment.map((eq) => eq.name))
  const covenants = new Map(catalog.covenants.map((c) => [c.id, c]))
  const strategies = new Set(catalog.strategies.map((s) => s.id))
  // The aggregate list includes covenant deductions and unique-candidate OCR
  // guesses, even if a future scan can prove full screen coverage. Only a read
  // slot or explicit correction can rule a guide out.
  const banned = new Set<string>([
    ...(match.source !== 'none' ? match.confirmedBannedOperators ?? [] : []),
    ...(match.source !== 'none' ? match.banGroups.flatMap((group) => group.slots.flatMap((slot) =>
      slot.name && !slot.inferred ? [slot.name] : [])) : []),
  ])
  const suspected = new Set(match.source === 'none' ? [] : match.bannedOperators.filter((name) => !banned.has(name)))
  const prtsNames = prts && new Set(prts.operators.flatMap((op) => [op.name, ...op.aliases]))
  const reasons: string[] = []
  const bannedFixedNames = new Set<string>()
  let blocked = false
  let review = false
  let rank = 0
  const note = (reason: string) => { if (!reasons.includes(reason)) reasons.push(reason) }
  const add = (reason: string, severity: 'blocked' | 'review', weight: number) => {
    note(reason)
    if (severity === 'blocked') blocked = true
    else review = true
    rank += weight
  }

  if (match.source === 'none') add('尚未识别本局禁用名单，先确认开局信息', 'review', 100)
  else if (!match.bansScanned)
    add('本局禁用名单尚未读全，阵容可用性待确认', 'review', 100)

  if (missing.operators || missing.equipment)
    add(`原攻略有 ${missing.operators} 名干员、${missing.equipment} 件装备尚未对上当前图鉴`, 'review', 500)
  if (sourceVersionId !== undefined) {
    if (!sourceVersionId) add('攻略未标明赛季版本，规则可能已变化', 'review', 200)
    else if (currentGuideVersion && sourceVersionId !== currentGuideVersion)
      add(`攻略使用 ${sourceVersionId} 版规则，当前图鉴为 ${currentGuideVersion}`, 'review', 250)
  }
  if (prtsNames) {
    const names = new Set([
      ...lineup.members.map((m) => m.name),
      ...(lineup.groups ?? []).flatMap((g) => g.members.map((m) => m.name)),
      ...(lineup.stages ?? []).flatMap((s) => [...s.members.map((m) => m.name), ...(s.groups ?? []).flatMap((g) => g.members.map((m) => m.name))]),
    ])
    const absent = [...names].filter((name) => !prtsNames.has(name))
    if (absent.length) add(`当前 PRTS 干员页未列出 ${absent.length} 名，先核对攻略适用版本`, 'review', 250)
  }
  if (lineup.strategyId && !strategies.has(lineup.strategyId))
    add('攻略策略未收录，暂时无法核对其打法', 'review', 300)
  else if (match.source !== 'none' && lineup.strategyId && match.strategyId && lineup.strategyId !== match.strategyId)
    add('攻略使用的策略与本局不同', 'review', 100)

  const inspect = (members: LineupMember[], groups: LineupGroup[] = [], goals = lineup.goals, stage = '成型阵容') => {
    const fixed = new Set(members.map((m) => m.name))
    if (fixed.size !== members.length) add(`${stage}重复使用同一名干员`, 'review', 100)
    for (const member of [...members, ...groups.flatMap((g) => g.members)]) {
      const op = operators.get(member.name)
      if (!op) add(`${stage}有未收录干员`, 'review', 300)
      else if (isPrtsDisplayOnly(op)) add(`${stage}包含识别和推荐待验证的新干员：${member.name}`, 'review', 150)
      else if (op.obtain) add(`${stage}包含不能从商店招募的干员：${member.name}`, 'review', 150)
      if (member.equipment?.some((eq) => !equipment.has(eq.name))) add(`${stage}有未收录装备`, 'review', 150)
    }
    const uncertain = [...new Set([...members, ...groups.flatMap((g) => g.members)]
      .map((member) => member.name).filter((name) => suspected.has(name)))]
    if (uncertain.length)
      add(`${stage}的${uncertain.join('、')}被推算为禁用，仍需看游戏禁用列表确认`, 'review', 100)
    for (const group of groups) {
      const remaining = group.members.filter((m) => !banned.has(m.name))
      const available = remaining.filter((m) => operators.has(m.name))
      const bannedChoices = group.members.filter((m) => banned.has(m.name)).map((m) => m.name)
      if (group.need < 1 || group.need > group.members.length)
        add(`${stage}的替代人选人数有误`, 'blocked', 1000)
      else if (remaining.length < group.need)
        add(`${stage}的替代人选本局凑不齐：需 ${group.need} 名，已确认禁用后只剩 ${remaining.length} 名候选`, 'blocked', 1000)
      else if (available.length < group.need)
        add(`${stage}的替代人选有未收录干员：已核对 ${available.length} 名，另有 ${remaining.length - available.length} 名待确认`, 'review', 250)
      else if (bannedChoices.length)
        note(`${stage}的${bannedChoices.join('、')}被禁；可从${available.map((m) => m.name).join('、')}中选 ${group.need} 名`)
    }
    const bannedFixed = members.filter((m) => banned.has(m.name)).map((m) => m.name)
    if (match.source !== 'none' && bannedFixed.length) {
      bannedFixed.forEach((name) => bannedFixedNames.add(name))
      add(`${stage}有固定干员本局被禁：${bannedFixed.join('、')}`, 'blocked', 1000)
      const occupied = new Set([...members, ...groups.flatMap((group) => group.members)].map((m) => m.name))
      // Several fixed bans mean this guide needs a new route, not a long list
      // of speculative one-for-one swaps under a short match timer.
      for (const name of bannedFixed.length <= 2 ? bannedFixed : []) {
        const original = operators.get(name)
        if (!original) continue
        const goalIds = goals.filter((goal) => goal.id !== ELITE_COVENANT &&
          (original.core.includes(goal.id) || original.extra.includes(goal.id))).map((goal) => goal.id)
        if (!goalIds.length) continue
        const choices = [...operators.values()].filter((op) =>
          !op.obtain && !op.diy && !banned.has(op.name) && !occupied.has(op.name) &&
          op.tier <= original.tier && goalIds.every((id) => op.core.includes(id) || op.extra.includes(id)),
        ).sort((a, b) => Math.abs(a.tier - original.tier) - Math.abs(b.tier - original.tier)
          || a.name.localeCompare(b.name, 'zh')).slice(0, 2)
        if (choices.length) note(`${name}被禁；同目标盟约可考虑${choices.map((op) => op.name).join('、')}${match.bansScanned || match.source === 'manual' ? '' : '（完整禁用名单待读）'}。技能和站位仍需另看。`)
      }
    }
    for (const goal of goals) {
      const covenant = covenants.get(goal.id)
      if (!covenant || !covenant.thresholds[goal.level - 1]) {
        add(`${stage}有无法核对的盟约目标`, 'review', 300)
        continue
      }
      if (match.source !== 'none' && match.covenants.some((c) => c.id === goal.id && c.incomplete))
        add(`${stage}的目标盟约本局阵容不完整：${covenant.name}`, 'blocked', 1000)
      const possible = new Set([...members, ...groups.flatMap((g) => g.members)].filter((m) => !banned.has(m.name)).filter((m) => {
        const op = operators.get(m.name)
        return op && (goal.id === ELITE_COVENANT ? !!m.elite : op.core.includes(goal.id) || op.extra.includes(goal.id))
      }).map((m) => m.name)).size
      if (possible < covenant.thresholds[goal.level - 1])
        add(`${stage}列出的干员不足以凑齐目标盟约`, 'review', 100)
    }
    const unknownEquipment = lineup.equipment.filter((name) => !equipment.has(name))
    if (unknownEquipment.length) add('阵容有未收录装备', 'review', 150)
  }

  inspect(lineup.members, lineup.groups)
  const stages = [...(lineup.stages ?? [])].sort((a, b) => a.fromRound - b.fromRound)
  for (let i = 0; i < stages.length; i++) {
    const stage = stages[i]
    const title = `${stage.fromRound}～${stage.toRound} 回合`
    if (stage.fromRound < 1 || stage.toRound < stage.fromRound || (i > 0 && stages[i - 1].toRound >= stage.fromRound))
      add('攻略的回合阶段有重叠或范围错误', 'blocked', 1000)
    inspect(stage.members, stage.groups, stage.goals, title)
    if (stage.equipment.some((eq) => !equipment.has(eq))) add(`${title}有未收录装备`, 'review', 150)
    const earlyHighTier = stage.members.filter((m) => (operators.get(m.name)?.tier ?? 0) >= 5 && stage.toRound <= 4)
    if (earlyHighTier.length >= 2) add(`${title}需要较早凑齐多名高阶干员，成型难度较高`, 'review', 100)
  }

  const reasonPriority = (reason: string) =>
    reason.includes('固定干员本局被禁') ? 0
      : reason.includes('被禁；同目标盟约') ? 1
        : reason.includes('替代人选本局凑不齐') || reason.includes('替代人选有未收录干员')
          || reason.includes('目标盟约本局阵容不完整') || reason.includes('回合阶段有重叠') ? 2 : 3
  const orderedReasons = [...reasons].sort((a, b) => reasonPriority(a) - reasonPriority(b))
  const globalOnly = orderedReasons.length > 0 && orderedReasons.every((reason) =>
    reason === '尚未识别本局禁用名单，先确认开局信息'
    || reason === '本局禁用名单尚未读全，阵容可用性待确认')

  return {
    status: blocked ? 'blocked' : review ? 'needs_review' : 'candidate',
    label: blocked
      ? bannedFixedNames.size ? bannedFixedNames.size === 1 ? `${[...bannedFixedNames][0]}被禁` : `${bannedFixedNames.size}名固定干员被禁`
        : reasons.some((reason) => reason.includes('替代人选本局凑不齐')) ? '替补凑不齐'
          : reasons.some((reason) => reason.includes('目标盟约本局阵容不完整')) ? '盟约阵容不全'
            : reasons.some((reason) => reason.includes('回合阶段有重叠或范围错误')) ? '攻略回合有误'
              : '阵容条件有误'
      : review ? reasons.some((reason) => reason.includes('替代人选有未收录干员')) ? '替补资料待核'
        : reasons.some((reason) => reason.includes('识别和推荐待验证的新干员')) ? '新干员待验证'
          : reasons.some((reason) => reason.includes('被推算为禁用')) ? '禁用待确认'
            : reasons.some((reason) => reason.includes('攻略使用的策略与本局不同')) ? '本局策略不同'
              : reasons.some((reason) => reason.includes('攻略使用') && reason.includes('版规则')) ? '攻略版本待核'
                : reasons.some((reason) => reason.includes('原攻略有')) ? '攻略资料待核'
                  : globalOnly ? '禁用待确认' : '需要核对' : '可参考·待实测',
    reasons: orderedReasons,
    globalOnly,
    rank: (blocked ? 10000 : review ? 1000 : 0) + rank,
  }
}
