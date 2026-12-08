import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "analyze_shop_shelves", ROOT / "scripts/overnight/analyze-shop-shelves.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def shop(attempt=1, level=5, round_no=4, names=None, **changes):
    names = names or ["甲", "乙", "目标", "丙"]
    cards = [{"shopSlot": 0, "status": "namedEquipment", "equipment": "装备", "cost": 1}]
    cards.extend({"shopSlot": index, "status": "namedOperator", "operator": name, "cost": 3}
                 for index, name in enumerate(names, 1))
    result = {"schemaVersion": 2, "shopMode": "speedy", "completeShelf": True,
              "cardSource": "frame", "attempt": attempt, "round": round_no,
              "level": level, "observedCards": cards}
    result.update(changes)
    return result


class ShopShelfSampleTests(unittest.TestCase):
    def run_with(self, events, summary):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
            (run / "events.jsonl").write_text("\n".join(json.dumps(row, ensure_ascii=False)
                                                         for row in events), encoding="utf-8")
            return MODULE.collect(run, "目标")

    def test_counts_distinct_complete_shelves_and_target_cards(self):
        five = shop()
        six = shop(level=6, names=["甲", "目标", "目标", "丁", "戊"])
        events = [
            {"at": "now", "id": 1, "details": {"what": "StrongholdShopObservation", "details": five}},
            {"what": "StrongholdShopObservation", "details": {**five, "stage": "beforeUpgrade"}},
            {"what": "StrongholdShopObservation", "details": shop(names=["甲", "乙", "目标", "丁"])},
            {"what": "StrongholdShopObservation", "details": six},
        ]
        result = self.run_with(events, {"observedQuickAttempts": [1]})
        self.assertEqual(result["levels"][5], {"shelves": 2, "targetShelves": 2, "targetCards": 2})
        self.assertEqual(result["levels"][6], {"shelves": 1, "targetShelves": 1, "targetCards": 2})
        self.assertEqual(result["counts"]["duplicate_read"], 1)

    def test_excludes_unverified_mode_and_unread_or_reused_cards(self):
        events = [{"what": "StrongholdShopObservation", "details": shop(attempt=2)},
                  {"what": "StrongholdShopObservation", "details": shop(completeShelf=False)},
                  {"what": "StrongholdShopObservation", "details": shop(cardSource="frameWithPrevious")},
                  {"what": "StrongholdShopObservation", "details": shop(level=2)},
                  {"what": "StrongholdShopObservation", "details": shop(
                      observedCards=[{"shopSlot": 0, "status": "namedEquipment", "equipment": "装备", "cost": 1}])}]
        result = self.run_with(events, {"observedQuickAttempts": [1]})
        self.assertEqual(result["levels"], {})
        self.assertEqual(result["counts"]["mode_unverified"], 1)
        self.assertEqual(result["counts"]["incomplete_or_reused"], 3)
        self.assertEqual(result["counts"]["unsupported"], 1)

    def test_missing_readback_is_empty_evidence(self):
        result = self.run_with([{"what": "StrongholdShopObservation", "details": shop()}], {})
        self.assertEqual(result["levels"], {})
        self.assertEqual(result["counts"]["mode_unverified"], 1)


if __name__ == "__main__":
    unittest.main()
