#!/usr/bin/env python3
"""Summarize confirmed MAA shop actions from a local probe run.

Usage: python3 tools/summarize_maa_probe.py out/maa-probe/<timestamp>
The report stays in the ignored run directory. Candidate inspection log lines
are counted separately from actual purchases.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path


ROUND = re.compile(r"\bround (\d+) gold (\d+) maxed (\d+)\b")
BOUGHT = re.compile(r"\bbought: (.+?) cost (\d+) tier (\d+) purchases (\d+)\b")
DEPLOYED = re.compile(r"\bdeployed (.+?) tier (\d+) elite (\d+) to (\w+)\b")
STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\]")


def log_lines(path: Path):
    with path.open(encoding="utf-8", errors="replace") as source:
        yield from source


def summarize(run_dir: Path) -> dict:
    log = run_dir / "maa-user/debug/asst.log"
    if not log.is_file():
        raise FileNotFoundError(f"找不到 MAA 原始日志：{log}")
    rounds: list[dict] = []
    regressions: list[dict] = []
    current: dict | None = None
    attempt = 1
    next_attempt = False
    for line in log_lines(log):
        if "[INF]" not in line:
            continue
        stamp = STAMP.match(line)
        at = stamp.group(1) if stamp else None
        if "settlement: " in line:
            if current is not None:
                current["ended_at"] = at
            next_attempt = True
            continue
        found = ROUND.search(line)
        if found:
            number, gold, maxed = map(int, found.groups())
            if next_attempt:
                attempt += 1
                next_attempt = False
            # A repeated OCR of the same round is one round, not a new entry.
            if current is not None and current["attempt"] == attempt and current["round"] == number:
                continue
            if current is not None and current["attempt"] == attempt and number < current["round"]:
                regressions.append({"at": at, "from": current["round"], "to": number})
            current = {"attempt": attempt, "round": number, "started_at": at, "gold": gold,
                       "shop_maxed": bool(maxed), "purchases": [], "deployments": [],
                       "high_tier_candidate_checks": 0, "bench_confirmation_misses": 0,
                       "upgrade_confirmation_failed": 0, "upgrade_fallbacks": 0}
            rounds.append(current)
            continue
        if current is None:
            continue
        if 'SubTaskCompleted' in line and '"task":"ReadyClick"' in line:
            current["ready_at"] = at
            continue
        if found := BOUGHT.search(line):
            name, cost, tier, copies = found.groups()
            current["purchases"].append({"at": at, "name": name, "cost": int(cost),
                                         "tier": int(tier), "copies": int(copies)})
        elif found := DEPLOYED.search(line):
            name, tier, elite, target = found.groups()
            current["deployments"].append({"at": at, "name": name, "tier": int(tier),
                                           "elite": bool(int(elite)), "target": target})
        elif "buy V/VI:" in line:
            current["high_tier_candidate_checks"] += 1
        elif "bench operator not confirmed" in line:
            current["bench_confirmation_misses"] += 1
        elif 'SubTaskError' in line and '"first":["StrongholdProtocol@UpgradeConfirmClick"]' in line:
            current["upgrade_confirmation_failed"] += 1
        elif "shop upgrade unavailable; continue with operator cards" in line:
            current["upgrade_fallbacks"] += 1

    for before, after in zip(rounds, rounds[1:]):
        if before["attempt"] == after["attempt"] and before["started_at"] and after["started_at"]:
            before["ended_at"] = after["started_at"]
            elapsed = datetime.fromisoformat(after["started_at"]) - datetime.fromisoformat(before["started_at"])
            before["until_next_round_seconds"] = round(elapsed.total_seconds())
    for item in rounds:
        if item.get("ready_at") and item.get("started_at"):
            elapsed = datetime.fromisoformat(item["ready_at"]) - datetime.fromisoformat(item["started_at"])
            item["preparation_seconds"] = round(elapsed.total_seconds())
        if item.get("ready_at") and item.get("ended_at"):
            elapsed = datetime.fromisoformat(item["ended_at"]) - datetime.fromisoformat(item["ready_at"])
            item["after_ready_seconds"] = round(elapsed.total_seconds())

    summary_path = run_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    requested_mode = summary.get("requested_mode_id")
    expected_final_round = summary.get("expected_final_round")
    rounds_past_expected = [
        {"attempt": item["attempt"], "round": item["round"]}
        for item in rounds if isinstance(expected_final_round, int) and item["round"] > expected_final_round
    ]
    catalog_path = Path(__file__).resolve().parents[1] / "data/prts_operator_reference.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    known_names = {alias for operator in catalog["operators"] for alias in operator["aliases"]}
    purchased_names = [purchase["name"] for item in rounds for purchase in item["purchases"]]
    unlisted = sorted({name for name in purchased_names if name not in known_names})
    report = {"source": str(log.relative_to(run_dir)), "result": summary.get("result"),
              "requested_mode_id": requested_mode, "expected_final_round": expected_final_round,
              "rounds_past_expected_final": rounds_past_expected,
              "clears": summary.get("clears"), "settlements": summary.get("settlements"),
              "round_reading_regressions": regressions, "rounds": rounds,
              "prts_catalog_release": catalog["releaseId"],
              "purchased_names_missing_from_prts_catalog": unlisted}
    (run_dir / "round-ledger.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# MAA 试局回合账", "", f"结果：{report['result']}；结算 {report['settlements']}，通关 {report['clears']}。", ""]
    if requested_mode:
        lines += [f"任务目标模式：{requested_mode}；数据表末回合：{expected_final_round}。实际进入的模式仍需结合游戏截图核对。", ""]
    else:
        lines += ["旧报告没有记录目标模式，不能自动归入任何难度样本。", ""]
    if rounds_past_expected:
        lines += [f"注意：{len(rounds_past_expected)} 条回合读数超过目标模式末回合，请核对是否进错模式或识别出错。", ""]
    if regressions:
        pairs = "、".join(f"{r['from']}→{r['to']}" for r in regressions)
        lines += [f"注意：回合号识别倒退 {len(regressions)} 次（{pairs}）。以下按日志读数顺序列出，不能当成真实回合顺序。", ""]
    if unlisted:
        lines += [f"已买入但当前 PRTS 图鉴尚未收录：{'、'.join(unlisted)}。需核对游戏画面与 PRTS 正式资料；这不提供盟约或数值，不能据此启用计算。", ""]
    lines += [
             "| 尝试 | 回合 | 起始资金 | 实际买入 | 实际摆放 | 升级失败／转购卡 | 高阶候选检查 | 准备操作秒 | 准备后秒 |", "| ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |"]
    for item in rounds:
        bought = "、".join(f"{p['name']} {p['tier']}阶" for p in item["purchases"]) or "—"
        deployed = "、".join(f"{p['name']}→{p['target']}" for p in item["deployments"]) or "—"
        prep = item.get("preparation_seconds")
        after = item.get("after_ready_seconds")
        fallback = f"{item['upgrade_confirmation_failed']}／{item['upgrade_fallbacks']}"
        lines.append(f"| {item['attempt']} | {item['round']} | {item['gold']} | {bought} | {deployed} | {fallback} | "
                     f"{item['high_tier_candidate_checks']} | {prep if prep is not None else '—'} | "
                     f"{after if after is not None else '—'} |")
    lines += ["", "“高阶候选检查”是日志里检查候选的条数，不等于买入次数；表中只把 `bought:` 记为实际购买。",
              "“准备操作秒”是首次读到本回合商店至最后一次点准备就绪；“准备后秒”到下回合或结算，包含战斗、过场和奖励，不能全算作战斗时间。",
              "本账不含血量、漏怪和战斗站位效果，需与同局录像或截图对照，不能仅凭它归因胜负。", ""]
    (run_dir / "round-ledger.md").write_text("\n".join(lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    result = summarize(args.run_dir)
    print(f"已整理 {len(result['rounds'])} 条回合读数：{args.run_dir / 'round-ledger.md'}")
