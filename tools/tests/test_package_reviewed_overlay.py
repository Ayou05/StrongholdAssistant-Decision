"""The installable overlay must name the published base, not an intermediate ZIP."""

import hashlib
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
PREFIX = "StrongholdAssistant-candidate/"


class ReviewedOverlayTests(TestCase):
    def test_cumulative_update_rebases_both_receipts(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            base, candidate, update = (folder / name for name in ("published.zip", "candidate.zip", "update.zip"))
            with ZipFile(base, "w") as archive:
                archive.writestr(PREFIX + "StrongholdAssistant.exe", b"launcher")
                archive.writestr(PREFIX + "StrongholdAssistant.dll", b"old host")
                archive.writestr(PREFIX + "ui/index.html", b"old page")
            with ZipFile(candidate, "w") as archive:
                archive.writestr(PREFIX + "StrongholdAssistant.exe", b"launcher")
                archive.writestr(PREFIX + "StrongholdAssistant.dll", b"new host")
                archive.writestr(PREFIX + "ui/index.html", b"new page")
                archive.writestr(PREFIX + "UI-REVISION.txt", b"new source")
                archive.writestr(PREFIX + "UI-BUILD-RECEIPT.json", json.dumps({
                    "uiSource": "new source", "baseZipSha256": "intermediate"}))
                archive.writestr(PREFIX + "MANUAL-BUILD-RECEIPT.json", json.dumps({
                    "source": "new source", "baseZipSha256": "intermediate"}))
            run(["python3", str(ROOT / "scripts/package-reviewed-overlay.py"),
                 str(base), str(candidate), str(update), "--revision", "new source"],
                cwd=ROOT, check=True, capture_output=True, text=True)
            digest = hashlib.sha256(base.read_bytes()).hexdigest()
            with ZipFile(update) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read(PREFIX + "StrongholdAssistant.dll"), b"new host")
                self.assertEqual(archive.read(PREFIX + "ui/index.html"), b"new page")
                for name in ("UI-BUILD-RECEIPT.json", "MANUAL-BUILD-RECEIPT.json"):
                    receipt = json.loads(archive.read(PREFIX + name))
                    self.assertEqual(receipt["baseZipSha256"], digest)
                    self.assertEqual(receipt["scope"], "Cumulative update over the named published ZIP")
