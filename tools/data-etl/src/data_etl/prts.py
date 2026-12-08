from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from lxml import html

from .client import SourceError
from .review import PARSER_VERSION, ReviewBundle


TIER_NUMBERS = {"Ⅰ": 1, "Ⅱ": 2, "Ⅲ": 3, "Ⅳ": 4, "Ⅴ": 5, "Ⅵ": 6}
CATEGORIES = {"持续叠加", "单次叠加", "整备能力", "作战能力", "特异化"}
NEVER_BANNED = {"协防干员", "独行", "绝技"}


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def provisional_id(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def load_crosswalk(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SourceError(f"crosswalk not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_html(path: Path) -> html.HtmlElement:
    if not path.is_file():
        raise SourceError(f"saved HTML not found: {path}")
    document = html.fromstring(path.read_bytes())
    for node in document.xpath("//style|//script"):
        node.drop_tree()
    return document


def text_of(node: html.HtmlElement) -> str:
    return normalize_text(node.text_content())


def provenance(source: dict[str, Any], excerpt: str, status: str = "verified") -> dict[str, Any]:
    return {
        "source": source,
        "excerpt": excerpt,
        "confidence": "high" if status == "verified" else "low",
        "verificationStatus": status,
    }


def _crosswalk_entry(
    crosswalk: dict[str, Any],
    kind: str,
    name: str,
    prefix: str,
    source_value: str,
) -> dict[str, Any]:
    entry = crosswalk.get(kind, {}).get(name)
    if entry:
        return entry
    return {
        "stableId": provisional_id(prefix, source_value),
        "sourceId": None,
        "name": name,
        "aliases": [name],
    }


def _parse_gain(value: str) -> int:
    patterns = (
        r"层数\s*\+(\d+)",
        r"转化\s*(\d+)\s*层",
        r"叠加\s*(\d+)\s*层",
        r"\+(\d+)\s*层",
    )
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return int(match.group(1))
    return 0


def _position_rules(value: str) -> list[str]:
    rules: list[str] = []
    if "吞噬" in value:
        rules.append("devour-chain")
    if any(token in value for token in ("身前", "身后", "同一行")):
        rules.append("relative-position")
    if "攻击范围内每有一名敌人被击倒" in value:
        rules.append("enemy-kill-in-range")
    if ("攻击范围内" in value and "友" in value) or ("周围" in value and "友" in value):
        rules.append("ally-coverage")
    return rules or ["none"]


def parse_operators(
    bundle: ReviewBundle,
    crosswalk: dict[str, Any],
) -> list[dict[str, Any]]:
    source = bundle.source_ref("operator-database")
    operators: list[dict[str, Any]] = []
    for raw in bundle.extracts.get("operators", []):
        name = str(raw["name"])
        entry = _crosswalk_entry(crosswalk, "operators", name, "prts-op", str(raw["url"]))
        tier_raw = str(raw.get("tier", ""))
        tier_match = re.match(r"([ⅠⅡⅢⅣⅤⅥ])阶", tier_raw)
        tier = tier_match.group(1) if tier_match else ""
        tier_num = TIER_NUMBERS.get(tier, 0)
        covenant_names = [line.strip() for line in str(raw.get("covenants", "")).splitlines() if line.strip()]
        covenant_ids = [
            _crosswalk_entry(crosswalk, "covenants", covenant, "prts-cov", covenant)["stableId"]
            for covenant in covenant_names
        ]
        core_ids = [
            _crosswalk_entry(crosswalk, "covenants", covenant, "prts-cov", covenant)["stableId"]
            for covenant in covenant_names
            if crosswalk.get("covenants", {}).get(covenant, {}).get("kind") == "core"
        ]
        trait_text = str(raw.get("traits", ""))
        lines = trait_text.splitlines()
        category = lines[0].strip() if lines and lines[0].strip() in CATEGORIES else ""
        body = "\n".join(lines[1:]).strip() if category else trait_text.strip()
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        first = paragraphs[0] if paragraphs else ""
        second = paragraphs[1] if len(paragraphs) > 1 else first
        gain = _parse_gain(first)
        elite_gain = _parse_gain(second)
        trigger_match = re.search(r"<([^>]+)>", body)
        purchase = re.search(r"购买价格(?:为)?\s*(\d+)", body)
        sell = re.search(r"(?:售出价格|出售价格)(?:为)?\s*(\d+)", body)
        avatar_url = entry.get("avatarUrl")
        avatar = (
            {
                "url": avatar_url,
                "source": "closure",
                "verificationStatus": "pending",
            }
            if avatar_url
            else None
        )
        operators.append(
            {
                "id": entry["stableId"],
                "name": name,
                "tier": tier,
                "tierNum": tier_num,
                "covenantIds": covenant_ids,
                "coreCovenantIds": core_ids,
                "category": category,
                "trigger": trigger_match.group(1) if trigger_match else "",
                "trait": body,
                "gain": gain,
                "eliteGain": elite_gain,
                "gainMode": "parsed" if gain > 0 else "none",
                "benchEffective": "整备区也生效" in body or "整备区生效" in body,
                "purchasePrice": int(purchase.group(1)) if purchase else None,
                "sellPrice": int(sell.group(1)) if sell else None,
                "positionRules": _position_rules(body),
                "avatar": avatar,
                "gameId": entry.get("sourceId"),
                "englishCode": entry.get("englishCode"),
                "aliases": entry.get("aliases", [name]),
                "provenance": {"name": provenance(source, name), "trait": provenance(source, body)},
            }
        )
    return operators


def parse_covenants(
    bundle: ReviewBundle,
    crosswalk: dict[str, Any],
    operators: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    source = bundle.source_ref("covenant-report")
    operator_ids = {operator["name"]: operator["id"] for operator in operators}
    covenants: list[dict[str, Any]] = []
    for index, raw in enumerate(bundle.extracts.get("covenants", [])):
        name = str(raw["name"])
        entry = _crosswalk_entry(crosswalk, "covenants", name, "prts-cov", name)
        kind = entry.get("kind") or ("core" if index < 10 else "support")
        effect = str(raw.get("text", ""))
        thresholds = [
            {"stacks": int(match.group(1)), "effect": normalize_text(match.group(0))}
            for match in re.finditer(r"(?:每叠加|达到)\s*(\d+)\s*层", effect)
        ]
        member_ids = [
            operator_ids[str(member["name"])]
            for member in raw.get("members", [])
            if str(member["name"]) in operator_ids
        ]
        covenants.append(
            {
                "id": entry["stableId"],
                "name": name,
                "kind": kind,
                "activation": int(raw.get("activationRequired") or 0),
                "effect": effect,
                "formula": None,
                "memberIds": member_ids,
                "bannable": name not in NEVER_BANNED,
                "thresholds": thresholds,
                "iconUrl": None,
                "provenance": {"name": provenance(source, name), "effect": provenance(source, effect)},
            }
        )
    return covenants


def _strategy_mode(text: str) -> str:
    passive = "被动效果" in text
    active = "点击使用" in text or "拖拽使用" in text
    if "效果替换" in text or "效果改为" in text:
        return "transform"
    if passive and active:
        return "mixed"
    if active:
        return "active"
    return "passive"


def _strategy_modifiers(text: str) -> list[str]:
    modifiers: set[str] = set()
    if "资金可以继承" in text or "剩余的资金" in text:
        modifiers.add("retains-gold")
    if "刷新" in text and ("优先" in text or "必定包含" in text):
        modifiers.add("rewrites-refresh-pool")
    if "购买价" in text or "售价" in text or "售出价格" in text:
        modifiers.add("rewrites-price")
    if "层数+" in text or "层数 +" in text:
        modifiers.add("produces-layers")
    if "资金" in text:
        modifiers.add("economy")
    if "装备" in text:
        modifiers.add("equipment")
    if any(token in text for token in ("攻击力", "生命", "伤害", "攻击速度")):
        modifiers.add("combat")
    if "召唤" in text or "获得1名" in text or "获得一名" in text:
        modifiers.add("summon")
    return sorted(modifiers)


def _strategy_domain(modifiers: list[str]) -> str:
    for domain in ("economy", "probability", "production", "equipment", "combat", "utility"):
        if domain in modifiers:
            return domain
    return "utility"


def _strategy_identity(text: str) -> tuple[str, str] | None:
    # PRTS has used both "阿米娅 发起【众志合一】" and
    # "阿米娅 初始生命值 25【众志合一】" as strategy table headings.
    match = re.search(r"^(.*?)\s*(?:发起\s*)?(?:初始生命值\s*\d+\s*)?【([^】]+)】", text)
    if not match:
        return None
    initiator = re.sub(r"\s*(?:发起|初始生命值\s*\d+)\s*$", "", match.group(1)).strip()
    name = match.group(2).strip()
    return (initiator, name) if initiator and name else None


def parse_strategies(
    bundle: ReviewBundle,
    crosswalk: dict[str, Any],
    covenants: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    source = bundle.source_ref("strategy-report")
    document = load_html(bundle.page_path("strategy-report", "html"))
    tables = document.xpath('//div[contains(@class,"mw-parser-output")]//table')
    covenant_by_name = {covenant["name"]: covenant for covenant in covenants}
    strategies: list[dict[str, Any]] = []
    for table in tables:
        text = text_of(table)
        identity = _strategy_identity(text)
        if not identity:
            continue
        initiator, name = identity
        entry = _crosswalk_entry(crosswalk, "strategies", name, "prts-strategy", name)
        headings = table.xpath('preceding::*[self::h2 or self::h3][1]/text()')
        section = headings[0] if headings else ""
        kind = "covenant" if "盟约型" in section else "general"
        target_names = [covenant_name for covenant_name in covenant_by_name if f"【{covenant_name}】" in text]
        target = covenant_by_name[target_names[0]] if target_names else None
        hp = re.search(r"初始生命值\s*(\d+)", text)
        cost = re.search(r"消耗\s*(\d+)", text)
        cooldown = re.search(r"冷却\s*(\d+)\s*回合", text)
        per_round = re.search(r"每回合限\s*(\d+)\s*次", text)
        per_match = re.search(r"每场模拟限\s*(\d+)\s*次", text)
        unlock_lines = [line.strip() for line in text.split("。") if "解锁" in line]
        modifiers = _strategy_modifiers(text)
        effect_start = text.find("初始生命值")
        effect = text[effect_start:] if effect_start >= 0 else text
        effect = re.sub(
            rf"^(初始生命值\s*\d+)\s*【{re.escape(name)}】\s*",
            r"\1",
            effect,
            count=1,
        )
        strategies.append(
            {
                "id": entry["stableId"],
                "name": name,
                "initiator": initiator,
                "kind": kind,
                "mode": _strategy_mode(text),
                "targetCovenantId": target["id"] if target else None,
                "initialHp": int(hp.group(1)) if hp else None,
                "cost": int(cost.group(1)) if cost else 0,
                "cooldown": int(cooldown.group(1)) if cooldown else None,
                "usesPerRound": int(per_round.group(1)) if per_round else None,
                "usesPerMatch": int(per_match.group(1)) if per_match else None,
                "unlockCondition": normalize_text("。".join(unlock_lines)) if unlock_lines else None,
                "effect": effect,
                "text": text,
                "modifiers": modifiers,
                "effects": [
                    {
                        "id": f"{entry['stableId']}:{modifiers[0] if modifiers else 'utility'}",
                        "domain": _strategy_domain(modifiers),
                        "operation": "strategy-text-rule",
                        "target": target["id"] if target else None,
                        "params": {
                            "cost": int(cost.group(1)) if cost else 0,
                            "cooldown": int(cooldown.group(1)) if cooldown else None,
                        },
                        "conditions": unlock_lines,
                    }
                ],
                "modelStatus": "typed-deferred",
                "provenance": {"name": provenance(source, name), "effect": provenance(source, effect)},
            }
        )
    return strategies


def parse_equipment(bundle: ReviewBundle) -> list[dict[str, Any]]:
    source = bundle.source_ref("equipment-database")
    document = load_html(bundle.page_path("equipment-database", "html"))
    tables = document.xpath('//div[contains(@class,"mw-parser-output")]//table')
    equipment: list[dict[str, Any]] = []
    for table in tables:
        rows = table.xpath(".//tr")
        if not rows:
            continue
        first_cells = [text_of(cell) for cell in rows[0].xpath("./th|./td")]
        if len(first_cells) < 2:
            continue
        tier_match = re.match(r"([ⅠⅡⅢⅣⅤⅥ])阶", first_cells[0])
        if not tier_match:
            continue
        tier = tier_match.group(1)
        name = first_cells[1].replace("不会合并为进阶品质", "").strip()
        price_row = next(
            (
                [text_of(cell) for cell in row.xpath("./th|./td")]
                for row in rows
                if row.xpath("./th|./td") and re.fullmatch(r"\d+", text_of(row.xpath("./th|./td")[0]))
            ),
            None,
        )
        if not price_row or len(price_row) < 2:
            continue
        price = int(price_row[0])
        effect = price_row[1]
        advanced = None
        if "【进阶】" in effect:
            effect, advanced = effect.split("【进阶】", 1)
            effect = effect.replace("【基础】", "").strip()
            advanced = advanced.strip()
        equipment.append(
            {
                "id": provisional_id("prts-equipment", name),
                "name": name,
                "tier": tier,
                "price": price,
                "effect": effect,
                "advancedEffect": advanced,
                "merges": "不会合并为进阶品质" not in first_cells[1],
                "provenance": {"name": provenance(source, name), "effect": provenance(source, price_row[1])},
            }
        )
    return equipment


def parse_enemies(bundle: ReviewBundle) -> list[dict[str, Any]]:
    source = bundle.source_ref("enemy-database")
    document = load_html(bundle.page_path("enemy-database", "html"))
    tables = document.xpath('//div[contains(@class,"mw-parser-output")]//table')
    enemies: dict[str, dict[str, Any]] = {}

    if tables:
        rows = tables[0].xpath(".//tr")
        headers = [text_of(cell) for cell in rows[1].xpath("./th|./td")] if len(rows) > 1 else []
        for row in rows[2:]:
            cells = [text_of(cell) for cell in row.xpath("./th|./td")]
            if not cells or not cells[0]:
                continue
            name = cells[0]
            attributes = {header: cells[index] for index, header in enumerate(headers) if index < len(cells)}
            enemies[name] = {
                "id": provisional_id("prts-enemy", name),
                "name": name,
                "category": "leader",
                "attributes": attributes,
                "provenance": {"name": provenance(source, name)},
            }

    if len(tables) > 2:
        for row in tables[2].xpath(".//tr"):
            cells = [text_of(cell) for cell in row.xpath("./th|./td")]
            if not cells:
                continue
            category = cells[0]
            for link in row.xpath(".//a[@title]"):
                name = link.get("title") or ""
                if not name or name in enemies:
                    continue
                enemies[name] = {
                    "id": provisional_id("prts-enemy", name),
                    "name": name,
                    "category": category,
                    "attributes": {},
                    "provenance": {"name": provenance(source, name)},
                }
    return list(enemies.values())


def parse_pending_updates(bundle: ReviewBundle) -> list[dict[str, Any]]:
    lines = [line.strip() for line in bundle.page_text("update-log").splitlines() if line.strip()]
    generated_date = datetime.fromisoformat(bundle.generated_at.replace("Z", "+00:00")).date()
    pending: list[dict[str, Any]] = []
    headings = [(index, match) for index, line in enumerate(lines)
                if (match := re.search(r"(20\d{2}/\d{2}/\d{2})", line))]
    for position, (index, match) in enumerate(headings):
        update_date = datetime.strptime(match.group(1), "%Y/%m/%d").date()
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        section = lines[index:end]
        unknown_values = any("?" in line or "？" in line for line in section)
        # Only the newest past notice can still require action. A known-value
        # notice remains pending until the relevant structured PRTS pages have
        # been edited on or after its date; the calendar alone never clears it.
        if update_date < generated_date and position != 0:
            continue
        awaiting_sources = _notice_unsynced_sources(bundle, section, update_date)
        if update_date <= generated_date and not unknown_values and not awaiting_sources:
            continue
        evidence = "\n".join(section[:5])
        pending.append(
            {
                "date": match.group(1),
                "title": lines[index],
                "evidence": evidence,
                "status": ("pending-values" if unknown_values else
                           "scheduled" if update_date > generated_date else "awaiting-source-sync"),
                "awaitingSources": awaiting_sources if update_date <= generated_date and not unknown_values else [],
            }
        )
    if bundle.comparison.get("prts", {}).get("pendingUpdate") and not pending:
        pending.append(
            {
                "date": "unknown",
                "title": "PRTS 已列出待更新内容",
                "evidence": "comparison.json pendingUpdate=true",
                "status": "pending-values",
            }
        )
    return pending


def parse_maps(bundle: ReviewBundle) -> list[dict[str, Any]]:
    """Capture PRTS battlefield availability as review data, not wave rules."""
    if not any(page["id"] == "battlefield-index" for page in bundle.manifest["pages"]):
        return []
    source = bundle.source_ref("battlefield-index")
    document = load_html(bundle.page_path("battlefield-index", "html"))
    maps: list[dict[str, Any]] = []
    for heading in document.xpath("//h2"):
        label = text_of(heading)
        match = re.fullmatch(r"#(\d{2})", label)
        if not match:
            continue
        section = heading.getparent().getnext()
        if section is None or section.tag != "ul":
            raise SourceError(f"PRTS 战场 {label} 的适用范围未找到")
        availability = [text_of(item) for item in section.xpath("./li")]
        if not availability or not any("地图" in line for line in availability):
            raise SourceError(f"PRTS 战场 {label} 的适用范围未读出")
        maps.append({
            "id": f"prts-map-{match.group(1)}",
            "name": label,
            "availability": availability,
            "provenance": {"availability": provenance(source, "\n".join(availability))},
        })
    if not maps:
        raise SourceError("PRTS 战场一览没有读出地图；保留上一次候选")
    return maps


def _notice_unsynced_sources(bundle: ReviewBundle, section: list[str], update_date: date) -> list[str]:
    # These pages feed the reviewable catalog. Enemy waves, economy and mode
    # rules have separate blockers and must not silently clear through this gate.
    source_sections = {
        "盟约调整": "covenant-report",
        "策略调整": "strategy-report",
        "预设干员调整": "operator-database",
        "干员名单调整": "operator-database",
        "干员特质调整": "operator-database",
        "装备调整": "equipment-database",
    }
    needed = {source_sections[line.rstrip("：:")] for line in section if line.rstrip("：:") in source_sections}
    if not needed:
        return ["unclassified-update"]
    waiting: list[str] = []
    for page_id in sorted(needed):
        try:
            modified = bundle.page(page_id).get("lastModified") or ""
        except SourceError:
            waiting.append(page_id)
            continue
        match = re.search(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", modified)
        if not match or date(*map(int, match.groups())) < update_date:
            waiting.append(page_id)
    return waiting


def parse_review(
    bundle: ReviewBundle,
    crosswalk: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    operators = parse_operators(bundle, crosswalk)
    covenants = parse_covenants(bundle, crosswalk, operators)
    strategies = parse_strategies(bundle, crosswalk, covenants)
    entities = {
        "operators": operators,
        "covenants": covenants,
        "strategies": strategies,
        "equipment": parse_equipment(bundle),
        "enemies": parse_enemies(bundle),
        "maps": parse_maps(bundle),
        "waves": [],
    }
    source_refs = [bundle.source_ref(str(page["id"])) for page in bundle.manifest["pages"]]
    return entities, source_refs
