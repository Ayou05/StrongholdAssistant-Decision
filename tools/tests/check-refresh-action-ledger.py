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

    extra = json.loads((ROOT / "data/codex_extra.json").read_text())["operators"]
    names = [row["name"] for row in json.loads((ROOT / "data/operators.json").read_text())["operators"]
             if "charId" in extra.get(row["name"], {})][:5]
    assert len(names) == 5

    def bond_shop(request_id):
        return {"schemaVersion": 2, "shopMode": "speedy", "completeShelf": True,
                "attempt": 1, "round": 5, "stage": "maxed", "decisionRequestId": request_id,
                "strategy": "团伙行动", "money": 9, "level": 6, "maxed": True,
                "upgradeCost": None, "refreshCost": 1,
                "observedCards": [{"shopSlot": 0, "cost": 1, "equipment": "测试装备",
                                   "status": "namedEquipment"}] +
                                 [{"shopSlot": slot, "cost": 2, "operator": name,
                                   "status": "namedOperator"} for slot, name in enumerate(names, 1)],
                "board": {"identitiesComplete": True, "field": [], "bench": [], "purchases": []}}

    def action(result):
        return {"what": "StrongholdRefreshAction", "details": {
            "schemaVersion": 1, "attempt": 1, "round": 5, "stage": "maxed",
            "source": "native", "result": result, "cost": 1,
            "beforeMoney": 9, "afterMoney": 8,
            "beforeShelf": "old", "afterShelf": "new", "shelfChanged": result == "executed"}}

    sequence = [action("executed") for _ in range(3)]
    sequence.append({"what": "StrongholdShopObservation", "details": bond_shop(41)})
    sequence.append(action("unconfirmed"))
    sequence.append({"what": "StrongholdShopObservation", "details": bond_shop(42)})
    bond_events = root / "bond-events.jsonl"
    bond_events.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in sequence) + "\n",
                           encoding="utf-8")
    bond_output = root / "bond-report"
    subprocess.run(["dotnet", str(badge), "--replay-observation-events", str(bond_events),
                    str(root / "maa-user"), str(bond_output), str(ROOT / "data"), str(root / "unused-recognizer")],
                   check=True, cwd=ROOT)
    decisions = [json.loads(line) for line in (bond_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [row["confirmedRoundRefreshes"] for row in decisions] == [3, None], decisions
    assert [row["status"] for row in decisions] == ["fallback", "fallback"], decisions
    first_refresh = next(choice for choice in decisions[0]["decision"]["choices"] if choice["kind"] == "refresh")
    second_refresh = next(choice for choice in decisions[1]["decision"]["choices"] if choice["kind"] == "refresh")
    assert "团伙行动：这是本轮第 4 次主动刷新" in first_refresh["note"], first_refresh
    assert "第 4 次主动刷新" not in second_refresh["note"], second_refresh
    for request_id in (41, 42):
        response = json.loads((root / "maa-user/debug/stronghold/decisions" / f"{request_id}.json").read_text())
        assert response["kind"] == "none", response
    print("bond strategy: third confirmed refresh reaches a diagnostic fourth-refresh note; uncertainty removes it; automatic action remains off")
