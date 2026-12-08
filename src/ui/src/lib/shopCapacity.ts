import type { FieldState } from './api/types'
import { copiesNeededForPromotion } from './promotionRules.ts'

/** A complete current roster can prove that a full bench has no immediate merge path. */
export function confirmedNoPromotionPair(field: FieldState | null, round: number): boolean {
  if (!field || field.round !== round || field.units.length === 0 || field.units.some(unit =>
    !unit.operator || unit.elite == null || unit.status === 'pending' || unit.status === 'unknown')) return false
  const copies = new Map<string, number>()
  for (const unit of field.units) {
    if (unit.elite === false)
      copies.set(unit.operator!, (copies.get(unit.operator!) ?? 0) + 1)
  }
  return ![...copies].some(([name, count]) => count >= copiesNeededForPromotion(name) - 1)
}
