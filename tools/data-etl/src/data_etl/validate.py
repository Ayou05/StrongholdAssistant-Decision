from __future__ import annotations

import re
from typing import Any

from .normalize import content_sha256


ENTITY_TYPES = ("operators", "covenants", "strategies", "equipment", "enemies", "maps", "waves")


def validate_release(release: dict[str, Any], manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if release.get("schemaVersion") != 1:
        errors.append("release.schemaVersion must be 1")
    if manifest.get("schemaVersion") != 1:
        errors.append("manifest.schemaVersion must be 1")
    if release.get("releaseId") != manifest.get("releaseId"):
        errors.append("release and manifest releaseId differ")
    if manifest.get("contentSha256") != content_sha256(release):
        errors.append("manifest contentSha256 does not match release")

    entities = release.get("entities", {})
    ids_by_type: dict[str, set[str]] = {}
    for entity_type in ENTITY_TYPES:
        rows = entities.get(entity_type, [])
        ids = [str(row.get("id", "")) for row in rows]
        if any(not entity_id for entity_id in ids):
            errors.append(f"{entity_type} contains an empty id")
        if len(ids) != len(set(ids)):
            errors.append(f"{entity_type} contains duplicate ids")
        ids_by_type[entity_type] = set(ids)
        if manifest.get("counts", {}).get(entity_type) != len(rows):
            errors.append(f"manifest count mismatch for {entity_type}")

    covenant_ids = ids_by_type["covenants"]
    operator_ids = ids_by_type["operators"]
    for operator in entities.get("operators", []):
        if operator.get("tierNum", 0) < 1 or operator.get("tierNum", 0) > 6:
            errors.append(f"operator {operator.get('id')} has invalid tierNum")
        unknown = set(operator.get("covenantIds", [])) - covenant_ids
        if unknown:
            errors.append(f"operator {operator.get('id')} references unknown covenants: {sorted(unknown)}")

    for covenant in entities.get("covenants", []):
        if covenant.get("activation", 0) <= 0:
            errors.append(f"covenant {covenant.get('id')} has invalid activation")
        unknown = set(covenant.get("memberIds", [])) - operator_ids
        if unknown:
            errors.append(f"covenant {covenant.get('id')} references unknown operators: {sorted(unknown)}")

    for strategy in entities.get("strategies", []):
        target = strategy.get("targetCovenantId")
        if target and target not in covenant_ids:
            errors.append(f"strategy {strategy.get('id')} references unknown covenant {target}")
        if not strategy.get("effects"):
            errors.append(f"strategy {strategy.get('id')} has no structured effects")
        if strategy.get("modelStatus") == "unknown":
            errors.append(f"strategy {strategy.get('id')} is unknown")

    for wave in entities.get("waves", []):
        if wave.get("mapId") not in ids_by_type["maps"]:
            errors.append(f"wave {wave.get('id')} references unknown map {wave.get('mapId')}")
        unknown = {enemy.get("enemyId") for enemy in wave.get("enemies", [])} - ids_by_type["enemies"]
        if unknown:
            errors.append(f"wave {wave.get('id')} references unknown enemies: {sorted(unknown)}")

    for source in manifest.get("sourceRefs", []):
        if not re.fullmatch(r"[a-f0-9]{64}", str(source.get("sha256", ""))):
            errors.append(f"source {source.get('title')} has invalid sha256")
        if not str(source.get("url", "")).startswith("https://"):
            errors.append(f"source {source.get('title')} is not an HTTPS URL")

    return errors
