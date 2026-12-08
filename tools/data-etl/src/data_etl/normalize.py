from __future__ import annotations

import hashlib
import json
from typing import Any

from .prts import parse_review, provenance
from .review import PARSER_VERSION, ReviewBundle


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def content_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _partial_economy(bundle: ReviewBundle) -> dict[str, Any]:
    source = bundle.source_ref("help-v2")
    return {
        "income": [],
        "upgradePrices": [],
        "refreshPrice": 1,
        "buyPrices": {},
        "sellPrices": {},
        "shopSlots": {},
        "poolCopies": {},
        "leftoverFundsLost": True,
        "verificationStatus": "pending",
        "notes": [
            "帮助 v2 确认默认刷新消耗 1、默认卖出返还 1、回合末资金清零。",
            "规程版完整收入、升本价、逐阶买卖价和池份数尚未核实，不进入正式推演。",
        ],
        "provenance": {"refreshPrice": provenance(source, "默认每次消耗1资金", "pending")},
    }


def _partial_probability(bundle: ReviewBundle) -> dict[str, Any]:
    source = bundle.source_ref("help-v2")
    return {
        "shopOdds": {},
        "poolCopies": {},
        "coopPoolMultiplier": 1,
        "verificationStatus": "pending",
        "notes": ["共享池份数、各本等阶出现规则和联机池倍率尚未回 PRTS 逐项核实。"],
        "provenance": {"poolCopies": provenance(source, "待核实", "pending")},
    }


def _crosswalk_records(crosswalk: dict[str, Any]) -> dict[str, Any]:
    records: dict[str, Any] = {}
    for kind in ("operators", "covenants", "strategies"):
        for entry in crosswalk.get(kind, {}).values():
            records[entry["stableId"]] = {
                "stableId": entry["stableId"],
                "sourceId": entry.get("sourceId"),
                "name": entry["name"],
                "aliases": entry.get("aliases", [entry["name"]]),
            }
    return records


def source_disagreements(entities: dict[str, list[dict[str, Any]]], extracts: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Compare the two PRTS pages that independently list operator covenant membership."""
    operators = entities["operators"]
    covenants = entities["covenants"]
    covenant_names = {c["id"]: c["name"] for c in covenants}
    from_covenants: dict[str, set[str]] = {op["id"]: set() for op in operators}
    for covenant in covenants:
        for member_id in covenant["memberIds"]:
            if member_id in from_covenants:
                from_covenants[member_id].add(covenant["id"])
    mismatched = []
    for op in operators:
        operator_page = set(op["covenantIds"])
        covenant_page = from_covenants[op["id"]]
        if operator_page != covenant_page:
            mismatched.append({
                "name": op["name"],
                "operatorPageOnly": sorted(covenant_names.get(id, id) for id in operator_page - covenant_page),
                "covenantPageOnly": sorted(covenant_names.get(id, id) for id in covenant_page - operator_page),
            })
    known_names = {op["name"] for op in extracts.get("operators", [])}
    unlisted = sorted({
        (str(covenant["name"]), str(member["name"]))
        for covenant in extracts.get("covenants", [])
        for member in covenant.get("members", [])
        if str(member["name"]) not in known_names
    })
    return {
        "operators": mismatched,
        "unlistedMembers": [{"covenant": covenant, "name": name} for covenant, name in unlisted],
    }


def build_candidate(
    bundle: ReviewBundle,
    crosswalk: dict[str, Any],
    previous_release_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    entities, source_refs = parse_review(bundle, crosswalk)
    disagreements = source_disagreements(entities, bundle.extracts)
    pending_updates = _pending_updates(bundle)
    prts_meta = bundle.comparison.get("prts", {})
    torappu_meta = bundle.comparison.get("torappu", {})
    source_revision = prts_meta.get("sourceRevision")
    update_revision = prts_meta.get("updateLogRevision")
    game_data_version = str(torappu_meta.get("dataVersion") or "unknown")
    # One review snapshot is immutable. fetchedAt is embedded in provenance, so a
    # second fetch of unchanged pages still needs a distinct package identity.
    snapshot_id = content_sha256({
        "generatedAt": bundle.generated_at,
        "pages": [(page["id"], page.get("revisionId"), page["htmlSha256"])
                  for page in bundle.manifest["pages"]],
        "parsedEntitiesSha256": content_sha256(entities),
    })[:12]
    release_id = f"prts-r{source_revision or 'na'}-r{update_revision or 'na'}-t{game_data_version}-s{snapshot_id}"

    blockers = [
        "pending-update" if pending_updates else None,
        "source-disagreement" if disagreements["operators"] or disagreements["unlistedMembers"] else None,
        "economy-unverified",
        "probability-unverified",
        "waves-missing" if entities["maps"] else "maps-waves-missing",
    ]
    blockers = [item for item in blockers if item]
    warnings = [
        "avatars-pending-verification",
        f"strategies-typed-deferred:{sum(1 for item in entities['strategies'] if item['modelStatus'] == 'typed-deferred')}",
        "torappu-latest-is-not-semantic-authority",
    ]

    release: dict[str, Any] = {
        "schemaVersion": 1,
        "releaseId": release_id,
        "entities": entities,
        "tables": {
            "economy": _partial_economy(bundle),
            "probability": _partial_probability(bundle),
        },
        "specialRules": [],
        "crosswalk": _crosswalk_records(crosswalk),
    }
    manifest: dict[str, Any] = {
        "schemaVersion": 1,
        "releaseId": release_id,
        "status": "candidate",
        "gameDataVersion": game_data_version,
        "seasonId": str(torappu_meta.get("seasonId") or "unknown"),
        "createdAt": bundle.generated_at,
        "previousReleaseId": previous_release_id,
        "sourceRefs": source_refs,
        "parserVersion": PARSER_VERSION,
        "contentSha256": content_sha256(release),
        "counts": {
            "operators": len(entities["operators"]),
            "covenants": len(entities["covenants"]),
            "strategies": len(entities["strategies"]),
            "equipment": len(entities["equipment"]),
            "enemies": len(entities["enemies"]),
            "maps": len(entities["maps"]),
            "waves": len(entities["waves"]),
        },
        "activatable": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "pendingUpdates": pending_updates,
        "sourceDisagreements": disagreements,
    }
    return release, manifest


def _pending_updates(bundle: ReviewBundle) -> list[dict[str, Any]]:
    from .prts import parse_pending_updates

    return parse_pending_updates(bundle)
