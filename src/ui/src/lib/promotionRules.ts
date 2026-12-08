/** Reviewed PRTS operator exception; ordinary operators still need three copies. */
export function copiesNeededForPromotion(name: string): number {
  return name === '星极' ? 2 : 3
}
