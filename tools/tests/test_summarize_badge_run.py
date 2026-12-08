import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("summarize_badge_run", ROOT / "scripts/overnight/summarize-run.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BadgeRunSummaryTests(unittest.TestCase):
    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def test_startup_failure_does_not_claim_a_played_game(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "startup_failed", "message": "没有找到游戏窗口"})
            text = MODULE.summarize(run)
            self.assertIn("没有找到游戏窗口", text)
            self.assertIn("没有游戏操作验收", text)
            self.assertNotIn("观察到 0 局", text)

    def test_interrupted_run_keeps_partial_evidence_without_claiming_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "run_interrupted", "message": "连接中断",
                "attemptsObserved": 1, "clears": 0, "errors": 1})
            (run / "shop-decisions.jsonl").write_text(json.dumps({"status": "fallback"}) + "\n")
            text = MODULE.summarize(run)
            self.assertIn("运行中断：连接中断", text)
            self.assertIn("不能当作完整刷角标结果", text)
            self.assertIn("观察到 1 局，通关 0 局", text)
            self.assertIn("商店观测：1 次", text)

    def test_conflicting_old_settlement_counts_are_not_reported_as_a_clear(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 1, "errors": 0})
            text = MODULE.summarize(run)
            self.assertIn("结算统计互相矛盾", text)
            self.assertIn("不能据此确认通关", text)
            self.assertNotIn("结算：观察到 0 局，通关 1 局", text)

    def test_external_badge_claim_keeps_independent_readback_unverified(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "maa_reports_all_badges_complete", "attemptsObserved": 1,
                "clears": 1, "errors": 0, "modeReadback": "observed_for_all_settled_attempts",
                "externalShopEnabled": True,
                "observedQuickAttempts": [1], "allBadgesConfirmed": True})
            self.write(run / "strategy-progress.json", {"strategies": [
                {"strategy": "坚不可摧", "attempts": 1, "clears": 1}]})
            text = MODULE.summarize(run)
            self.assertIn("MAA 报告所有角标已达标", text)
            self.assertIn("已开启本项目的可选商店交接", text)
            self.assertIn("不能当作游戏里已累计的角标次数", text)
            self.assertIn("尚未从游戏策略页逐项读回", text)
            self.assertIn("没有执行回执", text)
            self.assertIn("这是极速记录，不代表规程高难", text)

    def test_first_round_guard_takes_priority_over_missing_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "shop_recognition_failed", "attemptsObserved": 0,
                "clears": 0, "modeReadback": "unverified", "shopGuardReason": "首轮未识别商店卡"})
            (run / "shop-decisions.jsonl").write_text(json.dumps({"status": "needs_read", "missing": ["缺少姓名"]}) + "\n")
            text = MODULE.summarize(run)
            self.assertIn("先核对：首轮未识别商店卡", text)
            self.assertIn("需补读 1 次", text)

    def test_default_shop_is_named_as_maa_and_old_reports_remain_explicit(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 0, "externalShopEnabled": False})
            self.assertIn("默认由 MAA 买牌", MODULE.summarize(run))
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 0})
            self.assertIn("这版报告未记录开关", MODULE.summarize(run))

    def test_missing_execution_receipt_is_not_counted_as_action(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 1,
                "clears": 1, "modeReadback": "observed_for_all_settled_attempts",
                "externalShopEnabled": True, "shopExecution": {"responses": 1, "pending": 1}})
            (run / "shop-decisions.jsonl").write_text(json.dumps({"status": "handoff_buy"}) + "\n")
            text = MODULE.summarize(run)
            self.assertIn("1 次交接未收到 MAA 执行回执", text)
            self.assertIn("不能计作已执行", text)
            self.assertIn("请对照 MAA 原始日志", text)

    def test_first_buy_names_the_reply_and_pairs_maa_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 1,
                "clears": 0, "externalShopEnabled": True})
            (run / "shop-decisions.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in [
                {"status": "fallback", "attempt": 1, "round": 1, "missing": ["开局识别还没完成"]},
                {"status": "handoff_buy", "attempt": 1, "round": 2,
                 "observation": {"decisionRequestId": 7}},
            ]))
            (run / "shop-execution.jsonl").write_text(json.dumps({
                "decisionRequestId": 7, "status": "executed", "attempt": 1, "round": 2}) + "\n")
            reply = run / "maa-user/debug/stronghold/decisions/7.json"
            reply.parent.mkdir(parents=True)
            self.write(reply, {"kind": "buy", "operator": "拜松", "shopSlot": 2, "cost": 3})
            text = MODULE.summarize(run)
            self.assertIn("首次本项目买牌：第 1 局第 2 回合建议买「拜松」（第 2 格，3 资金）", text)
            self.assertIn("MAA 回报已执行，仍需核对游戏画面", text)
            self.assertIn("首次交回 MAA：第 1 局第 1 回合；开局识别还没完成", text)

    def test_first_buy_without_reply_file_does_not_invent_a_purchase(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 0, "externalShopEnabled": True})
            (run / "shop-decisions.jsonl").write_text(json.dumps({"status": "handoff_buy",
                "attempt": 1, "round": 1, "observation": {"decisionRequestId": 9}}) + "\n")
            text = MODULE.summarize(run)
            self.assertIn("缺少对应回复文件，无法核对买了哪张", text)
            self.assertNotIn("MAA 回报已执行", text)

    def test_badge_count_shows_game_readback_and_unconfirmed_projection(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 2,
                "clears": 1, "modeReadback": "observed_for_all_settled_attempts", "observedQuickAttempts": [1, 2]})
            self.write(run / "strategy-progress.json", {"strategies": [
                {"strategy": "坚不可摧", "attempts": 2, "clears": 1,
                 "gamePassedAtLastSelection": 4, "targetAtLastSelection": 6, "projectedGamePasses": 5},
                {"strategy": "利滚利", "attempts": 0, "clears": 0,
                 "gamePassedAtLastSelection": None, "targetAtLastSelection": 6,
                 "projectedGamePasses": None}]})
            text = MODULE.summarize(run)
            self.assertIn("坚不可摧角标：游戏选策略时显示 4/6；按本次结算推算 5/6，尚未回看策略页", text)
            self.assertNotIn("利滚利角标：", text)
            self.assertIn("本次策略结算：坚不可摧 1/2 通关", text)

    def test_reports_opening_timeout_and_local_reply_latency_without_claiming_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 0, "externalShopEnabled": True})
            (run / "opening-recognition.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [
                {"status": "recognized", "recognitionMs": 1600, "attempt": 1},
                {"status": "recognized", "recognitionMs": 2200, "attempt": 2},
            ]))
            rows = [
                {"status": "handoff_buy", "responseMs": 100, "openingStatus": "recognized", "attempt": 1, "round": 1},
                {"status": "fallback", "responseMs": 960, "openingStatus": "opening_pending_timeout",
                 "openingFrameAgeMs": 230, "openingWaitMs": 900, "attempt": 2, "round": 1},
                {"status": "handoff_buy", "responseMs": 320, "openingStatus": "recognized", "attempt": 2, "round": 2},
            ]
            (run / "shop-decisions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            text = MODULE.summarize(run)
            self.assertIn("中位 320 毫秒，最慢 960 毫秒", text)
            self.assertIn("开局识别耗时：2 帧，中位 1600 毫秒，最慢 2200 毫秒", text)
            self.assertIn("不含此前截图和之后游戏操作", text)
            self.assertIn("开局识别等候超时：1 次；首次为第 2 局第 1 回合", text)
            self.assertIn("商店观测到来前已识别 230 毫秒，商店又等了 900 毫秒", text)
            self.assertIn("先核对：第 2 局第 1 回合开局识别未赶上买牌", text)

    def test_refresh_actions_show_confirmed_and_first_uncertain_without_claiming_a_clear(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 0,
                "clears": 0, "externalShopEnabled": True})
            (run / "refresh-actions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [
                {"status": "executed", "confirmedRoundRefreshes": 1,
                 "observation": {"attempt": 1, "round": 1, "stage": "maxed"}},
                {"status": "unconfirmed", "confirmedRoundRefreshes": 1,
                 "observation": {"attempt": 1, "round": 1, "stage": "maxed"}},
            ]))
            text = MODULE.summarize(run)
            self.assertIn("刷新动作：记录 2 次，按当前画面判据确认 1 次，未确认 1 次", text)
            self.assertIn("首次待核刷新：第 1 局第 1 回合", text)
            self.assertIn("本次没有结算", text)

    def test_strategy_and_settlement_mismatch_is_visible_before_badge_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "needs_review", "attemptsObserved": 2,
                "clears": 1, "modeReadback": "observed_for_all_settled_attempts",
                "observedQuickAttempts": [1, 2], "externalShopEnabled": True})
            self.write(run / "strategy-progress.json", {"strategies": [
                {"strategy": "策略甲", "attempts": 1, "clears": 0}],
                "unattributedAttempts": 0, "unattributedClears": 0})
            text = MODULE.summarize(run)
            self.assertIn("策略与结算账目不一致", text)
            self.assertIn("按策略及未归属合计 1 局、通关 0 局；总报告为 2 局、通关 1 局", text)
            self.assertIn("不能据此判断角标刷到了几次", text)

    def test_duplicate_execution_receipt_is_not_silent_success(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            self.write(run / "summary.json", {"result": "shop_execution_needs_review", "attemptsObserved": 1,
                "clears": 1, "modeReadback": "observed_for_all_settled_attempts",
                "observedQuickAttempts": [1], "externalShopEnabled": True,
                "allBadgesConfirmed": True})
            (run / "shop-execution.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [
                {"status": "executed", "attempt": 1, "round": 1},
                {"status": "duplicate", "attempt": 1, "round": 1},
            ]), encoding="utf-8")
            text = MODULE.summarize(run)
            self.assertIn("重复回执 1 次", text)
            self.assertIn("不能据此判断游戏是否重复操作", text)
            self.assertIn("先核对：第 1 局第 1 回合买牌回执重复出现", text)


if __name__ == "__main__":
    unittest.main()
