from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data_etl.client import SourceDocument, SourceError, fetch_document
from data_etl.report import build_report, latest_season_id, write_report
from data_etl.update_brief import newest_notice


FETCHED_AT = "2026-11-30T00:00:00Z"


def document(url: str, value: object) -> SourceDocument:
    import hashlib

    content = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return SourceDocument(url=url, content=content, sha256=hashlib.sha256(content).hexdigest())


def fixtures() -> tuple[SourceDocument, SourceDocument]:
    gamedata = document(
        "https://example.test/gamedata_const.json",
        {"dataVersion": "79.4.0"},
    )
    activity = document(
        "https://example.test/activity_table.json",
        {
            "activity": {
                "AUTOCHESS": {
                    "act3autochess": {
                        "V3_1": {"modeDataDict": {"mode_multi_normal": {"modeId": "mode_multi_normal"}}}
                    }
                }
            },
            "autoChessData": {
                "versionInfoDict": {"V3_1": {"versionId": "V3_1", "seasonName": "规程"}},
                "bondInfoDict": {"yanShip": {"bondId": "yanShip"}, "lateranoShip": {"bondId": "lateranoShip"}},
                "bandDataDict": {"band_amiya": {"bandId": "band_amiya"}},
                "cultivateEffectList": [{"effectId": "effect_1"}],
                "skillTriggerDataList": [{"triggerId": "trigger_1"}],
            },
        },
    )
    return gamedata, activity


class ReportTests(unittest.TestCase):
    def test_update_brief_summarizes_notice_without_treating_it_as_published_data(self) -> None:
        text = """2026/12/02 调整 1.0.1
盟约调整：
炎<在场6名不同干员>：
比例：6%  20%
策略调整：
裁度【量体裁衣】：
预设干员调整：
新增：
[Ⅰ阶]镜匠【协防干员】
轮替：
[Ⅱ阶]矩
盟约调整：
Ⅰ  拉普兰德  独行
干员特质调整：
[Ⅰ阶]拉普兰德：
层数：+2  +3
[Ⅱ阶]奥斯塔：
获得一次免费刷新
2026/11/08 协议初始化
"""
        brief = newest_notice(text, {"炎", "萨尔贡"})
        self.assertEqual(brief["title"], "2026/12/02 调整 1.0.1")
        self.assertFalse(brief["hasUnknownValues"])
        self.assertEqual(brief["groups"]["新增干员"], ["镜匠"])
        self.assertEqual(brief["groups"]["轮替干员"], ["矩"])
        self.assertEqual(brief["groups"]["盟约"], ["炎"])
        self.assertEqual(brief["groups"]["策略"], ["裁度"])
        self.assertEqual(brief["groups"]["盟约归属"], ["拉普兰德"])
        self.assertEqual(brief["groups"]["叠层相关"], ["拉普兰德"])
        self.assertEqual(brief["groups"]["经济相关"], ["奥斯塔"])

    def test_extracts_current_schema_and_counts(self) -> None:
        report = build_report(*fixtures(), FETCHED_AT)
        self.assertEqual(report["dataVersion"], "79.4.0")
        self.assertEqual(report["season"]["selectedId"], "V3_1")
        self.assertEqual(report["entityCounts"]["modeDataDict"], 1)
        self.assertEqual(report["entityCounts"]["bondInfoDict"], 2)
        self.assertEqual(report["entityCounts"]["bandDataDict"], 1)
        self.assertNotIn("bandDataDict", report["unavailableExpectedTables"])
        self.assertNotIn("bandDataListDict", report["unavailableExpectedTables"])
        self.assertIn("garrisonDataDict", report["unavailableExpectedTables"])

    def test_report_is_deterministic_for_identical_inputs(self) -> None:
        first = build_report(*fixtures(), FETCHED_AT)
        second = build_report(*fixtures(), FETCHED_AT)
        self.assertEqual(first, second)

    def test_latest_season_uses_natural_version_order(self) -> None:
        self.assertEqual(latest_season_id(["V3_1", "V3_10", "V3_2"]), "V3_10")
        with self.assertRaises(SourceError):
            latest_season_id([])

    def test_rejects_unknown_season(self) -> None:
        with self.assertRaises(SourceError):
            build_report(*fixtures(), FETCHED_AT, "V9_9")

    def test_atomic_report_write(self) -> None:
        report = build_report(*fixtures(), FETCHED_AT)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "report.json"
            write_report(path, report)
            self.assertEqual(json.loads(path.read_text()), report)
            self.assertEqual(list(path.parent.glob(".report.json.*")), [])

    def test_fetch_failure_is_explicit(self) -> None:
        with patch("data_etl.client.urllib.request.urlopen", side_effect=OSError("offline")):
            with self.assertRaises(SourceError):
                fetch_document("https://example.test/source.json")


if __name__ == "__main__":
    unittest.main()
