"""A UI refresh must retain game portraits absent from the current Vite output."""

from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile
import hashlib
import json


ROOT = Path(__file__).resolve().parents[2]
PREFIX = "StrongholdAssistant-candidate/"


class ManualUiRefreshTests(TestCase):
    def test_keeps_unrebuilt_portraits_and_replaces_generated_assets(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            base, output, ui = folder / "base.zip", folder / "new.zip", folder / "ui"
            (ui / "assets" / "data").mkdir(parents=True)
            (ui / "assets" / "index-new.js").write_bytes(b"new script")
            (ui / "assets" / "data" / "replace.webp").write_bytes(b"new portrait")
            (ui / "index.html").write_text("new page", encoding="utf-8")
            with ZipFile(base, "w") as archive:
                archive.writestr(PREFIX + "StrongholdAssistant.exe", b"host")
                archive.writestr(PREFIX + "ui/index.html", b"old page")
                archive.writestr(PREFIX + "ui/assets/index-old.js", b"old script")
                archive.writestr(PREFIX + "ui/assets/data/keep.webp", b"kept portrait")
                archive.writestr(PREFIX + "ui/assets/data/replace.webp", b"old portrait")
                archive.writestr(PREFIX + "UI-REVISION.txt", b"old revision")
                archive.writestr(PREFIX + "UI-BUILD-RECEIPT.json", b'{"uiSource":"old"}')
            run(["python3", str(ROOT / "scripts/assemble-manual-ui-refresh.py"),
                 "--base", str(base), "--ui", str(ui), "--output", str(output)],
                cwd=ROOT, check=True, capture_output=True, text=True)
            with ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read(PREFIX + "ui/assets/data/keep.webp"), b"kept portrait")
                self.assertEqual(archive.read(PREFIX + "ui/assets/data/replace.webp"), b"new portrait")
                self.assertEqual(archive.read(PREFIX + "ui/assets/index-new.js"), b"new script")
                self.assertNotIn(PREFIX + "ui/assets/index-old.js", archive.namelist())
                self.assertEqual(archive.read(PREFIX + "StrongholdAssistant.exe"), b"host")
                source = archive.read(PREFIX + "UI-REVISION.txt").decode().strip()
                ui_receipt = json.loads(archive.read(PREFIX + "UI-BUILD-RECEIPT.json"))
                self.assertEqual(ui_receipt["uiSource"], source)
                self.assertEqual(ui_receipt["baseZipSha256"], hashlib.sha256(base.read_bytes()).hexdigest())
