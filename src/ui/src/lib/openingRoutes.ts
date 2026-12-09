import type { Catalog, Lineup, MatchInfo } from './api/types'
import { assessLineupCandidate, lineupRecommendationReady, type CandidateAssessment } from './lineupAssessment'
import { isPrtsDisplayOnly } from './operatorAvailability'
import { allStages, currentStage } from './stages'
import { autoRoutePublished } from './guidePublication'

type Offer = { shopSlot: number; name: string; price: number; affordable: boolean }

export type OpeningRoute = {
  lineup: Lineup
  assessment: CandidateAssessment
  target: boolean
  recommendable: boolean
  /** Maintainer-reviewed result for automatic route choice; manual targets remain available. */
  autoApproved: boolean
  owned: number | null
  needed: number
  keyOwned: number
  offers: Offer[]
  keyVisible: number
  keyOffers: number
  keyOfferSlots: number[]
}

/** Order saved routes by this run's bans, confirmed holdings and current visible shop. No win-rate claim. */
export function openingRoutes(
  lineups: Lineup[], catalog: Catalog, match: MatchInfo, round: number | null,
  ownedNames: ReadonlySet<string> | null, visibleOffers: readonly Offer[], targetId: string | null,
): OpeningRoute[] {
  if (match.source === 'none') return []
  const verified = new Set(catalog.operators.filter((operator) => !isPrtsDisplayOnly(operator)).map((operator) => operator.name))
  return lineups.map((lineup) => {
    const stage = allStages(lineup)[currentStage(lineup, null, round)]
    const fixed = [...new Set(stage.members.map((member) => member.name))]
    const groups = stage.groups ?? []
    const keyNames = new Set([...stage.members, ...groups.flatMap((group) => group.members)]
      .filter((member) => member.key).map((member) => member.name))
    const stageNames = new Set([...fixed, ...groups.flatMap((group) => group.members.map((member) => member.name))])
    const offers = visibleOffers.filter((offer) => stageNames.has(offer.name) && verified.has(offer.name))
    const owned = ownedNames ? fixed.filter((name) => ownedNames.has(name)).length
      + groups.reduce((count, group) => count + Math.min(group.need,
        group.members.filter((member) => ownedNames.has(member.name)).length), 0) : null
    return {
      lineup,
      assessment: assessLineupCandidate(lineup, catalog, match, { operators: 0, equipment: 0 }, null,
        lineup.origin?.sourceVersion ?? undefined),
      target: lineup.id === targetId,
      recommendable: lineupRecommendationReady(lineup, catalog),
      autoApproved: autoRoutePublished(lineup, match),
      owned,
      needed: fixed.length + groups.reduce((count, group) => count + group.need, 0),
      keyOwned: ownedNames ? [...keyNames].filter((name) => ownedNames.has(name)).length : 0,
      offers,
      keyVisible: offers.filter((offer) => keyNames.has(offer.name)).length,
      keyOffers: offers.filter((offer) => offer.affordable && keyNames.has(offer.name)).length,
      keyOfferSlots: offers.filter((offer) => offer.affordable && keyNames.has(offer.name)).map((offer) => offer.shopSlot),
    }
  }).sort((a, b) => Number(b.target) - Number(a.target)
    || Number(a.assessment.status === 'blocked') - Number(b.assessment.status === 'blocked')
    || Number(b.recommendable) - Number(a.recommendable)
    || Number(b.autoApproved) - Number(a.autoApproved)
    || ((b.owned ?? 0) / Math.max(b.needed, 1)) - ((a.owned ?? 0) / Math.max(a.needed, 1))
    || b.keyOwned - a.keyOwned
    || b.keyOffers - a.keyOffers
    || b.offers.filter((offer) => offer.affordable).length - a.offers.filter((offer) => offer.affordable).length
    || a.assessment.rank - b.assessment.rank
    || a.lineup.name.localeCompare(b.lineup.name, 'zh-CN'))
}
