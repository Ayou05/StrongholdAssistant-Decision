import type { CovenantBarItem, Economy, Operator } from './api/types'

/** PRTS 帮助v2 rev.458384 explicitly names these as counting reserve-area members. */
export function countsBenchForCovenant(id: string): boolean {
  return id === 'visi' || id === 'mira' || id === 'invest'
}

/** PRTS covenant report rev.457327 + help-v2 rev.458438: at stage two after 100 layers,
 * a refresh replaces the rightmost slot with a current-level operator. This is a display
 * hint only; unknown future stock is not scored as a guaranteed target operator. */
export function miracleRefreshTier(bar: readonly CovenantBarItem[] | null | undefined,
  economy: Economy | null | undefined): number | null {
  if (economy?.round == null || economy.level == null || economy.level < 1 || economy.level > 6) return null
  return bar?.some(item => item.id === 'mira' && item.level != null && item.level >= 2
    && item.layers != null && item.layers >= 100 && item.round === economy.round) ? economy.level : null
}

/** PRTS help: the third initial copy is consumed; only the promoted unit's acquire trait fires. */
export function promotionAcquireNote(operator: Pick<Operator, 'normal' | 'elite'> | null | undefined): string {
  if (!operator) return ''
  const hasAcquire = (traits: readonly { text: string }[] | undefined) =>
    traits?.some(trait => trait.text.includes('获得时')) ?? false
  const initial = hasAcquire(operator.normal)
  const elite = hasAcquire(operator.elite)
  if (!initial && !elite) return ''
  return `晋升时${initial ? '第三张初始干员的「获得时」不触发' : ''}${initial && elite ? '，' : ''}${elite ? '精锐的「获得时」会触发' : ''}。`
}
