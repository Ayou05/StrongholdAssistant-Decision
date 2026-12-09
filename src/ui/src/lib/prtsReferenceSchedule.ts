import type { PrtsReferenceDocument } from './api/types'

export function prtsReferenceCheckDue(
  checked: boolean, lastCheckedAt: number,
  status: PrtsReferenceDocument['updateCheck'], now: number, force = false,
): boolean {
  if (force || !checked) return true
  const retryAfter = status === 'unavailable' || status === 'invalid' || status === 'held'
    ? 10 * 60_000 : 2 * 60 * 60_000
  return now < lastCheckedAt || now - lastCheckedAt >= retryAfter
}
