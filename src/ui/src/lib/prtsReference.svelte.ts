import { api } from './api'
import type { PrtsReferenceDocument } from './api/types'

class PrtsReferenceState {
  data = $state<PrtsReferenceDocument | null>(null)
  checking = $state(false)
  updateCheck = $state<PrtsReferenceDocument['updateCheck']>(null)
  private loaded = false
  private pending: Promise<void> | null = null
  private checked = false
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
    if (this.checked && !force) return Promise.resolve(this.updateCheck)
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
        this.checking = false
        this.pendingCheck = null
      }
      return this.updateCheck
    })()
  }
}

export const prtsReference = new PrtsReferenceState()
