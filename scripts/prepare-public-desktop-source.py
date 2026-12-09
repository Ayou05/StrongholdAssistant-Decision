#!/usr/bin/env python3
"""Export a clean, buildable desktop-source snapshot from committed HEAD.

This creates a new directory only. It never publishes or modifies the source
repository. Game art and data are retained under their own attribution; player
recordings, screenshots, test fixtures, deployment files and Git history are not.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile


ROOT_FILES = {
    ".gitignore", "ASSETS.md", "Directory.Build.props", "LICENSE",
    "LICENSE.upstream", "NOTICE", "StrongholdAssistant.sln",
    "branding/icon.ico",
    ".github/workflows/maa-patched-windows.yml",
    ".github/workflows/opening-runtime-smoke.yml",
}
SOURCE_ROOTS = (
    "data/", "scripts/", "tools/", "patches/maa/", "installer/",
    "third_party_licenses/", "src/ASPAssistant.Core/",
    "src/StrongholdAssistant.Host/", "src/StrongholdAssistant.Cli/",
    "src/StrongholdAssistant.BadgeNight/",
    "src/StrongholdAssistant.OpeningRecognizer/", "src/StrongholdAssistant.Tests/",
    "src/ui/", "src/plaza/shared/",
)
EXCLUDED_PARTS = {"TestData", "node_modules", "bin", "obj", "dist", "out", "__pycache__"}
PUBLIC_PATCH_AUTHOR = b"Ayou05@users.noreply.github.com"

# The development tree inherits upstream release jobs. The public source uses
# an independent build check, with no upstream MirrorChyan product ID or
# private screenshot fixtures.
SOURCE_CHECK = """name: Build public source

on:
  push:
    branches: [main]
  pull_request:

jobs:
  windows-build:
    runs-on: windows-latest
    timeout-minutes: 35
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: '22'
          cache: npm
          cache-dependency-path: src/ui/package-lock.json
      - uses: actions/setup-dotnet@v4
        with:
          dotnet-version: '8.0.x'
      - name: Check and build interface
        run: |
          npm ci --prefix src/ui
          npm run check --prefix src/ui
          npm run build --prefix src/ui
      - name: Compile desktop source
        run: dotnet build StrongholdAssistant.sln -c Release
      - name: Compile badge runner and opening recognizer
        run: |
          dotnet build src/StrongholdAssistant.BadgeNight/StrongholdAssistant.BadgeNight.csproj -c Release
          dotnet build src/StrongholdAssistant.OpeningRecognizer/StrongholdAssistant.OpeningRecognizer.csproj -c Release
"""


def included(name: str) -> bool:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or any(part in EXCLUDED_PARTS for part in path.parts):
        return False
    return name in ROOT_FILES or name.startswith(SOURCE_ROOTS)


def public_patch(data: bytes) -> bytes:
    """Retain patch authorship while omitting the development mailbox."""
    return re.sub(rb"(?m)^(From: Ayou05) <[^>]+>$",
                  lambda match: match.group(1) + b" <" + PUBLIC_PATCH_AUTHOR + b">", data)


def export(repo: Path, output: Path) -> dict:
    if output.exists():
        raise ValueError(f"destination already exists: {output}")
    revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    process = subprocess.Popen(["git", "-C", str(repo), "archive", "--format=tar", "HEAD"], stdout=subprocess.PIPE)
    assert process.stdout is not None
    files = []
    try:
        output.mkdir(parents=True)
        with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
            for item in archive:
                if not item.isfile() or not included(item.name):
                    continue
                path = output / item.name
                path.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(item)
                assert source is not None
                digest = hashlib.sha256()
                size = 0
                with path.open("wb") as target:
                    if item.name.startswith("patches/maa/") and item.name.endswith(".patch"):
                        data = public_patch(source.read())
                        target.write(data)
                        digest.update(data)
                        size = len(data)
                    else:
                        while chunk := source.read(1024 * 1024):
                            target.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
                files.append({"path": item.name, "size": size, "sha256": digest.hexdigest()})
        if process.wait() != 0:
            raise RuntimeError("git archive failed")
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.kill()
            process.wait()
    if not any(item["path"] == "src/ui/package-lock.json" for item in files):
        raise RuntimeError("frontend dependency lockfile missing")
    if not any(item["path"] == "data/operators.json" for item in files):
        raise RuntimeError("game data missing")
    readme = (
        "# 卫戍协议决策助手：桌面端源码\n\n"
        "基于[高效雅雅·卫戍协议助手](https://github.com/LBEILC/StrongholdAssistant)的 Windows 玩家工具。"
        "它从游戏画面读取开局、商店与场上信息，给出买牌、升本、转阵和站位建议。"
        "手操决策仍在实机验证；自动刷角标使用本仓库的 BadgeNight 测试器与单独的 MAA 分支，"
        "尚未证明稳定完成六次。\n\n"
        "## 构建\n\n"
        "需要 Node.js 22、npm 和 .NET 8 WindowsDesktop SDK。Windows 上依次运行：\n\n"
        "```sh\nnpm ci --prefix src/ui\nnpm run build --prefix src/ui\n"
        "dotnet restore src/StrongholdAssistant.Host/StrongholdAssistant.Host.csproj -r win-x64\n"
        "dotnet build src/StrongholdAssistant.Host/StrongholdAssistant.Host.csproj -c Release -r win-x64 --no-restore\n"
        "dotnet build src/StrongholdAssistant.BadgeNight/StrongholdAssistant.BadgeNight.csproj -c Release -r win-x64\n"
        "dotnet build src/StrongholdAssistant.OpeningRecognizer/StrongholdAssistant.OpeningRecognizer.csproj -c Release -r win-x64\n```\n\n"
        "维护或回放时可另构建命令行工具：`dotnet build src/StrongholdAssistant.Cli/StrongholdAssistant.Cli.csproj -c Release`。\n\n"
        "界面构建完成后也可运行 `dotnet build StrongholdAssistant.sln -c Release`。"
        "其中部分识别回归测试需要未公开的实战截图，源码包可编译测试工程，但不能独立跑完这些用例。\n\n"
        "Mac 可交叉编译，但不能代替 Windows 启动和游戏内验收。"
        "`SOURCE-MANIFEST.json` 列出所有文件的 SHA-256 和来源提交。"
        "这份桌面源码不含原仓库历史、玩家实录、游戏截图测试夹具、网站和服务器部署配置；"
        "图像回归测试需要另备夹具。MAA 的代码在其[上游仓库](https://github.com/MaaAssistantArknights/MaaAssistantArknights)，"
        "本项目对它的修改保存在 `patches/maa/`；BadgeNight 源码和打包脚本随这份快照保留，"
        "完整自动玩法仍需要按补丁构建 MAA 本体。\n\n"
        "## 构建补丁版 MAA\n\n"
        "在 Windows x64 安装 Git、Git Bash、Python、CMake、.NET 8 SDK 和带 C++ 工具的 Visual Studio 2026。"
        "CMake 需要支持 `Visual Studio 18 2026` 生成器。然后在 PowerShell 运行"
        " `./scripts/build-patched-maa-local.ps1`。脚本固定检出 MAA v6.23.2，按"
        " `patches/maa/windows-bundle-manifest.json` 应用补丁，构建 MaaCore，核对官方包摘要，"
        "并生成可携带的 BadgeNight 包。完整构建还需要下载上游依赖。\n\n"
        "私有实战截图未随源码公开；缺图时脚本会跳过开局图像识别烟测，"
        "仍运行不依赖该图的商店桥接检查。这不表示开局识别已在你的 Windows 游戏画面通过。\n\n"
        "## 来源与许可\n\n"
        "助手代码按 [Apache-2.0](LICENSE) 发布，保留[上游许可](LICENSE.upstream)和[修改说明](NOTICE)。"
        "MAA 的改动补丁适用其 AGPL-3.0 许可，见 [MAA 许可](third_party_licenses/MAA-v6.23.2-AGPL-3.0.txt)。"
        "游戏美术、数据、识别模型和字体有各自的来源与许可，见 [ASSETS.md](ASSETS.md) 和 `third_party_licenses/`；"
        "这些资料不因代码开源而变成 Apache-2.0。\n"
    ).encode("utf-8")
    (output / "README.md").write_bytes(readme)
    files.append({"path": "README.md", "size": len(readme), "sha256": hashlib.sha256(readme).hexdigest(), "generated": True})
    workflow = output / ".github/workflows/source-check.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow_bytes = SOURCE_CHECK.encode("utf-8")
    workflow.write_bytes(workflow_bytes)
    files.append({"path": ".github/workflows/source-check.yml", "size": len(workflow_bytes),
                  "sha256": hashlib.sha256(workflow_bytes).hexdigest(), "generated": True})
    manifest = {
        "source_head": revision,
        "scope": "desktop app, local data tools, MAA patches; no Git history, player captures, test frames, website or deployment files",
        "files": files,
    }
    (output / "SOURCE-MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = export(args.repo.resolve(), args.output.expanduser().resolve())
    except (ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(f"Exported {len(manifest['files'])} files from {manifest['source_head']} to {args.output}")
    print("Local snapshot only; nothing was published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
