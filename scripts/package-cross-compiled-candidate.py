#!/usr/bin/env python3
"""Package a Mac-cross-published Windows host for a short manual PC check.

Pass Microsoft's x64 VC++ Redistributable to include the same app-local DLLs
as the official Windows packager. This still needs a real Windows game check.
"""

import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "StrongholdAssistant.exe",
    "StrongholdAssistant.dll",
    "data/covenants.json",
    "data/operators.json",
    "ui/index.html",
    "runtimes/win-x64/native/MaaFramework.dll",
)
LICENSE_FILES = ("LICENSE", "LICENSE.upstream", "NOTICE", "ASSETS.md")
VC_DLLS = (
    "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll",
)


def include(path: Path, source: Path) -> bool:
    relative = path.relative_to(source)
    if relative.parts[0] == "MaaAgentBinary":
        return False
    if len(relative.parts) > 1 and relative.parts[0] == "runtimes" and relative.parts[1] != "win-x64":
        return False
    return path.suffix.lower() not in {".pdb", ".xml"} and path.name != "createdump.exe" and not path.name.startswith("opencv_videoio_ffmpeg")


def extract_vc_dlls(installer: Path, destination: Path) -> dict[str, Path]:
    if shutil.which("7zz") is None:
        raise RuntimeError("7zz is required to extract the official VC++ Redistributable")

    def sevenzip(*args: str) -> str:
        result = subprocess.run(["7zz", *args], capture_output=True, text=True, check=True)
        return result.stdout

    attached = destination / "attached"
    attached.mkdir()
    sevenzip("x", "-t#", "-y", str(installer), f"-o{attached}")
    needed = {f"{name}_amd64" for name in VC_DLLS}
    for outer in sorted(attached.glob("*.cab")):
        payload = destination / f"payload-{outer.stem}"
        payload.mkdir()
        sevenzip("x", "-y", str(outer), f"-o{payload}")
        for cab in payload.iterdir():
            if not cab.is_file():
                continue
            with cab.open("rb") as stream:
                is_cab = stream.read(4) == b"MSCF"
            if not is_cab:
                continue
            listing = sevenzip("l", str(cab))
            if not all(name in listing for name in needed):
                continue
            dll_dir = destination / "dlls"
            dll_dir.mkdir()
            sevenzip("x", "-y", str(cab), f"-o{dll_dir}")
            files = {name: dll_dir / f"{name}_amd64" for name in VC_DLLS}
            if not all(path.is_file() and is_x64_pe(path) for path in files.values()):
                raise RuntimeError("VC++ installer did not contain all eight x64 runtime DLLs")
            return files
    raise RuntimeError("Could not locate the x64 VC++ runtime payload in the supplied installer")


def is_x64_pe(path: Path) -> bool:
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            return False
        stream.seek(0x3C)
        offset = struct.unpack("<I", stream.read(4))[0]
        stream.seek(offset)
        return stream.read(4) == b"PE\0\0" and struct.unpack("<H", stream.read(2))[0] == 0x8664


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("publish_dir", type=Path, help="dotnet publish output for win-x64")
    parser.add_argument("output_zip", type=Path)
    parser.add_argument("--vc-redist", type=Path, help="official Microsoft VC_redist.x64.exe (recommended for a portable candidate)")
    args = parser.parse_args()
    source = args.publish_dir.resolve()
    missing = [item for item in REQUIRED if not (source / item).is_file()]
    if missing:
        parser.error(f"publish output is incomplete: {', '.join(missing)}")
    output = args.output_zip.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = "StrongholdAssistant-candidate/"
    vc_source = args.vc_redist.resolve() if args.vc_redist else None
    source_revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if vc_source and not vc_source.is_file():
        parser.error(f"VC++ installer not found: {vc_source}")
    if vc_source:
        with vc_source.open("rb") as stream:
            vc_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    else:
        vc_hash = None
    readme = (
        "Windows 便携候选包（尚未实机验证）\r\n"
        "全部解压到单独文件夹，双击 StrongholdAssistant.exe。\r\n"
        "此包由 Mac 交叉编译，仅供 Windows PC 短测。\r\n"
        + (f"已从提供的微软 VC++ x64 安装包提取本地运行库；原安装包 SHA-256: {vc_hash}。\r\n"
           if vc_hash else "未包含 VC++ 运行库；请用微软官方安装包重新打包或在 Windows 上生成正式包。\r\n")
        + "如果系统缺少 WebView2，界面仍可能需要微软运行时。\r\n"
        + "商店和站位建议仅供手动参考；部分 PRTS 战斗细则仍待核对，代点买牌、刷新和升本暂未启用。\r\n"
    )
    with tempfile.TemporaryDirectory(prefix="stronghold-vcredist-") as temp:
        vc_files = extract_vc_dlls(vc_source, Path(temp)) if vc_source else {}
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
            for file in sorted(source.rglob("*")):
                if file.is_file() and include(file, source):
                    archive.write(file, prefix + file.relative_to(source).as_posix())
            for name, file in vc_files.items():
                archive.write(file, prefix + "runtimes/win-x64/native/" + name)
            for name in LICENSE_FILES:
                archive.write(ROOT / name, prefix + name)
            for file in sorted((ROOT / "third_party_licenses").glob("*-LICENSE.txt")):
                archive.write(file, prefix + "third_party_licenses/" + file.name)
            archive.writestr(prefix + "HOST-REVISION.txt", source_revision + "\n")
            archive.writestr(prefix + "UI-REVISION.txt", source_revision + "\n")
            archive.writestr(prefix + "CANDIDATE-READ-ME.txt", readme)
    with zipfile.ZipFile(output) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"ZIP integrity failure: {bad}")
        count = len(archive.namelist())
    checksum = hashlib.sha256()
    with output.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    digest = checksum.hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(f"{output} ({output.stat().st_size} bytes, {count} files, SHA-256 {digest})")


if __name__ == "__main__":
    main()
