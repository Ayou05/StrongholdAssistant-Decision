#!/usr/bin/env python3
"""Build a small UI update for a specific existing Windows portable build."""

import argparse
import hashlib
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
    args = parser.parse_args()
    base, updated = files(args.base_ui), files(args.updated_ui)
    if "index.html" not in base or "index.html" not in updated:
        parser.error("both UI directories need index.html")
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
        archive.writestr("StrongholdAssistant-candidate/UI-UPDATE-READ-ME.txt", readme)
    with zipfile.ZipFile(args.output_zip) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("UI update ZIP failed integrity check")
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
