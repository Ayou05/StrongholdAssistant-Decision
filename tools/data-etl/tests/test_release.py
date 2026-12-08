from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data_etl.client import SourceError
from data_etl.normalize import build_candidate, content_sha256, source_disagreements
from data_etl.prts import parse_pending_updates, parse_review
from data_etl.review import ReviewBundle, load_review
from data_etl.release import (
    activate_release,
    build_candidate_package,
    load_release_package,
    release_status,
    rollback_release,
    write_json_atomic,
)
from data_etl.validate import validate_release


PROJECT_ROOT = Path(__file__).resolve().parents[3]
REVIEW = Path(os.environ.get("PRTS_REVIEW_FIXTURE", PROJECT_ROOT / "tools" / "data-etl" / "review"))
CROSSWALK = PROJECT_ROOT / "tools" / "data-etl" / "data" / "crosswalk.json"


def empty_release(release_id: str) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "releaseId": release_id,
        "entities": {
            "operators": [],
            "covenants": [],
            "strategies": [],
            "equipment": [],
            "enemies": [],
            "maps": [],
            "waves": [],
        },
        "tables": {"economy": None, "probability": None},
        "specialRules": [],
        "crosswalk": {},
    }


def empty_manifest(release_id: str, release: dict[str, object]) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "releaseId": release_id,
        "status": "candidate",
        "gameDataVersion": "test",
        "seasonId": "test",
        "createdAt": "2026-11-30T00:00:00Z",
        "previousReleaseId": None,
        "sourceRefs": [],
        "parserVersion": "0.2.0",
        "contentSha256": content_sha256(release),
        "counts": {
            "operators": 0,
            "covenants": 0,
            "strategies": 0,
            "equipment": 0,
            "enemies": 0,
            "maps": 0,
            "waves": 0,
        },
        "activatable": True,
        "blockers": [],
        "warnings": [],
        "pendingUpdates": [],
    }


class ReleasePipelineTests(unittest.TestCase):
    @unittest.skipUnless((REVIEW / "manifest.json").is_file(), "saved PRTS review fixture not available")
    def test_zero_parsed_strategies_cannot_replace_a_candidate(self) -> None:
        bundle = load_review(REVIEW)
        entities, refs = parse_review(bundle, json.loads(CROSSWALK.read_text(encoding="utf-8")))
        entities["strategies"] = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("data_etl.normalize.parse_review", return_value=(entities, refs)):
                with self.assertRaisesRegex(SourceError, "parsed as 0 entries"):
                    build_candidate_package(root, REVIEW, CROSSWALK)
            self.assertFalse((root / "releases").exists())

    def test_cross_page_membership_conflict_is_reported_without_silently_merging(self) -> None:
        entities = {
            "operators": [{"id": "op-a", "name": "甲", "covenantIds": ["cov-a"]}],
            "covenants": [
                {"id": "cov-a", "name": "甲盟约", "memberIds": []},
                {"id": "cov-b", "name": "乙盟约", "memberIds": ["op-a"]},
            ],
        }
        extracts = {
            "operators": [{"name": "甲"}],
            "covenants": [{"name": "乙盟约", "members": [{"name": "甲"}, {"name": "新干员"}]}],
        }
        report = source_disagreements(entities, extracts)
        self.assertEqual(report["operators"], [{
            "name": "甲", "operatorPageOnly": ["甲盟约"], "covenantPageOnly": ["乙盟约"]
        }])
        self.assertEqual(report["unlistedMembers"], [{"covenant": "乙盟约", "name": "新干员"}])

    @unittest.skipUnless((REVIEW / "manifest.json").is_file(), "saved PRTS review fixture not available")
    def test_builds_complete_candidate_from_saved_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = build_candidate_package(root, REVIEW, CROSSWALK)
            release_id = manifest["releaseId"]
            bundle = load_review(REVIEW)
            covenant_revision = bundle.source_ref("covenant-report")["revid"]
            update_revision = bundle.source_ref("update-log")["revid"]
            data_version = bundle.comparison["torappu"]["dataVersion"]
            self.assertTrue(release_id.startswith(f"prts-r{covenant_revision}-r{update_revision}-t{data_version}-s"))
            # The saved review is refreshed in place. A new PRTS operator must not
            # make this pipeline test require a hand-edited count on every update.
            for category, minimum in {"operators": 100, "covenants": 20,
                                      "strategies": 50, "equipment": 60}.items():
                self.assertGreaterEqual(manifest["counts"][category], minimum)
            self.assertGreater(manifest["counts"]["maps"], 0)
            self.assertEqual(manifest["counts"]["waves"], 0)
            self.assertGreater(manifest["counts"]["enemies"], 180)
            self.assertFalse(manifest["activatable"])
            self.assertTrue(manifest["blockers"])
            release, stored_manifest = load_release_package(root, release_id)
            self.assertEqual(manifest["counts"]["enemies"], len(release["entities"]["enemies"]))
            self.assertEqual(manifest["counts"]["maps"], len(release["entities"]["maps"]))
            self.assertEqual(validate_release(release, stored_manifest), [])
            self.assertTrue((root / "releases" / release_id / "sources" / "prts" / "strategy-report.html").is_file())
            diff = json.loads((root / "releases" / release_id / "diff.json").read_text())
            self.assertEqual(len(diff["added"]["operators"]), manifest["counts"]["operators"])
            self.assertEqual(len(diff["added"]["strategies"]), manifest["counts"]["strategies"])

    @unittest.skipUnless((REVIEW / "manifest.json").is_file(), "saved PRTS review fixture not available")
    def test_rebuild_is_immutable_and_repeatable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = build_candidate_package(root, REVIEW, CROSSWALK)
            second = build_candidate_package(root, REVIEW, CROSSWALK)
            self.assertEqual(first, second)
            self.assertEqual(len(list((root / "releases").iterdir())), 1)

    @unittest.skipUnless((REVIEW / "manifest.json").is_file(), "saved PRTS review fixture not available")
    def test_new_fetch_uses_a_new_package_identity(self) -> None:
        bundle = load_review(REVIEW)
        crosswalk = json.loads(CROSSWALK.read_text(encoding="utf-8"))
        first, _ = build_candidate(bundle, crosswalk)
        second_bundle = ReviewBundle(bundle.root, {**bundle.manifest, "generatedAt": "2026-12-02T00:00:00Z"},
                                     bundle.extracts, bundle.comparison)
        second, _ = build_candidate(second_bundle, crosswalk)
        self.assertNotEqual(first["releaseId"], second["releaseId"])

    def test_same_day_update_stays_pending_until_values_are_known(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "update-log.txt").write_text("2026/12/02 调整 1.0.1\n盟约调整：\n炎：?\n2026/11/08 协议初始化\n", encoding="utf-8")
            for fetched_at in ("2026-12-02T02:00:00Z", "2026-12-03T02:00:00Z"):
                bundle = ReviewBundle(root, {
                    "generatedAt": fetched_at,
                    "pages": [{"id": "update-log", "files": {"text": "update-log.txt"}}],
                }, {}, {"prts": {"pendingUpdate": True}})
                updates = parse_pending_updates(bundle)
                self.assertEqual(updates[0]["date"], "2026/12/02")
                self.assertEqual(updates[0]["status"], "pending-values")

    def test_same_day_announcement_with_values_waits_for_source_sync(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "update-log.txt").write_text(
                "2026/12/02 调整 1.0.1\n炎：6% 改为 20%\n2026/11/08 协议初始化\n", encoding="utf-8")
            bundle = ReviewBundle(root, {
                "generatedAt": "2026-12-02T03:00:00Z",
                "pages": [{"id": "update-log", "files": {"text": "update-log.txt"}}],
            }, {}, {"prts": {"pendingUpdate": True}})
            updates = parse_pending_updates(bundle)
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["status"], "awaiting-source-sync")

    def test_known_values_wait_on_later_days_until_affected_pages_are_edited(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "update-log.txt").write_text(
                "2026/12/02 调整 1.0.1\n盟约调整：\n炎：6% 20%\n策略调整：\n阿米娅：24 18\n2026/11/08 协议初始化\n",
                encoding="utf-8")
            pages = [
                {"id": "update-log", "files": {"text": "update-log.txt"}},
                {"id": "covenant-report", "lastModified": "此页面最后编辑于2026年12月1日。"},
                {"id": "strategy-report", "lastModified": "此页面最后编辑于2026年12月2日。"},
            ]
            bundle = ReviewBundle(root, {"generatedAt": "2026-12-05T03:00:00Z", "pages": pages}, {}, {"prts": {}})
            self.assertEqual(parse_pending_updates(bundle)[0]["status"], "awaiting-source-sync")
            pages[1] = {**pages[1], "lastModified": "此页面最后编辑于2026年12月3日。"}
            self.assertEqual(parse_pending_updates(bundle), [])

    def test_notice_names_only_the_source_page_still_waiting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'update-log.txt').write_text(
                '2026/12/02 调整 1.0.1\n盟约调整：\n炎：6% 20%\n'
                '策略调整：\n复奏：24 18\n装备调整：\n某装备：1 2\n'
                '2026/11/08 协议初始化\n', encoding='utf-8')
            pages = [{'id': 'update-log', 'files': {'text': 'update-log.txt'}},
                     {'id': 'covenant-report', 'lastModified': '此页面最后编辑于2026年12月4日。'},
                     {'id': 'strategy-report', 'lastModified': '此页面最后编辑于2026年12月3日。'},
                     {'id': 'equipment-database', 'lastModified': '此页面最后编辑于2026年11月30日。'}]
            bundle = ReviewBundle(root, {'generatedAt': '2026-12-05T03:00:00Z', 'pages': pages}, {}, {'prts': {}})
            updates = parse_pending_updates(bundle)
            self.assertEqual(updates[0]['awaitingSources'], ['equipment-database'])
            pages[-1] = {**pages[-1], 'lastModified': '此页面最后编辑于2026年12月5日。'}
            self.assertEqual(parse_pending_updates(bundle), [])

    def test_same_day_update_stays_pending_until_values_are_known(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "update-log.txt").write_text(
                "2026/12/02 调整 1.0.1\n盟约调整：\n炎：?\n2026/11/08 协议初始化\n", encoding="utf-8")
            for fetched_at in ("2026-12-02T02:00:00Z", "2026-12-03T02:00:00Z"):
                bundle = ReviewBundle(root, {
                    "generatedAt": fetched_at,
                    "pages": [{"id": "update-log", "files": {"text": "update-log.txt"}}],
                }, {}, {"prts": {"pendingUpdate": True}})
                updates = parse_pending_updates(bundle)
                self.assertEqual(updates[0]["date"], "2026/12/02")
                self.assertEqual(updates[0]["status"], "pending-values")

    def test_same_day_announcement_with_values_waits_for_source_sync(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "update-log.txt").write_text(
                "2026/12/02 调整 1.0.1\n炎：6% 改为 20%\n2026/11/08 协议初始化\n", encoding="utf-8")
            bundle = ReviewBundle(root, {
                "generatedAt": "2026-12-02T03:00:00Z",
                "pages": [{"id": "update-log", "files": {"text": "update-log.txt"}}],
            }, {}, {"prts": {"pendingUpdate": True}})
            updates = parse_pending_updates(bundle)
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["status"], "awaiting-source-sync")

    @unittest.skipUnless((REVIEW / "manifest.json").is_file(), "saved PRTS review fixture not available")
    def test_pending_candidate_cannot_be_activated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = build_candidate_package(root, REVIEW, CROSSWALK)
            with self.assertRaises(SourceError):
                activate_release(root, manifest["releaseId"])
            self.assertIsNone(release_status(root)["active"])

    def test_activation_and_rollback_use_atomic_pointer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for release_id in ("release-a", "release-b"):
                release = empty_release(release_id)
                manifest = empty_manifest(release_id, release)
                destination = root / "releases" / release_id
                write_json_atomic(destination / "release.json", release)
                write_json_atomic(destination / "manifest.json", manifest)
            activate_release(root, "release-a")
            activate_release(root, "release-b")
            active = release_status(root)["active"]
            self.assertEqual(active["activeReleaseId"], "release-b")
            self.assertEqual(active["previousReleaseId"], "release-a")
            rollback_release(root)
            active = release_status(root)["active"]
            self.assertEqual(active["activeReleaseId"], "release-a")
            self.assertEqual(active["previousReleaseId"], "release-b")


if __name__ == "__main__":
    unittest.main()
