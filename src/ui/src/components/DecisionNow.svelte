<script lang="ts">
  import { tick } from 'svelte'
  import { app } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { control } from '../lib/control.svelte'
  import { field } from '../lib/field.svelte'
  import { openShopDecision, pressureMove } from '../lib/openShopDecision'
  import { placementStep } from '../lib/placementStep'
  import { manualShopStep } from '../lib/manualShopPolicy'
  import { shopPrimaryGuidance } from '../lib/shopPrimaryGuidance'
  import { dueLineupUpgrade } from '../lib/plannedUpgrade'
  import { actionableShopStep, confirmedAvailableCovenants, currentShopFacts, reviewedVisibleRouteCards, reviewedVisibleThirdCopy, routeFreeShopFacts, standardSoloShopMode } from '../lib/shopEvidence'
  import { miracleRefreshTier } from '../lib/shopRuleContext'
  import { advanceRouteMemory, consecutiveRouteMisses, routePivot } from '../lib/routePivot'
  import { assessLineupCandidate, lineupRecommendationReady } from '../lib/lineupAssessment'
  import { allStages, currentStage } from '../lib/stages'
  import type { OpeningRoute } from '../lib/openingRoutes'
  import Icon from './Icon.svelte'

  let { onChooseStrategy, routes }: { onChooseStrategy: () => void; routes: OpeningRoute[] } = $props()

  const match = $derived(app.match)
  const economy = $derived(match.economy)
  let now = $state(Date.now())
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 1000)
    return () => clearInterval(timer)
  })
  const freshEconomy = $derived(!!economy && now - new Date(economy.readAt).getTime() < 20_000)
  const bestAdapt = $derived(match.adaptAdvice?.status === 'ok' ? match.adaptAdvice.cards.find((card) => card.rank === 1) : null)
  const shop = $derived(freshEconomy && app.settings.shopAdvice && app.shopAdvice?.status === 'ready'
    && currentShopFacts(app.shopAdvice, economy)?.targetLineupId === app.target?.id ? app.shopAdvice.action : null)
  const shopReviewPending = $derived(app.shopAdvice?.missingInputs.includes('rulesUnreviewedAfterDec02') ?? false)
  const upgrade = $derived(freshEconomy
    ? dueLineupUpgrade(app.target?.upgrades, economy?.round, economy?.level) : null)
  const bestStrategy = $derived(
    !match.strategyId && match.strategyAdvice?.status === 'ok' ? match.strategyAdvice.items[0] : null,
  )
  const placement = $derived(
    freshEconomy && field.plan && field.state && !field.planStale && field.plan.goal === (app.settings.placementGoal ?? 'balanced')
      && (economy?.round == null || field.state.round === economy.round) ? field.plan : null,
  )
  const facts = $derived(freshEconomy ? currentShopFacts(app.shopAdvice, economy) : null)
  const miracleTier = $derived(miracleRefreshTier(match.covenantBar, freshEconomy ? economy : null))
  const reviewedShopMode = $derived(standardSoloShopMode(match.mode?.id))
  const targetFacts = $derived(facts?.targetLineupId === app.target?.id ? facts : null)
  const activeRoute = $derived(routes.find((item) => item.lineup.id === app.target?.id) ?? null)
  $effect(() => {
    const id = `${match.mode?.id ?? ''}|${match.bossId ?? ''}|${match.strategyId ?? ''}|${[...match.bannedOperators].sort().join(',')}|${app.target?.id ?? ''}`
    const complete = freshEconomy && economy && activeRoute && targetFacts?.shelfComplete && targetFacts.rosterFresh
      && targetFacts.visibleOffers && targetFacts.money === economy.money
    const next = advanceRouteMemory(app.routeMemory, id, economy?.round ?? null,
      complete ? targetFacts.visibleOffers! : null, complete ? activeRoute.keyOwned : null, complete ? activeRoute.keyVisible : 0)
    if (next !== app.routeMemory) app.routeMemory = next
  })
  const missedShops = $derived(consecutiveRouteMisses(app.routeMemory.observations))
  const currentPlacement = $derived(placement && field.state ? placementStep(placement, field.state, field.board, match) : null)
  const recovery = $derived(economy && pressureMove(economy.round, facts, currentPlacement))
  const availableCovenants = $derived(confirmedAvailableCovenants(app.catalog.covenants, match))
  const boardBonds = $derived.by(() => {
    const available = new Set(availableCovenants.map(c => c.id))
    const names = new Set(field.state?.round === economy?.round ? field.state?.units
      .filter(u => u.zone === 'board' && (u.status === 'auto' || u.status === 'sure')).map(u => u.operator) : [])
    return new Set(app.catalog.operators.filter(o => names.has(o.name)).flatMap(o => o.core).filter(id => available.has(id)))
  })
  const pivot = $derived(routePivot(routes, app.target?.id ?? null, targetFacts, freshEconomy ? economy?.money ?? null : null, missedShops, {
    upgrade: upgrade && economy?.level != null && economy.upgradeCost != null
      ? { level: economy.level + 1, cost: economy.upgradeCost } : null,
    carryFunds: economy?.rule === 'carry',
    sharedBonds: name => availableCovenants.filter(c => boardBonds.has(c.id)
      && app.catalog.operators.find(o => o.name === name)?.core.includes(c.id)).map(c => c.name),
    defense: currentPlacement,
  }))
  const third = $derived(reviewedVisibleThirdCopy(facts, app.catalog.operators))
  const route = $derived(reviewedVisibleRouteCards(targetFacts, app.catalog.operators)[0] ?? null)
  const ownedNames = $derived(field.state && economy?.round === field.state.round
    ? new Set(field.state.roster.filter((entry) => !entry.sold).map((entry) => entry.operator)) : null)
  const bondContext = $derived.by(() => {
    if (!field.state || field.state.round !== economy?.round || field.state.units.some(unit =>
      (unit.zone === 'board' || unit.zone === 'bench')
        && (!unit.operator || !['sure', 'auto'].includes(unit.status)))) return null
    return {
      deployedNames: new Set(field.state.units.filter(unit => unit.zone === 'board').map(unit => unit.operator!)),
      benchNames: new Set(field.state.units.filter(unit => unit.zone === 'bench').map(unit => unit.operator!)),
      operators: app.catalog.operators, covenants: availableCovenants,
      blockedBonds: new Set(match.covenants.filter(c => c.incomplete).map(c => c.id)),
    }
  })
  const targetAssessment = $derived(app.target ? assessLineupCandidate(app.target, app.catalog, match) : null)
  const targetUsable = $derived(!!app.target && targetAssessment?.status !== 'blocked'
    && lineupRecommendationReady(app.target, app.catalog))
  const stageNames = $derived.by(() => {
    if (!app.target || !economy) return null
    const stage = allStages(app.target)[currentStage(app.target, null, economy.round)]
    return new Set([...stage.members.map((member) => member.name), ...(stage.groups ?? []).flatMap((group) => group.members.map((member) => member.name))])
  })
  const sixTierTargets = $derived.by(() => {
    if (!app.target) return new Set<string>()
    const desired = new Set([...app.target.members, ...(app.target.groups ?? []).flatMap(group => group.members),
      ...(app.target.stages ?? []).flatMap(stage => [...stage.members, ...(stage.groups ?? []).flatMap(group => group.members)])]
      .map(member => member.name))
    return new Set(app.catalog.operators.filter(operator => operator.tier === 6 && !operator.obtain && desired.has(operator.name)
      && !app.banned.has(operator.name)).map(operator => operator.name))
  })
  const strategyMembers = $derived.by(() => {
    const covenant = match.strategyId === 'band_mlynar' ? 'kazimierz'
      : match.strategyId === 'band_kjerag' ? 'kjerag' : null
    return new Set(covenant ? app.catalog.operators.filter(operator =>
      !operator.obtain && (operator.core.includes(covenant) || operator.extra.includes(covenant))).map(operator => operator.name) : [])
  })
  const openingRoute = $derived(!app.target && freshEconomy && economy && economy.round <= 2
    ? routes.find((item) => item.assessment.status !== 'blocked' && item.recommendable && item.autoApproved
        && (item.owned ?? 0) + item.offers.filter((offer) => offer.affordable).length > 0) ?? null : null)
  const routeAlternatives = $derived(openingRoute ? routes.filter((item) => item.lineup.id !== openingRoute.lineup.id
    && item.assessment.status !== 'blocked' && item.recommendable && item.autoApproved).slice(0, 2) : [])
  const manualStep = $derived(manualShopStep(targetFacts, freshEconomy ? economy : null, upgrade,
    targetUsable, ownedNames, stageNames, sixTierTargets, match.strategyId, strategyMembers, bondContext, miracleTier,
    app.catalog.operators, field.state))
  const routeFreeFacts = $derived(routeFreeShopFacts(facts, app.target?.id ?? null, targetUsable))
  const untracked = $derived(routeFreeFacts && freshEconomy && economy
    ? openShopDecision(economy, routeFreeFacts, field.state, app.catalog.operators, availableCovenants,
      new Set(match.covenants.filter(c => c.incomplete).map(c => c.id)),
      currentPlacement, miracleTier, match.strategyId) : null)
  const openingSecond = $derived.by(() => {
    if (!reviewedShopMode || !facts?.confirmedOpeningSecond || !economy || !field.state) return null
    // This immediate defense need also applies when a lineup is selected.
    const choice = openShopDecision(economy, { ...facts, targetLineupId: null }, field.state,
      app.catalog.operators, availableCovenants,
      new Set(match.covenants.filter(c => c.incomplete).map(c => c.id))).choices[0]
    return choice?.kind === 'buy' && choice.priority === 58 ? choice : null
  })
  const targetRoute = $derived(routes.find((item) => item.target && item.assessment.status !== 'blocked'
    && item.recommendable) ?? null)
  const modelDecision = $derived.by(() => {
    if (!shop || shopReviewPending) return null
    const action = actionableShopStep(shop, !app.target || targetUsable, app.catalog.operators, facts)
    if (!action) return null
    const name = action.targetId ? app.catalog.operators.find((op) => op.charId === action.targetId)?.name : null
    const ledger = app.shopAdvice?.tradeoff
    const upgradeTradeoff = upgrade && action.kind !== 'upgrade' && ledger?.upgradeCost != null
      ? `本轮阵容计划升本；做完这步${ledger.moneyAfter >= ledger.upgradeCost ? '仍够升本' : `还差 ${ledger.upgradeCost - ledger.moneyAfter} 资金`}。`
      : ''
    const title = action.kind === 'refresh' ? '建议刷新商店'
      : action.kind === 'upgrade' ? '建议升级调度中心'
        : `建议买第 ${action.shopSlot! + 1} 格 · ${name}`
    return {
      kind: 'model', eyebrow: `第 ${economy?.round ?? '—'} 回合 · 商店`,
      title,
      note: ledger
        ? `${action.kind === 'buy' && ledger.heldCopies ? `场上和备战已有同名 ${ledger.heldCopies} 张；` : ''}当前 ${ledger.moneyBefore}，本次花 ${ledger.actionCost} 后余 ${ledger.moneyAfter}${action.kind !== 'upgrade' && ledger.upgradeCost !== null ? `，升本需 ${ledger.upgradeCost}` : ''}。${upgradeTradeoff}单人模型估算；手牌与待入账资金尚未读到。`
        : `已覆盖策略下的单人规程当前操作建议；尚未覆盖多人和完整长期收益。`,
      action: app.settings.decisionView === 'expert' && app.shopAdvice?.alternatives?.some(option =>
        actionableShopStep(option.action, !app.target || targetUsable, app.catalog.operators, facts))
        ? '比较可选操作' : '看商店建议', target: 'match-shop-advice',
    }
  })
  const shopSource = $derived(shopPrimaryGuidance(manualStep, modelDecision ? shop : null,
    modelDecision ? app.shopAdvice?.tradeoff : null, economy?.upgradeCost ?? null))

  const decision = $derived.by(() => {
    const routeDecision = route && economy ? (() => {
      const cash = facts?.money ?? economy.money
      const afterBuy = cash - route.price
      const relation = route.relation === 'key' ? '目标阵容关键卡' : route.relation === 'tracked' ? '目标阵容名单' : '目标盟约相关卡'
      const sameThird = facts?.thirdCopies?.find(card => card.shopSlot === route.shopSlot
        && card.name === route.name && card.price === route.price)
      const dueUpgrade = upgrade && economy.upgradeCost != null && economy.money === cash
      const upgradeHint = dueUpgrade
        ? `本轮升本需 ${economy.upgradeCost}；买后${afterBuy >= economy.upgradeCost! ? '仍够' : `还差 ${economy.upgradeCost! - afterBuy}`}。`
        : ''
      return {
        kind: 'fact', eyebrow: `第 ${economy.round} 回合 · 商店路线`,
        title: `先看第 ${route.shopSlot + 1} 格的${route.name}`,
        note: `这张牌符合${relation}。当前 ${cash}，买这张花 ${route.price} 后余 ${afterBuy}。${sameThird ? '已有两张普通同名卡，可凑第三张。' : ''}${upgradeHint}这是目标匹配线索，是否购买仍看本局节奏。`,
        action: '看商店与资金', target: 'match-shop-advice',
      }
    })() : null
    if (bestAdapt?.name) {
      return {
        kind: 'model', eyebrow: `第 ${match.adaptAdvice!.round} 回合 · 机变`,
        title: `优先选「${bestAdapt.name}」`,
        note: '按模型估算；点开可比较其他卡和依据。',
        action: '看卡片比较', target: 'match-adapt-advice',
      }
    }
    if (recovery && facts?.shelfComplete !== true) return {
      kind: 'guided', eyebrow: `第 ${economy!.round} 回合 · 站位`, title: recovery.title,
      note: recovery.note, action: '看棋盘', target: 'match-field-board',
    }
    if (economy && !reviewedShopMode) return match.mode?.id ? {
      kind: 'waiting', eyebrow: '本局商店', title: facts ? '已读货架，先看资金与场上' : '当前模式买牌建议待验证',
      note: '本模式的买牌节奏还没单独验证；暂不套用单人规程的买牌、升本和刷新建议。已读商品、资金、场上和敌路仍可查看。',
      action: '看资金与场上', target: 'match-economy',
    } : {
      kind: 'waiting', eyebrow: '当前商店', title: '先核对本局模式',
      note: '商店和资金已有读数，但还没确认是哪个模式；确认后再给买牌建议。',
      action: '读取对局详情', target: 'read-information',
    }
    if (app.shopAdvice?.status === 'unavailable' && !facts &&
      app.shopAdvice.missingInputs.some(reason => ['shopCard', 'shopSlots', 'shopLayout'].includes(reason))) return {
      kind: 'waiting', eyebrow: '当前商店', title: '先保持商店打开',
      note: '货架上的牌还没看清，读到后会更新建议。',
      action: freshEconomy ? '重读商店' : '', target: 'read-shop',
    }
    if (app.target && facts && (facts.shelfComplete !== true || !facts.visibleOffers)) return {
      kind: 'waiting', eyebrow: '当前商店', title: '先读全这次货架',
      note: '还没核对完各格的牌和价格。读全后再比较买牌、升本和刷新。',
      action: '重读商店', target: 'read-shop',
    }
    if (app.target && facts?.rosterFresh === false) return {
      kind: 'waiting', eyebrow: '当前商店', title: '先核对场上与备战区',
      note: '持有的干员发生过变化，读到最新名单后再判断能否凑第三张。',
      action: '识别场上', target: 'read-field',
    }
    if (openingSecond) return {
      kind: 'guided', eyebrow: `第 ${economy!.round} 回合 · 补守线`,
      title: openingSecond.title, note: openingSecond.note,
      action: '看商店与资金', target: 'match-shop-advice',
    }
    // A verified fifth-level third copy creates an immediate free sixth-tier
    // choice. Keep it visible even when the old model or a stalled route also
    // has a suggestion; the player can compare upgrading in the detail.
    if (manualStep?.kind === 'buy' && economy?.level === 5 &&
      facts?.thirdCopies.some(copy => copy.shopSlot === manualStep.shopSlot)) return {
      kind: 'guided', eyebrow: `第 ${economy.round} 回合 · 晋升`,
      title: manualStep.title, note: manualStep.note,
      action: '看商店与资金', target: 'match-shop-advice',
    }
    if (manualStep?.reason === 'promotion_search') return {
      kind: 'guided', eyebrow: `第 ${economy!.round} 回合 · 找第三张`,
      title: manualStep.title, note: manualStep.note,
      action: '看商店与资金', target: 'match-shop-advice',
    }
    if (manualStep?.reason === 'bond') return {
      kind: 'guided', eyebrow: `第 ${economy!.round} 回合 · 补盟约`,
      title: manualStep.title, note: manualStep.note,
      action: '看本轮资金', target: 'match-economy',
    }
    // The shop model was evaluated for the old target. Once two complete
    // shelves support a better route, show the route change before that action.
    if (pivot) return {
      kind: pivot.step.kind === 'buy' ? 'pivot' : 'fact', eyebrow: `第 ${economy?.round ?? '—'} 回合 · 路线比较`,
      title: pivot.step.title,
      note: `${pivot.reason === 'blocked' ? '原路线当前不可用' : pivot.reason === 'unreviewed'
        ? '原路线有待验证干员' : '已完整读到 ' + pivot.missedShops + ' 店未见原路线关键卡'}；备选「${pivot.route.lineup.name}」已持有 ${pivot.route.owned}/${pivot.route.needed}。${pivot.route.assessment.globalOnly ? '本局禁用名单尚未读全，备选可用性待确认。' : ''}${pivot.step.note}`,
      action: pivot.step.kind === 'buy' ? '转追这套' : pivot.step.kind === 'move' ? '看场上位置' : '看商店与资金',
      target: pivot.step.kind === 'move' ? 'match-field-board' : 'match-shop-advice',
    }
    if (shopSource === 'manual' && manualStep) return {
      kind: 'guided', eyebrow: `第 ${economy?.round ?? '—'} 回合 · 商店`,
      title: manualStep.title, note: manualStep.note,
      action: manualStep.target === 'match-field-board' ? '看场上位置'
        : manualStep.target === 'match-shop-advice' ? '看商店与资金'
        : manualStep.kind === 'buy' || manualStep.kind === 'refresh' ? '看商店与资金' : '看本轮资金',
      target: manualStep.target ?? (manualStep.kind === 'buy' || manualStep.kind === 'refresh'
        ? 'match-shop-advice' : 'match-economy'),
    }
    if (shopSource === 'model' && modelDecision) return modelDecision
    const routeFreeStep = untracked?.choices[0]
    if (routeFreeStep) return {
      kind: 'guided', eyebrow: `第 ${economy!.round} 回合 · ${routeFreeStep.kind === 'move' ? '站位' : '商店'}`,
      title: routeFreeStep.title,
      note: `${app.target && !targetUsable ? `原目标${targetAssessment?.label ?? '待核对'}；先按当前牌面处理。` : ''}${routeFreeStep.note}`,
      action: routeFreeStep.kind === 'move' ? '看棋盘' : '看本轮资金',
      target: routeFreeStep.kind === 'move' ? 'match-field-board' : 'match-economy',
    }
    // A reviewed route may lead only after the current shelf and roster are
    // complete; otherwise the next step is to finish the read.
    if (openingRoute && economy && facts?.shelfComplete && facts.rosterFresh) {
      const offer = openingRoute.offers.find((item) => item.affordable)
      const held = openingRoute.owned != null ? `当前阶段已拿 ${openingRoute.owned}/${openingRoute.needed}；` : ''
      return {
        kind: 'route', eyebrow: `第 ${economy.round} 回合 · 主备方向`,
        title: `开局先追「${openingRoute.lineup.name}」`,
        note: `${held}${offer ? `本店可补 ${offer.name}，花 ${offer.price} 后余 ${economy.money - offer.price}。` : ''}${openingRoute.assessment.status === 'needs_review' ? '这套阵容资料还需核对；' : ''}按已拿卡和本店商品排序，下一轮会随新牌重排。`,
        action: '设为本局目标', target: 'match-lineups',
      }
    }
    if (untracked?.missing.length) {
      const readField = untracked.readField === true
      return {
        kind: 'waiting', eyebrow: '当前商店', title: readField ? '先核对场上与备战区' : '先核对这次货架',
        note: untracked.missing.join(' '), action: readField ? '识别场上' : '重读商店',
        target: readField ? 'read-field' : 'read-shop',
      }
    }
    if (app.target && !targetUsable && !pivot) return {
      kind: 'waiting', eyebrow: '当前阵容',
      title: `${targetAssessment?.label ?? '阵容待核对'}，先换阵容`,
      note: '这套阵容暂时不能用于本局推荐。打开阵容列表，选一套本局可用的；商店货架读全后再比较买牌。',
      action: '看可用阵容', target: 'match-lineups',
    }
    if (targetRoute && economy && targetRoute.offers.some((item) => item.affordable)) {
      const offer = targetRoute.offers.find((item) => item.affordable)!
      return {
        kind: 'fact', eyebrow: `第 ${economy.round} 回合 · 当前路线`,
        title: `目标路线可补 ${offer.name}`,
        note: `第 ${offer.shopSlot + 1} 格，花 ${offer.price} 后余 ${economy.money - offer.price}。商店建议正在按新目标更新；这只是已读商品与阵容名单的匹配线索。`,
        action: '看商店与路线', target: 'match-lineups',
      }
    }
    if (routeDecision && economy?.round != null && economy.round <= 2) return routeDecision
    if (placement && field.state) {
      const hint = placementStep(placement, field.state, field.board, match)
      return {
        kind: hint.ready ? 'model' : 'waiting', eyebrow: `第 ${field.state.round} 回合 · 站位`,
        title: hint.title, note: hint.note, action: hint.ready ? '看棋盘' : '识别场上',
        target: hint.ready ? 'match-field-board' : 'read-field',
      }
    }
    if (third && economy) {
      const name = app.catalog.operators.find((op) => op.charId === third.targetId)?.name
      const afterBuy = economy.money - third.price
      const upgradeHint = upgrade && economy.upgradeCost != null
        ? `本轮升本需 ${economy.upgradeCost}；不买${economy.money >= economy.upgradeCost ? '已够' : `还差 ${economy.upgradeCost - economy.money}`}，买后${afterBuy >= economy.upgradeCost ? '仍够' : `还差 ${economy.upgradeCost - afterBuy}`}。`
        : ''
      return {
        kind: 'fact', eyebrow: `第 ${economy.round} 回合 · 商店与升本`,
        title: `第 ${third.shopSlot + 1} 格${name ? ` ${name}` : ''}可凑第三张`,
        note: `已有 ${third.normalCopies} 张普通同名卡；当前 ${economy.money}，买这张花 ${third.price} 后余 ${afterBuy}。${upgradeHint}${facts?.freeRefresh ? '当前刷新费为 0。' : ''}这是已读线索，仍需按阵容方向决定。`,
        action: '看商店与资金', target: 'match-shop-advice',
      }
    }
    if (routeDecision) return routeDecision
    if (upgrade && economy?.upgradeCost != null) {
      return {
        kind: 'plan', eyebrow: `第 ${economy.round} 回合 · 阵容计划`,
        title: `先升到 ${economy.level! + 1} 级`,
        note: economy.money >= economy.upgradeCost
          ? `当前资金 ${economy.money}，这次升级需 ${economy.upgradeCost}。${upgrade.level > economy.level! + 1 ? `阵容计划升到 ${upgrade.level} 级，后续升级费用还需再看。` : '这是追踪阵容的计划提示。'}`
          : `这次升级需 ${economy.upgradeCost}，当前还差 ${economy.upgradeCost - economy.money}。${upgrade.level > economy.level! + 1 ? `阵容计划升到 ${upgrade.level} 级，后续升级费用还需再看。` : '这是追踪阵容的计划提示。'}`,
        action: '看资金', target: 'match-economy',
      }
    }
    if (facts?.freeRefresh) {
      return {
        kind: 'fact', eyebrow: `第 ${economy?.round ?? '—'} 回合 · 商店线索`,
        title: '当前有免费刷新',
        note: '刷新费为 0。这是画面读数；是否刷新仍要看阵容方向。',
        action: '看商店线索', target: 'match-shop-advice',
      }
    }
    if (bestStrategy) {
      const name = app.catalog.strategies.find((item) => item.id === bestStrategy.strategyId)?.name
      if (name) return {
        kind: 'model', eyebrow: '开局 · 策略方向', title: `先看「${name}」`,
        note: bestStrategy.targetPool
          ? `按随包名单，${bestStrategy.targetPool.covenantName}常规卡池可用 ${bestStrategy.targetPool.available}/${bestStrategy.targetPool.total} 名，激活需 ${bestStrategy.targetPool.required} 名。通关率未按禁卡重算；看到手牌后再收窄方向。`
          : '按第三方复刻机器人估算；看到手牌后仍需结合实际选择。',
        action: '比较策略', target: 'match-strategy-advice',
      }
    }
    if (match.source === 'none' && match.awaitingDetail) return {
      kind: 'waiting', eyebrow: '本局情报', title: '先打开对局详情',
      note: '进入对局详情后会自动读取盟约、禁用和首领。保持详情顶部可见，也可以手动重读。',
      action: '读取对局详情', target: 'read-information',
    }
    if (!facts && freshEconomy && field.state?.units.length && field.state.round === economy?.round && !field.state.mapId) return {
      kind: 'waiting', eyebrow: '场上', title: '先识别本回合地图',
      note: '已有干员位置，仍缺地图，无法核对部署格和本回合敌路。',
      action: '识别场上', target: 'read-field',
    }
    const shopMissing = app.settings.shopAdvice && app.shopAdvice?.status === 'unavailable' ? app.shopAdvice.missingInputs : []
    if (shopMissing.includes('strategyOutsideTrainingPool')) return {
      kind: 'waiting', eyebrow: '当前商店', title: '这项策略暂无可靠的买牌建议',
      note: '商店模型尚未覆盖本局策略；资金、场上和敌人路线仍可照常查看。',
      action: '看资金与场上', target: 'match-economy',
    }
    if (match.mode?.id && !reviewedShopMode) return {
      kind: 'waiting', eyebrow: '当前商店', title: '这个模式的商店建议还在验证',
      note: '可先查看资金、场上站位和敌人路线；不要套用单人规程的买牌模型。',
      action: '看资金与场上', target: 'match-economy',
    }
    if (facts && freshEconomy) return {
      kind: 'waiting', eyebrow: '当前商店', title: '先核对这次货架',
      note: '暂时没有把握推荐购买。保持商店打开，可以再读一次当前的牌。',
      action: '重读商店', target: 'read-shop',
    }
    if (freshEconomy && field.state?.mapId && field.state.round === economy?.round
      && now - Date.parse(field.state.updatedAt) < 20_000) return {
      kind: 'waiting', eyebrow: '场上', title: '休整时读一次场上干员',
      note: '关掉弹窗，保持棋盘可见。读到干员和位置后会重新计算站位。',
      action: '识别场上', target: 'read-field',
    }
    return {
      kind: 'waiting', eyebrow: '当前建议', title: '休整时打开商店，等本回合资金更新',
      note: '想看站位时，回到棋盘，点「场上」里的「识别」。',
      action: '', target: '',
    }
  })
  const directShop = $derived(decision?.kind === 'model' && decision.target === 'match-shop-advice' && app.shopAdvice?.status === 'ready'
    && !!app.shopAdvice.action && control.settings.enabled && !shopReviewPending)

  let lastDisplayKey = ''
  $effect(() => {
    const enabled = app.settings.collect
    const revision = app.shopAdvice?.stateRevision
    const title = decision?.title
    const kind = decision?.kind
    const collapsed = app.collapsed
    if (!enabled || !revision || !title || !kind || collapsed) return
    const key = `${revision}|${kind}|${title}`
    if (key === lastDisplayKey) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const frame = requestAnimationFrame(() => {
      // This callback runs before paint; the following task can observe the
      // updated DOM after WebView has had a paint opportunity.
      timer = setTimeout(() => {
        if (cancelled || document.visibilityState !== 'visible') return
        const heading = document.querySelector('[aria-label="当前建议"] .main strong')
        if (!heading || heading.textContent !== title || !heading.getBoundingClientRect().width) return
        lastDisplayKey = key
        void api.reportDecisionDisplay(revision, title, kind, new Date().toISOString()).catch(() => {})
      }, 0)
    })
    return () => {
      cancelled = true
      cancelAnimationFrame(frame)
      if (timer) clearTimeout(timer)
    }
  })

  function primaryAction() {
    if (decision?.kind === 'pivot' && pivot) {
      app.setTarget(pivot.route.lineup.id)
      app.showToast(`已改追「${pivot.route.lineup.name}」；商店建议会按新路线更新`)
      return
    }
    if (decision?.kind === 'route' && openingRoute) {
      const chosen = openingRoute.lineup
      app.setTarget(chosen.id)
      app.showToast(`已追踪「${chosen.name}」；之后仍可换路线`)
      return
    }
    if (directShop && app.shopAdvice) {
      control.run(() => api.runRecommendedShopAction(app.shopAdvice!.stateRevision))
      return
    }
    if (decision) showEvidence(decision.target)
  }

  async function showEvidence(target: string) {
    if (target === 'match-strategy-advice') {
      onChooseStrategy()
      return
    }
    if (target === 'read-shop') {
      try {
        await api.rereadShop()
        app.showToast('已请求重读，请保持商店打开')
      } catch (error) {
        app.showToast((error as Error).message, true)
      }
      return
    }
    if (target === 'read-field') {
      await field.recognize()
      return
    }
    if (target === 'read-information') {
      app.rescan()
      return
    }
    if (target === 'match-field-board' && app.folded['match.field']) {
      app.toggleFold('match.field')
      await tick()
    }
    if (target === 'match-shop-advice') {
      const details = document.getElementById(target)
      if (details instanceof HTMLDetailsElement) {
        details.open = true
        await tick()
      }
    }
    document.getElementById(target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
</script>

{#if decision}
  <section class="decision" class:waiting={decision.kind === 'waiting'} class:fact={decision.kind === 'fact'} aria-label="当前建议">
    <div class="signal" aria-hidden="true"><span></span><span></span><span></span></div>
    <div class="copy">
      <div class="eyebrow"><span class="dot"></span>{decision.eyebrow}<em>{decision.kind === 'model' ? '模型估算' : decision.kind === 'guided' || decision.kind === 'pivot' ? '按当前信息' : decision.kind === 'route' ? '路线线索' : decision.kind === 'plan' ? '阵容计划' : decision.kind === 'fact' ? '已读线索' : match.strategyId ? '暂不可用' : '待识别'}</em></div>
      <div class="main"><strong>{decision.title}</strong>{#if decision.action}<button onclick={primaryAction} disabled={decision.kind === 'waiting' && app.scanning || directShop && control.running}>{directShop ? control.settings.mode === 'dryRun' ? '试运行建议' : '照建议操作' : decision.action}<Icon name="arrowRight" size={14} /></button>{/if}</div>
      {#key decision.title}
        <details class="compare">
          <summary>{decision.kind === 'waiting' ? '查看说明' : '为什么这样选'}</summary>
          <p>{decision.note}{#if directShop}<button class="why" onclick={() => showEvidence(decision.target)}>看商店详情</button>{/if}</p>
        </details>
      {/key}
      {#if decision.kind === 'guided' && untracked && decision.title === untracked.choices[0]?.title && untracked.choices.length > 1 && app.settings.decisionView === 'expert'}
        {#key app.shopAdvice?.stateRevision}
          <details class="compare">
            <summary>比较本轮其他操作</summary>
            {#each untracked.choices.slice(1) as choice}<p><b>{choice.title}</b> · {choice.note}</p>{/each}
            <small>按当前货架、资金和已读干员比较，未估算装备价值和后续战斗收益。</small>
          </details>
        {/key}
      {/if}
      {#if decision.kind === 'guided' && decision.title === manualStep?.title && app.settings.decisionView === 'expert' && manualStep?.alternative}
        <details class="compare">
          <summary>比较另一种走法</summary>
          <b>{manualStep.alternative.title}</b>
          <span>{manualStep.alternative.note}</span>
          <small>仅比较已读资金和你选的阵容阶段；未计算通关概率。</small>
        </details>
      {/if}
      {#if decision.kind === 'route' && app.settings.decisionView === 'expert' && routeAlternatives.length}
        <details class="compare">
          <summary>比较另外 {routeAlternatives.length} 条路线</summary>
          {#each routeAlternatives as item (item.lineup.id)}
            <b>{item.lineup.name}</b>
            <span>{item.owned != null ? `当前阶段已拿 ${item.owned}/${item.needed}；` : ''}{item.offers.filter((offer) => offer.affordable).length ? `本店可补 ${item.offers.filter((offer) => offer.affordable).map((offer) => offer.name).slice(0, 2).join('、')}。` : '本店暂未见可买的阶段成员。'}{item.assessment.status === 'needs_review' ? '阵容资料需核对。' : ''}</span>
          {/each}
          <small>只按本局禁用、已拿卡和本店可见商品比较；<button class="why" onclick={() => showEvidence('match-lineups')}>看全部路线</button></small>
        </details>
      {/if}
    </div>
  </section>
{/if}

<style>
  .decision {
    --decision-accent: var(--mint);
    display: flex;
    gap: 12px;
    min-width: 0;
    padding: 12px 14px;
    color: var(--fg-1);
    background: linear-gradient(100deg, var(--mint-tint), var(--bg-1) 64%);
    box-shadow: inset 3px 0 0 var(--decision-accent), inset 0 0 0 1px var(--line-soft);
  }
  .decision.waiting { --decision-accent: var(--fg-4); background: var(--bg-1); }
  .decision.waiting .eyebrow { color: var(--fg-2); }
  .decision.fact { --decision-accent: var(--gold); background: var(--bg-1); }
  .signal { display: flex; align-items: end; flex: none; gap: 2px; height: 24px; padding-top: 5px; }
  .signal span { width: 3px; background: var(--decision-accent); opacity: .75; }
  .signal span:nth-child(1) { height: 9px; }
  .signal span:nth-child(2) { height: 17px; }
  .signal span:nth-child(3) { height: 12px; }
  .copy { flex: 1; min-width: 0; }
  .eyebrow { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-height: 16px; color: var(--decision-accent); font-size: var(--fs-base); font-weight: var(--fw-bold); letter-spacing: .04em; }
  .eyebrow .dot { width: 5px; height: 5px; background: currentColor; transform: rotate(45deg); }
  .eyebrow em { margin-left: auto; color: var(--fg-3); font-size: var(--fs-base); font-style: normal; font-weight: var(--fw-base); letter-spacing: 0; }
  .main { display: flex; align-items: center; gap: 12px; margin-top: 3px; }
  .main strong { flex: 1; min-width: 0; font-size: var(--fs-3xl); line-height: 1.3; font-weight: var(--fw-bold); }
  .main button { display: inline-flex; align-items: center; justify-content: center; gap: 3px; flex: none; min-height: 30px; padding: 0 9px; color: var(--mint-ink); background: var(--mint); font-size: var(--fs-base); font-weight: var(--fw-bold); transition: filter var(--t-fast), transform var(--t-fast); }
  .main button:hover { filter: brightness(1.12); transform: translateX(2px); }
  .main button:disabled { opacity: .5; cursor: wait; transform: none; }
  .waiting .main button { color: var(--fg-1); background: var(--bg-3); }
  .fact .main button { color: var(--gold); background: var(--bg-3); }
  p { margin: 4px 0 0; color: var(--fg-2); font-size: var(--fs-base); line-height: 1.45; }
  .compare { margin-top: 7px; padding-top: 6px; border-top: 1px solid var(--line-soft); color: var(--fg-2); font-size: var(--fs-base); line-height: 1.45; }
  .compare summary { width: fit-content; color: var(--mint); cursor: pointer; }
  .compare b, .compare span, .compare small { display: block; margin-top: 4px; }
  .compare b { color: var(--fg-1); }
  .compare small { color: var(--fg-3); }
  .why { margin-left: 8px; padding: 0; background: none; color: var(--mint); font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 2px; }
  @media (max-width: 480px) {
    .decision { gap: 9px; padding: 10px 11px; }
    .main { flex-direction: column; align-items: flex-start; gap: 7px; }
    .main strong { font-size: var(--fs-2xl); }
    .main button { min-height: 32px; padding: 0 9px; }
  }
</style>
