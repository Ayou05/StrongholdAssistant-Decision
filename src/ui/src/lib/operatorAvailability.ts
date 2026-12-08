import type { Operator } from './api/types'

export const PRTS_DISPLAY_ONLY = 'PRTS 图鉴已收录，游戏识别待验证'

export const isPrtsDisplayOnly = (operator: Pick<Operator, 'obtain'>) =>
  operator.obtain === PRTS_DISPLAY_ONLY
