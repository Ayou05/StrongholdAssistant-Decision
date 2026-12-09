import { api } from './api'
import type { PrtsReferenceDocument } from './api/types'
import { prtsReferenceCheckDue } from './prtsReferenceSchedule'

class PrtsReferenceState {
  data = $state<PrtsReferenceDocument | null>(null)
  checking = $state(false)
  updateCheck = $state<PrtsReferenceDocument['updateCheck']>(null)
  private loaded = false
  private pending: Promise<void> | null = null
  private checked = false
  private lastCheckedAt = 0
  private pendingCheck: Promise<PrtsReferenceDocument['updateCheck']> | null = null

  set(data: PrtsReferenceDocument | null) {
    if (data) {
      this.data = data
      this.loaded = true
    }
  }

  load() {
    if (this.loaded) return Promise.resolve()
    return this.pending ??= api.prtsOperatorReference(false)
      .then((data) => this.set(data))
      .catch(() => { if (!this.loaded) this.data = null })
      .finally(() => { this.pending = null })
  }

  check(force = false) {
    if (this.pendingCheck) return this.pendingCheck
    if (!prtsReferenceCheckDue(this.checked, this.lastCheckedAt, this.updateCheck, Date.now(), force))
      return Promise.resolve(this.updateCheck)
    return this.pendingCheck ??= (async () => {
      this.checking = true
      try {
        await this.load()
        const fresh = await api.prtsOperatorReference(true)
        this.set(fresh)
        this.updateCheck = fresh?.updateCheck ?? 'unavailable'
      } catch {
        this.updateCheck = 'unavailable'
      } finally {
        this.checked = true
        this.lastCheckedAt = Date.now()
        this.checking = false
        this.pendingCheck = null
      }
      return this.updateCheck
    })()
  }
}

export const prtsReference = new PrtsReferenceState()
