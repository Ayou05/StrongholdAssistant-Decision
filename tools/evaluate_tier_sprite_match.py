#!/usr/bin/env python3
"""Evaluate locally extracted game tier sprites on reviewed shop crops.

The sprites stay in ignored out/game-assets. This diagnostic does not publish
game art or train on the evaluation frames.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def evaluate(index: Path, sprite_root: Path, matches: set[str] | None = None) -> int:
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise SystemExit("需要 OpenCV 和 NumPy：uv run --with opencv-python python tools/evaluate_tier_sprite_match.py") from exc

    samples = json.loads(index.read_text(encoding="utf-8"))["samples"]
    templates: dict[str, dict[int, tuple]] = {}
    for theme in ("terminal", "closure", "ursus"):
        templates[theme] = {}
        for tier in range(1, 7):
            path = sprite_root / theme / f"chess_level_icon_{tier}.png"
            raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if raw is None or raw.ndim != 3 or raw.shape[2] != 4:
                raise ValueError(f"缺少带透明通道的本机等阶素材：{path}")
            templates[theme][tier] = (raw[:, :, :3], raw[:, :, 3])

    counts: dict[str, Counter] = {}
    errors: list[str] = []
    for sample in samples:
        if sample["source_kind"] != "gameplay" or (matches and sample["match"] not in matches):
            continue
        crop = cv2.imread(str(index.parent / sample["file"]), cv2.IMREAD_COLOR)
        if crop is None:
            raise ValueError(f"缺少角标裁图：{sample['file']}")
        scores: list[tuple[float, int]] = []
        for tier, (sprite, alpha) in templates[sample["theme"]].items():
            for scale in np.arange(0.85, 1.66, 0.05):
                width = round(sprite.shape[1] * scale)
                height = round(sprite.shape[0] * scale)
                if width > crop.shape[1] or height > crop.shape[0]:
                    continue
                size = (width, height)
                templ = cv2.resize(sprite, size, interpolation=cv2.INTER_LINEAR)
                mask = cv2.resize(alpha, size, interpolation=cv2.INTER_LINEAR)
                score = cv2.matchTemplate(crop, templ, cv2.TM_CCORR_NORMED, mask=mask)
                scores.append((float(np.nanmax(score)), tier))
        if not scores:
            raise ValueError(f"没有可匹配的等阶模板：{sample['file']}")
        score, predicted = max(scores)
        stats = counts.setdefault(sample["theme"], Counter())
        stats["total"] += 1
        stats["correct"] += predicted == sample["tier"]
        if predicted != sample["tier"]:
            errors.append(f"{sample['file']}: 实际 {sample['tier']}，预测 {predicted}，得分 {score:.3f}")
    for theme, count in sorted(counts.items()):
        print(f"{theme}: {count['correct']}/{count['total']}")
    print(f"合计：{sum(c['correct'] for c in counts.values())}/{sum(c['total'] for c in counts.values())}")
    if errors:
        print("误判：")
        print("\n".join(errors))
    print("仅是离线角标匹配；不验证卡位、姓名、费用、购买或独立实战成功率。")
    return 0


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=root / "out/tier-dataset/index.json")
    parser.add_argument("--sprites", type=Path, default=root / "out/game-assets/tier-sprites")
    parser.add_argument("--match", action="append", help="只评价指定完整对局，可重复传入")
    options = parser.parse_args()
    raise SystemExit(evaluate(options.index, options.sprites, set(options.match) if options.match else None))
