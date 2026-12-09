import importlib.util
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('combined_portable', ROOT / 'scripts' / 'assemble-combined-portable.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CombinedPortableTests(unittest.TestCase):
    def make_sources(self, folder: Path, *, manual_extra: dict[str, bytes] | None = None):
        manual, badge = folder / 'manual.zip', folder / 'badge.zip'
        with ZipFile(manual, 'w') as archive:
            files = {
                'StrongholdAssistant-candidate/StrongholdAssistant.exe': b'manual exe',
                'StrongholdAssistant-candidate/ui/index.html': b'<html>manual</html>',
                'StrongholdAssistant-candidate/HOST-REVISION.txt': b'abc123\n',
                'StrongholdAssistant-candidate/data/operators.json': b'manual catalog',
            } | (manual_extra or {})
            for name, value in files.items():
                archive.writestr(name, value)
        with ZipFile(badge, 'w') as archive:
            for name, value in {
                'BadgeNight.exe': b'badge exe',
                'Run-Patched-BadgeNight.cmd': b'badge launcher',
                'Collect-BadgeNight-Report.cmd': b'badge collector',
                'maa-patched/MaaCore.dll': b'patched maa',
                'BUILD-RECEIPT.json': b'{"source":"def456"}',
                'data/operators.json': b'badge catalog',
            }.items():
                archive.writestr(name, value)
        return manual, badge

    def test_combines_without_overwriting_either_data_or_launcher(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manual, badge = self.make_sources(folder)
            output = folder / 'combined.zip'
            result = MODULE.assemble(manual, badge, output)
            self.assertEqual(15, result['entries'])
            with ZipFile(output) as archive:
                root = 'StrongholdAssistant-candidate/'
                self.assertEqual(b'manual catalog', archive.read(root + 'data/operators.json'))
                self.assertEqual(b'badge catalog', archive.read(root + 'BadgeNight/data/operators.json'))
                self.assertEqual(b'badge exe', archive.read(root + 'BadgeNight/BadgeNight.exe'))
                launcher = archive.read(root + 'Run-BadgeNight.cmd')
                self.assertIn(b'--runs 1 --attempts 1', launcher)
                self.assertIn(b'if "%~1"==""', launcher)
                self.assertIn(b'Run-Patched-BadgeNight.cmd" %*', launcher)
                smart = archive.read(root + 'Run-Smart-BadgeNight-Test.cmd')
                self.assertIn(b'--runs 1 --attempts 1 --external-shop', smart)
                collector = archive.read(root + 'Collect-BadgeNight-Report.cmd')
                self.assertIn(b'Collect-BadgeNight-Report.cmd', collector)
                self.assertEqual(b'badge collector', archive.read(root + 'BadgeNight/Collect-BadgeNight-Report.cmd'))
                self.assertIn('默认都只跑一局'.encode(), archive.read(root + 'COMBINED-READ-ME.txt'))
                self.assertIn('位于 BadgeNight 子文件夹'.encode(), archive.read(root + 'COMBINED-READ-ME.txt'))
                self.assertIn('只用于极速模拟'.encode(), archive.read(root + 'COMBINED-READ-ME.txt'))
                self.assertIn('放弃已有存档'.encode(), archive.read(root + 'COMBINED-READ-ME.txt'))
                self.assertIn('桌面会生成最新一局报告 ZIP'.encode(), archive.read(root + 'COMBINED-READ-ME.txt'))
                self.assertEqual('abc123', __import__('json').loads(archive.read(root + 'COMBINED-BUILD-RECEIPT.json'))['manualSource'])
            self.assertIn(result['sha256'], output.with_suffix('.zip.sha256').read_text())

    def test_refuses_manual_bundle_with_existing_badge_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manual, badge = self.make_sources(folder, manual_extra={
                'StrongholdAssistant-candidate/BadgeNight/old.txt': b'old'
            })
            with self.assertRaisesRegex(ValueError, 'already contains'):
                MODULE.assemble(manual, badge, folder / 'combined.zip')


if __name__ == '__main__':
    unittest.main()
