#!/usr/bin/env python3
"""Crop reviewed shop tier badges into a local dataset; no game operation."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def build(manifest: Path, destination: Path) -> dict:
    try:
        from PIL import Image
    except ImportError as exc:
        raise SystemExit("需要 Pillow：uv run --with Pillow python tools/build_tier_samples.py") from exc

    root = Path(__file__).resolve().parents[1]
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise ValueError("不支持的标注格式")
    destination.mkdir(parents=True, exist_ok=True)
    samples: list[dict] = []
    matches: set[str] = set()
    preview_frames = 0
    frame_ids: set[str] = set()
    for frame in data["frames"]:
        match = frame["match"]
        frame_id = frame.get("id", match)
        if frame_id in frame_ids:
            raise ValueError(f"重复的画面标识：{frame_id}")
        frame_ids.add(frame_id)
        source_kind = frame.get("source_kind", "gameplay")
        if source_kind not in ("gameplay", "theme_preview"):
            raise ValueError(f"未知画面来源：{source_kind}")
        if source_kind == "gameplay":
            matches.add(match)
        else:
            preview_frames += 1
        source = root / frame["image"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != frame["sha256"]:
            raise ValueError(f"原图已改变，需重新核对标注：{source}")
        with Image.open(source) as image:
            for slot, card in enumerate(frame["cards"]):
                x, y, width, height = card["box"]
                if min(x, y) < 0 or min(width, height) <= 0 or x + width > image.width or y + height > image.height:
                    raise ValueError(f"卡牌标注越过原图：{source} 第 {slot + 1} 张")
                tier = card["tier"]
                if tier not in range(1, 7) or card["kind"] not in ("item", "operator"):
                    raise ValueError(f"等阶或卡牌类型无效：{source} 第 {slot + 1} 张")
                name = f"{frame_id}-{slot:02d}.png"
                image.crop((x, y, x + width, y + height)).save(destination / name)
                samples.append({"file": name, "frame": frame_id, "match": match, "source_kind": source_kind,
                                "theme": frame["theme"],
                                "tier": tier, "kind": card["kind"], "source": frame["image"], "box": card["box"]})
    index = {"version": 1, "samples": samples}
    (destination / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = Counter(sample["tier"] for sample in samples)
    themes = Counter(sample["theme"] for sample in samples)
    print(f"已生成 {len(samples)} 张等阶样本，来自 {len(matches)} 局实战、{preview_frames} 张主题预览、{len(frame_ids)} 张画面：{dict(themes)}")
    print("等阶分布：" + "、".join(f"{tier} 阶 {counts[tier]}" for tier in range(1, 7)))
    print(f"输出：{destination}")
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[1] / "data/recognition/tier_samples.json")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "out/tier-dataset")
    options = parser.parse_args()
    build(options.manifest, options.output)
