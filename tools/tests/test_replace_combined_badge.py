import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from zipfile import ZipFile

replace = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/replace-combined-badge.py"))["replace"]


class ReplaceCombinedBadgeTests(unittest.TestCase):
    def test_replaces_auto_folder_and_preserves_manual_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            base, badge, result = (path / name for name in ("old.zip", "badge.zip", "new.zip"))
            root = "portable"
            with ZipFile(base, "w") as archive:
                archive.writestr(f"{root}/StrongholdAssistant.exe", b"manual exe")
                archive.writestr(f"{root}/ui/index.html", b"manual ui")
                archive.writestr(f"{root}/Run-BadgeNight.cmd", b"launcher")
                archive.writestr(f"{root}/BadgeNight/BadgeNight.exe", b"old auto")
                archive.writestr(f"{root}/COMBINED-BUILD-RECEIPT.json", b"{}")
            core, exe = b"patched core", b"new auto"
            receipt = {"patchedCoreSha256": hashlib.sha256(core).hexdigest(),
                       "badgeNightSha256": hashlib.sha256(exe).hexdigest()}
            with ZipFile(badge, "w") as archive:
                archive.writestr("BadgeNight.exe", exe)
                archive.writestr("Run-Patched-BadgeNight.cmd", b"launcher")
                archive.writestr("Collect-BadgeNight-Report.cmd", b"report collector")
                archive.writestr("maa-patched/MaaCore.dll", core)
                archive.writestr("BUILD-RECEIPT.json", json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "recognizer/OpeningRecognizer.exe"):
                replace(base, badge, result)
            with ZipFile(badge, "a") as archive:
                archive.writestr("recognizer/OpeningRecognizer.exe", b"recognizer")
                archive.writestr("recognizer/runtimes/win-x64/native/MaaFramework.dll", b"native")
                archive.writestr("recognizer/runtimes/win-x64/native/fastdeploy_ppocr_maa.dll", b"ocr")
            report = replace(base, badge, result)
            self.assertEqual(report["badge"], receipt)
            with ZipFile(result) as archive:
                self.assertEqual(archive.read(f"{root}/StrongholdAssistant.exe"), b"manual exe")
                self.assertEqual(archive.read(f"{root}/ui/index.html"), b"manual ui")
                self.assertEqual(archive.read(f"{root}/BadgeNight/BadgeNight.exe"), exe)
                self.assertEqual(archive.read(f"{root}/BadgeNight/maa-patched/MaaCore.dll"), core)
                self.assertIn(b'--runs 1 --attempts 1', archive.read(f"{root}/Run-BadgeNight.cmd"))
                self.assertIn(b'--runs 1 --attempts 1 --external-shop',
                              archive.read(f"{root}/Run-Smart-BadgeNight-Test.cmd"))
                self.assertIn('默认都只跑一局'.encode(), archive.read(f"{root}/COMBINED-READ-ME.txt"))
                self.assertIn('位于 BadgeNight 子文件夹'.encode(), archive.read(f"{root}/COMBINED-READ-ME.txt"))
                self.assertIn('只用于极速模拟'.encode(), archive.read(f"{root}/COMBINED-READ-ME.txt"))
                self.assertIn('放弃已有存档'.encode(), archive.read(f"{root}/COMBINED-READ-ME.txt"))
                self.assertIn(b"Collect-BadgeNight-Report.cmd",
                              archive.read(f"{root}/Collect-BadgeNight-Report.cmd"))
                self.assertEqual(archive.read(f"{root}/BadgeNight/Collect-BadgeNight-Report.cmd"), b"report collector")
                self.assertEqual(json.loads(archive.read(f"{root}/COMBINED-BUILD-RECEIPT.json"))["scope"],
                                 "BadgeNight folder replaced; manual executable, UI and assets retained")
            repeated = path / "replaced-again.zip"
            replace(result, badge, repeated)
            with ZipFile(repeated) as archive:
                self.assertEqual(1, archive.namelist().count(f"{root}/Run-Smart-BadgeNight-Test.cmd"))
                self.assertIn(b'--external-shop', archive.read(f"{root}/Run-Smart-BadgeNight-Test.cmd"))


if __name__ == "__main__":
    unittest.main()
