import type { Lineup, MatchInfo } from './api/types'
import { lineupEvidenceKey } from './lineupEvidence'
import strategyData from '../../../../data/strategies.json'

/** A maintainer release decision, tied to the exact guide content and tested conditions. */
export type GuidePublication = {
  originKind: 'skland' | 'plaza' | 'local'
  originId: string
  contentKey: string
  sourceVersion: string | null
  season: string
  modeId: string
  strategyId: string | null
}

// Add entries only after the corresponding game records and review are published.
// No imported guide has that evidence in the current release.
export const publishedGuideRoutes: readonly GuidePublication[] = []

/** Imported guides may be browsed and chosen by the player before publication. */
export function autoRoutePublished(
  lineup: Lineup, match: MatchInfo,
  publications: readonly GuidePublication[] = publishedGuideRoutes,
): boolean {
  if (!match.mode?.id) return false
  const origin = lineup.origin
  const currentKey = lineupEvidenceKey(lineup)
  if (origin && (!origin.contentKey || origin.contentKey !== currentKey)) return false
  const kind = origin?.kind ?? 'local'
  const id = origin?.id ?? lineup.id
  const sourceVersion = origin?.sourceVersion ?? null
  return publications.some((entry) => entry.originKind === kind
    && entry.originId === id
    && entry.contentKey === currentKey
    && entry.sourceVersion === sourceVersion
    && entry.season === strategyData.season
    && entry.modeId === match.mode?.id
    && entry.strategyId === match.strategyId)
}
