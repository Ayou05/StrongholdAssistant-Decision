"""Replay hand-labelled shop frames against a built MAA shop reader.

Example:
  python3 tools/tests/check-maa-theme-tiers.py \
    --maa-source ../MaaAssistantArknights-Stronghold \
    --resource /tmp/maa-tier-resource-test
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CARD = re.compile(r"^  x=\d+ cost=-?\d+ tier=(\d+)", re.MULTILINE)
MIN_MATCHED = {"closure": 8, "terminal": 14, "ursus": 5}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maa-source", type=Path, required=True)
    parser.add_argument("--resource", type=Path, required=True)
    args = parser.parse_args()
    maa = args.maa_source.resolve()
    resource = args.resource.resolve()
    labels = json.loads((ROOT / "data/recognition/tier_samples.json").read_text())
    counts: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    skipped: list[str] = []

    for frame in labels["frames"]:
        image = ROOT / frame["image"]
        if not image.is_file():
            skipped.append(f"{frame['id']}: 原图不存在")
            continue
        result = subprocess.run(
            [
                sys.executable, str(maa / "tools/maa_core_eval.py"),
                "--mode", "stronghold_shop", "--dll-dir", str(maa / "build/bin/Debug"),
                "--resource", str(resource), "--user-dir", "/tmp/maa-theme-tier-replay",
                str(image),
            ],
            cwd=maa, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            check=False,
        )
        if result.returncode:
            print(result.stdout[-1200:], file=sys.stderr)
            print(f"无法复放 {frame['id']}", file=sys.stderr)
            return 2
        predicted = [int(value) for value in CARD.findall(result.stdout)]
        expected = [card["tier"] for card in frame["cards"]]
        if len(predicted) != len(expected):
            skipped.append(f"{frame['id']}: 读到 {len(predicted)}/{len(expected)} 格，不能逐格对照")
            continue
        for slot, (actual, wanted) in enumerate(zip(predicted, expected)):
            if actual == wanted:
                counts[frame["theme"]]["correct"] += 1
            elif actual == 0:
                counts[frame["theme"]]["unknown"] += 1
            else:
                counts[frame["theme"]]["wrong"] += 1
                print(f"错误：{frame['id']} 第 {slot + 1} 格，读成 {actual}，标签是 {wanted}")

    for theme in MIN_MATCHED:
        c = counts[theme]
        print(f"{theme}: 正确 {c['correct']}，未知 {c['unknown']}，错误 {c['wrong']}")
    print(f"未能逐格对照的画面：{len(skipped)} 张")
    for item in skipped:
        print(f"  {item}")
    if any(counts[t]["correct"] < minimum or counts[t]["unknown"] or counts[t]["wrong"]
           for t, minimum in MIN_MATCHED.items()):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
