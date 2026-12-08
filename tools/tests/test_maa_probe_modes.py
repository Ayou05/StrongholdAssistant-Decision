import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from summarize_maa_probe import summarize


class ProbeModeReportTests(unittest.TestCase):
    def test_requested_mode_is_kept_separate_from_observed_round(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            log = run / "maa-user/debug/asst.log"
            log.parent.mkdir(parents=True)
            log.write_text("[2026-12-02 10:00:00.000] [INF] round 10 gold 3 maxed 0\n", encoding="utf-8")
            (run / "summary.json").write_text(json.dumps({
                "result": "needs_review", "requested_mode_id": "mode_single_funny",
                "expected_final_round": 9,
            }), encoding="utf-8")
            report = summarize(run)
            self.assertEqual("mode_single_funny", report["requested_mode_id"])
            self.assertEqual([{"attempt": 1, "round": 10}], report["rounds_past_expected_final"])
            self.assertIn("实际进入的模式仍需结合游戏截图核对", (run / "round-ledger.md").read_text())

    def test_old_report_stays_unclassified(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            log = run / "maa-user/debug/asst.log"
            log.parent.mkdir(parents=True)
            log.write_text("[2026-12-02 10:00:00.000] [INF] round 1 gold 3 maxed 0\n", encoding="utf-8")
            report = summarize(run)
            self.assertIsNone(report["requested_mode_id"])
            self.assertEqual([], report["rounds_past_expected_final"])
            self.assertIn("不能自动归入任何难度样本", (run / "round-ledger.md").read_text())


if __name__ == "__main__":
    unittest.main()
