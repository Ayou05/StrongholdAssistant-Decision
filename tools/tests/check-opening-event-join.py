#!/usr/bin/env python3
"""Replay a saved-style opening event followed by two distinct shop attempts."""
import json
import pathlib
import subprocess
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
rows = json.loads((DATA / "covenants.json").read_text())["covenants"]
extra = json.loads((DATA / "codex_extra.json").read_text())["operators"]
names = [x["name"] for x in json.loads((DATA / "operators.json").read_text())["operators"] if "charId" in extra.get(x["name"], {})][:5]

def shop(attempt):
    cards = [{"shopSlot": 0, "cost": 1, "equipment": "测试装备", "status": "namedEquipment"}]
    cards += [{"shopSlot": i + 1, "cost": 2, "operator": name, "status": "namedOperator"}
              for i, name in enumerate(names[:3])]
    return {"schemaVersion": 2, "shopMode": "speedy", "completeShelf": True, "attempt": attempt,
            "round": 1, "money": 6, "level": 1, "maxed": False, "upgradeCost": 5,
            "stage": "opening", "observedCards": cards,
            "board": {"identitiesComplete": True, "field": [],
                      "bench": [{"x": 0, "y": 0} for _ in range(4)], "purchases": []}}

def maxed_shop(attempt, request_id):
    result = shop(attempt)
    result.update({"stage": "maxed", "decisionRequestId": request_id, "strategy": "坚不可摧", "level": 6,
                   "maxed": True, "upgradeCost": None})
    result["observedCards"] = [{"shopSlot": 0, "cost": 1, "equipment": "测试装备", "status": "namedEquipment"}]
    result["observedCards"] += [{"shopSlot": i + 1, "cost": 2, "operator": name, "status": "namedOperator"}
                                 for i, name in enumerate(names)]
    return result

opening = {"result": {
    "CoreCovenants": [{"Name": x["name"], "IsBanned": x["name"] == "炎"}
                      for x in rows if x["bondType"] == "SEASON"],
    "AdditionalCovenants": [{"Name": x["name"], "IsBanned": False}
                            for x in rows if x["bondType"] != "SEASON"]},
    "enemy": None, "failure": None}

with tempfile.TemporaryDirectory(prefix="badge-opening-join-") as raw:
    temp = pathlib.Path(raw)
    user = temp / "maa-user"
    frame = user / "debug" / "stronghold" / "opening-1.png"
    frame.parent.mkdir(parents=True)
    frame.write_bytes(b"saved-frame-placeholder")
    fixture = temp / "opening.json"
    fixture.write_text(json.dumps(opening, ensure_ascii=False))
    recognizer = temp / "fake-recognizer"
    recognizer.write_text("#!/usr/bin/env python3\nimport pathlib,sys\n"
                          "pathlib.Path(sys.argv[2]).write_bytes(pathlib.Path(__file__).with_name('opening.json').read_bytes())\n")
    recognizer.chmod(0o755)
    events = temp / "events.jsonl"
    payload = [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350,
         "details": {"attempt": 1, "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": {**shop(1), "strategy": "坚不可摧", "decisionRequestId": 6}},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 1,
            "decisionRequestId": 6, "stage": "opening", "action": "buy", "result": "executed"}},
        {"what": "StrongholdShopObservation", "details": shop(1)},
        {"what": "StrongholdShopObservation", "details": shop(2)},
        {"what": "StrongholdShopObservation", "details": maxed_shop(1, 7)},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 9,
            "decisionRequestId": 7, "stage": "maxed", "action": "none", "result": "fallback"}},
        {"what": "StrongholdShopObservation", "details": maxed_shop(2, 8)},
        {"what": "StrongholdShopObservation", "details": {**maxed_shop(1, 9), "strategy": "加急调派"}},
    ]
    events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in payload) + "\n")
    output = temp / "report"
    subprocess.run(["dotnet", "build", str(ROOT / "src/StrongholdAssistant.BadgeNight"),
                    "-p:UseAppHost=false", "-v:q"], check=True, cwd=ROOT)
    badge_dll = ROOT / "src/StrongholdAssistant.BadgeNight/bin/Debug/net8.0-windows/BadgeNight.dll"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(events), str(user), str(output), str(DATA), str(recognizer)], check=True, cwd=ROOT)
    decisions = [json.loads(x) for x in (output / "shop-decisions.jsonl").read_text().splitlines()]
    assert len(decisions) == 6, decisions
    execution_rows = [json.loads(x) for x in (output / "shop-execution.jsonl").read_text().splitlines()]
    assert [x["status"] for x in execution_rows] == ["executed", "declined"], execution_rows
    execution_summary = json.loads((output / "shop-execution-summary.json").read_text())
    assert execution_summary["executed"] == 1 and execution_summary["declined"] == 1, execution_summary
    assert execution_summary["pending"] == 2, execution_summary
    assert execution_summary["requiresReview"] is True, execution_summary
    assert decisions[0]["status"] == "handoff_buy", decisions[0]
    assert decisions[3]["status"] == "handoff_buy", decisions[3]
    assert decisions[4]["status"] == "fallback", decisions[4]
    assert not any("禁用盟约未知" in gap for gap in decisions[0]["missing"]), decisions[0]
    assert any("禁用盟约未知" in gap for gap in decisions[2]["missing"]), decisions[2]
    first_buy = json.loads((user / "debug/stronghold/decisions/6.json").read_text())
    assert first_buy["decisionRequestId"] == 6 and first_buy["kind"] == "buy", first_buy
    first_card = shop(1)["observedCards"][first_buy["shopSlot"]]
    assert first_buy["shopSlot"] > 0 and first_buy["operator"] == first_card["operator"] and first_buy["cost"] == first_card["cost"], first_buy
    accepted = json.loads((user / "debug/stronghold/decisions/7.json").read_text())
    refused = json.loads((user / "debug/stronghold/decisions/8.json").read_text())
    unsupported = json.loads((user / "debug/stronghold/decisions/9.json").read_text())
    assert accepted["decisionRequestId"] == 7 and accepted["kind"] == "buy", accepted
    card = maxed_shop(1, 7)["observedCards"][accepted["shopSlot"]]
    assert accepted["operator"] == card["operator"] and accepted["cost"] == card["cost"], accepted
    assert refused["decisionRequestId"] == 8 and refused["kind"] == "none", refused
    assert unsupported["kind"] == "none" and "尚未核验自动买牌" in unsupported["reason"], unsupported
    assert (output / "opening-recognition-1.json").exists()

    # The saved post-buy frame has one vacant operator slot and three freshly
    # readable surviving cards. A second decision must use the new balance and
    # the first unit held on the bench; stale or incomplete observations decline.
    second = shop(1)
    second.update({"strategy": "坚不可摧", "decisionRequestId": 10,
                   "money": 6 - first_buy["cost"],
                   "cardSource": "frameWithConfirmedVacancy", "moneySource": "postActionFrame",
                   "confirmedOpeningVacancy": True})
    second["observedCards"][first_buy["shopSlot"]] = {"shopSlot": first_buy["shopSlot"], "status": "empty"}
    second["board"]["bench"][0] = {"x": 727, "y": 600, "operator": first_buy["operator"]}
    second["board"]["purchases"] = [{"operator": first_buy["operator"], "total": 1,
                                      "unmerged": 1, "promotions": 0}]
    stale = json.loads(json.dumps(second, ensure_ascii=False))
    stale.update({"decisionRequestId": 11, "cardSource": "frameWithPrevious"})
    no_first_unit = json.loads(json.dumps(second, ensure_ascii=False))
    no_first_unit.update({"decisionRequestId": 12})
    no_first_unit["board"]["bench"][0] = {"x": 727, "y": 600}
    no_money_read = json.loads(json.dumps(second, ensure_ascii=False))
    no_money_read.update({"decisionRequestId": 13, "moneySource": "unknown"})
    partial = json.loads(json.dumps(second, ensure_ascii=False))
    partial.update({"decisionRequestId": 14, "completeShelf": False})
    wrong_first = json.loads(json.dumps(second, ensure_ascii=False))
    wrong_first.update({"decisionRequestId": 15})
    wrong_first["board"]["purchases"][0]["operator"] = names[-1]
    events2 = temp / "after-buy-events.jsonl"
    events2.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        *({"what": "StrongholdShopObservation", "details": x}
          for x in (second, stale, no_first_unit, no_money_read, partial, wrong_first)),
    ]) + "\n")
    output2 = temp / "after-buy-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(events2), str(user), str(output2), str(DATA), str(recognizer)], check=True, cwd=ROOT)
    after_rows = [json.loads(x) for x in (output2 / "shop-decisions.jsonl").read_text().splitlines()]
    assert [x["status"] for x in after_rows] == ["handoff_buy", "fallback", "fallback", "fallback", "fallback", "fallback"], after_rows
    second_buy = json.loads((user / "debug/stronghold/decisions/10.json").read_text())
    assert second_buy["kind"] == "buy" and second_buy["money"] == second["money"], second_buy
    assert second["observedCards"][second_buy["shopSlot"]]["operator"] == second_buy["operator"], second_buy
    assert json.loads((user / "debug/stronghold/decisions/11.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/12.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/13.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/14.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/15.json").read_text())["kind"] == "none"
    print("opening first and post-buy decisions join the same attempt; stale shelf, money, roster and partial reads decline")

    # One complete attempt, not two independent bridge calls: the same
    # opening read, first reply, confirmed purchase, fresh shelf and second
    # reply must carry the actual bought name and remaining funds forward.
    first_pair = shop(1)
    first_pair.update({"strategy": "坚不可摧", "decisionRequestId": 40})
    for card, name in zip(first_pair["observedCards"][1:], ("拜松", "灰喉", "夏栎")):
        card["operator"] = name
    second_pair = json.loads(json.dumps(first_pair, ensure_ascii=False))
    second_pair.update({"decisionRequestId": 41, "money": 4,
                        "cardSource": "frameWithConfirmedVacancy", "moneySource": "postActionFrame",
                        "confirmedOpeningVacancy": True})
    second_pair["observedCards"][1] = {"shopSlot": 1, "status": "empty", "empty": True}
    second_pair["board"]["bench"][0] = {"x": 727, "y": 600, "operator": "拜松", "elite": False}
    second_pair["board"]["purchases"] = [{"operator": "拜松", "total": 1,
                                              "unmerged": 1, "promotions": 0}]
    pair_events = temp / "opening-pair-events.jsonl"
    pair_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350,
         "details": {"attempt": 1, "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": first_pair},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 1,
            "decisionRequestId": 40, "stage": "opening", "action": "buy", "result": "executed"}},
        {"what": "StrongholdShopObservation", "details": second_pair},
    ]) + "\n")
    pair_output = temp / "opening-pair-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(pair_events), str(user), str(pair_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    pair_rows = [json.loads(x) for x in (pair_output / "shop-decisions.jsonl").read_text().splitlines()]
    pair_first = json.loads((user / "debug/stronghold/decisions/40.json").read_text())
    pair_second = json.loads((user / "debug/stronghold/decisions/41.json").read_text())
    assert [row["status"] for row in pair_rows] == ["handoff_buy", "handoff_buy"], pair_rows
    assert pair_first["operator"] == "拜松" and pair_first["shopSlot"] == 1, pair_first
    assert pair_second["kind"] == "buy" and pair_second["operator"] in {"灰喉", "夏栎"}, pair_second
    assert pair_second["shopSlot"] != pair_first["shopSlot"] and pair_second["money"] == 4, pair_second
    assert pair_rows[1]["decision"]["choices"][0]["kind"] == "buy", pair_rows[1]
    assert pair_rows[1]["decision"]["choices"][0]["shopSlot"] == pair_second["shopSlot"], pair_rows[1]
    assert not pair_rows[1]["missing"] and pair_rows[1]["openingStatus"] == "recognized", pair_rows[1]
    print("one opening attempt buys a frontline unit, then uses the fresh post-buy shelf to buy a different ranged unit")

    # Fifth-level advice may choose only a confirmed third copy. This is an
    # injected roster against a saved-style shelf, not a real held roster.
    promotion = shop(1)
    promotion.update({"stage": "beforePromotion", "strategy": "坚不可摧", "decisionRequestId": 16,
                      "round": 4, "money": 9, "level": 5, "upgradeCost": 9})
    promotion["observedCards"].append({"shopSlot": 4, "cost": 3, "operator": names[3],
                                       "status": "namedOperator"})
    promoted_name = names[1]
    promotion["board"]["field"] = [
        {"tile": i, "operator": promoted_name, "elite": False} for i in (1, 2)]
    promotion["board"]["purchases"] = [{"operator": promoted_name, "total": 2,
                                          "unmerged": 2, "promotions": 0}]
    wrong_count = json.loads(json.dumps(promotion, ensure_ascii=False))
    wrong_count["decisionRequestId"] = 17
    wrong_count["board"]["purchases"][0]["unmerged"] = 1
    partial_promotion = json.loads(json.dumps(promotion, ensure_ascii=False))
    partial_promotion["decisionRequestId"] = 18
    partial_promotion["completeShelf"] = False
    promotion_events = temp / "before-promotion-events.jsonl"
    promotion_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        *({"what": "StrongholdShopObservation", "details": x}
          for x in (promotion, wrong_count, partial_promotion)),
    ]) + "\n")
    promotion_output = temp / "before-promotion-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(promotion_events), str(user), str(promotion_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    promotion_rows = [json.loads(x) for x in (promotion_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [x["status"] for x in promotion_rows] == ["handoff_buy", "fallback", "fallback"], promotion_rows
    chosen = json.loads((user / "debug/stronghold/decisions/16.json").read_text())
    assert chosen["operator"] == promoted_name and chosen["cost"] == 2 and chosen["money"] == 9, chosen
    assert json.loads((user / "debug/stronghold/decisions/17.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/18.json").read_text())["kind"] == "none"
    print("fifth-level third copy receives a buy request; inconsistent roster and incomplete shelf decline")

    # PRTS says Asteria promotes with two normal copies. A prior elite must
    # not be counted as another unmerged material.
    asteria = json.loads(json.dumps(promotion, ensure_ascii=False))
    asteria["decisionRequestId"] = 116
    asteria["observedCards"][1]["operator"] = "星极"
    asteria["board"]["field"] = [{"tile": 1, "operator": "星极", "elite": False},
                                  {"tile": 2, "operator": "星极", "elite": True}]
    asteria["board"]["purchases"] = [{"operator": "星极", "total": 2,
                                         "unmerged": 1, "promotions": 1}]
    asteria_events = temp / "asteria-promotion-events.jsonl"
    asteria_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": asteria},
    ]) + "\n")
    asteria_output = temp / "asteria-promotion-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(asteria_events), str(user), str(asteria_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    asteria_rows = [json.loads(x) for x in (asteria_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [x["status"] for x in asteria_rows] == ["handoff_buy"], asteria_rows
    asteria_buy = json.loads((user / "debug/stronghold/decisions/116.json").read_text())
    assert asteria_buy["kind"] == "buy" and asteria_buy["operator"] == "星极", asteria_buy
    print("Asteria's second normal copy reaches the automatic purchase handoff")

    # After upgrading, the remaining money can buy one reviewed card from a
    # newly read level-four shelf. The roster and prices here are injected;
    # this checks the request handoff, not a real Windows purchase.
    after_upgrade = shop(1)
    after_upgrade.update({"stage": "afterUpgrade", "strategy": "坚不可摧",
                          "decisionRequestId": 19, "round": 4, "money": 3,
                          "level": 4, "upgradeCost": 9})
    after_upgrade["observedCards"].append({"shopSlot": 4, "cost": 4,
                                            "operator": names[3], "status": "namedOperator"})
    after_upgrade["board"]["field"] = [
        {"tile": "front-1", "operator": names[0], "elite": False}]
    after_upgrade["board"]["purchases"] = [
        {"operator": names[0], "total": 1, "unmerged": 1, "promotions": 0}]
    stale_after_upgrade = json.loads(json.dumps(after_upgrade, ensure_ascii=False))
    stale_after_upgrade.update({"decisionRequestId": 20, "completeShelf": False})
    unknown_after_upgrade = json.loads(json.dumps(after_upgrade, ensure_ascii=False))
    unknown_after_upgrade.update({"decisionRequestId": 21})
    unknown_after_upgrade["board"]["identitiesComplete"] = False
    after_upgrade_events = temp / "after-upgrade-events.jsonl"
    after_upgrade_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        *({"what": "StrongholdShopObservation", "details": x}
          for x in (after_upgrade, stale_after_upgrade, unknown_after_upgrade)),
    ]) + "\n")
    after_upgrade_output = temp / "after-upgrade-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(after_upgrade_events), str(user), str(after_upgrade_output),
                    str(DATA), str(recognizer)], check=True, cwd=ROOT)
    after_upgrade_rows = [json.loads(x) for x in
                          (after_upgrade_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [x["status"] for x in after_upgrade_rows] == [
        "handoff_buy", "fallback", "fallback"], after_upgrade_rows
    selected = json.loads((user / "debug/stronghold/decisions/19.json").read_text())
    assert selected["kind"] == "buy" and selected["money"] == 3, selected
    picked_card = after_upgrade["observedCards"][selected["shopSlot"]]
    assert selected["operator"] == picked_card["operator"] and selected["cost"] == picked_card["cost"]
    assert json.loads((user / "debug/stronghold/decisions/20.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/21.json").read_text())["kind"] == "none"
    print("post-upgrade remaining-funds buy receives a reviewed choice; partial shelf and roster decline")

    after_one_buy = json.loads(json.dumps(after_upgrade, ensure_ascii=False))
    after_one_buy.update({"decisionRequestId": 26, "money": 3 - selected["cost"], "refreshCost": 2,
                          "cardSource": "frameWithConfirmedVacancy",
                          "moneySource": "postActionFrame",
                          "confirmedAfterUpgradeVacancies": True})
    after_one_buy["observedCards"][selected["shopSlot"]] = {
        "shopSlot": selected["shopSlot"], "status": "empty", "empty": True}
    after_one_buy["board"]["field"].append({
        "tile": "front-2", "operator": selected["operator"], "elite": False})
    after_one_buy["board"]["purchases"] = [
        {"operator": name, "total": sum(unit["operator"] == name
                                            for unit in after_one_buy["board"]["field"]),
         "unmerged": sum(unit["operator"] == name
                         for unit in after_one_buy["board"]["field"]), "promotions": 0}
        for name in {unit["operator"] for unit in after_one_buy["board"]["field"]}]
    post_buy_events = temp / "after-upgrade-post-buy-events.jsonl"
    post_buy_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": after_one_buy},
    ]) + "\n")
    post_buy_output = temp / "after-upgrade-post-buy-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(post_buy_events), str(user), str(post_buy_output),
                    str(DATA), str(recognizer)], check=True, cwd=ROOT)
    post_buy_rows = [json.loads(x) for x in
                     (post_buy_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [x["status"] for x in post_buy_rows] == ["handoff_hold"], post_buy_rows
    assert json.loads((user / "debug/stronghold/decisions/26.json").read_text())["money"] == 3 - selected["cost"]
    print("after one reviewed purchase, the confirmed new shelf is re-evaluated and stops on hold")

    # 利滚利 may keep its balance. With a buyable card still on the shelf,
    # a speculative refresh returns to MAA until combat value is modeled.
    carry = json.loads(json.dumps(after_upgrade, ensure_ascii=False))
    carry.update({"decisionRequestId": 22, "strategy": "利滚利", "money": 6,
                  "refreshCost": 2})
    carry["board"]["field"] = [{"tile": "front-1", "operator": names[4], "elite": False}]
    carry["board"]["purchases"] = [{"operator": names[4], "total": 1,
                                      "unmerged": 1, "promotions": 0}]
    neutral = json.loads(json.dumps(carry, ensure_ascii=False))
    neutral.update({"decisionRequestId": 23, "strategy": "坚不可摧"})
    carry_events = temp / "carry-events.jsonl"
    carry_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": carry},
        {"what": "StrongholdShopObservation", "details": neutral},
    ]) + "\n")
    carry_output = temp / "carry-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(carry_events), str(user), str(carry_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    carry_rows = [json.loads(x) for x in (carry_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [row["status"] for row in carry_rows] == ["handoff_hold", "fallback"], carry_rows
    assert carry_rows[0]["decision"]["choices"][0]["kind"] == "hold", carry_rows[0]
    assert json.loads((user / "debug/stronghold/decisions/22.json").read_text())["kind"] == "hold"
    assert json.loads((user / "debug/stronghold/decisions/23.json").read_text())["kind"] == "none"
    print("carry strategy preserves five funds; speculative refresh with buyable cards stays with MAA")

    # The upgrade loop asks before spending. A six-fund shop should preserve
    # the five-fund interest threshold instead of buying a five-fund upgrade.
    before_upgrade = json.loads(json.dumps(carry, ensure_ascii=False))
    before_upgrade.update({"stage": "beforeUpgrade", "decisionRequestId": 24,
                           "upgradeCost": 5})
    affordable_upgrade = json.loads(json.dumps(before_upgrade, ensure_ascii=False))
    affordable_upgrade.update({"decisionRequestId": 25, "money": 10})
    before_upgrade_events = temp / "carry-before-upgrade-events.jsonl"
    before_upgrade_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": before_upgrade},
        {"what": "StrongholdShopObservation", "details": affordable_upgrade},
    ]) + "\n")
    before_upgrade_output = temp / "carry-before-upgrade-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(before_upgrade_events), str(user), str(before_upgrade_output),
                    str(DATA), str(recognizer)], check=True, cwd=ROOT)
    rows = [json.loads(line) for line in (before_upgrade_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert rows[0]["status"] == "handoff_hold" and rows[0]["decision"]["choices"][0]["kind"] == "hold", rows
    assert rows[1]["status"] == "handoff_upgrade" and rows[1]["decision"]["choices"][0]["kind"] == "upgrade", rows
    assert json.loads((user / "debug/stronghold/decisions/24.json").read_text())["kind"] == "hold"
    assert json.loads((user / "debug/stronghold/decisions/25.json").read_text())["kind"] == "upgrade"
    print("carry strategy holds when upgrading breaks five funds and upgrades when five remain")

    # A reviewed strategy must reach the same event-to-response handoff, not
    # merely pass the bridge's standalone decision test. The one-fund price is
    # observed on this shelf; no unobserved first-purchase discount is assumed.
    kjerag_name = next(x["name"] for x in json.loads((DATA / "operators.json").read_text())["operators"]
                       if "谢拉格" in x.get("coreCovenants", []) and
                       "charId" in extra.get(x["name"], {}))
    kjerag = maxed_shop(1, 30)
    kjerag["strategy"] = "雪域礼赠"
    kjerag["observedCards"][1].update({"operator": kjerag_name, "cost": 1})
    kjerag["board"]["field"] = [{"tile": "front-1", "operator": "霜叶", "elite": False}]
    kjerag_events = temp / "kjerag-events.jsonl"
    kjerag_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350, "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": kjerag},
    ]) + "\n")
    kjerag_output = temp / "kjerag-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(kjerag_events), str(user), str(kjerag_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    kjerag_row = json.loads((kjerag_output / "shop-decisions.jsonl").read_text().strip())
    kjerag_response = json.loads((user / "debug/stronghold/decisions/30.json").read_text())
    assert kjerag_row["status"] == "handoff_buy" and kjerag_response["kind"] == "buy", kjerag_row
    assert kjerag_response["operator"] == kjerag_name and kjerag_response["cost"] == 1, kjerag_response
    assert kjerag_row["responseMs"] < 1500, kjerag_row
    print("Kjerag strategy: one-fund observed card reaches the actionable handoff")

    # A nearly finished opening OCR should join the first shop within MAA's
    # 1.5 s reply window, even when the shop event arrives immediately.
    joining_recognizer = temp / "joining-recognizer"
    joining_recognizer.write_text("#!/usr/bin/env python3\nimport pathlib,sys,time\n"
                                  "time.sleep(0.2)\n"
                                  "pathlib.Path(sys.argv[2]).write_bytes(pathlib.Path(__file__).with_name('opening.json').read_bytes())\n")
    joining_recognizer.chmod(0o755)
    joining_events = temp / "joining-opening-events.jsonl"
    joining_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": maxed_shop(1, 29)},
    ]) + "\n")
    joining_output = temp / "joining-opening-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(joining_events), str(user), str(joining_output), str(DATA),
                    str(joining_recognizer)], check=True, cwd=ROOT)
    joined = json.loads((joining_output / "shop-decisions.jsonl").read_text().strip())
    assert joined["status"] == "handoff_buy" and joined["openingStatus"] == "recognized", joined
    assert joined["openingWaitMs"] > 0, joined
    assert joined["responseMs"] < 1500, joined
    assert json.loads((user / "debug/stronghold/decisions/29.json").read_text())["kind"] == "buy"

    # Opening OCR can also exceed MAA's reply window. Bound the wait, record
    # why this shop fell back, and let a later shop use the completed result.
    slow_recognizer = temp / "slow-recognizer"
    slow_recognizer.write_text("#!/usr/bin/env python3\nimport pathlib,sys,time\n"
                               "time.sleep(2)\n"
                               "pathlib.Path(sys.argv[2]).write_bytes(pathlib.Path(__file__).with_name('opening.json').read_bytes())\n")
    slow_recognizer.chmod(0o755)
    slow_events = temp / "slow-opening-events.jsonl"
    slow_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "details": {"attempt": 1,
            "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "replayDelayMs": 2500,
         "details": maxed_shop(1, 30)},
        {"what": "StrongholdShopObservation", "details": maxed_shop(1, 31)},
    ]) + "\n")
    slow_output = temp / "slow-opening-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(slow_events), str(user), str(slow_output), str(DATA), str(slow_recognizer)],
                   check=True, cwd=ROOT)
    slow_rows = [json.loads(line) for line in (slow_output / "shop-decisions.jsonl").read_text().splitlines()]
    opening_row = json.loads((slow_output / "opening-recognition.jsonl").read_text().strip())
    assert [row["status"] for row in slow_rows] == ["fallback", "handoff_buy"], slow_rows
    assert slow_rows[0]["openingStatus"] == "opening_pending_timeout", slow_rows[0]
    assert "开局识别还没完成" in slow_rows[0]["missing"][0], slow_rows[0]
    assert slow_rows[0]["openingWaitMs"] >= 800, slow_rows[0]
    assert type(slow_rows[0]["openingFrameAgeMs"]) is int, slow_rows[0]
    assert slow_rows[0]["responseMs"] < 1500, slow_rows[0]
    assert slow_rows[1]["openingStatus"] == "recognized", slow_rows[1]
    assert datetime.fromisoformat(slow_rows[0]["at"]) < datetime.fromisoformat(opening_row["at"]), slow_rows
    assert opening_row["recognitionMs"] >= 1900, opening_row
    assert json.loads((user / "debug/stronghold/decisions/30.json").read_text())["kind"] == "none"
    assert json.loads((user / "debug/stronghold/decisions/31.json").read_text())["kind"] == "buy"
    print(f"opening join: {joined['responseMs']} ms, timeout fallback: "
          f"{slow_rows[0]['responseMs']} ms; later shop uses completed bans")

    # A malformed but identified shop request must receive an explicit native
    # fallback promptly, rather than making MAA wait for its reply timeout.
    broken = maxed_shop(1, 32)
    broken["stage"] = {"unexpected": "object"}
    broken_events = temp / "broken-observation-events.jsonl"
    broken_events.write_text(json.dumps({"what": "StrongholdShopObservation", "details": broken},
                                        ensure_ascii=False) + "\n")
    broken_output = temp / "broken-observation-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(broken_events), str(user), str(broken_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    broken_row = json.loads((broken_output / "shop-decisions.jsonl").read_text().strip())
    broken_reply = json.loads((user / "debug/stronghold/decisions/32.json").read_text())
    assert broken_row["status"] == "replay_error" and broken_row["fallbackWritten"], broken_row
    assert broken_row["responseMs"] < 1500, broken_row
    assert broken_reply["kind"] == "none" and broken_reply["decisionRequestId"] == 32, broken_reply
    assert json.loads((broken_output / "shop-execution-summary.json").read_text())["pending"] == 1
    print("malformed identified shop request receives a bounded MAA fallback")

    # A repeated native outcome for the same request must be visible to the
    # tester. It could be harmless duplicate telemetry or a second game click;
    # either way a successful badge signal must not conceal it.
    duplicate_events = temp / "duplicate-outcome-events.jsonl"
    duplicate_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350,
         "details": {"attempt": 1, "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": maxed_shop(1, 33)},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 9,
            "decisionRequestId": 33, "stage": "maxed", "action": "buy", "result": "executed"}},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 9,
            "decisionRequestId": 33, "stage": "maxed", "action": "buy", "result": "executed"}},
    ]) + "\n")
    duplicate_output = temp / "duplicate-outcome-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(duplicate_events), str(user), str(duplicate_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    duplicate_rows = [json.loads(line) for line in
                      (duplicate_output / "shop-execution.jsonl").read_text().splitlines()]
    duplicate_summary = json.loads((duplicate_output / "shop-execution-summary.json").read_text())
    assert [row["status"] for row in duplicate_rows] == ["executed", "duplicate"], duplicate_rows
    assert duplicate_summary["executed"] == 1 and duplicate_summary["duplicate"] == 1, duplicate_summary
    assert duplicate_summary["requiresReview"] is True, duplicate_summary
    print("duplicate native outcome is counted and held for review")

    # The first action on an unaffordable six-level shelf may be a refresh,
    # but only when MAA observed the button's current price. The reply carries
    # that exact price for native revalidation before the click.
    refresh = maxed_shop(1, 70)
    refresh["money"] = 4
    refresh["refreshCost"] = 1
    for card in refresh["observedCards"][1:]:
        card["cost"] = 6
    unread_refresh = json.loads(json.dumps(refresh, ensure_ascii=False))
    unread_refresh["decisionRequestId"] = 71
    unread_refresh.pop("refreshCost")
    after_upgrade_refresh = json.loads(json.dumps(refresh, ensure_ascii=False))
    after_upgrade_refresh.update({"decisionRequestId": 72, "stage": "afterUpgrade",
                                  "level": 4, "maxed": False, "upgradeCost": 9})
    after_upgrade_refresh["observedCards"] = after_upgrade_refresh["observedCards"][:5]
    refresh_events = temp / "refresh-events.jsonl"
    refresh_events.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
        {"what": "StrongholdOpeningFrame", "replayDelayMs": 350,
         "details": {"attempt": 1, "relativePath": "debug/stronghold/opening-1.png"}},
        {"what": "StrongholdShopObservation", "details": refresh},
        {"what": "StrongholdShopDecisionOutcome", "details": {"attempt": 1, "round": 1,
            "decisionRequestId": 70, "stage": "maxed", "action": "refresh", "result": "executed"}},
        {"what": "StrongholdShopObservation", "details": unread_refresh},
        {"what": "StrongholdShopObservation", "details": after_upgrade_refresh},
    ]) + "\n")
    refresh_output = temp / "refresh-report"
    subprocess.run(["dotnet", str(badge_dll), "--replay-observation-events",
                    str(refresh_events), str(user), str(refresh_output), str(DATA), str(recognizer)],
                   check=True, cwd=ROOT)
    refresh_rows = [json.loads(line) for line in (refresh_output / "shop-decisions.jsonl").read_text().splitlines()]
    assert [row["status"] for row in refresh_rows] == ["handoff_refresh", "fallback", "handoff_refresh"], refresh_rows
    refresh_reply = json.loads((user / "debug/stronghold/decisions/70.json").read_text())
    unread_reply = json.loads((user / "debug/stronghold/decisions/71.json").read_text())
    after_upgrade_reply = json.loads((user / "debug/stronghold/decisions/72.json").read_text())
    assert refresh_reply["kind"] == "refresh" and refresh_reply["cost"] == 1 and refresh_reply["money"] == 4, refresh_reply
    assert unread_reply["kind"] == "none", unread_reply
    assert after_upgrade_reply["kind"] == "refresh" and after_upgrade_reply["cost"] == 1, after_upgrade_reply
    refresh_summary = json.loads((refresh_output / "shop-execution-summary.json").read_text())
    assert refresh_summary["executed"] == 1 and refresh_summary["pending"] == 2, refresh_summary
    print("observed refresh price reaches maxed and post-upgrade replies; unread price stays with MAA")
