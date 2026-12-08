#!/usr/bin/env python3
"""Replay refresh callbacks across rounds without touching a game account."""

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]

with tempfile.TemporaryDirectory(prefix="badge-refresh-ledger-") as raw:
    root = pathlib.Path(raw)
    events = root / "events.jsonl"
    actions = [
        (1, 1, "external", "executed"),
        (1, 1, "native", "unconfirmed"),
        (1, 1, "native", "executed"),
        (1, 2, "native", "executed"),
        (2, 1, "external", "failed"),
    ]
    rows = [{"what": "StrongholdRefreshAction", "details": {
        "schemaVersion": 1, "attempt": attempt, "round": round_no, "stage": "maxed",
        "source": source, "result": status, "cost": 1,
        "beforeMoney": 9, "afterMoney": 8,
        "beforeShelf": "old", "afterShelf": "new", "shelfChanged": True,
    }} for attempt, round_no, source, status in actions]
    rows.append({"what": "StrongholdRefreshAction", "details": {
        "schemaVersion": 1, "attempt": 2, "round": 1, "result": "unknown"}})
    events.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    subprocess.run(["dotnet", "build", str(ROOT / "src/StrongholdAssistant.BadgeNight"),
                    "-p:UseAppHost=false", "-v:q"], check=True, cwd=ROOT)
    badge = ROOT / "src/StrongholdAssistant.BadgeNight/bin/Debug/net8.0-windows/BadgeNight.dll"
    output = root / "report"
    subprocess.run(["dotnet", str(badge), "--replay-observation-events", str(events),
                    str(root / "maa-user"), str(output), str(ROOT / "data"), str(root / "unused-recognizer")],
                   check=True, cwd=ROOT)
    recorded = [json.loads(line) for line in (output / "refresh-actions.jsonl").read_text().splitlines()]
    assert [row["status"] for row in recorded] == [
        "executed", "unconfirmed", "executed", "executed", "failed", "invalid_event"], recorded
    assert [row["confirmedRoundRefreshes"] for row in recorded] == [1, None, None, 1, None, None], recorded
    assert not (output / "shop-decisions.jsonl").read_text().strip()
    print("refresh events keep exact counts per attempt and round; uncertain clicks stop exact-count claims")
