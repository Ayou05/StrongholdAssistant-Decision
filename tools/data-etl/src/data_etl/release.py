from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .client import SourceError
from .diff import build_diff
from .normalize import build_candidate, content_sha256
from .review import load_review
from .validate import validate_release


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SourceError(f"JSON file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def release_dir(root: Path, release_id: str) -> Path:
    return root / "releases" / release_id


def load_release_package(root: Path, release_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    directory = release_dir(root, release_id)
    release = read_json(directory / "release.json")
    manifest = read_json(directory / "manifest.json")
    errors = validate_release(release, manifest)
    if errors:
        raise SourceError(f"invalid release {release_id}: {'; '.join(errors)}")
    return release, manifest


def load_active(root: Path) -> dict[str, Any] | None:
    path = root / "active.json"
    return read_json(path) if path.is_file() else None


def load_previous_release(root: Path) -> dict[str, Any] | None:
    active = load_active(root)
    if not active:
        return None
    release, _ = load_release_package(root, str(active["activeReleaseId"]))
    return release


def _copy_review_sources(bundle: Any, destination: Path, crosswalk_path: Path) -> None:
    prts_dir = destination / "sources" / "prts"
    review_dir = destination / "sources" / "review"
    prts_dir.mkdir(parents=True, exist_ok=True)
    review_dir.mkdir(parents=True, exist_ok=True)
    for page in bundle.manifest["pages"]:
        page_id = str(page["id"])
        for kind in ("html", "text"):
            source = bundle.page_path(page_id, kind)
            shutil.copy2(source, prts_dir / f"{page_id}.{ 'html' if kind == 'html' else 'txt' }")
    for name in ("manifest.json", "extracts.json", "comparison.json"):
        shutil.copy2(bundle.root / name, review_dir / name)
    shutil.copy2(crosswalk_path, review_dir / "crosswalk.json")
    torappu_source = bundle.comparison.get("torappu", {}).get("source", {})
    snapshot_dir = torappu_source.get("snapshotDir")
    if snapshot_dir:
        source_dir = bundle.root / snapshot_dir
        if source_dir.is_dir():
            destination_dir = destination / "sources" / "torappu"
            destination_dir.mkdir(parents=True, exist_ok=True)
            for source in source_dir.glob("*.json"):
                shutil.copy2(source, destination_dir / source.name)


def build_candidate_package(
    root: Path,
    review_path: Path,
    crosswalk_path: Path,
    activate: bool = False,
) -> dict[str, Any]:
    bundle = load_review(review_path)
    crosswalk = read_json(crosswalk_path)
    previous = load_previous_release(root)
    release, manifest = build_candidate(
        bundle,
        crosswalk,
        previous_release_id=previous["releaseId"] if previous else None,
    )
    if manifest["counts"]["strategies"] == 0:
        raise SourceError("PRTS strategy report parsed as 0 entries; keep the previous candidate and review the page layout")
    errors = validate_release(release, manifest)
    if errors:
        raise SourceError(f"candidate validation failed: {'; '.join(errors)}")

    diff = build_diff(previous, release, bundle.generated_at)
    destination = release_dir(root, str(release["releaseId"]))
    if destination.exists():
        existing_release = read_json(destination / "release.json")
        existing_manifest = read_json(destination / "manifest.json")
        if existing_release != release or existing_manifest != manifest:
            raise SourceError(f"immutable release already exists with different content: {release['releaseId']}")
    else:
        destination.mkdir(parents=True, exist_ok=False)
        write_json_atomic(destination / "release.json", release)
        write_json_atomic(destination / "manifest.json", manifest)
        write_json_atomic(destination / "diff.json", diff)
        _copy_review_sources(bundle, destination, crosswalk_path)

    if activate:
        activate_release(root, str(release["releaseId"]))
    return manifest


def activate_release(root: Path, release_id: str) -> dict[str, Any]:
    release, manifest = load_release_package(root, release_id)
    if not manifest.get("activatable"):
        blockers = ", ".join(manifest.get("blockers", [])) or "unknown"
        raise SourceError(f"release {release_id} is not activatable: {blockers}")
    active = load_active(root)
    pointer = {
        "activeReleaseId": release_id,
        "previousReleaseId": str(active["activeReleaseId"]) if active else manifest.get("previousReleaseId"),
        "activatedAt": manifest["createdAt"],
        "releaseSha256": content_sha256(release),
    }
    write_json_atomic(root / "active.json", pointer)
    return pointer


def rollback_release(root: Path) -> dict[str, Any]:
    active = load_active(root)
    if not active or not active.get("previousReleaseId"):
        raise SourceError("no previous release is available for rollback")
    return activate_release(root, str(active["previousReleaseId"]))


def release_status(root: Path) -> dict[str, Any]:
    active = load_active(root)
    releases: list[dict[str, Any]] = []
    releases_root = root / "releases"
    if releases_root.is_dir():
        for directory in sorted(path for path in releases_root.iterdir() if path.is_dir()):
            manifest_path = directory / "manifest.json"
            if manifest_path.is_file():
                manifest = read_json(manifest_path)
                releases.append(
                    {
                        "releaseId": manifest["releaseId"],
                        "status": manifest["status"],
                        "createdAt": manifest["createdAt"],
                        "activatable": manifest["activatable"],
                        "blockers": manifest["blockers"],
                        "counts": manifest["counts"],
                    }
                )
    return {"active": active, "releases": releases}
