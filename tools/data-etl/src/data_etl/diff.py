from __future__ import annotations

from typing import Any


ENTITY_TYPES = ("operators", "covenants", "strategies", "equipment", "enemies")


def build_diff(
    previous: dict[str, Any] | None,
    candidate: dict[str, Any],
    generated_at: str,
) -> dict[str, Any]:
    previous_entities = previous.get("entities", {}) if previous else {}
    candidate_entities = candidate.get("entities", {})
    added: dict[str, list[str]] = {}
    removed: dict[str, list[str]] = {}
    changed: list[dict[str, Any]] = []

    for entity_type in ENTITY_TYPES:
        before = {row["id"]: row for row in previous_entities.get(entity_type, [])}
        after = {row["id"]: row for row in candidate_entities.get(entity_type, [])}
        added[entity_type] = sorted(set(after) - set(before))
        removed[entity_type] = sorted(set(before) - set(after))
        for entity_id in sorted(set(before) & set(after)):
            before_row = before[entity_id]
            after_row = after[entity_id]
            fields = sorted(
                key
                for key in set(before_row) | set(after_row)
                if before_row.get(key) != after_row.get(key)
            )
            if fields:
                changed.append({"entityType": entity_type, "id": entity_id, "fields": fields})

    notes = [
        "Diff compares stable IDs and top-level fields; provenance-only changes are retained.",
        "Torappu-only entities are not added unless PRTS confirms them.",
    ]
    return {
        "schemaVersion": 1,
        "fromReleaseId": previous.get("releaseId") if previous else None,
        "toReleaseId": candidate["releaseId"],
        "generatedAt": generated_at,
        "added": added,
        "removed": removed,
        "changed": changed,
        "notes": notes,
    }
