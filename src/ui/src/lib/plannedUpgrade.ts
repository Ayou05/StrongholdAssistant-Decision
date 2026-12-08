import type { LineupUpgrade } from './api/types'

/** Earliest due target that the shop has not reached yet. One click still buys one level. */
export function dueLineupUpgrade(upgrades: readonly LineupUpgrade[] | undefined,
  round: number | null | undefined, level: number | null | undefined): LineupUpgrade | null {
  if (round == null || level == null) return null
  return upgrades?.filter(step => step.round <= round && step.level > level)
    .sort((a, b) => a.round - b.round || a.level - b.level)[0] ?? null
}
