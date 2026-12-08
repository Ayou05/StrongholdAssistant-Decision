#!/usr/bin/env python3
"""Replay archived full game frames through MAA's real refresh-price OCR."""

import argparse
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
FRAMES = {
    "docs/testing/evidence/maa-closure-level12-20261203-first-shop.png": "1",
    "docs/testing/evidence/maa-closure-shop-no-buy.png": "1",
    "docs/testing/evidence/maa-closure-speedy-20261203-first-shop.png": "1",
    "docs/testing/evidence/maa-terminal-shop-capture.png": "1",
    "docs/testing/evidence/maa-ursus-shop-no-buy.png": "1",
    "docs/testing/evidence/speedy-paired-20261202-first-shop.png": "1",
    "src/StrongholdAssistant.Tests/TestData/shop-ui100-2000x1125.png": "1",
    "src/StrongholdAssistant.Tests/TestData/shop-ursus-live-20261201.png": "1",
    "docs/testing/evidence/speedy-paired-20261202-opening.png": "missing",
    "docs/testing/evidence/speedy-paired-20261202-strategy.png": "missing",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True,
                        help="MAA build/bin/Debug/stronghold_ocr_probe")
    parser.add_argument("--resource-root", type=Path, required=True,
                        help="package root containing resource/ OCR models and this branch's task JSON")
    args = parser.parse_args()
    failures = []
    for relative, expected in FRAMES.items():
        result = subprocess.run([str(args.probe.resolve()), str(args.resource_root.resolve()),
                                 str(ROOT / relative), expected], capture_output=True, text=True)
        observed = next((line for line in result.stdout.splitlines()
                         if line.startswith("refresh_cost=")), "no OCR result")
        print(f"{'PASS' if result.returncode == 0 else 'FAIL'} {relative}: {observed}")
        if result.returncode:
            failures.append(relative)
    print(f"{len(FRAMES) - len(failures)}/{len(FRAMES)} archived frames matched")
    if failures:
        print("These frames need visual review:", ", ".join(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
