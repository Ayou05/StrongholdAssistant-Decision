#!/usr/bin/env python3
"""Count distinct, fully read speedy-mode shop shelves from one BadgeNight run.

This is observed sample coverage, not a draw probability: MAA chooses when to
refresh, and identical shelves cannot yet be distinguished from repeated reads.
"""

import argparse
import json
from collections import Counter
from pathlib import Path


def json_lines(path: Path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            yield row


def shop_details(row: dict) -> dict | None:
    envelope = row if row.get("what") == "StrongholdShopObservation" else row.get("details")
    if not isinstance(envelope, dict) or envelope.get("what") != "StrongholdShopObservation":
        return None
    details = envelope.get("details")
    return details if isinstance(details, dict) else None


def collect(run: Path, target: str | None = None) -> dict:
    summary_path = run / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8-sig")) if summary_path.is_file() else {}
    confirmed_attempts = set(summary.get("observedQuickAttempts") or [])
    counts = Counter()
    seen = set()
    levels = {}
    for row in json_lines(run / "events.jsonl"):
        details = shop_details(row)
        if details is None:
            continue
        counts["observations"] += 1
        attempt, level, round_no = details.get("attempt"), details.get("level"), details.get("round")
        if attempt not in confirmed_attempts:
            counts["mode_unverified"] += 1
            continue
        if details.get("schemaVersion") != 2 or details.get("shopMode") != "speedy" or level not in (1, 3, 4, 5, 6):
            counts["unsupported"] += 1
            continue
        if details.get("completeShelf") is not True or details.get("cardSource") != "frame":
            counts["incomplete_or_reused"] += 1
            continue
        cards = details.get("observedCards")
        expected = 4 if level == 1 else 6 if level == 6 else 5
        if not isinstance(cards, list) or len(cards) != expected or any(
            not isinstance(card, dict) or card.get("shopSlot") != slot or
            card.get("status") != ("namedEquipment" if slot == 0 else "namedOperator") or
            not isinstance(card.get("equipment" if slot == 0 else "operator"), str) or
            not isinstance(card.get("cost"), int)
            for slot, card in enumerate(cards)
        ):
            counts["incomplete_or_reused"] += 1
            continue
        # MAA may revisit the same rack before buying. A true reroll to the exact
        # same rack is indistinguishable here and would also be merged.
        signature = (attempt, round_no, level, tuple(
            (card.get("equipment") if index == 0 else card.get("operator"), card["cost"])
            for index, card in enumerate(cards)))
        if signature in seen:
            counts["duplicate_read"] += 1
            continue
        seen.add(signature)
        row_counts = levels.setdefault(level, {"shelves": 0, "targetShelves": 0, "targetCards": 0})
        row_counts["shelves"] += 1
        hits = sum(card.get("operator") == target for card in cards[1:]) if target else 0
        row_counts["targetShelves"] += int(hits > 0)
        row_counts["targetCards"] += hits
    return {"run": run.name, "target": target, "confirmedQuickAttempts": sorted(confirmed_attempts),
            "counts": dict(counts), "levels": levels,
            "limits": ["仅列实际读全且模式已从战斗画面读回的极速模拟货架",
                       "相同牌面在同局同回合按一次计，真实重复刷新可能被合并",
                       "MAA 的刷新和升本选择会改变样本；这里不是目标卡出率或未来命中概率"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--target", help="要数的干员名字，例如某张想凑第三张的牌")
    args = parser.parse_args()
    print(json.dumps(collect(args.run_dir.resolve(), args.target), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
