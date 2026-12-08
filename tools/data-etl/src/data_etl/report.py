from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .client import SourceDocument, SourceError


GAMEDATA_URL = "https://torappu.prts.wiki/gamedata/latest/excel/gamedata_const.json"
ACTIVITY_URL = "https://torappu.prts.wiki/gamedata/latest/excel/activity_table.json"
EXPECTED_OPTIONAL_TABLES = (
    "bandDataDict",
    "garrisonDataDict",
    "charChessDataDict",
    "stageDatasDict",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _natural_key(value: str) -> tuple[tuple[int, str | int], ...]:
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", value))


def latest_season_id(season_ids: list[str]) -> str:
    if not season_ids:
        raise SourceError("activity.AUTOCHESS.act3autochess contains no seasons")
    return sorted(season_ids, key=_natural_key)[-1]


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SourceError(f"{label} must be an object")
    return value


def _count(value: Any) -> int:
    if isinstance(value, (dict, list)):
        return len(value)
    return 0


def _find_auto_chess_data(activity: dict[str, Any]) -> dict[str, Any]:
    direct = activity.get("autoChessData")
    if isinstance(direct, dict):
        return direct
    basic_info = activity.get("basicInfo")
    if isinstance(basic_info, dict):
        candidates = basic_info.get("act3autochess")
        if isinstance(candidates, dict):
            for value in candidates.values():
                if isinstance(value, dict) and isinstance(value.get("autoChessData"), dict):
                    return value["autoChessData"]
    raise SourceError("autoChessData was not found in activity_table.json")


def build_report(
    gamedata_doc: SourceDocument,
    activity_doc: SourceDocument,
    fetched_at: str,
    season_id: str | None = None,
) -> dict[str, Any]:
    try:
        datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SourceError(f"invalid fetched_at: {fetched_at}") from exc

    gamedata = _mapping(gamedata_doc.json(), "gamedata_const.json")
    activity = _mapping(activity_doc.json(), "activity_table.json")
    data_version = gamedata.get("dataVersion")
    if not isinstance(data_version, str) or not data_version:
        raise SourceError("gamedata_const.json is missing dataVersion")

    seasons = _mapping(
        _mapping(_mapping(activity.get("activity"), "activity").get("AUTOCHESS"), "activity.AUTOCHESS").get(
            "act3autochess"
        ),
        "activity.AUTOCHESS.act3autochess",
    )
    selected_season = season_id or latest_season_id(list(seasons))
    if selected_season not in seasons:
        raise SourceError(f"season {selected_season} was not found")

    auto_chess = _find_auto_chess_data(activity)
    version_info = _mapping(auto_chess.get("versionInfoDict"), "autoChessData.versionInfoDict")
    selected_version = version_info.get(selected_season)
    if not isinstance(selected_version, dict):
        raise SourceError(f"autoChessData.versionInfoDict is missing {selected_season}")

    count_tables = (
        "modeDataDict",
        "bondInfoDict",
        "bandDataDict",
        "cultivateEffectList",
        "effectTypeDataDict",
        "skillTriggerDataList",
        "turnInfoDataDict",
        "skillRangeDict",
        "enemyTypeDatas",
    )
    counts = {name: _count(auto_chess.get(name)) for name in count_tables}
    counts["modeDataDict"] = _count(seasons[selected_season].get("modeDataDict"))

    return {
        "schemaVersion": 1,
        "fetchedAt": fetched_at,
        "dataVersion": data_version,
        "season": {
            "selectedId": selected_season,
            "availableIds": sorted(seasons, key=_natural_key),
            "versionInfo": selected_version,
        },
        "sources": [
            {"url": doc.url, "sha256": doc.sha256, "bytes": len(doc.content)}
            for doc in (gamedata_doc, activity_doc)
        ],
        "entityCounts": counts,
        "availableAutoChessTables": sorted(auto_chess),
        "unavailableExpectedTables": [name for name in EXPECTED_OPTIONAL_TABLES if name not in auto_chess],
        "notes": [
            "Counts reflect raw Torappu entities, not PRTS semantic verification.",
            "Missing optional tables are reported explicitly and are not synthesized.",
        ],
    }


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
