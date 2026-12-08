#!/usr/bin/env python3
"""Compare the real opening recognizer against saved, hand-checked covenant screens."""

import json
import pathlib
import subprocess
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROJECT = ROOT / "src/StrongholdAssistant.OpeningRecognizer"
SAMPLES = ROOT / "src/StrongholdAssistant.Tests/TestData"
EXPECTED = {
    "ban-sample-2-1920x1080.png": (
        {"维多利亚", "阿戈尔", "叙拉古", "乌萨斯", "莱塔尼亚"},
        {"精准", "助力", "不屈", "聚合", "奥术"},
    ),
    "user-ban-1-1920x1080.png": (set(), {"迅捷", "不屈"}),
    "user-ban-2-1920x1080.png": (set(), {"迅捷", "不屈"}),
    "user-ban-3-xianjing-1936x1119.png": (
        {"维多利亚", "叙拉古", "卡西米尔", "乌萨斯", "莱塔尼亚"},
        {"迅捷", "灵巧", "远见", "突袭", "聚合"},
    ),
}

subprocess.run(["dotnet", "build", str(PROJECT), "-p:UseAppHost=false", "-v:q",
                "-clp:ErrorsOnly"], check=True, cwd=ROOT)
dll = PROJECT / "bin/Debug/net8.0-windows/OpeningRecognizer.dll"
with tempfile.TemporaryDirectory(prefix="stronghold-opening-check-") as directory:
    for filename, (expected_core, expected_extra) in EXPECTED.items():
        output = pathlib.Path(directory) / (filename + ".json")
        start = time.monotonic()
        process = subprocess.run(["dotnet", str(dll), str(SAMPLES / filename), str(output),
                                  str(ROOT / "data")], cwd=ROOT, capture_output=True, text=True)
        result = json.loads(output.read_text()) if output.exists() else {}
        recognized = result.get("result") or {}
        core = {row["Name"] for row in recognized.get("CoreCovenants", []) if row["IsBanned"]}
        extra = {row["Name"] for row in recognized.get("AdditionalCovenants", []) if row["IsBanned"]}
        ok = process.returncode == 0 and result.get("failure") is None \
            and core == expected_core and extra == expected_extra
        print(f"{filename}: {'PASS' if ok else 'FAIL'} ({time.monotonic() - start:.2f}s)")
        if not ok:
            raise AssertionError({"sample": filename, "failure": result.get("failure"),
                                  "core_difference": sorted(core ^ expected_core),
                                  "extra_difference": sorted(extra ^ expected_extra),
                                  "stderr_tail": process.stderr[-500:]})
