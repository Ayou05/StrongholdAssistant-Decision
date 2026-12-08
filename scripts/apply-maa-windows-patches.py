"""Apply the reviewed MAA patch chain used by both Windows bundle builders."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches" / "maa"
MANIFEST = PATCHES / "windows-bundle-manifest.json"
RESTORE = (
    "resource/tasks/StrongholdProtocol/StrongholdProtocol.json",
    "src/MaaCore/Task/Stronghold/StrongholdProtocolTaskPlugin.cpp",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("maa_source", type=Path)
    args = parser.parse_args()
    source = args.maa_source.resolve()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    active = manifest["active"]
    absorbed = manifest["absorbedIntoCumulative"]
    names = active + absorbed
    if not active or len(names) != len(set(names)):
        raise ValueError("MAA 补丁清单为空或有重复名称")
    available = {p.name for p in PATCHES.glob(f"{manifest['baseTag']}-*.patch")}
    if set(names) != available:
        raise ValueError(
            f"MAA 补丁清单与目录不一致；未登记：{sorted(available - set(names))}；缺失：{sorted(set(names) - available)}"
        )
    for path in RESTORE:
        original = subprocess.run(
            ["git", "show", f"HEAD:{path}"], cwd=source, check=True, capture_output=True
        ).stdout
        (source / path).write_bytes(original)
    with tempfile.TemporaryDirectory(prefix="maa-reviewed-patches-") as temp:
        for name in active:
            normalized = Path(temp) / name
            normalized.write_bytes((PATCHES / name).read_bytes().replace(b"\r\n", b"\n"))
            subprocess.run(["git", "apply", "--check", str(normalized)], cwd=source, check=True)
            subprocess.run(["git", "apply", str(normalized)], cwd=source, check=True)
            print(f"已装入 {name}", flush=True)
    print(f"已装入 {len(active)} 份增量补丁；{len(absorbed)} 份历史补丁已包含在累计补丁中。", flush=True)


if __name__ == "__main__":
    main()
