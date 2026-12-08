import type { ShopAdvice } from './api/types'
import type { ManualShopStep } from './manualShopPolicy'

/** Pick the first instruction shown to the player after both paths saw one shelf. */
export function shopPrimaryGuidance(
  manual: ManualShopStep | null,
  model: ShopAdvice['action'],
  ledger: ShopAdvice['tradeoff'],
  upgradeCost: number | null,
): 'manual' | 'model' | null {
  if (!model) return manual ? 'manual' : null
  if (!manual) return 'model'
  if (manual.reason === 'promotion_search' && model.kind === 'upgrade') return 'manual'
  if (manual.kind === 'upgrade') {
    // A buy that still leaves the next upgrade affordable can safely lead.
    if (model.kind === 'buy' && upgradeCost != null && ledger?.moneyAfter != null
      && ledger.moneyAfter >= upgradeCost) return 'model'
    return 'manual'
  }
  if (manual.kind === 'hold' && manual.reason === 'bench')
    return model.kind === 'buy' ? 'manual' : 'model'
  if (manual.kind === 'hold' && manual.reason === 'capacity')
    return model.kind === 'upgrade' ? 'model' : 'manual'
  if (manual.kind === 'hold' && manual.reason === 'carry') {
    // A different purchase or free refresh can still preserve next-round funds.
    if (ledger?.moneyAfter != null && ledger.moneyAfter >= 5)
      return 'model'
    return 'manual'
  }
  return 'model'
}
