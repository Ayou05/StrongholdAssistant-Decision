"""The reviewed catalog can be published without exposing source code."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/publish-reviewed-prts-catalog.py'
SPEC = importlib.util.spec_from_file_location('catalog_publisher', SCRIPT)
PUBLISHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PUBLISHER)


class PublishReviewedCatalogTests(unittest.TestCase):
    def test_review_digest_private_branch_and_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            remote = root / 'remote.git'
            subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
            packet = root / 'packet'
            packet.mkdir()
            source = ROOT / 'data/prts_operator_reference.json'
            (packet / 'operators.json').write_bytes(source.read_bytes())
            (packet / 'REVIEW.md').write_text('已审阅\n', encoding='utf-8')
            release_id = json.loads(source.read_text(encoding='utf-8'))['releaseId']
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            (packet / 'changes.json').write_text(json.dumps({'releaseId': release_id,
                                                             'candidateSha256': digest}), encoding='utf-8')

            self.assertIn(digest, PUBLISHER.publish(packet, str(remote), None, False))
            with self.assertRaisesRegex(ValueError, '审核摘要不匹配'):
                PUBLISHER.publish(packet, str(remote), '0' * 64, True)
            self.assertIn('已发布图鉴', PUBLISHER.publish(packet, str(remote), digest, True))
            self.assertIn('无需发布', PUBLISHER.publish(packet, str(remote), digest, True))

            branches = subprocess.run(['git', '--git-dir', str(remote), 'branch', '--format=%(refname:short)'],
                                      check=True, capture_output=True, text=True).stdout.splitlines()
            self.assertEqual(branches, ['catalog'])
            published = subprocess.run(['git', '--git-dir', str(remote), 'show', 'catalog:operators.json'],
                                       check=True, capture_output=True).stdout
            self.assertEqual(published, source.read_bytes())

            (packet / 'operators.json').write_bytes(source.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, '审核后图鉴文件发生变化'):
                PUBLISHER.publish(packet, str(remote), None, False)

    def test_packet_must_match_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            packet = Path(folder)
            (packet / 'operators.json').write_bytes((ROOT / 'data/prts_operator_reference.json').read_bytes())
            (packet / 'REVIEW.md').write_text('已审阅\n', encoding='utf-8')
            (packet / 'changes.json').write_text('{"releaseId":"wrong"}\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '不是同一批次'):
                PUBLISHER.publish(packet, str(packet / 'remote.git'), None, False)

    def test_reviewed_catalog_can_publish_to_a_separate_main_branch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            remote = root / 'data-only.git'
            subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
            packet = root / 'packet'
            packet.mkdir()
            source = ROOT / 'data/prts_operator_reference.json'
            packet.joinpath('operators.json').write_bytes(source.read_bytes())
            packet.joinpath('REVIEW.md').write_text('已审阅\n', encoding='utf-8')
            release_id = json.loads(source.read_text(encoding='utf-8'))['releaseId']
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            packet.joinpath('changes.json').write_text(json.dumps({
                'releaseId': release_id, 'candidateSha256': digest}), encoding='utf-8')
            self.assertIn('已发布图鉴', PUBLISHER.publish(packet, str(remote), digest, True, 'main'))
            self.assertIn('无需发布', PUBLISHER.publish(packet, str(remote), digest, True, 'main'))
            published = subprocess.run(['git', '--git-dir', str(remote), 'ls-tree', '--name-only', 'main'],
                                       check=True, capture_output=True, text=True).stdout.splitlines()
            self.assertEqual(published, ['README.md', 'operators.json'])
            readme = subprocess.run(['git', '--git-dir', str(remote), 'show', 'main:README.md'],
                                    check=True, capture_output=True, text=True).stdout
            self.assertIn('PRTS', readme)
            self.assertIn('版权与署名、相同方式共享条款', readme)
            with self.assertRaisesRegex(ValueError, '分支名'):
                PUBLISHER.publish(packet, str(remote), digest, True, '../main')


if __name__ == '__main__':
    unittest.main()
