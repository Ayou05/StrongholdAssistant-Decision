import type { Covenant, Economy, MatchInfo, Operator, ShopAdvice } from './api/types'
import { copiesNeededForPromotion } from './promotionRules.ts'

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

/** Do not keep a purchase suggestion after the HUD has stopped updating. */
export function freshShopFacts(advice: ShopAdvice | null, economy: Economy | null, now: number) {
  if (!economy?.readAt || !Number.isFinite(Date.parse(economy.readAt))
    || now - Date.parse(economy.readAt) >= 20_000) return null
  return currentShopFacts(advice, economy)
}

/** A change to any input that can affect a shop choice withdraws the old
 * recommendation immediately, even if this round's displayed money matches. */
export function shopAdviceContext(match: MatchInfo): string {
  const economy = match.economy
  return JSON.stringify([
    match.source, match.recognizedAt, match.mode?.id, match.strategyId, match.bossId,
    [...match.enemyTypes].sort(), [...match.bannedOperators].sort(), match.bansScanned,
    match.covenants.map(item => [item.id, item.incomplete]).sort((a, b) => String(a[0]).localeCompare(String(b[0]))),
    match.customPicks, match.roundEnemies,
    economy?.round, economy?.money, economy?.level, economy?.upgradeCost,
    economy?.rule, economy?.next, economy?.incomes,
  ])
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
  facts?: ShopFacts | null,
): NonNullable<ShopAdvice['action']> | null {
  if (!action || !targetReady) return null
  if (action.kind !== 'buy') return action
  const operator = operators.find(item => item.charId === action.targetId)
  if (!Number.isInteger(action.shopSlot) || action.shopSlot! < 0 || action.shopSlot! >= 6
    || !operator || operator.obtain) return null
  if (facts !== undefined) {
    const offer = facts?.visibleOffers?.find(item => item.shopSlot === action.shopSlot)
    if (!facts?.shelfComplete || !facts.rosterFresh || offer?.name !== operator.name) return null
    if (facts.benchFull !== false && ![...facts.thirdCopies, ...(facts.secondCopies ?? [])].some(copy =>
      copy.shopSlot === action.shopSlot && copy.targetId === action.targetId
      && copy.name === offer.name && copy.price === offer.price
      && copy.normalCopies === copiesNeededForPromotion(copy.name ?? '') - 1)) return null
  }
  return action
}
