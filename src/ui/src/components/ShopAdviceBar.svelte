<script lang="ts">
  import { app } from '../lib/state.svelte'
  import { actionableShopStep, freshShopFacts, reviewedVisibleRouteCards, reviewedVisibleThirdCopy } from '../lib/shopEvidence'
  import { assessLineupCandidate, lineupRecommendationReady } from '../lib/lineupAssessment'
  import { dueLineupUpgrade } from '../lib/plannedUpgrade'
  import Icon from './Icon.svelte'

  // 商店建议（409，单人规程，设置「商店建议」打开才有）：模型来自 garrison-rl（作者 CarlosDJY）。
  // 一行：「建议 买第 2 格 摆渡人 · 把握 62%」；给不出时说一句为什么、怎么办。
  const a = $derived(app.shopAdvice)
  let now = $state(Date.now())
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 1000)
    return () => clearInterval(timer)
  })
  const name = (charId: string | null) => (charId ? app.catalog.operators.find((o) => o.charId === charId)?.name : undefined)
  function actionLabel(action: { kind: 'buy' | 'refresh' | 'upgrade'; targetId: string | null; shopSlot: number | null }) {
    if (action.kind === 'refresh') return '刷新商店'
    if (action.kind === 'upgrade') return '升级调度中心'
    const operator = name(action.targetId)
    return `买第 ${(action.shopSlot ?? 0) + 1} 格${operator ? ' ' + operator : ''}`
  }

  // 宿主给的暂停原因（英文代号）按先后挑第一个能说清的；其余是「用了默认值」，不打扰玩家
  const REASONS: [string, string][] = [
    ['mode', '当前模式暂无模型买牌建议'],
    ['strategy', '还没认出本局策略，暂时无法判断商店'],
    ['strategyOutsideTrainingPool', '这项策略还没有可靠的商店建议'],
    ['targetCovenant', '先在「阵容」页追踪一套阵容，用它的核心盟约当本局目标'],
    ['unitIdentity', '场上或备战区有人没认出来，先点「场上」的「识别」'],
    ['units', '场上或备战区有人没认出来，先点「场上」的「识别」'],
    ['shopCard', '还有牌没看清，请稍等'],
    ['shopSlots', '还有牌没看清，请稍等'],
    ['shopLayout', '还没看清货架，请保持商店打开'],
    ['economy', '回合、资金或商店等级没读到'],
    ['hp', '血量没读到'],
    ['refreshCost', '刷新费没读到'],
    ['upgradeCost', '升级费没读到'],
    ['gameDataVersion', '游戏版本和模型对不上'],
    ['onlyEndRound', '这一轮没什么可买的了'],
    ['unsupportedTopAction', '这一轮模型更想卖人或直接结束，先不给建议'],
  ]
  const reason = $derived(a?.status === 'unavailable' ? (REASONS.find(([k]) => a.missingInputs.includes(k))?.[1] ?? null) : null)
  const facts = $derived(freshShopFacts(a, app.match.economy, now))
  const targetAssessment = $derived(app.target ? assessLineupCandidate(app.target, app.catalog, app.match) : null)
  const targetReady = $derived(!app.target || (targetAssessment?.status !== 'blocked'
    && lineupRecommendationReady(app.target, app.catalog)))
  const ruleReviewPending = $derived(a?.missingInputs.includes('rulesUnreviewedAfterDec02') ?? false)
  const act = $derived(a?.status === 'ready' && !ruleReviewPending && !!facts && facts.targetLineupId === app.target?.id
    ? actionableShopStep(a.action, targetReady, app.catalog.operators, facts) : null)
  const displayReason = $derived(reason ?? (a?.status === 'ready' && !!facts && facts.targetLineupId === app.target?.id && !act
    ? ruleReviewPending ? '当前规则还在核对，先看已读信息'
      : !targetReady ? `追踪阵容暂不可用：${targetAssessment?.label ?? '待确认'}`
      : a.action?.kind === 'buy' ? facts.benchFull == null ? '整备区空位还没读清，先看场上'
        : facts.benchFull ? '整备区已满，先安排空位或核对能否晋升'
          : '这张牌与当前货架或图鉴不符，先重读商店' : null : null))
  const alternatives = $derived(a?.alternatives?.filter(option =>
    actionableShopStep(option.action, targetReady, app.catalog.operators, facts)) ?? [])
  const label = $derived(act ? actionLabel(act) : '')
  const share = $derived(a?.preference ? Math.round(a.preference.topShare * 100) : null)
  const ledger = $derived(a?.status === 'ready' ? a.tradeoff : null)
  const dueUpgrade = $derived(dueLineupUpgrade(app.target?.upgrades,
    app.match.economy?.round, app.match.economy?.level))
  const third = $derived(reviewedVisibleThirdCopy(facts, app.catalog.operators))
  const thirdName = $derived(third?.name ?? undefined)
  const routeCards = $derived(facts?.rosterFresh !== true || facts.shelfComplete !== true
    || facts.targetLineupId !== app.target?.id || !targetReady ? []
    : reviewedVisibleRouteCards(facts, app.catalog.operators))
  const secondSlots = $derived(new Set(facts?.rosterFresh === false ? [] : (facts?.secondCopies ?? [])
    .filter(copy => facts?.visibleOffers?.some(offer => offer.shopSlot === copy.shopSlot
      && offer.name === copy.name && offer.price === copy.price)).map(card => card.shopSlot)))
  const thirdFit = $derived(third ? routeCards.find(card => card.shopSlot === third.shopSlot
    && card.name === third.name && card.price === third.price) : null)
  const routeLabel = (relation: 'key' | 'tracked' | 'covenant') => relation === 'key' ? '阵容关键' : relation === 'tracked' ? '阵容名单' : '目标盟约'
  const thirdBudget = $derived(third && dueUpgrade && app.match.economy?.upgradeCost != null
    ? { before: app.match.economy.money, afterBuy: app.match.economy.money - third.price, upgradeCost: app.match.economy.upgradeCost }
    : null)
</script>

{#if a && (act || displayReason || facts?.freeRefresh || third || routeCards.length || facts?.rosterFresh === false)}
  {#key a.stateRevision}
  <details class="shop-evidence" id="match-shop-advice" open={app.settings.decisionView === 'expert'}>
    <summary>商店依据与备选</summary>
  <div class="advice" class:off={!act} title={act ? '商店建议来自 garrison-rl（作者 CarlosDJY）的模型，只按单人规程训练过，仅供参考' : '仅显示已读到的商店和库存事实，不代表最优选择'}>
    <Icon name={act ? 'magic' : 'warn'} size={13} />
    {#if act}
      <span class="k">模型参考</span>
      <b>{label}</b>
      {#if share !== null}<span class="p" title="模型在当前候选动作中的偏好占比，不是通关概率">偏好 {share}%</span>{/if}
      {#if ledger}
        <span class="ledger">当前 {ledger.moneyBefore} · 本次花 {ledger.actionCost} · 余 {ledger.moneyAfter}{#if act.kind !== 'upgrade' && ledger.upgradeCost !== null} · 升本需 {ledger.upgradeCost}{/if}{#if act.kind === 'buy' && ledger.heldCopies} · 已有同名 {ledger.heldCopies} 张{/if}{#if dueUpgrade && act.kind !== 'upgrade' && ledger.upgradeCost !== null}<strong> · 本轮计划升本，{ledger.moneyAfter >= ledger.upgradeCost ? '买后仍够' : `买后还差 ${ledger.upgradeCost - ledger.moneyAfter}`}</strong>{/if}</span>
      {/if}
      {#if app.settings.decisionView === 'expert' && alternatives.length}
        <details class="compare">
          <summary>比较另外 {alternatives.length} 种操作</summary>
          <div class="options">
            {#each alternatives as option, index}
              <div class="option">
                <b>{index + 2}. {actionLabel(option.action)}</b>
                <span>模型偏好 {Math.round(option.preferenceShare * 100)}%{#if option.tradeoff} · 花 {option.tradeoff.actionCost}，余 {option.tradeoff.moneyAfter}{#if option.tradeoff.upgradeCost !== null && option.action.kind !== 'upgrade'}，升本需 {option.tradeoff.upgradeCost}{/if}{/if}</span>
              </div>
            {/each}
          </div>
          <small>偏好只比较当前模型给这些动作的分数，不是通关概率；手牌和待入账资金尚未读到。</small>
        </details>
      {/if}
    {:else}
      {#if displayReason}<span class="r">商店建议：{displayReason}</span>{:else}<span class="k">商店线索</span>{/if}
    {/if}
    {#if !act}
      {#if facts?.rosterFresh === false}<span class="ledger">还有干员没认全。休整时会再看一次，认全后再提示该补哪张牌。</span>{/if}
      {#if third}<span class="ledger">本店第 {third.shopSlot + 1} 格{thirdName ? ` ${thirdName}` : ''}可买；已有 {third.normalCopies} 张普通同名卡，买前可考虑凑第三张（花 {third.price}）。{#if thirdFit}<strong>也符合{routeLabel(thirdFit.relation)}。</strong>{/if}{#if thirdBudget}<strong>本轮升本需 {thirdBudget.upgradeCost}；不买{thirdBudget.before >= thirdBudget.upgradeCost ? '已够' : `还差 ${thirdBudget.upgradeCost - thirdBudget.before}`}，买后{thirdBudget.afterBuy >= thirdBudget.upgradeCost ? '仍够' : `还差 ${thirdBudget.upgradeCost - thirdBudget.afterBuy}`}。</strong>{/if}这是库存提示，不代表一定最值得买。</span>{/if}
      {#each routeCards.filter(card => card.shopSlot !== third?.shopSlot).slice(0, 3) as card (card.shopSlot)}<span class="ledger">{routeLabel(card.relation)}：第 {card.shopSlot + 1} 格 {card.name}，花 {card.price}{#if app.match.economy}，买后余 {app.match.economy.money - card.price}{/if}。{secondSlots.has(card.shopSlot) ? '已有一张普通同名卡；买下第二张仍需第三张才晋升。' : '这张卡符合当前目标，是否购买仍看本局节奏。'}</span>{/each}
      {#if facts?.freeRefresh}<span class="ledger">当前刷新费为 0；{facts.frozen === true ? '商店虽已冻结，仍可主动刷新。' : '是否刷新仍要看阵容方向。'}</span>{/if}
    {/if}
  </div>
  </details>
  {/key}
{/if}

<style>
  .shop-evidence { margin: 4px 12px 0; border-top: 1px solid var(--line-soft); }
  .shop-evidence > summary { width: fit-content; padding: 5px 0; cursor: pointer; color: var(--fg-3); font-size: 11px; }
  .shop-evidence[open] > summary { color: var(--mint); }
  .advice {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
    margin: 0 0 4px;
    padding: 6px 10px;
    border: 1px solid var(--mint);
    border-radius: 4px;
    color: var(--fg-1);
    font-size: 12px;
    line-height: 1.4;
  }
  .advice :global(svg) {
    flex: none;
    color: var(--mint);
  }
  .advice.off {
    border-color: var(--line);
    color: var(--fg-3);
  }
  .advice.off :global(svg) {
    color: var(--fg-3);
  }
  .k {
    color: var(--fg-3);
  }
  b {
    color: var(--mint);
    font-weight: 600;
  }
  .p {
    margin-left: auto;
    color: var(--fg-3);
    font-variant-numeric: tabular-nums;
  }
  .r {
    min-width: 0;
  }
  .ledger {
    flex-basis: 100%;
    margin-left: 19px;
    color: var(--fg-2);
    font-variant-numeric: tabular-nums;
    font-size: 11px;
  }
  .ledger strong { color: var(--mint); font-weight: 600; }
  .compare { flex-basis: 100%; margin-left: 19px; color: var(--fg-2); }
  .compare summary { cursor: pointer; width: fit-content; color: var(--mint); }
  .options { display: grid; gap: 4px; margin: 6px 0; }
  .option { display: flex; flex-wrap: wrap; gap: 5px 10px; }
  .option b { color: var(--fg-1); }
  .option span, .compare small { color: var(--fg-3); }
</style>
