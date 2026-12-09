import type { Covenant, Economy, FieldState, LineupUpgrade, Operator, ShopAdvice } from './api/types'
import { strategyRefresh } from './strategyRefresh.ts'
import { countsBenchForCovenant, promotionAcquireNote } from './shopRuleContext.ts'
import { copiesNeededForPromotion } from './promotionRules.ts'
import { confirmedNoPromotionPair } from './shopCapacity.ts'

type Facts = NonNullable<ShopAdvice['facts']>

export type ShopBondContext = {
  deployedNames: ReadonlySet<string>
  benchNames?: ReadonlySet<string>
  operators: readonly Operator[]
  covenants: readonly Covenant[]
  blockedBonds: ReadonlySet<string>
}

/** Next bond thresholds reached with distinct, confirmed members. */
function completingBonds(name: string, deployedNames: ReadonlySet<string>, benchNames: ReadonlySet<string>,
  operators: readonly Operator[], covenants: readonly Covenant[], blocked: ReadonlySet<string>): Covenant[] {
  const byName = new Map(operators.map(operator => [operator.name, operator]))
  const offered = byName.get(name)
  if (!offered || offered.obtain || deployedNames.has(name) || benchNames.has(name)) return []
  const bonds = new Set([...offered.core, ...offered.extra])
  return covenants.filter(covenant => {
    if (blocked.has(covenant.id) || !bonds.has(covenant.id)) return false
    const members = countsBenchForCovenant(covenant.id)
      ? new Set([...deployedNames, ...benchNames]) : deployedNames
    const count = [...members].filter(member => {
      const operator = byName.get(member)
      return operator && [...operator.core, ...operator.extra].includes(covenant.id)
    }).length
    return covenant.thresholds.includes(count + 1)
  })
}

export type ManualShopStep = {
  kind: 'buy' | 'upgrade' | 'refresh' | 'hold'
  reason?: 'bond' | 'carry' | 'bench' | 'capacity' | 'promotion_search'
  title: string
  note: string
  shopSlot: number | null
  alternative: { title: string; note: string } | null
  target?: 'match-shop-advice' | 'match-field-board'
}

/** Current, observed shop facts only. The result is guidance for the player, never an automatic click. */
export function manualShopStep(
  facts: Facts | null | undefined,
  economy: Economy | null,
  upgrade: LineupUpgrade | null | undefined,
  targetUsable: boolean,
  ownedNames: ReadonlySet<string> | null,
  stageNames: ReadonlySet<string> | null,
  sixTierTargets: ReadonlySet<string> = new Set(),
  strategyId: string | null = null,
  strategyMembers: ReadonlySet<string> = new Set(),
  bonds: ShopBondContext | null = null,
  miracleTier: number | null = null,
  recommendableOperators: readonly Operator[] | null = null,
  field: FieldState | null = null,
): ManualShopStep | null {
  if (!targetUsable || !facts || facts.rosterFresh !== true || facts.shelfComplete !== true
    || !facts.visibleOffers || !economy || facts.money == null
    || facts.money !== economy.money || !ownedNames || !stageNames) return null
  const offerAt = (shopSlot: number) => facts.visibleOffers!.find(offer => offer.shopSlot === shopSlot)
  const recommendable = (name: string) => recommendableOperators === null
    || recommendableOperators.some(operator => operator.name === name && !operator.obtain)
  const acquireNote = (name: string) => promotionAcquireNote(recommendableOperators?.find(operator => operator.name === name))
  const copyMatches = (card: Facts['thirdCopies'][number]) => {
    const offer = offerAt(card.shopSlot)
    return !!card.name && offer?.name === card.name && offer.price === card.price
  }
  // Route and copy hints must still describe the same complete shelf. A refresh
  // can leave old hints in flight even when the HUD balance has not changed.
  if ((facts.routeCards ?? []).some(card => {
    const offer = offerAt(card.shopSlot)
    return !offer || offer.name !== card.name || offer.price !== card.price
  }) || [...facts.thirdCopies, ...(facts.secondCopies ?? [])].some(card => !copyMatches(card))) return null
  const money = facts.money
  const carry = (balance: number) => balance + (balance >= 5 ? 1 : 0)
  const nextWith = (balance: number) => economy.rule === 'carry' && economy.next != null
    ? economy.next - carry(money) + carry(balance) : null
  const carryNote = (balance: number) => economy.rule !== 'carry' ? ''
    : `利滚利：${balance >= 5 ? '仍保住下回合额外 +1' : money >= 5 ? '余额跌破 5，下回合失去额外 +1' : '余额仍不足 5，下回合没有额外 +1'}${nextWith(balance) != null ? `；若本轮不再花钱，下回合约 ${nextWith(balance)}` : ''}。`
  const miracleNote = miracleTier === economy.level
    ? `奇迹二阶段已达 100 层：刷新后最右侧固定为 ${miracleTier} 阶干员，具体是谁未知。` : ''
  const refreshEffect = strategyRefresh(strategyId, facts, bonds?.deployedNames ?? null, bonds?.operators ?? [])
  const unmodeled = '未估算其余策略效果、后续抽卡和战斗收益。'
  // A guide may target level 6 while the shop is still level 4. The HUD cost
  // is only for the next click, so never describe it as a two-level purchase.
  const nextUpgradeLevel = upgrade && economy.level != null && economy.level < upgrade.level
    ? economy.level + 1 : null
  const upgradeCost = nextUpgradeLevel != null && economy.upgradeCost != null && economy.upgradeCost >= 0
    ? economy.upgradeCost : null
  const canUpgrade = upgradeCost != null && upgradeCost <= money
  // A marker that still matches the shelf can carry an invalid copy count.
  // Only the observed counts may grant a merge or second-copy purchase path.
  const promotionCards = [
    ...facts.thirdCopies.filter(card => card.normalCopies === 2 && copiesNeededForPromotion(card.name ?? '') === 3),
    ...(facts.secondCopies ?? []).filter(card => card.normalCopies === 1 && copiesNeededForPromotion(card.name ?? '') === 2),
  ]
  const promotionSlots = new Set(promotionCards.map(card => card.shopSlot))
  const secondSlots = new Set((facts.secondCopies ?? []).filter(card => card.normalCopies === 1
    && copiesNeededForPromotion(card.name ?? '') === 3).map(card => card.shopSlot))
  const doubleReward = strategyId === 'band_bonus'
  const strategyBuyNote = (name: string, price: number, third: boolean) => {
    if (doubleReward && third) return '二重奏：若这是本轮首次晋升，还可多领一次晋升奖励；首次次数未读到。'
    if (strategyId === 'band_mlynar' && strategyMembers.has(name))
      return '业务指标：买卡西米尔干员可为下回合增加 1 资金，每轮最多 3；本轮已触发次数未读到，未计入上方资金预计。'
    if (strategyId === 'band_kjerag' && strategyMembers.has(name) && price === 1)
      return '雪域礼赠：本轮首次购买谢拉格干员只需 1 资金；这里按商店当前标价计算。'
    return ''
  }
  const promotionCandidates = economy.level === 5 || promotionCards.some(card => copiesNeededForPromotion(card.name ?? '') === 2)
    ? promotionCards.map(card => ({ card, offer: offerAt(card.shopSlot) }))
      .filter(({ card, offer }) => (economy.level === 5 || copiesNeededForPromotion(card.name ?? '') === 2)
        && recommendable(card.name ?? '') && !!offer && offer.name === card.name
        && offer.price === card.price && offer.price <= money)
      .sort((a, b) => Number(stageNames.has(b.card.name ?? '')) - Number(stageNames.has(a.card.name ?? ''))
        || a.card.price - b.card.price || a.card.shopSlot - b.card.shopSlot) : []
  const promotion = promotionCandidates[0]
  const promotionNote = economy.level === 5
    ? `晋升后免费六阶三选一；${sixTierTargets.size ? `阵容有 ${sixTierTargets.size} 名六阶目标，命中率未核实。` : '当前阵容未列六阶目标，奖励能否补守线待看实际三选一。'}${doubleReward ? '二重奏若本轮首次晋升，还可多领一次奖励；首次次数未读到。' : ''}先选奖励再刷新。`
    : `晋升后可免费选一名高于当前本数一阶的干员（最高六阶）；${doubleReward ? '二重奏若本轮首次晋升，还可多领一次奖励；首次次数未读到。' : ''}先选奖励再刷新。`
  const normalPairs = new Map<string, number>()
  if (field?.round === economy.round && field.units.every(unit => unit.operator &&
    (unit.status === 'sure' || unit.status === 'auto') && unit.elite != null)) {
    for (const unit of field.units) if (unit.elite === false)
      normalPairs.set(unit.operator!, (normalPairs.get(unit.operator!) ?? 0) + 1)
  }
  const stagePair = [...normalPairs].find(([name, count]) => count === copiesNeededForPromotion(name) - 1
    && stageNames.has(name))?.[0]
  const eligible = (facts.routeCards ?? [])
    .filter(card => recommendable(card.name) && card.price >= 0 && card.price <= money)
    // Held copies are eligible only when the host can distinguish a second or third copy.
    .filter(card => !ownedNames.has(card.name) || promotionSlots.has(card.shopSlot) || secondSlots.has(card.shopSlot))
    // A third copy can merge immediately; other purchases need an open bench slot.
    .filter(card => facts.benchFull === false || promotionSlots.has(card.shopSlot))
    .sort((a, b) => {
      const rank = (card: typeof a) => (stageNames.has(card.name) ? 10 : 0)
        + (card.relation === 'key' ? 4 : card.relation === 'tracked' ? 2 : 1)
        + (promotionSlots.has(card.shopSlot) ? 2 : 0)
      return rank(b) - rank(a) || a.shopSlot - b.shopSlot
    })
  const priority = eligible.find(card => card.relation === 'key' || promotionSlots.has(card.shopSlot))
    ?? eligible.find(card => secondSlots.has(card.shopSlot) && stageNames.has(card.name))
  const buy = priority ?? (!upgrade ? eligible.find(card => card.relation === 'tracked') : undefined)
  const conflict = !!buy && canUpgrade && money - buy.price < upgradeCost!
  const currentNeed = !!buy && stageNames.has(buy.name)
  const second = !!buy && secondSlots.has(buy.shopSlot)
  const bondOffer = bonds && facts.benchFull === false ? facts.visibleOffers
    .filter(offer => offer.affordable && offer.price >= 0 && offer.price <= money
      && !ownedNames.has(offer.name) && !facts.routeCards?.some(card => card.shopSlot === offer.shopSlot))
    .map(offer => ({ offer, completed: completingBonds(offer.name, bonds.deployedNames, bonds.benchNames ?? new Set(),
      bonds.operators, bonds.covenants, bonds.blockedBonds) }))
    .filter(item => item.completed.length >= 2 || item.completed.some(c => countsBenchForCovenant(c.id)))
    .sort((a, b) => b.completed.length - a.completed.length
      || b.completed.filter(c => countsBenchForCovenant(c.id)).length
        - a.completed.filter(c => countsBenchForCovenant(c.id)).length
      || a.offer.price - b.offer.price
      || a.offer.shopSlot - b.offer.shopSlot)[0] : null
  if (promotion && (!buy || !promotionSlots.has(buy.shopSlot)) && (!buy || !currentNeed)) {
    const { card, offer } = promotion
    const after = money - card.price
    return {
      kind: 'buy', shopSlot: card.shopSlot,
      title: `先买第 ${card.shopSlot + 1} 格 ${offer!.name}，凑${card.normalCopies === 1 ? '第二' : '第三'}张`,
      note: `买入花 ${card.price}，余 ${after}，合成为精锐；${promotionCandidates.length > 1 ? stageNames.has(card.name ?? '') ? '本店有多张可晋升牌，这张属于当前阶段目标；精锐守线效果还未比较。' : '本店有多张可晋升牌，当前阶段没有对应目标，先选花费较少的；精锐守线效果还未比较。' : ''}${promotionNote}${acquireNote(offer!.name)}${canUpgrade ? `升本：花 ${upgradeCost}，余 ${money - upgradeCost!}；买后${after >= upgradeCost! ? '仍够升本' : `还差 ${upgradeCost! - after}`}。` : ''}${strategyBuyNote(offer!.name, card.price, true)}这一步的战斗收益尚未实测。`,
      alternative: canUpgrade ? { title: `改为先升到 ${nextUpgradeLevel} 级`,
        note: `花 ${upgradeCost} 后余 ${money - upgradeCost!}；直接升本扩大后续商店可见范围，但不会保证目标六阶出现。${carryNote(money - upgradeCost!)}` } : null,
    }
  }
  // A card outside the saved guide can complete multiple live bonds, or one
  // reserve-active operating bond. Keep a third copy or current key ahead.
  if (bondOffer && !(buy && (promotionSlots.has(buy.shopSlot) || currentNeed && buy.relation === 'key'))
    && (!canUpgrade || money - bondOffer.offer.price >= upgradeCost!)
    && (economy.rule !== 'carry' || money < 5 || money - bondOffer.offer.price >= 5)) {
    const { offer, completed } = bondOffer
    const after = money - offer.price
    const immediate = completed.filter(covenant => countsBenchForCovenant(covenant.id))
    const deployed = completed.filter(covenant => !countsBenchForCovenant(covenant.id))
    const activation = `${immediate.length ? `买入整备区即可达到${immediate.map(c => `「${c.name}」`).join('、')}的人数门槛。` : ''}${deployed.length ? `上场后可达到${deployed.map(c => `「${c.name}」`).join('、')}的人数门槛。` : ''}`
    return {
      kind: 'buy', reason: 'bond', shopSlot: offer.shopSlot,
      title: `先买第 ${offer.shopSlot + 1} 格 ${offer.name}`,
      note: `所选阵容未列这张。${activation}花 ${offer.price}，余 ${after}。${upgradeCost != null ? `本轮升本需 ${upgradeCost}，买后${after >= upgradeCost ? '仍够升本' : `还差 ${upgradeCost - after}`}。` : ''}${carryNote(after)}这张牌的守线效果未估算。`,
      alternative: buy ? { title: `改为买第 ${buy.shopSlot + 1} 格 ${buy.name}`,
        note: `按所选阵容买入，花 ${buy.price} 后余 ${money - buy.price}。${carryNote(money - buy.price)}` }
        : canUpgrade ? { title: `改为先升到 ${nextUpgradeLevel} 级`,
          note: `花 ${upgradeCost} 后余 ${money - upgradeCost!}。${carryNote(money - upgradeCost!)}` }
          : null,
    }
  }
  if (buy && economy.rule === 'carry' && !upgrade && !promotionSlots.has(buy.shopSlot)
    && (second || !currentNeed && buy.relation === 'tracked') && money >= 5 && money - buy.price < 5) {
    const after = money - buy.price
    return {
      kind: 'hold', reason: 'carry', shopSlot: null, title: '先留住利滚利的 5 资金',
      note: `${second ? `${buy.name} 已有一张普通同名，买第二张仍需第三张才能晋升` : `${buy.name} 不在本阶段目标里`}；现在 ${money}，买后余 ${after}，会失去下回合额外 +1。${nextWith(money) != null ? `若本轮不再花钱，下回合约 ${nextWith(money)}。` : ''}${facts.freeRefresh ? '可先用免费刷新找本阶段目标；' : '可等下一轮商店；'}未估算这张卡未来的战斗收益。`,
      alternative: { title: `改为买第 ${buy.shopSlot + 1} 格 ${buy.name}`,
        note: `花 ${buy.price} 后余 ${after}。${carryNote(after)}` },
    }
  }
  // The player's own stage plan breaks a funding tie: buy this stage's key or third copy;
  // otherwise follow the due upgrade and look for the later key afterward.
  const buyWins = !!buy && (!conflict || currentNeed && !second)
  if (buyWins && buy) {
    const after = money - buy.price
    const label = buy.relation === 'key' ? '目标关键卡' : buy.relation === 'tracked' ? '目标阵容卡' : '目标盟约卡'
  const third = promotionSlots.has(buy.shopSlot)
  const heldForPromotion = promotionCards.find(card => card.shopSlot === buy.shopSlot)?.normalCopies
    return {
      kind: 'buy', shopSlot: buy.shopSlot,
      title: `先买第 ${buy.shopSlot + 1} 格 ${buy.name}`,
      note: `${currentNeed ? '本阶段' : '后期'}${label}${third ? heldForPromotion === 1 ? '，已有一张普通同名卡，买下即可晋升' : '，已有两张普通同名卡，买下可凑第三张晋升' : second ? '，已有一张普通同名卡，买下仍差第三张才晋升' : ''}。当前 ${money}，花 ${buy.price} 后余 ${after}。${third ? promotionNote + acquireNote(buy.name) : ''}${strategyBuyNote(buy.name, buy.price, third)}${upgradeCost != null ? `本轮升本需 ${upgradeCost}，${after >= upgradeCost ? '买后仍够升本' : `买后升本还差 ${upgradeCost - after}`}。` : ''}${carryNote(after)}${conflict ? '按所选阵容的当前阶段，先留这张牌，升本顺延。' : '按所选阵容和当前商店判断。'}${second ? '第三张何时刷出未知。' : ''}${unmodeled}`,
      alternative: canUpgrade ? { title: `改为先升到 ${nextUpgradeLevel} 级`,
        note: `花 ${upgradeCost} 后余 ${money - upgradeCost!}；第 ${buy.shopSlot + 1} 格 ${buy.name} 本轮${money - upgradeCost! >= buy.price ? '仍买得起' : `还差 ${buy.price - (money - upgradeCost!)} 资金`}。${carryNote(money - upgradeCost!)}` }
        : second ? { title: `改为暂缓第 ${buy.shopSlot + 1} 格 ${buy.name}`,
          note: `留住当前 ${money} 资金；这张只是第二张普通同名，仍需第三张才晋升。${carryNote(money)}` } : null,
    }
  }
  if (canUpgrade) {
    const other = buy ?? eligible[0]
    if (economy.level === 5 && facts.freeRefresh && facts.frozen != null && stagePair
      && eligible.length === 0 && !bondOffer) {
      return {
        kind: 'refresh', reason: 'promotion_search', shopSlot: null,
        title: `先用免费刷新找${stagePair}的${copiesNeededForPromotion(stagePair) === 2 ? '第二' : '第三'}张`,
        note: `场上与整备区已读到${copiesNeededForPromotion(stagePair) === 2 ? '一' : '两'}张普通${stagePair}。五本凑${copiesNeededForPromotion(stagePair) === 2 ? '第二' : '第三'}张会立刻晋升，并可免费选一名六阶干员。刷新花 0，当前 ${money} 资金不变；没刷到仍可花 ${upgradeCost} 升六本。免费次数会用掉，${copiesNeededForPromotion(stagePair) === 2 ? '第二' : '第三'}张的刷新率未核实；新货架出现后立即重新判断。`,
        alternative: { title: `改为先升到 ${nextUpgradeLevel} 级`,
          note: `现在花 ${upgradeCost}，余 ${money - upgradeCost!}；免费刷新可留到升本后再用。五本与六本刷到${stagePair}的机会尚无可靠出率可比较。` },
      }
    }
    // When a paid probe still leaves enough for this known upgrade, show it
    // beside the upgrade. Its unknown hit rate cannot justify making it the
    // default action, and the new shelf must be read before another choice.
    const paidRefresh = !facts.freeRefresh && facts.refreshCost != null && facts.refreshCost > 0
      ? facts.refreshCost : null
    const afterRefresh = paidRefresh == null ? null : money - paidRefresh + refreshEffect.refund
    const promotionSearchAlternative = economy.level === 5 && facts.frozen != null && stagePair
      && eligible.length === 0 && !bondOffer && paidRefresh != null
      && afterRefresh != null && afterRefresh >= upgradeCost!
      ? { title: `改为先刷新找${stagePair}的${copiesNeededForPromotion(stagePair) === 2 ? '第二' : '第三'}张`,
          note: `刷新花 ${paidRefresh}，${refreshEffect.note}余 ${afterRefresh}；若没刷到，仍够花 ${upgradeCost} 升六本，升后余 ${afterRefresh - upgradeCost!}。若刷到，先按实际售价确认能否买下并领奖。五本与六本刷到这张牌的机会尚无可靠出率。${carryNote(afterRefresh)}` }
      : null
    return {
      kind: 'upgrade', shopSlot: null,
      title: `先升到 ${nextUpgradeLevel} 级`,
      note: `已到阵容计划的升本回合${upgrade!.level > nextUpgradeLevel! ? `，目标是 ${upgrade!.level} 级，先升一级` : ''}。当前 ${money}，这次升级需 ${upgradeCost}，升后余 ${money - upgradeCost!}。${carryNote(money - upgradeCost!)}${conflict && buy ? second ? `${buy.name} 已有一张普通同名卡；第二张还不能晋升，先按升本节奏走。` : `${buy.name} 是后期目标，先按本阶段的升本节奏走。` : ''}${eligible.length ? '本店目标卡可在升本后按余额再看。' : ''}${facts.freeRefresh ? '升本会提高后续刷新可见的等阶；本次免费刷新可在升本后再看。' : ''}${unmodeled}`,
      alternative: other ? { title: `改为先买第 ${other.shopSlot + 1} 格 ${other.name}`,
        note: `花 ${other.price} 后余 ${money - other.price}；升本需 ${upgradeCost}，买后${money - other.price >= upgradeCost! ? '仍够升本' : `还差 ${upgradeCost! - (money - other.price)} 资金`}。${secondSlots.has(other.shopSlot) ? '买下仍差第三张才晋升。' : ''}${carryNote(money - other.price)}` } : promotionSearchAlternative,
    }
  }
  if (facts.benchFull === true && (facts.routeCards ?? []).some(card => card.price <= money && !promotionSlots.has(card.shopSlot))) {
    return {
      kind: 'hold', reason: 'bench', shopSlot: null, target: 'match-field-board',
      title: '整备区已满，先处理位置',
      note: `本店有符合目标的卡，但整备区已满；普通买入不能当作可执行建议。可先看场上与整备区，再决定是否挪位或腾出位置。当前资金 ${money}。`,
      alternative: null,
    }
  }
  if (facts.benchFull == null && (facts.routeCards ?? []).some(card => card.price <= money
    && recommendable(card.name) && !promotionSlots.has(card.shopSlot))) {
    return {
      kind: 'hold', reason: 'capacity', shopSlot: null, target: 'match-field-board',
      title: '先确认整备区空位',
      note: `本店有目标牌，但空位还没读清，暂时不能确认能否买入。当前资金 ${money}；核对场上与整备区后立即重新判断。`,
      alternative: null,
    }
  }
  const outOfReachTarget = facts.visibleOffers
    .filter(offer => recommendable(offer.name) && stageNames.has(offer.name) && offer.price > money)
    .sort((a, b) => a.price - b.price || a.shopSlot - b.shopSlot)[0]
  if (outOfReachTarget && eligible.length === 0 && !promotion && !bondOffer) {
    const gap = outOfReachTarget.price - money
    return {
      kind: 'hold', shopSlot: null, target: 'match-shop-advice',
      title: facts.frozen === false ? `先冻结商店，留住${outOfReachTarget.name}`
        : facts.frozen === true ? `这排已冻结，留住${outOfReachTarget.name}` : '先核对商店冻结状态',
      note: `第 ${outOfReachTarget.shopSlot + 1} 格${outOfReachTarget.name}符合本阶段阵容，但当前 ${money}，购买还差 ${gap}。${facts.frozen == null ? '冻结状态尚未读到；' : ''}冻结后，未买的牌可留到下一轮；届时能否买得起还要看收入。${carryNote(money)}先保留已见目标，刷新能否再找到它未知。`,
      alternative: facts.freeRefresh || facts.refreshCost != null && facts.refreshCost <= money
        ? { title: facts.freeRefresh ? '改用免费刷新' : '改为付费刷新',
          note: `当前刷新费 ${facts.freeRefresh ? 0 : facts.refreshCost}，新一排能否补到目标未知；先确认冻结的牌是否需要保留。` }
        : null,
    }
  }
  if (facts.benchFull && confirmedNoPromotionPair(field, economy.round)) {
    return {
      kind: 'hold', reason: 'capacity', shopSlot: null, target: 'match-field-board',
      title: '整备区已满，先安排空位',
      note: `当前持有名单没有两张普通同名卡可等第三张。刷新也不能直接买入新的普通干员；先看场上与整备区，决定换位或出售。当前资金 ${money}。`,
      alternative: null,
    }
  }
  // A named route card can still be out of reach, or be an already owned copy
  // without a confirmed merge. In that case there is no actionable purchase.
  const refreshCost = facts.freeRefresh ? 0 : facts.refreshCost
  const noActionableCard = eligible.length === 0 && !promotion && !bondOffer
  if (noActionableCard && facts.benchFull !== true && refreshCost != null && refreshCost >= 0
    && refreshCost <= money) {
    const after = money - refreshCost + refreshEffect.refund
    if (refreshCost > 0 && economy.rule === 'carry' && money >= 5 && after < 5) {
      return {
        kind: 'hold', reason: 'carry', shopSlot: null, title: '先留住利滚利的 5 资金',
        note: `本店没有可买的阵容牌。现在 ${money}，刷新要花 ${refreshCost}，会跌破 5，失去下回合额外 +1。${nextWith(money) != null ? `若本轮不再花钱，下回合约 ${nextWith(money)}。` : ''}后续刷出目标的机会未核实。`,
        alternative: { title: '改为付费刷新', note: `花 ${refreshCost} 后余 ${after}。${carryNote(after)}下一排商品未知。` },
      }
    }
    return {
      kind: 'refresh', shopSlot: null, title: refreshCost === 0 ? '先用这次免费刷新' : '先刷新一次商店',
      note: `本店没有可买的阵容牌${(facts.routeCards ?? []).some(card => card.price > money) ? '，有目标牌但当前资金不够' : ''}；刷新花 ${refreshCost}，${refreshEffect.note}余 ${after}。刷新后按新商店重新判断。${facts.frozen === true ? '商店已冻结，但按 PRTS 规则仍可主动刷新。' : ''}${miracleNote}${carryNote(after)}${facts.freeRefresh ? '免费刷新次数也能留到后续回合。' : ''}下一排是否有目标卡未知。`,
      alternative: { title: facts.freeRefresh ? '把免费刷新留到后面' : '改为暂缓刷新',
        note: `${facts.freeRefresh ? '免费刷新次数可跨回合保留。' : ''}${facts.frozen === true ? '下回合会保留冻结的非空格，空格仍补新牌。' : '下回合会自动刷新未冻结的格位。'}${economy.rule === 'carry' ? carryNote(money) : '普通资金在本轮结束时清零。'}` },
    }
  }
  return null
}
