#!/usr/bin/env python3
"""Build a small UI update for a specific existing Windows portable build."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile


PREFIX = "StrongholdAssistant-candidate/ui/"


def files(root: Path) -> dict[str, Path]:
    return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_ui", type=Path, help="ui directory in the published full build")
    parser.add_argument("updated_ui", type=Path, help="newly built src/ui/dist directory")
    parser.add_argument("output_zip", type=Path)
    parser.add_argument("--base-name", required=True, help="exact full ZIP filename this update fits")
    parser.add_argument("--base-zip", required=True, type=Path, help="the exact published full ZIP")
    parser.add_argument("--revision", required=True, help="source commit used to build updated_ui")
    args = parser.parse_args()
    if args.base_zip.name != args.base_name:
        parser.error("--base-name does not match --base-zip")
    base, updated = files(args.base_ui), files(args.updated_ui)
    if "index.html" not in base or "index.html" not in updated:
        parser.error("both UI directories need index.html")
    with zipfile.ZipFile(args.base_zip) as source:
        published = {name.removeprefix(PREFIX) for name in source.namelist()
                     if name.startswith(PREFIX) and not name.endswith("/")}
        if published != set(base) or any(source.read(PREFIX + name) != path.read_bytes()
                                         for name, path in base.items()):
            parser.error("base_ui is not the UI in --base-zip")
    with args.base_zip.open("rb") as stream:
        base_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    changed = [name for name, path in sorted(updated.items())
               if name not in base or path.read_bytes() != base[name].read_bytes()]
    if "index.html" not in changed:
        parser.error("updated index.html is unchanged; no UI update to package")
    index = updated["index.html"].read_text(encoding="utf-8")
    referenced = re.findall(r'["\']\./(assets/[^"\']+)["\']', index)
    if not referenced or any(name not in updated and name not in base for name in referenced):
        parser.error("index.html references an asset absent from both UI directories")

    readme = (
        f"卫戍协议助手侧栏更新；仅适用于 {args.base_name}\r\n"
        "先完整解压上述 Windows 便携包，再把本更新包解压到同一位置，"
        "遇到同名文件选择合并、覆盖。打开 StrongholdAssistant-candidate/StrongholdAssistant.exe。\r\n"
        "本更新只更换侧栏文件；如需回退，重新解压原完整包。\r\n"
    )
    args.output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in changed:
            archive.write(updated[name], PREFIX + name)
        archive.writestr("StrongholdAssistant-candidate/UI-REVISION.txt", args.revision + "\r\n")
        archive.writestr("StrongholdAssistant-candidate/UI-BUILD-RECEIPT.json",
                         json.dumps({"uiSource": args.revision, "baseZipSha256": base_digest,
                                     "scope": "UI update over the named full ZIP; runtime files unchanged"},
                                    ensure_ascii=False, indent=2) + "\n")
        archive.writestr("StrongholdAssistant-candidate/UI-UPDATE-READ-ME.txt", readme)
    with zipfile.ZipFile(args.output_zip) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(set(archive.namelist())):
            raise RuntimeError("UI update ZIP failed integrity check")
        receipt = json.loads(archive.read("StrongholdAssistant-candidate/UI-BUILD-RECEIPT.json"))
        if receipt["baseZipSha256"] != base_digest:
            raise RuntimeError("UI update base digest does not match")
        for name in referenced:
            if name not in base and PREFIX + name not in archive.namelist():
                raise RuntimeError(f"UI update leaves {name} unavailable")
    with args.output_zip.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    args.output_zip.with_suffix(args.output_zip.suffix + ".sha256").write_text(
        f"{digest}  {args.output_zip.name}\n", encoding="ascii")
    print(f"{args.output_zip} ({args.output_zip.stat().st_size} bytes; "
          f"{len(changed)} changed files; SHA-256 {digest})")


if __name__ == "__main__":
    main()
