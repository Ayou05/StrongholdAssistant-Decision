import type { ShopAdvice } from './api/types'
import type { OpeningRoute } from './openingRoutes'

type ShopFacts = NonNullable<ShopAdvice['facts']>
export type RouteObservation = { signature: string; hit: boolean }
export type RouteMemory = { id: string; keyOwned: number | null; observations: RouteObservation[] }

export function routeMemoryAfterMatch(
  memory: RouteMemory, previousRound: number | null | undefined, nextRound: number | null | undefined,
): RouteMemory {
  // A newly recognized game clears the old economy before its first shop.
  // The next game's ban/boss/strategy tuple may be identical to the last one.
  return previousRound != null && nextRound == null
    ? { id: '', keyOwned: null, observations: [] } : memory
}

export function recordRouteShop(
  observations: readonly RouteObservation[], round: number,
  offers: NonNullable<ShopFacts['visibleOffers']>, keyVisible: number,
): RouteObservation[] {
  const signature = `${round}|${[...offers].sort((a, b) => a.shopSlot - b.shopSlot)
    .map((offer) => `${offer.shopSlot}:${offer.name}:${offer.price}`).join('|')}`
  if (observations.some((item) => item.signature === signature)) return observations as RouteObservation[]
  // A frozen shelf can survive into the next round without any new draw.
  // Treat an exact repeat conservatively, even if a genuine reroll coincided.
  if (observations.at(-1)?.signature.split('|').slice(1).join('|') === signature.split('|').slice(1).join('|'))
    return observations as RouteObservation[]
  // Buying removes an offer from this shelf. Count another miss only when
  // there is evidence of a new shelf, even if OCR reported every remaining slot.
  const previous = observations.at(-1)?.signature.split('|')
  if (previous?.[0] === String(round)) {
    const priorSlots = new Set(previous.slice(1))
    if (offers.every(o => priorSlots.has(`${o.shopSlot}:${o.name}:${o.price}`)))
      return observations as RouteObservation[]
  }
  return [...observations, { signature, hit: keyVisible > 0 }].slice(-8)
}

export function advanceRouteMemory(
  previous: RouteMemory, id: string, round: number | null,
  offers: NonNullable<ShopFacts['visibleOffers']> | null, keyOwned: number | null, keyVisible: number,
): RouteMemory {
  const lastRound = Number(previous.observations.at(-1)?.signature.split('|', 1)[0] ?? -1)
  let memory = previous.id !== id || round != null && lastRound > round
    ? { id, keyOwned: null, observations: [] } as RouteMemory : previous
  if (round == null || offers == null || keyOwned == null) return memory
  if (memory.keyOwned !== keyOwned) {
    memory = { id, keyOwned, observations: memory.keyOwned == null ? memory.observations : [] }
  }
  const observations = recordRouteShop(memory.observations, round, offers, keyVisible)
  return observations === memory.observations ? memory : { ...memory, observations }
}

export function consecutiveRouteMisses(observations: readonly RouteObservation[]): number {
  let count = 0
  for (let i = observations.length - 1; i >= 0 && !observations[i].hit; i--) count++
  return count
}

export type RoutePivot = {
  route: OpeningRoute
  offer: OpeningRoute['offers'][number]
  step: { kind: 'buy' | 'upgrade' | 'hold' | 'move'; title: string; note: string }
  reason: 'blocked' | 'unreviewed' | 'stalled'
  missedShops: number
}

/** Compare only routes supported by the current roster and a fully read shop. */
export function routePivot(
  routes: readonly OpeningRoute[], targetId: string | null, facts: ShopFacts | null | undefined,
  money: number | null, missedShops: number,
  context: { sharedBonds: (name: string) => string[];
    defense?: { ready: boolean; title: string; note: string } | null;
    upgrade?: { level: number; cost: number } | null; carryFunds?: boolean } = { sharedBonds: () => [] },
): RoutePivot | null {
  if (!targetId || !facts || facts.rosterFresh !== true || facts.shelfComplete !== true
    || facts.targetLineupId !== targetId || money == null || facts.money !== money
    || !facts.visibleOffers || facts.visibleOffers.length === 0) return null
  const target = routes.find((route) => route.lineup.id === targetId)
  if (!target || target.owned == null) return null
  const blocked = target.assessment.status === 'blocked' || target.recommendable === false
  const upgrade = context.upgrade && context.upgrade.cost <= money ? context.upgrade : null
  // A due upgrade belongs to the old route's plan. If that route cannot be
  // recommended this run, a visible replacement key may take precedence.
  const plannedUpgrade = blocked ? null : upgrade
  const reserve = Math.max(context.carryFunds && money >= 5 ? 5 : 0, plannedUpgrade?.cost ?? 0)
  if (!blocked && (missedShops < 2 || target.keyVisible > 0
    || facts.thirdCopies.some((copy) => facts.routeCards?.some((card) =>
      card.shopSlot === copy.shopSlot && card.name === copy.name && card.price === copy.price)))) return null

  const hasSpace = (offer: OpeningRoute['offers'][number]) => facts.benchFull === false ||
    facts.thirdCopies.some(c => c.shopSlot === offer.shopSlot && c.name === offer.name
      && c.price === offer.price && c.normalCopies === 2)
  const candidates = routes.filter(route => route.lineup.id !== targetId && route.assessment.status !== 'blocked'
    && route.autoApproved === true
    && (route.assessment.status !== 'needs_review' || route.assessment.globalOnly === true)
    && route.recommendable !== false
    && route.owned != null && (blocked || (route.keyOwned >= target.keyOwned
      && route.owned * Math.max(target.needed, 1) > target.owned! * Math.max(route.needed, 1))))
    .flatMap(route => facts.visibleOffers!.filter(offer => route.keyOfferSlots.includes(offer.shopSlot)
      && route.offers.some(o => o.shopSlot === offer.shopSlot && o.name === offer.name && o.price === offer.price)
      && offer.affordable && offer.price >= 0 && offer.price <= money && Number.isInteger(offer.shopSlot)
      && offer.shopSlot >= 0 && offer.shopSlot < 6).map(offer => ({ route, offer, bonds: context.sharedBonds(offer.name) })))
    .sort((a, b) => Number(hasSpace(b.offer)) - Number(hasSpace(a.offer))
      || Number(money - b.offer.price >= reserve) - Number(money - a.offer.price >= reserve)
      || b.route.keyOwned - a.route.keyOwned
      || b.route.owned! * a.route.needed - a.route.owned! * b.route.needed
      || b.bonds.length - a.bonds.length || a.offer.price - b.offer.price || a.offer.shopSlot - b.offer.shopSlot
      || a.route.lineup.id.localeCompare(b.route.lineup.id))
  const candidate = candidates[0]
  if (!candidate) return null
  const { route, offer, bonds } = candidate
  const after = money - offer.price
  const step: RoutePivot['step'] = context.defense?.ready
    ? { kind: 'move', title: context.defense.title, note: context.defense.note }
    : !hasSpace(offer)
      ? { kind: 'hold', title: '先处理整备区空位', note: `当前没有确认的备战空位或买入即晋升的依据；${context.carryFunds ? '资金是否留到下轮按当前策略结算。' : '普通策略的剩余资金在本轮结束时清零。'}` }
      : after < reserve
        ? plannedUpgrade && after < plannedUpgrade.cost
          ? { kind: 'upgrade', title: `先升到 ${plannedUpgrade.level} 级`,
            note: `升级花 ${plannedUpgrade.cost}，余 ${money - plannedUpgrade.cost}；现在买${offer.name}后只余 ${after}，本轮就升不了。` }
          : { kind: 'hold', title: context.carryFunds ? '先留住利滚利资金' : '本轮先不买这张',
            note: `买${offer.name}后余 ${after}，低于本轮应留的 ${reserve}。${context.carryFunds ? '剩余资金按策略继承到下回合。' : '普通策略的剩余资金在本轮结束时清零。'}` }
        : { kind: 'buy', title: `买第 ${offer.shopSlot + 1} 格的${offer.name}`,
          note: `花 ${offer.price}，余 ${after}。${blocked && upgrade && after < upgrade.cost
            ? `原路线计划本轮升本需 ${upgrade.cost}，先拿备选关键卡，升本顺延。` : ''}${bonds.length ? '与已确认场上成员共有盟约：' + bonds.join('、') + '。' : ''}` }
  return { route, offer, step, reason: target.assessment.status === 'blocked' ? 'blocked'
    : target.recommendable === false ? 'unreviewed' : 'stalled', missedShops }
}
