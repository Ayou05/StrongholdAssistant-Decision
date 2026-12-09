import type { Covenant, Economy, MatchInfo, Operator, ShopAdvice } from './api/types'

/** A catalog bond only counts when this match has confirmed it is playable. */
export function confirmedAvailableCovenants(
  catalog: readonly Covenant[], match: Pick<MatchInfo, 'covenants'>,
): Covenant[] {
  const available = new Set(match.covenants.filter(item => !item.incomplete).map(item => item.id))
  return catalog.filter(item => available.has(item.id))
}

/** Match the host's reviewed single-player shop model boundary. */
export function standardSoloShopMode(modeId: string | null | undefined): boolean {
  const level = /^mode_single_(\d+)$/.exec(modeId ?? '')
  return !!level && Number(level[1]) >= 1 && Number(level[1]) <= 20
}

/** Keep a shop observation only while its round and money match the live HUD. */
export function currentShopFacts(advice: ShopAdvice | null, economy: Economy | null) {
  const facts = advice?.facts
  return facts && economy && facts.round === economy.round && facts.money === economy.money
    ? facts : null
}

type ShopFacts = NonNullable<ShopAdvice['facts']>

/** If a tracked guide is unusable, keep the observed shelf available for a
 * route-free, current-turn choice. A shelf read for another target is stale. */
export function routeFreeShopFacts(facts: ShopFacts | null, targetId: string | null,
  targetUsable: boolean): ShopFacts | null {
  if (!facts || (targetId !== null && targetUsable) || facts.targetLineupId !== targetId) return null
  return { ...facts, targetLineupId: null }
}

/** Facts can outlive a catalog refresh; only show purchase-shaped hints for reviewed operators on this shelf. */
export function reviewedVisibleThirdCopy(facts: ShopFacts | null, operators: readonly Operator[]) {
  if (!facts || facts.rosterFresh !== true || facts.shelfComplete !== true) return null
  return facts.thirdCopies.find(copy => operators.some(operator => operator.charId === copy.targetId
    && operator.name === copy.name && !operator.obtain)
    && facts.visibleOffers?.some(offer => offer.shopSlot === copy.shopSlot
      && offer.name === copy.name && offer.price === copy.price)) ?? null
}

export function reviewedVisibleRouteCards(facts: ShopFacts | null, operators: readonly Operator[]) {
  if (!facts || facts.rosterFresh !== true || facts.shelfComplete !== true) return []
  return (facts.routeCards ?? []).filter(card => operators.some(operator => operator.name === card.name
    && !operator.obtain) && facts.visibleOffers?.some(offer => offer.shopSlot === card.shopSlot
      && offer.name === card.name && offer.price === card.price))
}

/** A direct shop action must still refer to a playable route and a known shop card. */
export function actionableShopStep(
  action: ShopAdvice['action'], targetReady: boolean, operators: readonly Operator[],
): NonNullable<ShopAdvice['action']> | null {
  if (!action || !targetReady) return null
  if (action.kind !== 'buy') return action
  const operator = operators.find(item => item.charId === action.targetId)
  return Number.isInteger(action.shopSlot) && action.shopSlot! >= 0 && action.shopSlot! < 6
    && !!operator && !operator.obtain ? action : null
}
