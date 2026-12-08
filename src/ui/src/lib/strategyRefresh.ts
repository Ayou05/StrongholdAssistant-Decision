import type { Operator, ShopAdvice } from './api/types'

type Facts = NonNullable<ShopAdvice['facts']>

/** Verified current-round effects of an active shop refresh. Unknown triggers stay out of the cash ledger. */
export function strategyRefresh(strategyId: string | null, facts: Facts,
  deployedNames: ReadonlySet<string> | null, operators: readonly Pick<Operator, 'name' | 'core' | 'extra'>[]) {
  const deployed = deployedNames === null ? null : [...deployedNames].map(name => operators.find(item => item.name === name))
  const siracusaCount = deployed === null || deployed.some(item => !item) ? null
    : deployed.filter(item => item && [...item.core, ...item.extra].includes('siracusa')).length
  const refund = strategyId === 'band_siracusa' && facts.confirmedRoundRefreshes === 0
    && siracusaCount !== null && siracusaCount < 6 ? 1 : 0
  const note = strategyId === 'band_siracusa' ? refund
    ? '量体裁衣：本轮首次主动刷新返还 1 资金。'
    : (facts.observedRoundRefreshes ?? 0) > 0 ? ''
    : facts.confirmedRoundRefreshes == null || siracusaCount == null
      ? '量体裁衣：首次刷新次数或场上人数未核实，返还未计入余额。' : ''
    : strategyId === 'band_bond' && facts.confirmedRoundRefreshes === 3
      ? '团伙行动：这是本轮第 4 次主动刷新，随后获得一名不高于当前本数的叙拉古干员；具体是谁未知。' : ''
  return { refund, note }
}
