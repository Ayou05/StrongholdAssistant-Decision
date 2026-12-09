#!/usr/bin/env python3
"""Replace only BadgeNight in a checked combined Windows portable ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile

LAUNCHER = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'if "%~1"=="" (\r\n'
    '  call "Run-Patched-BadgeNight.cmd" --runs 1 --attempts 1\r\n'
    ') else (\r\n'
    '  call "Run-Patched-BadgeNight.cmd" %*\r\n'
    ')\r\n'
)
SMART_TEST_LAUNCHER = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'call "Run-Patched-BadgeNight.cmd" --runs 1 --attempts 1 --external-shop\r\n'
)
REPORT_COLLECTOR = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'call "Collect-BadgeNight-Report.cmd"\r\n'
)
README = (
    'Windows x64 便携测试合集\r\n'
    '完整解压到新文件夹。手操辅助：运行 StrongholdAssistant.exe。\r\n'
    '自动刷角标短测只用于极速模拟：先在游戏里放弃已有存档并回到卫戍活动首页。\r\n'
    '双击 Run-BadgeNight.cmd 测原有自动路线；双击 Run-Smart-BadgeNight-Test.cmd 测新的买牌与刷新判断。两个入口默认都只跑一局。\r\n'
    '以上两个启动文件都在最外层；Run-Patched-BadgeNight.cmd 位于 BadgeNight 子文件夹。\r\n'
    '自动模式和手操侧栏是独立程序；不要同时控制游戏。\r\n'
    '测试结束后双击 Collect-BadgeNight-Report.cmd，桌面会生成最新一局报告 ZIP；请连同游戏结算截图一起发送。\r\n'
    '原始报告在 %LOCALAPPDATA%\\StrongholdAssistant\\BadgeNight\\nightly-runs\\。\r\n'
    '这是待 Windows 游戏实测的候选包。\r\n'
)


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def names_of(archive: ZipFile) -> set[str]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("ZIP contains duplicate paths")
    for name in names:
        parts = name.removesuffix("/").split("/")
        if name.startswith("/") or "\\" in name or any(part in ("", ".", "..") for part in parts):
            raise ValueError(f"Unsafe ZIP path: {name}")
    return set(names)


def copy_entry(source: ZipFile, item, target: ZipFile, name: str) -> None:
    if item.is_dir():
        target.writestr(name, b"")
        return
    with source.open(item) as incoming, target.open(name, "w", force_zip64=True) as outgoing:
        shutil.copyfileobj(incoming, outgoing, 1024 * 1024)


def replace(base: Path, badge: Path, output: Path) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    with ZipFile(base) as old, ZipFile(badge) as new:
        old_names, badge_names = names_of(old), names_of(new)
        roots = {name.split("/", 1)[0] for name in old_names if name.endswith("/StrongholdAssistant.exe")}
        if len(roots) != 1:
            raise ValueError("Combined ZIP must have one portable root")
        root = roots.pop()
        prefix = f"{root}/BadgeNight/"
        if not any(name.startswith(prefix) for name in old_names):
            raise ValueError("Combined ZIP has no BadgeNight folder")
        for required in ("StrongholdAssistant.exe", "ui/index.html", "Run-BadgeNight.cmd"):
            if f"{root}/{required}" not in old_names:
                raise ValueError(f"Combined ZIP lacks {required}")
        for required in ("BadgeNight.exe", "Run-Patched-BadgeNight.cmd", "Collect-BadgeNight-Report.cmd",
                         "maa-patched/MaaCore.dll", "recognizer/OpeningRecognizer.exe",
                         "recognizer/runtimes/win-x64/native/MaaFramework.dll",
                         "recognizer/runtimes/win-x64/native/fastdeploy_ppocr_maa.dll",
                         "BUILD-RECEIPT.json"):
            if required not in badge_names:
                raise ValueError(f"BadgeNight ZIP lacks {required}")
        receipt = json.loads(new.read("BUILD-RECEIPT.json"))
        if receipt["patchedCoreSha256"] != hashlib.sha256(new.read("maa-patched/MaaCore.dll")).hexdigest():
            raise ValueError("BadgeNight receipt does not match MaaCore")
        if receipt["badgeNightSha256"] != hashlib.sha256(new.read("BadgeNight.exe")).hexdigest():
            raise ValueError("BadgeNight receipt does not match executable")
        replacement = {
            "manualBaseZip": base.name,
            "manualBaseSha256": digest(base),
            "newBadgeZip": badge.name,
            "newBadgeSha256": digest(badge),
            "badgeBuildReceipt": receipt,
            "scope": "BadgeNight folder replaced; manual executable, UI and assets retained",
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as result:
            for item in old.infolist():
                if item.filename.startswith(prefix) or item.filename in {
                    f"{root}/COMBINED-BUILD-RECEIPT.json", f"{root}/Run-BadgeNight.cmd",
                    f"{root}/COMBINED-READ-ME.txt", f"{root}/Run-Smart-BadgeNight-Test.cmd",
                }:
                    continue
                copy_entry(old, item, result, item.filename)
            for item in new.infolist():
                copy_entry(new, item, result, prefix + item.filename)
            result.writestr(f"{root}/Run-BadgeNight.cmd", LAUNCHER)
            result.writestr(f"{root}/Run-Smart-BadgeNight-Test.cmd", SMART_TEST_LAUNCHER)
            result.writestr(f"{root}/COMBINED-READ-ME.txt", README)
            if f"{root}/Collect-BadgeNight-Report.cmd" not in old_names:
                result.writestr(f"{root}/Collect-BadgeNight-Report.cmd", REPORT_COLLECTOR)
            result.writestr(f"{root}/COMBINED-BUILD-RECEIPT.json",
                            json.dumps(replacement, ensure_ascii=False, indent=2) + "\n")
    with ZipFile(output) as result, ZipFile(base) as old, ZipFile(badge) as new:
        if bad := result.testzip():
            raise ValueError(f"Combined ZIP CRC failed: {bad}")
        expected = {name for name in old_names if not name.startswith(prefix)} | {
            prefix + name for name in badge_names
        }
        expected.update({f"{root}/Run-BadgeNight.cmd", f"{root}/Run-Smart-BadgeNight-Test.cmd",
                         f"{root}/COMBINED-READ-ME.txt",
                         f"{root}/Collect-BadgeNight-Report.cmd"})
        if names_of(result) != expected:
            raise ValueError("Combined ZIP has missing or extra files")
        for item in old.infolist():
            if item.is_dir() or item.filename.startswith(prefix) or item.filename in {
                f"{root}/COMBINED-BUILD-RECEIPT.json", f"{root}/Run-BadgeNight.cmd",
                f"{root}/COMBINED-READ-ME.txt", f"{root}/Run-Smart-BadgeNight-Test.cmd",
            }:
                continue
            if result.getinfo(item.filename).CRC != item.CRC or result.getinfo(item.filename).file_size != item.file_size:
                raise ValueError(f"Manual content changed: {item.filename}")
        for item in new.infolist():
            if item.is_dir():
                continue
            combined = result.getinfo(prefix + item.filename)
            if combined.CRC != item.CRC or combined.file_size != item.file_size:
                raise ValueError(f"BadgeNight content changed: {item.filename}")
    sha = digest(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{sha}  {output.name}\n", encoding="ascii")
    return {"output": str(output), "bytes": output.stat().st_size,
            "entries": len(expected), "sha256": sha, "badge": receipt}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("badge", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(replace(args.base, args.badge, args.output), ensure_ascii=False, indent=2))
