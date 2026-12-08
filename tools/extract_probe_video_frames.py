#!/usr/bin/env python3
"""Extract a few local review frames from a recorded MAA game, aligned to its round ledger."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path


def extract(run_dir: Path) -> list[str]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    ledger = json.loads((run_dir / "round-ledger.json").read_text(encoding="utf-8"))
    video = run_dir / summary.get("video_file", "gameplay.mp4")
    if not video.is_file() or not summary.get("video_started_at"):
        raise ValueError("缺少录像或录像起始时间")
    start = datetime.fromisoformat(summary["video_started_at"])
    destination = run_dir / "video-review-frames"
    destination.mkdir(exist_ok=True)
    written: list[str] = []
    for round_info in ledger["rounds"]:
        ready = round_info.get("ready_at")
        ended = round_info.get("ended_at")
        if not ready or not ended:
            continue
        ready_time = datetime.fromisoformat(ready)
        end_time = datetime.fromisoformat(ended)
        if end_time <= ready_time:
            continue
        midpoint = ready_time + (end_time - ready_time) / 2
        points = {
            "placement": ready_time - timedelta(seconds=1),
            "battle": midpoint,
            "late": end_time - timedelta(seconds=3),
        }
        for label, when in points.items():
            offset = (when - start).total_seconds()
            if offset < 0:
                continue
            name = f"attempt-{round_info['attempt']:02d}-round-{round_info['round']:02d}-{label}.png"
            output = destination / name
            result = subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{offset:.3f}",
                 "-i", str(video), "-frames:v", "1", "-y", str(output)],
                capture_output=True, text=True, timeout=30, check=False,
            )
            if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
                raise ValueError(f"无法截取录像 {name}: {result.stderr.strip()[:150]}")
            written.append(str(output.relative_to(run_dir)))
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    print("\n".join(extract(parser.parse_args().run_dir)))
