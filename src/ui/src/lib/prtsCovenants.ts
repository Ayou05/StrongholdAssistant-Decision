/** PRTS uses game-data IDs (arcaneShip); the sidebar catalog uses short IDs (arcane). */
export function prtsCovenantId(sourceId: string, knownIds: ReadonlySet<string>): string | null {
  if (knownIds.has(sourceId)) return sourceId
  const shortId = sourceId.endsWith('Ship') ? sourceId.slice(0, -4) : sourceId
  return knownIds.has(shortId) ? shortId : null
}

export function prtsCovenantIds(sourceIds: readonly string[], knownIds: ReadonlySet<string>): string[] {
  return [...new Set(sourceIds.map((id) => prtsCovenantId(id, knownIds)).filter((id): id is string => id !== null))]
}
