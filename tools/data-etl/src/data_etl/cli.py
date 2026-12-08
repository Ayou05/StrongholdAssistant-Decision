from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .client import SourceError, fetch_document, load_document
from .release import (
    activate_release,
    build_candidate_package,
    release_status,
    rollback_release,
)
from .report import ACTIVITY_URL, GAMEDATA_URL, build_report, utc_now_iso, write_report


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ROOT = PROJECT_ROOT / "tools" / "data-etl"
DEFAULT_CANDIDATES = DEFAULT_ROOT / "candidates"
DEFAULT_CROSSWALK = DEFAULT_ROOT / "data" / "crosswalk.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect, build and publish PRTS/Torappu data releases.")
    parser.add_argument("--check", action="store_true", help="fetch sources and print a summary")
    parser.add_argument("--report", type=Path, help="write the full JSON source report atomically")
    parser.add_argument("--season", help="season ID; defaults to the latest natural-sorted ID")
    parser.add_argument("--gamedata", type=Path, help="use a local gamedata_const.json snapshot")
    parser.add_argument("--activity", type=Path, help="use a local activity_table.json snapshot")
    parser.add_argument("--fetched-at", help="ISO-8601 timestamp for reproducible offline reports")
    parser.add_argument("--data-root", type=Path, default=DEFAULT_CANDIDATES, help="independent candidate storage root")
    parser.add_argument("--crosswalk", type=Path, default=DEFAULT_CROSSWALK, help="stable ID crosswalk JSON")
    parser.add_argument("--update", action="store_true", help="refresh PRTS review and build a candidate release")
    parser.add_argument(
        "--from-review",
        nargs="?",
        const=DEFAULT_ROOT / "review",
        type=Path,
        help="build a candidate from a saved prts-review bundle",
    )
    parser.add_argument(
        "--activate",
        nargs="?",
        const="__latest__",
        help="activate a release id, or the release built in this command",
    )
    parser.add_argument("--rollback", action="store_true", help="reactivate the previous release")
    parser.add_argument("--status", action="store_true", help="print active and candidate release status")
    return parser


def _resolve_path(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


def _run_prts_refresh() -> None:
    script = PROJECT_ROOT / "tools" / "data-etl" / "scripts" / "fetch_prts_browser.mjs"
    if not script.is_file():
        raise SourceError(f"PRTS browser refresh script not found: {script}")
    subprocess.run(["node", str(script)], cwd=PROJECT_ROOT, check=True)


def _latest_candidate(data_root: Path) -> str:
    status = release_status(data_root)
    candidates = [release for release in status["releases"] if release["status"] == "candidate"]
    if not candidates:
        raise SourceError("no candidate release is available")
    return str(max(candidates, key=lambda release: release["createdAt"])["releaseId"])


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    data_root = _resolve_path(args.data_root)
    crosswalk_path = _resolve_path(args.crosswalk)
    built_release_id: str | None = None

    try:
        if args.update:
            _run_prts_refresh()
            manifest = build_candidate_package(data_root, DEFAULT_ROOT / "review", crosswalk_path)
            built_release_id = str(manifest["releaseId"])
            print(
                f"candidate: {built_release_id} activatable={manifest['activatable']} "
                f"blockers={','.join(manifest['blockers']) or 'none'}"
            )

        if args.from_review:
            manifest = build_candidate_package(
                data_root,
                _resolve_path(args.from_review),
                crosswalk_path,
            )
            built_release_id = str(manifest["releaseId"])
            print(
                f"candidate: {built_release_id} activatable={manifest['activatable']} "
                f"blockers={','.join(manifest['blockers']) or 'none'}"
            )

        if args.activate:
            release_id = built_release_id if args.activate == "__latest__" else args.activate
            if not release_id:
                release_id = _latest_candidate(data_root)
            pointer = activate_release(data_root, release_id)
            print(f"active: {pointer['activeReleaseId']} previous={pointer['previousReleaseId']}")

        if args.rollback:
            pointer = rollback_release(data_root)
            print(f"active: {pointer['activeReleaseId']} previous={pointer['previousReleaseId']}")

        if args.status:
            print(json.dumps(release_status(data_root), ensure_ascii=False, indent=2, sort_keys=True))

        if args.check or args.report:
            gamedata_doc = load_document(args.gamedata) if args.gamedata else fetch_document(GAMEDATA_URL)
            activity_doc = load_document(args.activity) if args.activity else fetch_document(ACTIVITY_URL)
            report = build_report(
                gamedata_doc,
                activity_doc,
                args.fetched_at or utc_now_iso(),
                args.season,
            )
            if args.report:
                write_report(args.report, report)
            if args.check:
                print(f"dataVersion: {report['dataVersion']}")
                print(f"season: {report['season']['selectedId']}")
                print("entities: " + ", ".join(f"{key}={value}" for key, value in report["entityCounts"].items()))
                print(f"report: {args.report}" if args.report else "report: not written")

        if not any((args.update, args.from_review, args.activate, args.rollback, args.status, args.check, args.report)):
            parser.print_help()
            return 2
        return 0
    except (SourceError, OSError, subprocess.CalledProcessError) as exc:
        print(f"data-etl: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
