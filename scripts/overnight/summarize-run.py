#!/usr/bin/env python3
"""Turn one BadgeNight run directory into a short, evidence-bounded Chinese review."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median_low


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    return value if isinstance(value, dict) else {}


def read_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            rows.append({"status": "invalid_json", "error": f"第 {number} 行：{exc.msg}"})
            continue
        rows.append(value if isinstance(value, dict) else {"status": "invalid_json", "error": f"第 {number} 行不是对象"})
    return rows


def summarize(run: Path) -> str:
    summary = read_json(run / "summary.json")
    if not summary:
        return "报告未生成 summary.json；请保留整个报告文件夹，先核对程序是否启动及日志是否仍在写入。"

    lines = [f"本次报告：{run.name}"]
    result = summary.get("result", "unknown")
    if result == "startup_failed":
        lines.append(f"启动未成功：{summary.get('message') or '原因未记录'}。本次没有游戏操作验收。")
        return "\n".join(lines)
    if result == "run_interrupted":
        lines.append(f"运行中断：{summary.get('message') or '原因未记录'}。以下只列已保存的观测，不能当作完整刷角标结果。")

    settled = summary.get("attemptsObserved", 0)
    clears = summary.get("clears", 0)
    errors = summary.get("errors", 0)
    mode = summary.get("modeReadback", "unverified")
    observed = summary.get("observedQuickAttempts", [])
    if settled == 0:
        lines.append("模式：本次没有结算，尚无可核对的实战模式。")
    elif mode == "observed_for_all_settled_attempts":
        lines.append(f"模式：已从画面读回 {settled}/{settled} 局极速模拟；这是极速记录，不代表规程高难。")
    else:
        lines.append(f"模式：极速模拟只读回 {len(observed)}/{settled} 局；其余结算不能确认模式。")
    if type(settled) is int and type(clears) is int and (settled < 0 or clears < 0 or clears > settled):
        lines.append(f"结算统计互相矛盾：报告写观察到 {settled} 局、通关 {clears} 局；不能据此确认通关，需看原始结算。")
    else:
        lines.append(f"结算：观察到 {settled} 局，通关 {clears} 局，错误事件 {errors} 条。")
    external_shop = summary.get("externalShopEnabled")
    if external_shop is True:
        lines.append("买牌模式：已开启本项目的可选商店交接；是否被游戏执行，还要看下方回执。")
    elif external_shop is False:
        lines.append("买牌模式：默认由 MAA 买牌，本项目只记录可比较的商店信息。")
    else:
        lines.append("买牌模式：这版报告未记录开关，请按实际启动命令核对。")

    strategy = read_json(run / "strategy-progress.json")
    named = strategy.get("strategies", [])
    named = named if isinstance(named, list) else []
    unattributed = strategy.get("unattributedAttempts", 0)
    unattributed_clears = strategy.get("unattributedClears", 0)
    named_attempts = sum(row.get("attempts", 0) for row in named if isinstance(row, dict)
                         and type(row.get("attempts")) is int and row["attempts"] >= 0)
    named_clears = sum(row.get("clears", 0) for row in named if isinstance(row, dict)
                       and type(row.get("clears")) is int and row["clears"] >= 0)
    strategy_mismatch = bool(strategy) and type(settled) is int and type(clears) is int
    strategy_mismatch = strategy_mismatch and type(unattributed) is int and type(unattributed_clears) is int
    strategy_mismatch = strategy_mismatch and (named_attempts + unattributed != settled
                                               or named_clears + unattributed_clears != clears)
    if strategy_mismatch:
        lines.append(f"策略与结算账目不一致：按策略及未归属合计 {named_attempts + unattributed} 局、通关 {named_clears + unattributed_clears} 局；总报告为 {settled} 局、通关 {clears} 局。角标进度须回看原始事件。")
    if named:
        names = "、".join(f"{row.get('strategy', '未知')} {row.get('clears', 0)}/{row.get('attempts', 0)} 通关"
                         for row in named if isinstance(row, dict))
        lines.append(f"本次策略结算：{names}；这是本次运行的胜负，不能当作游戏里已累计的角标次数。")
        for row in named:
            if not isinstance(row, dict):
                continue
            observed = row.get("gamePassedAtLastSelection")
            projected = row.get("projectedGamePasses")
            target = row.get("targetAtLastSelection")
            if type(observed) is not int or observed < 0:
                continue
            suffix = f"/{target}" if type(target) is int and target > 0 else " 次"
            if type(projected) is int and projected >= observed:
                lines.append(f"{row.get('strategy', '未知')}角标：游戏选策略时显示 {observed}{suffix}；按本次结算推算 {projected}{suffix}，尚未回看策略页。")
            else:
                lines.append(f"{row.get('strategy', '未知')}角标：游戏选策略时显示 {observed}{suffix}；本次之后的累计次数未确认。")
    if unattributed:
        lines.append(f"另有 {unattributed} 局未读到策略名，不能归入某个角标。")
    if summary.get("allBadgesConfirmed"):
        lines.append("MAA 报告所有角标已达标；尚未从游戏策略页逐项读回，需以游戏画面核对。")

    opening = read_lines(run / "opening-recognition.jsonl")
    shop = read_lines(run / "shop-decisions.jsonl")
    execution = read_lines(run / "shop-execution.jsonl")
    refresh = read_lines(run / "refresh-actions.jsonl")
    execution_summary = summary.get("shopExecution")
    if not isinstance(execution_summary, dict):
        execution_summary = read_json(run / "shop-execution-summary.json")
    pending_execution = execution_summary.get("pending", 0)
    pending_execution = pending_execution if isinstance(pending_execution, int) and pending_execution > 0 else 0
    shop_counts = Counter(row.get("status", "unknown") for row in shop)
    execution_counts = Counter(row.get("status", "unknown") for row in execution)
    if opening:
        recognized = sum(row.get("status") == "recognized" for row in opening)
        lines.append(f"开局识别：{recognized}/{len(opening)} 帧完成。")
        recognition_ms = [row['recognitionMs'] for row in opening
                          if row.get('status') == 'recognized' and type(row.get('recognitionMs')) is int
                          and row['recognitionMs'] >= 0]
        if recognition_ms:
            lines.append(f"开局识别耗时：{len(recognition_ms)} 帧，中位 {median_low(recognition_ms)} 毫秒，最慢 {max(recognition_ms)} 毫秒；从程序收到截图事件算到识别结束，不含此前游戏截图时间。")
    else:
        lines.append("开局识别：没有独立结果记录，不能确认禁用盟约读全。")
    if shop:
        lines.append(f"商店观测：{len(shop)} 次；需补读 {shop_counts['needs_read']} 次，退回 MAA {shop_counts['fallback']} 次，处理出错 {shop_counts['replay_error'] + shop_counts['invalid_json']} 次。")
        response_ms = [row['responseMs'] for row in shop if type(row.get('responseMs')) is int
                       and row['responseMs'] >= 0]
        if response_ms:
            lines.append(f"本地商店回复：{len(response_ms)} 次，中位 {median_low(response_ms)} 毫秒，最慢 {max(response_ms)} 毫秒；从收到 MAA 观测算到写出回复，不含此前截图和之后游戏操作。")
        opening_timeouts = [row for row in shop if row.get('openingStatus') == 'opening_pending_timeout']
        if opening_timeouts:
            first = opening_timeouts[0]
            lines.append(f"开局识别等候超时：{len(opening_timeouts)} 次；首次为第 {first.get('attempt', '?')} 局第 {first.get('round', '?')} 回合，已退回 MAA 原流程。")
            if type(first.get('openingFrameAgeMs')) is int and type(first.get('openingWaitMs')) is int:
                lines.append(f"首次超时时，商店观测到来前已识别 {first['openingFrameAgeMs']} 毫秒，商店又等了 {first['openingWaitMs']} 毫秒。")
    else:
        lines.append("商店观测：没有本项目记录；默认买牌是否执行需看 MAA 原始日志和游戏画面。")
    if execution:
        lines.append(f"本项目买牌交接：执行回执 {execution_counts['executed']} 次，未采纳 {execution_counts['declined']} 次，失败或未确认 {execution_counts['failed'] + execution_counts['unconfirmed'] + execution_counts['mismatch'] + execution_counts['orphan']} 次，重复回执 {execution_counts['duplicate']} 次。")
    else:
        lines.append("本项目买牌交接：没有执行回执；不能声称建议已被游戏执行。")
    if pending_execution:
        lines.append(f"另有 {pending_execution} 次交接未收到 MAA 执行回执，不能计作已执行。")
    if refresh:
        refresh_counts = Counter(row.get("status", "unknown") for row in refresh)
        lines.append(f"刷新动作：记录 {len(refresh)} 次，按当前画面判据确认 {refresh_counts['executed']} 次，"
                     f"未确认 {refresh_counts['unconfirmed']} 次，失败或记录不完整 "
                     f"{refresh_counts['failed'] + refresh_counts['invalid_event'] + refresh_counts['invalid_json']} 次。")
        first_uncertain = next((row for row in refresh if row.get("status") != "executed"), None)
        if first_uncertain:
            details = first_uncertain.get("observation")
            details = details if isinstance(details, dict) else {}
            lines.append(f"首次待核刷新：第 {details.get('attempt', '?')} 局第 {details.get('round', '?')} 回合，"
                         f"{details.get('stage', '未知阶段')}；点击与实际资金、货架变化见刷新原始记录。")
    if execution_counts['duplicate']:
        lines.append("同一买牌请求出现重复回执；不能据此判断游戏是否重复操作，请对照原始日志和游戏画面。")
    if external_shop is True and shop:
        first_buy = next((row for row in shop if row.get('status') == 'handoff_buy'), None)
        if first_buy:
            observation = first_buy.get('observation') or {}
            request_id = observation.get('decisionRequestId') if isinstance(observation, dict) else None
            reply = read_json(run / 'maa-user/debug/stronghold/decisions' / f'{request_id}.json') \
                if type(request_id) is int and request_id > 0 else {}
            place = f"第 {first_buy.get('attempt', '?')} 局第 {first_buy.get('round', '?')} 回合"
            if reply.get('kind') == 'buy' and isinstance(reply.get('operator'), str):
                receipt = next((row for row in execution if row.get('decisionRequestId') == request_id), None)
                receipt_label = {
                    'executed': 'MAA 回报已执行，仍需核对游戏画面',
                    'declined': 'MAA 未采纳', 'failed': 'MAA 报告执行失败',
                    'unconfirmed': 'MAA 未确认执行', 'mismatch': '回执动作不符',
                }.get(receipt.get('status'), '未收到可确认的执行回执') if receipt else '未收到执行回执'
                lines.append(f"首次本项目买牌：{place}建议买「{reply['operator']}」"
                             f"（第 {reply.get('shopSlot', '?')} 格，{reply.get('cost', '?')} 资金）；{receipt_label}。")
            else:
                lines.append(f"首次本项目买牌：{place}有买牌交接记录，但缺少对应回复文件，无法核对买了哪张。")
        else:
            lines.append("本项目没有记录可执行的买牌建议；MAA 原路线是否购买，仍须看游戏画面和原始日志。")
        first_fallback = next((row for row in shop if row.get('status') == 'fallback'), None)
        if first_fallback:
            reasons = first_fallback.get('missing')
            reason = next((item for item in reasons if isinstance(item, str) and item), None) \
                if isinstance(reasons, list) else None
            lines.append(f"首次交回 MAA：第 {first_fallback.get('attempt', '?')} 局"
                         f"第 {first_fallback.get('round', '?')} 回合；{reason or '本次原因见商店原始记录'}。")

    issue = summary.get("shopGuardReason")
    if issue:
        lines.append(f"先核对：{issue}；程序已停止空场推进。")
    else:
        bad_opening = next((row for row in opening if row.get("status") != "recognized"), None)
        bad_execution = next((row for row in execution if row.get("status") in
                              {"failed", "unconfirmed", "mismatch", "orphan", "duplicate", "invalid_json"}), None)
        opening_timeout = next((row for row in shop if row.get("openingStatus") == "opening_pending_timeout"), None)
        bad_shop = next((row for row in shop if row.get("status") in {"needs_read", "replay_error", "invalid_json"}), None)
        if bad_opening:
            lines.append(f"先核对：第 {bad_opening.get('attempt', '?')} 局开局识别为 {bad_opening.get('status')}；查看对应原图。")
        elif bad_execution:
            status = {"failed": "执行失败", "unconfirmed": "执行未确认", "mismatch": "动作与建议不一致",
                      "orphan": "找不到对应建议", "duplicate": "重复出现", "invalid_json": "记录损坏"}
            lines.append(f"先核对：第 {bad_execution.get('attempt', '?')} 局第 {bad_execution.get('round', '?')} 回合买牌回执{status.get(bad_execution.get('status'), '异常')}。")
        elif pending_execution:
            lines.append("先核对：有交接建议没有执行回执，请对照 MAA 原始日志和游戏画面。")
        elif opening_timeout:
            lines.append(f"先核对：第 {opening_timeout.get('attempt', '?')} 局第 {opening_timeout.get('round', '?')} 回合开局识别未赶上买牌；查看当时原图和时间记录。")
        elif strategy_mismatch:
            lines.append("先核对：策略选择和结算次数对不上，不能据此判断角标刷到了几次。")
        elif bad_shop:
            reason = bad_shop.get("missing") or []
            if isinstance(reason, list):
                reason = next((item for item in reason if isinstance(item, str)), "请看原始观测")
            lines.append(f"先核对：商店信息不够完整——{reason}。")
        elif mode != "observed_for_all_settled_attempts":
            lines.append("先核对：结算局的模式画面未全部读回。")
        elif clears < settled:
            lines.append("先核对：有未通关的结算；需结合 MAA 截图找第一处战斗或操作失误。")
        else:
            lines.append("当前结构化记录未指出明确失败点；仍需对照游戏结算截图与 MAA 原始日志。")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="nightly-runs 中的一局报告文件夹")
    args = parser.parse_args()
    print(summarize(args.run_dir.resolve()))


if __name__ == "__main__":
    main()
