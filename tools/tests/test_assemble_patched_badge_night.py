import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/assemble-patched-badge-night.py'
spec = importlib.util.spec_from_file_location('assemble_patched_badge_night', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AssemblePatchedBadgeNightTests(unittest.TestCase):
    def test_command_rejects_wrong_assistant_source_before_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, str(SCRIPT),
                '--official', str(Path(folder) / 'missing.zip'),
                '--artifact', str(Path(folder) / 'missing-artifact'),
                '--managed', str(Path(folder) / 'missing-managed'),
                '--output', str(Path(folder) / 'bundle.zip'),
                '--maa-source', 'maa-commit', '--assistant-source', 'wrong-commit'],
                capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('助手源码提交不匹配', result.stderr)
            self.assertFalse((Path(folder) / 'bundle.zip').exists())

    def test_replaces_only_reviewed_core_and_resources_with_source_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            official, artifact, managed, output = (root / name for name in
                                                   ('official.zip', 'artifact', 'managed', 'bundle.zip'))
            with zipfile.ZipFile(official, 'w') as archive:
                archive.writestr('MaaCore.dll', 'official-core')
                archive.writestr('LICENSE', 'AGPL-3.0-only')
                for target in module.RESOURCE_PATHS.values():
                    archive.writestr(target, 'old-resource')
            artifact.mkdir()
            (artifact / 'MaaCore.dll').write_bytes(b'new-core')
            (artifact / 'LICENSE-MAA-AGPL-3.0.txt').write_text('AGPL-3.0-only')
            for name in module.RESOURCE_PATHS:
                (artifact / name).write_text('new-' + name)
            purchase = json.dumps({'equipment_names': ['盟约之币', '维式重锤']}, ensure_ascii=False)
            (artifact / 'purchase.json').write_text(purchase)
            (artifact / 'SOURCE-AND-SHA256.txt').write_text(
                'source=maa-commit\nMaaCore.dll.sha256=' + module.digest(artifact / 'MaaCore.dll'))
            (managed / 'data/model/ocr').mkdir(parents=True)
            (managed / 'data/model/ocr/model.bin').write_bytes(b'ocr')
            catalog = root / 'equipment.json'
            catalog.write_text(json.dumps({'equipment': [
                {'name': '盟约之币'}, {'name': '维式重锤'}]}, ensure_ascii=False))
            (managed / 'recognizer/runtimes/win-x64').mkdir(parents=True)
            (managed / 'recognizer/runtimes/win-x64/native.dll').write_bytes(b'win')
            (managed / 'recognizer/runtimes/osx-x64').mkdir()
            (managed / 'recognizer/runtimes/osx-x64/native.dylib').write_bytes(b'mac')
            (managed / 'recognizer/OpeningRecognizer.exe').write_bytes(b'recognizer')
            (managed / 'BadgeNight.exe').write_bytes(b'badge')
            (managed / '带补丁测试包说明.md').write_text('test')
            for name in ('LICENSE', 'LICENSE.upstream', 'NOTICE', 'ASSETS.md'):
                (managed / name).write_text(name)
            with patch.object(module, 'EQUIPMENT_CATALOG', catalog), patch.object(module, 'OFFICIAL_SHA256', module.digest(official)):
                result = module.assemble(official, artifact, managed, output,
                                         'maa-commit', 'assistant-commit')
            self.assertEqual(result['maaSource'], 'maa-commit')
            self.assertEqual(result['bundleSha256'], module.digest(output))
            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read('maa-patched/MaaCore.dll'), b'new-core')
                self.assertEqual(archive.read('maa-patched/LICENSE'), b'AGPL-3.0-only')
                self.assertEqual(archive.read('LICENSE'), b'LICENSE')
                self.assertEqual(archive.read('maa-patched/' + module.RESOURCE_PATHS['purchase.json']), purchase.encode())
                self.assertIn('data/model/ocr/model.bin', archive.namelist())
                self.assertNotIn('recognizer/runtimes/osx-x64/native.dylib', archive.namelist())
                self.assertEqual(json.loads(archive.read('BUILD-RECEIPT.json'))['assistantSource'], 'assistant-commit')
                self.assertEqual(json.loads(archive.read('BUILD-RECEIPT.json'))['equipmentNames'], 2)
                collector = archive.read('Collect-BadgeNight-Report.cmd').decode('ascii')
                self.assertIn('nightly-runs', collector)
                self.assertIn('Compress-Archive', collector)
                self.assertIn('Stronghold-report-', collector)
            with patch.object(module, 'EQUIPMENT_CATALOG', catalog), patch.object(module, 'OFFICIAL_SHA256', module.digest(official)):
                with self.assertRaisesRegex(ValueError, '源码提交'):
                    module.assemble(official, artifact, managed, root / 'bad.zip',
                                    'wrong-commit', 'assistant-commit')
            self.assertFalse((root / 'bad.zip').exists())
            (artifact / 'purchase.json').write_text(json.dumps({'equipment_names': ['维式重锤']}, ensure_ascii=False))
            with patch.object(module, 'EQUIPMENT_CATALOG', catalog), patch.object(module, 'OFFICIAL_SHA256', module.digest(official)):
                with self.assertRaisesRegex(ValueError, '商店装备目录与助手图鉴不一致'):
                    module.assemble(official, artifact, managed, root / 'missing-equipment.zip',
                                    'maa-commit', 'assistant-commit')
            self.assertFalse((root / 'missing-equipment.zip').exists())


if __name__ == '__main__':
    unittest.main()
