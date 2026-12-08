"""Short, source-bound maintainer brief for the newest PRTS update notice."""

from __future__ import annotations

import re
from collections import defaultdict


SECTION_NAMES = (
    "盟约调整", "策略调整", "预设干员调整", "干员名单调整", "干员特质调整",
    "装备调整", "敌人出场调整", "模式参数调整",
)
OPERATOR = re.compile(r"^\[([ⅠⅡⅢⅣⅤⅥ])阶\]([^【：\s]+)")


def newest_notice(text: str, covenant_names: set[str]) -> dict[str, object] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    dates = [i for i, line in enumerate(lines) if re.match(r"^20\d{2}/\d{2}/\d{2}\b", line)]
    if not dates:
        return None
    start = dates[0]
    end = dates[1] if len(dates) > 1 else len(lines)
    section = ""
    groups: dict[str, list[str]] = defaultdict(list)
    kind = ""
    trait_name = ""
    trait_detail: list[str] = []

    def finish_trait() -> None:
        nonlocal trait_name, trait_detail
        if trait_name:
            detail = " ".join(trait_detail)
            if "层数" in detail or "叠加" in detail:
                groups["叠层相关"].append(trait_name)
            if any(word in detail for word in ("资金", "刷新", "售出价格")):
                groups["经济相关"].append(trait_name)
        trait_name, trait_detail = "", []

    for line in lines[start + 1:end]:
        if line.rstrip("：:") in SECTION_NAMES:
            finish_trait()
            heading = line.rstrip("：:")
            section = "干员盟约调整" if heading == "盟约调整" and section in ("预设干员调整", "干员名单调整") else heading
            kind = ""
            continue
        if section in ("预设干员调整", "干员名单调整") and line in ("新增：", "轮替："):
            kind = line.rstrip("：")
            continue
        if section == "盟约调整":
            for name in sorted(covenant_names, key=len, reverse=True):
                if line.startswith(name) and (len(line) == len(name) or line[len(name)] in "<：:"):
                    groups["盟约"].append(name)
                    break
        elif section == "策略调整":
            if match := re.match(r"^([^【：\s<]{1,16})【[^】]+】", line):
                groups["策略"].append(match.group(1))
        elif section == "干员盟约调整":
            if match := re.match(r"^[ⅠⅡⅢⅣⅤⅥ]\s+([^\s]+)", line):
                groups["盟约归属"].append(match.group(1))
        elif section in ("预设干员调整", "干员名单调整", "干员特质调整", "装备调整"):
            if match := OPERATOR.match(line):
                if section == "干员特质调整":
                    finish_trait()
                    trait_name = match.group(2)
                    trait_detail.append(line)
                label = ("新增干员" if kind == "新增" else "轮替干员" if kind == "轮替" else
                         "特质" if section == "干员特质调整" else "装备" if section == "装备调整" else "盟约归属")
                groups[label].append(match.group(2))
            elif section == "干员特质调整" and trait_name:
                trait_detail.append(line)
        elif section == "敌人出场调整":
            if line.startswith(("新增", "移除", "调整")):
                groups["敌人"].append(line)
        elif section == "模式参数调整":
            if line.startswith("调整"):
                groups["模式"].append(line)
    finish_trait()
    return {
        "title": lines[start],
        "hasUnknownValues": any("?" in line or "？" in line for line in lines[start:end]),
        "groups": {label: list(dict.fromkeys(names)) for label, names in groups.items()},
    }
