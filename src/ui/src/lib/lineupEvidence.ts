import type { Lineup, LineupMember } from './api/types'

/** 只签会改变打法的内容；自动补入的默认技能和模组不会把原攻略误判为修改版。 */
export function lineupEvidenceKey(lineup: Lineup): string {
  const member = (m: LineupMember) => [m.name, !!m.elite, !!m.key, m.transform ?? '',
    (m.equipment ?? []).map((e) => [e.name, !!e.priority])]
  const part = (p: Pick<Lineup, 'goals' | 'members' | 'equipment' | 'groups'>) => [
    p.goals.map((g) => [g.id, g.level]),
    p.members.map(member),
    p.equipment,
    (p.groups ?? []).map((g) => [g.need, g.members.map(member)]),
  ]
  return JSON.stringify([
    part(lineup),
    (lineup.stages ?? []).map((s) => [s.fromRound, s.toRound, part(s)]),
    lineup.upgrades ?? [],
    lineup.strategyId,
  ])
}

export function isOriginalGuideContent(lineup: Lineup): boolean {
  return !!lineup.origin?.contentKey && lineup.origin.contentKey === lineupEvidenceKey(lineup)
}
