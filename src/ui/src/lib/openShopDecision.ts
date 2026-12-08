import type { Covenant, Economy, FieldState, Operator, ShopAdvice } from './api/types'
import { strategyRefresh } from './strategyRefresh.ts'
import { countsBenchForCovenant, promotionAcquireNote } from './shopRuleContext.ts'
import { confirmedNoPromotionPair } from './shopCapacity.ts'
import { copiesNeededForPromotion } from './promotionRules.ts'

type Facts = NonNullable<ShopAdvice['facts']>
type Choice = {
  kind: 'buy' | 'upgrade' | 'refresh' | 'hold' | 'move'
  title: string
  note: string
  shopSlot?: number
  priority: number
  cost: number
}

type Result = { missing: string[]; choices: Choice[]; readField?: boolean }

export function pressureMove(round: number, facts: Facts | null | undefined,
  placement?: { ready: boolean; title: string; note: string } | null) {
  const hp = facts?.previousHp
  if (facts?.round !== round || !hp || hp.round !== round - 1 || !placement?.ready ||
    !Number.isInteger(hp.before) || !Number.isInteger(hp.after) || hp.after <= 0 || hp.before <= hp.after) return null
  return { title: placement.title, note: `相邻休整期血量从 ${hp.before} 降至 ${hp.after}。${placement.note}` }
}

/** One observed shop, with no tracked lineup. Priorities order evidence, not win probabilities. */
export function openShopDecision(e: Economy, facts: Facts | null | undefined,
  field: FieldState | null, operators: readonly Operator[],
  covenants: readonly Covenant[], blockedBonds: ReadonlySet<string>,
  placement?: { ready: boolean; title: string; note: string } | null,
  miracleTier: number | null = null, strategyId: string | null = null): Result {
  if (!facts || facts.targetLineupId != null || facts.round !== e.round)
    return { missing: ['打开本回合商店，等货架上的商品、价格和格位读全。'], choices: [] }
  const missing: string[] = []
  if (!facts.shelfComplete || !facts.visibleOffers) missing.push('需要读全本店各格的商品、售价和售出状态。')
  if (facts.money == null || facts.money !== e.money) missing.push('需要与货架同一画面的资金读数。')
  const rosterMissing = !facts.rosterFresh || field?.round !== e.round || facts.benchFull == null
    || !!field?.units.some(unit => !unit.operator || unit.status === 'pending' || unit.status === 'unknown')
  if (rosterMissing)
    missing.push('需要本回合场上与备战区的干员身份和空位。')
  if (e.level == null || e.level < 1 || e.level > 6 || (e.level < 6 && (e.upgradeCost == null || e.upgradeCost < 0))) missing.push('需要当前调度中心等级和升级费用。')
  if (missing.length || !field) return { missing, choices: [], readField: rosterMissing && missing.length === 1 }

  const choices: Choice[] = []
  const units = field.units
  const boardNames = new Set(units.filter(u => u.zone === 'board').map(u => u.operator))
  const heldNames = new Set(units.map(u => u.operator))
  const firstUnit = units.length === 0
  const canBlock = (op: Operator | null | undefined) => op?.position === '近战' && (op.blockCount ?? 0) > 0
  const openingSecond = facts.confirmedOpeningSecond === true && e.round === 1 && units.length === 1
    && units[0].zone === 'bench'
  const firstOpeningOp = openingSecond ? operators.find(op => op.name === units[0].operator) : null
  const preservesInterest = (cost: number) => e.rule !== 'carry' || e.money < 5 || e.money - cost >= 5
  const available = facts.visibleOffers!.flatMap(offer => {
    const op = operators.find(item => item.name === offer.name)
    return offer.affordable && offer.price >= 0 && offer.price <= e.money && op
      && !op.obtain ? [{ offer, op }] : []
  })
  if (openingSecond && !canBlock(firstOpeningOp) && !available.some(({ op }) =>
    op.name !== firstOpeningOp?.name && canBlock(op)))
    return { missing: ['首轮第二张还缺已确认能阻挡的近战干员；交回游戏原有选牌流程。'], choices: [] }

  // The first shop can fund two different operators. Compare every legal pair
  // before choosing which card to buy first; never count duplicate names twice.
  if (firstUnit && facts.benchFull === false) {
    const pairs = available.flatMap((a, i) => available.slice(i + 1).flatMap(b => {
      const total = a.offer.price + b.offer.price
      if (a.op.name === b.op.name || total > e.money || !preservesInterest(total)) return []
      const shared = covenants.filter(c => !blockedBonds.has(c.id) && c.thresholds.includes(2)
        && [...a.op.core, ...a.op.extra].includes(c.id)
        && [...b.op.core, ...b.op.extra].includes(c.id))
      if (!shared.length) return []
      const breadth = (op: Operator) => new Set([...op.core, ...op.extra]
        .filter(id => !blockedBonds.has(id))).size
      const [first, second] = canBlock(a.op) !== canBlock(b.op) ? canBlock(a.op) ? [a, b] : [b, a]
        : breadth(a.op) > breadth(b.op) ? [a, b]
          : breadth(b.op) > breadth(a.op) ? [b, a]
            : a.offer.shopSlot < b.offer.shopSlot ? [a, b] : [b, a]
      return [{ first, second, shared, total, breadth: breadth(first.op) + breadth(second.op),
        hasBlocker: canBlock(first.op) || canBlock(second.op),
        rolesKnown: [a.op, b.op].every(op => op.position != null && op.blockCount != null) }]
    }))
      .sort((a, b) => Number(b.hasBlocker) - Number(a.hasBlocker)
        || b.shared.length - a.shared.length || b.breadth - a.breadth
        || a.total - b.total || a.first.offer.shopSlot - b.first.offer.shopSlot)
    const pair = pairs[0]
    if (pair) choices.push({ kind: 'buy', priority: pair.hasBlocker || !pair.rolesKnown ? 57 : 53, cost: pair.first.offer.price,
      shopSlot: pair.first.offer.shopSlot,
      title: `先买第 ${pair.first.offer.shopSlot + 1} 格的${pair.first.op.name}`,
      note: `本店还可买第 ${pair.second.offer.shopSlot + 1} 格${pair.second.op.name}；两张共花 ${pair.total}，余 ${e.money - pair.total}。若两人都能上场，可激活${pair.shared.map(c => `「${c.name}」`).join('、')}。${pair.hasBlocker ? `${pair.first.op.name}可在近战位阻挡。` : ''}守线效果尚未估算。` })
  }

  for (const offer of facts.visibleOffers!) {
    if (!offer.affordable || offer.price < 0 || offer.price > e.money) continue
    const op = operators.find(o => o.name === offer.name)
    // Special-source and not-yet-reviewed cards can be displayed without entering purchase advice.
    if (!op || op.obtain) continue
    if (openingSecond && op.name === firstOpeningOp?.name) continue
    const matches = (c: { shopSlot: number; targetId: string; price: number }) =>
      c.shopSlot === offer.shopSlot && c.targetId === op.charId && c.price === offer.price
    const held = units.filter(u => u.operator === op.name)
    const ordinaryThird = facts.thirdCopies.some(c => matches(c) && c.normalCopies === 2)
    if (ordinaryThird && copiesNeededForPromotion(op.name) === 2)
      return { missing: ['星极只需两张即可晋升，当前却读到两张普通星极；请重读场上与备战区。'], choices: [], readField: true }
    const third = ordinaryThird
    const hasSecond = facts.secondCopies?.some(c => matches(c) && c.normalCopies === 1)
    const promotion = third || hasSecond && copiesNeededForPromotion(op.name) === 2
    if ((third || hasSecond) && (held.some(u => u.elite == null) ||
      held.filter(u => u.elite === false).length !== (third ? 2 : 1))) {
      return { missing: ['商店和棋盘的同名持有数不一致，请重读本回合场上与备战区。'], choices: [], readField: true }
    }
    if (facts.benchFull && !promotion) continue
    // A normal copy on the bench also starts a promotion pair. The confirmed
    // second-copy fact and the roster check above already agree on its owner.
    const second = heldNames.has(op.name) && hasSecond
    // Count distinct deployed operators. A bench purchase would still need to be deployed.
    const nearBonds = !heldNames.has(op.name) ? covenants.filter(c =>
      !blockedBonds.has(c.id) && [...op.core, ...op.extra].includes(c.id) &&
      c.thresholds.some(n => n > 1 && n === 1 + operators.filter(o => heldNames.has(o.name) &&
        [...o.core, ...o.extra].includes(c.id)).length)) : []
    const benchBonds = nearBonds.filter(c => countsBenchForCovenant(c.id))
    const boardBonds = nearBonds.filter(c => !countsBenchForCovenant(c.id))
    const reason = openingSecond && !canBlock(firstOpeningOp) && canBlock(op)
      ? '首轮第一张暂存在备战区，第二张先补能在近战位阻挡的干员；本轮敌情尚未估算。'
      : promotion ? `${third ? '已有两张普通同名' : '星极已有一张普通同名，两张即可合成精锐'}，买入可晋升。${e.level === 5 ? `晋升后可从三名免费六阶干员中选一名；领取前别刷新。${e.upgradeCost != null && e.upgradeCost <= e.money ? `若先升六本，花 ${e.upgradeCost}、余 ${e.money - e.upgradeCost}；这里先拿确定的晋升奖励，六本刷出目标卡的概率尚未核实。` : ''}` : ''}${strategyId === 'band_bonus' ? '二重奏：若这是本轮首次晋升，还可多领一次晋升奖励；首次次数未读到。' : ''}${promotionAcquireNote(op)}`
      : firstUnit ? canBlock(op)
        ? '场上和备战区均为空，先买一名能在近战位阻挡的干员；本轮敌情尚未估算。'
        : '场上和备战区均为空，先购入首名可部署干员。'
      : nearBonds.length ? `${benchBonds.length ? `买入整备区即可补足${benchBonds.map(c => `「${c.name}」`).join('、')}的人数门槛。` : ''}${boardBonds.length ? `若能与已持有的成员一同部署，可补足${boardBonds.map(c => `「${c.name}」`).join('、')}的人数门槛。` : ''}`
      : second ? '场上或备战区已有一张普通同名，买入后凑成两张，还差一张晋升。'
      : '当前持有情况没有显示直接晋升或在场同名收益。'
    const discountedKjerag = strategyId === 'band_kjerag' && offer.price === 1
      && [...op.core, ...op.extra].includes('kjerag')
    const priority = openingSecond && !canBlock(firstOpeningOp) && canBlock(op) ? 58
      : promotion ? 60 : firstUnit ? canBlock(op) ? 56 : 55 : nearBonds.length && preservesInterest(offer.price)
      ? nearBonds.length >= 2 ? 50 : 45 : second && preservesInterest(offer.price) ? 35
        : discountedKjerag ? 25 : 5
    choices.push({ kind: 'buy', priority, cost: offer.price, shopSlot: offer.shopSlot,
      title: `买第 ${offer.shopSlot + 1} 格的${op.name}`,
      note: `${reason}${discountedKjerag ? '雪域礼赠：这张谢拉格干员当前标价 1，按货架价格购买。' : ''}花 ${offer.price}，余 ${e.money - offer.price}。` })
  }
  if (e.level! < 6 && e.upgradeCost != null && e.upgradeCost >= 0 && e.upgradeCost <= e.money) {
    choices.push({ kind: 'upgrade', priority: preservesInterest(e.upgradeCost) ? 40 : 15, cost: e.upgradeCost,
      title: `点调度中心升级到 ${e.level! + 1} 级`,
      note: `升级扩大后续商店的等阶范围。花 ${e.upgradeCost}，余 ${e.money - e.upgradeCost}。` })
  }
  // With every operator slot occupied, a reroll cannot produce an immediately
  // buyable operator unless two confirmed normal copies can make a third.
  // Leave affordable upgrades and current third-copy purchases ahead of this.
  if (facts.benchFull && confirmedNoPromotionPair(field, e.round)) {
    choices.push({ kind: 'hold', priority: 12, cost: 0,
      title: '整备区已满，先安排空位',
      note: '当前持有名单没有两张普通同名卡可等第三张；刷新也不能直接买入新的普通干员。先看场上与整备区，决定换位或出售，再按新局面选择。' })
  }
  const refresh = facts.freeRefresh ? 0 : facts.refreshCost
  if (refresh != null && refresh >= 0 && refresh <= e.money) {
    const effect = strategyRefresh(strategyId, facts,
      units.some(unit => unit.zone === 'board' && !unit.operator) ? null
        : new Set([...boardNames].filter((name): name is string => name != null)), operators)
    choices.push({ kind: 'refresh', priority: refresh === 0 && !facts.benchFull ? 30 : 10, cost: refresh,
      title: refresh === 0 ? '点商店的免费刷新' : '点商店刷新',
      note: `换掉当前商品，花 ${refresh}，${effect.note}余 ${e.money - refresh + effect.refund}。${miracleTier === e.level ? `PRTS：奇迹已读到 100 层，至少有一名 ${miracleTier} 阶干员；不保证是目标卡。` : ''}${refresh === 0 ? '免费刷新次数可留到后续回合。' : ''}其余新商品未知。` })
  } else if (!facts.freeRefresh && refresh == null) {
    missing.push('刷新费用未读到，本次未比较付费刷新。')
  }
  if (e.rule === 'carry') {
    choices.push({ kind: 'hold', priority: 20, cost: 0, title: '本轮先留钱',
      note: `剩余 ${e.money} 资金带到下回合。${e.money >= 5 ? '保住利滚利的额外 1 资金。' : ''}` })
  } else {
    // PRTS: ordinary unspent funds are cleared when preparation ends. Keeping
    // an unwanted shelf is a valid last resort, but it does not save money.
    choices.push({ kind: 'hold', priority: 1, cost: 0, title: '本轮先不买',
      note: `本轮剩余 ${e.money} 资金会在休整结束时清零；当前没有更合适的已知操作。可留住冻结的商品。` })
  }
  choices.sort((a,b) => b.priority - a.priority || a.cost - b.cost || (a.shopSlot ?? 0) - (b.shopSlot ?? 0))
  if (missing.length && choices[0]) choices[0].note += ` ${missing.join(' ')}`
  const move = pressureMove(e.round, facts, placement)
  if (choices[0]?.kind === 'hold' && move)
    choices.unshift({kind: 'move', priority: 21, cost: 0, ...move})
  return { missing, choices }
}
