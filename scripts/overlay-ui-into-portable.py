#!/usr/bin/env python3
"""Replace the UI and optionally reviewed runtime data in a Windows portable ZIP.

The host binaries stay byte-for-byte identical. Use when a verified UI fix must
ship while a Windows native build is unavailable; keep the source ZIP for rollback.
"""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def package(source: Path, ui: Path, output: Path, revision: str,
            reviewed_data: Path | None = None, data_revision: str | None = None) -> None:
    if output.exists():
        raise FileExistsError(output)
    if not (ui / "index.html").is_file():
        raise ValueError("UI build has no index.html")
    ui_files = sorted(path for path in ui.rglob("*") if path.is_file())
    if bool(reviewed_data) != bool(data_revision):
        raise ValueError('reviewed data and its revision must be provided together')
    data_files = {name: reviewed_data / name for name in ('operators.json', 'strategies.json', 'codex_extra.json')} if reviewed_data else {}
    if any(not path.is_file() for path in data_files.values()):
        raise ValueError('reviewed data is missing operators.json, strategies.json or codex_extra.json')
    with zipfile.ZipFile(source) as original:
        entries = original.namelist()
        roots = {name.split("/", 1)[0] for name in entries if "/" in name}
        if len(roots) != 1:
            raise ValueError("Expected exactly one portable root directory")
        root = roots.pop()
        ui_prefix = f"{root}/ui/"
        if f"{ui_prefix}index.html" not in entries or f"{root}/StrongholdAssistant.exe" not in entries:
            raise ValueError("Source ZIP is not a complete Windows portable package")
        data_names = {f'{root}/data/{name}' for name in data_files}
        if not data_names <= set(entries):
            raise ValueError('Source ZIP is missing runtime data entries')
        new_ui_names = {ui_prefix + path.relative_to(ui).as_posix() for path in ui_files}
        with source.open('rb') as stream:
            source_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=1, allowZip64=True) as result:
            for item in original.infolist():
                # The previous package can contain static portraits that the
                # current Vite build omits from its own copied asset set.
                keep_static = item.filename.startswith(ui_prefix + "assets/data/") and item.filename not in new_ui_names
                if item.filename == f"{root}/UI-REVISION.txt":
                    continue
                if item.filename == f"{root}/UI-BUILD-RECEIPT.json":
                    continue
                if (data_revision and item.filename == f"{root}/DATA-REVISION.txt") or item.filename in data_names:
                    continue
                if not item.filename.startswith(ui_prefix) or keep_static:
                    result.writestr(item, original.read(item))
            for path in ui_files:
                result.write(path, ui_prefix + path.relative_to(ui).as_posix())
            result.writestr(f"{root}/UI-REVISION.txt", revision + "\r\n")
            result.writestr(f"{root}/UI-BUILD-RECEIPT.json", json.dumps({
                'uiSource': revision,
                'baseZipSha256': source_hash,
                'scope': 'UI files replaced; all other runtime files copied from base ZIP',
            }, ensure_ascii=False, indent=2) + '\n')
            for name, path in data_files.items():
                result.write(path, f'{root}/data/{name}')
            if data_revision:
                result.writestr(f'{root}/DATA-REVISION.txt', data_revision + "\r\n")
    with zipfile.ZipFile(output) as result:
        if result.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
        if len([name for name in result.namelist() if name == f"{ui_prefix}index.html"]) != 1:
            raise ValueError("UI entry is missing or duplicated")
        if len([name for name in result.namelist() if name == f"{root}/UI-REVISION.txt"]) != 1:
            raise ValueError("UI revision entry is missing or duplicated")
        for name, path in data_files.items():
            if result.read(f'{root}/data/{name}') != path.read_bytes():
                raise ValueError(f'{name} differs from reviewed data')
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{digest}  {output.name}\n", encoding="ascii")
    print(f"{output} ({output.stat().st_size} bytes; SHA-256 {digest})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("ui", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--reviewed-data", type=Path)
    parser.add_argument("--data-revision")
    args = parser.parse_args()
    package(args.source, args.ui, args.output, args.revision, args.reviewed_data, args.data_revision)
