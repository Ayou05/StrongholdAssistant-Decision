#!/usr/bin/env python3
"""List or copy a conservative, source-only preview from tracked HEAD files.

Default behavior is read-only: print the candidate manifest. Pass --copy and
--output to create a new preview directory. This does not publish or push.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


SOURCE_SUFFIXES = {
    ".cs", ".csproj", ".sln", ".props", ".targets", ".xaml", ".py",
    ".ps1", ".mjs", ".cjs", ".js", ".ts", ".svelte", ".css", ".html",
    ".sql", ".sh", ".cmd", ".iss", ".toml", ".yml", ".yaml",
}
RETAINED_LEGAL_FILES = {"LICENSE", "LICENSE.upstream", "NOTICE", "ASSETS.md"}
RETAINED_BUILD_FILES = {
    ".gitignore", "src/ui/package.json", "src/ui/package-lock.json",
    "patches/maa/windows-bundle-manifest.json",
}
PUBLIC_PATCH_AUTHOR = b"Ayou05@users.noreply.github.com"
EXCLUDED_PARTS = {
    "assets", "asset", "data", "public", "static", "branding", "testdata",
    "fixtures", "screenshots", "screenshot", "captures", "recordings",
    "recording", "models", "fonts", "skin", "skins", "third_party",
    "third-party", "node_modules", "bin", "obj", ".git",
}
MAX_FILE_BYTES = 1_000_000


def tracked_paths(repo: Path) -> list[tuple[str, str, str]]:
    result = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-rz", "--full-tree", "HEAD"],
        check=True, stdout=subprocess.PIPE,
    )
    rows = []
    for item in result.stdout.split(b"\0"):
        if not item:
            continue
        metadata, raw_path = item.split(b"\t", 1)
        mode, _kind, oid = metadata.decode("ascii").split()
        rows.append((os.fsdecode(raw_path), oid, mode))
    return rows


def is_candidate(rel: str) -> bool:
    path = PurePosixPath(rel)
    if rel in RETAINED_LEGAL_FILES or rel in RETAINED_BUILD_FILES:
        return True
    if rel.startswith("third_party_licenses/") and path.name.endswith(("-LICENSE.txt", "-OFL.txt", "-AGPL-3.0.txt")):
        return True
    if rel.startswith("patches/maa/") and path.suffix == ".patch":
        return True
    if any(part.casefold() in EXCLUDED_PARTS for part in path.parts):
        return False
    # Keep implementation and build inputs, while omitting prose and datasets.
    if not (path.parts[0] in {"src", "scripts", "tools", "installer"}
            or len(path.parts) == 1):
        return False
    return path.suffix.casefold() in SOURCE_SUFFIXES


def inspect_file(repo: Path, rel: str, oid: str, mode: str) -> tuple[dict | None, str | None, bytes | None]:
    path = PurePosixPath(rel)
    if path.is_absolute() or ".." in path.parts:
        return None, "unsafe repository path", None
    if mode != "100644" and mode != "100755":
        return None, "not a regular file", None
    data = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", oid], check=True, stdout=subprocess.PIPE).stdout
    if rel.startswith("patches/maa/") and rel.endswith(".patch"):
        data = re.sub(rb"(?m)^(From: Ayou05) <[^>]+>$",
                      lambda match: match.group(1) + b" <" + PUBLIC_PATCH_AUTHOR + b">", data)
    size = len(data)
    if size > MAX_FILE_BYTES:
        return None, f"over {MAX_FILE_BYTES} byte limit", None
    if b"\0" in data:
        return None, "contains NUL byte", None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not UTF-8 text", None
    return {
        "path": rel,
        "size": size,
        "sha256": hashlib.sha256(data).hexdigest(),
    }, None, data


def build_manifest(repo: Path) -> tuple[list[dict], list[dict], dict[str, bytes]]:
    selected: list[dict] = []
    rejected: list[dict] = []
    contents: dict[str, bytes] = {}
    for rel, oid, mode in tracked_paths(repo):
        if not is_candidate(rel):
            continue
        entry, reason, data = inspect_file(repo, rel, oid, mode)
        if entry:
            selected.append(entry)
            contents[rel] = data
        else:
            rejected.append({"path": rel, "reason": reason})
    return selected, rejected, contents


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="git repository (default: current directory)")
    parser.add_argument("--copy", action="store_true", help="copy validated files to a new preview directory")
    parser.add_argument("--output", type=Path, help="destination; required with --copy and must not exist")
    parser.add_argument("--verbose", action="store_true", help="print every selected path (also useful with --copy)")
    args = parser.parse_args()

    repo = args.repo.resolve()
    if args.copy and args.output is None:
        parser.error("--output is required with --copy")
    if not args.copy and args.output is not None:
        parser.error("--output is only used with --copy")
    selected, rejected, contents = build_manifest(repo)
    if not args.copy:
        print(f"HEAD source preview: {len(selected)} validated text files; {len(rejected)} candidate(s) excluded by file checks")
        for entry in selected:
            print(f"{entry['size']:>8}  {entry['path']}")
        if rejected:
            print("Excluded candidates:")
            for entry in rejected:
                print(f"  {entry['path']}: {entry['reason']}")
        print("List only. Nothing was copied, published, or pushed.")
        return 0

    output = args.output.expanduser().resolve()
    if output.exists():
        parser.error(f"destination already exists: {output}")
    output.mkdir(parents=True)
    for entry in selected:
        destination = output / entry["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(contents[entry["path"]])
    metadata = {
        "source_head": subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip(),
        "scope": "tracked files at HEAD; source suffix allowlist; excluded assets, game data, player captures and binary files",
        "buildable": False,
        "files": selected,
        "file_check_exclusions": rejected,
    }
    (output / "SOURCE-PREVIEW-MANIFEST.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Copied {len(selected)} validated text files to {output}; no publish or push was performed.")
    if args.verbose:
        for entry in selected:
            print(f"{entry['size']:>8}  {entry['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
