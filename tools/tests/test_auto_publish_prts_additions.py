import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('auto_additions', ROOT / 'scripts/auto-publish-prts-additions.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def catalog(rows, release='r1'):
    return {'schemaVersion': 1, 'releaseId': release, 'fetchedAt': '2026-12-05T00:00:00Z',
            'operators': rows, 'operatorsSha256': hashlib.sha256(json.dumps(
                rows, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}


def operator(index, *, name=None, trait='旧数值', revision=100):
    return {'id': f'id{index}', 'gameId': f'char{index}', 'name': name or f'干员{index}',
            'aliases': [], 'tier': 1, 'covenants': ['c1'], 'trait': trait,
            'sourceUrl': 'https://prts.wiki/w/test', 'sourceRevision': revision}


class AutoPublishAdditionsTests(unittest.TestCase):
    def setUp(self):
        self.old_rows = [operator(i) for i in range(100)]
        self.old = catalog(self.old_rows)

    def test_publishes_new_operator_without_unreviewed_existing_value(self):
        changed = [operator(0, trait='未审核的新数值'), *self.old_rows[1:], operator(100, revision=101)]
        merged, names, pending = MODULE.additions_only(self.old, catalog(changed, 'r2'))
        self.assertEqual(names, ['干员100'])
        self.assertEqual(pending, [])
        self.assertEqual(merged['operators'][0]['trait'], '旧数值')
        self.assertEqual(merged['operators'][-1]['name'], '干员100')
        self.assertEqual(MODULE.PREPARE['read_catalog'](self.write(merged))['releaseId'],
                         'r2-display-additions')
        summary, changes = MODULE.PREPARE['make_packet'](self.old, merged)
        self.assertEqual(len(changes['added']), 1)
        self.assertEqual(changes['modified'], {})
        self.assertIn('干员100', summary)

    def test_no_additions_does_not_publish_value_changes(self):
        self.assertEqual(MODULE.additions_only(self.old, catalog(
            [operator(0, trait='新数值'), *self.old_rows[1:]], 'r2')), (None, [], []))

    def test_new_operator_with_unknown_tier_is_display_only(self):
        newcomer = {**operator(100, revision=101), 'tier': None}
        merged, names, pending = MODULE.additions_only(
            self.old, catalog([operator(0, trait='未审核数值'), *self.old_rows[1:], newcomer], 'r2'))
        self.assertEqual(names, ['干员100'])
        self.assertEqual(pending, [])
        self.assertIsNone(merged['operators'][-1]['tier'])
        self.assertEqual(merged['operators'][0]['trait'], '旧数值')
        MODULE.PREPARE['read_catalog'](self.write(merged))

    def test_new_operator_rejects_invalid_known_tier(self):
        for tier in (0, 7, '4', True):
            with self.subTest(tier=tier), self.assertRaisesRegex(ValueError, '身份或 PRTS 来源待核对'):
                MODULE.additions_only(self.old, catalog([*self.old_rows, {**operator(100, revision=101), 'tier': tier}], 'r2'))

    def test_rotation_publishes_new_entries_and_marks_old_for_review(self):
        prts_only = {**operator(100, revision=101), 'id': 'prts-op-0123456789abcdef', 'gameId': None}
        candidate = catalog([*self.old_rows[2:], prts_only,
                             operator(101, revision=101), operator(102, revision=101)], 'r2')
        merged, names, pending = MODULE.additions_only(self.old, candidate)
        self.assertEqual(names, ['干员100', '干员101', '干员102'])
        self.assertEqual(pending, ['干员0', '干员1'])
        self.assertEqual(len(merged['operators']), 103)
        self.assertEqual(merged['operators'][0]['reviewStatus'], 'pending-rotation')
        self.assertEqual(merged['operators'][1]['reviewStatus'], 'pending-rotation')
        self.assertEqual(merged['operators'][2]['trait'], '旧数值')
        self.assertEqual(MODULE.PREPARE['read_catalog'](self.write(merged))['operatorsSha256'],
                         merged['operatorsSha256'])
        again, new_names, still_pending = MODULE.additions_only(merged, candidate)
        self.assertIsNone(again)
        self.assertEqual(new_names, [])
        self.assertEqual(still_pending, ['干员0', '干员1'])
        restored = catalog([*self.old_rows, *candidate['operators'][-3:]], 'r3')
        cleared, _, no_pending = MODULE.additions_only(merged, restored)
        self.assertEqual(no_pending, [])
        self.assertNotIn('reviewStatus', cleared['operators'][0])

    def test_rejects_disappearance_and_suspicious_identity(self):
        for rows in ([*self.old_rows[11:], operator(100, revision=101)],
                     [*self.old_rows[:-1], operator(100, revision=100)],
                     [*self.old_rows, operator(100, revision=99)],
                     [*self.old_rows, operator(100, name='干员0', revision=101)],
                     [*self.old_rows, {**operator(100, revision=101), 'gameId': 'char0'}],
                     [*self.old_rows, *[operator(i, revision=101) for i in range(100, 111)]]):
            with self.subTest(rows=len(rows), last=rows[-1]['name']), self.assertRaises(ValueError):
                MODULE.additions_only(self.old, catalog(rows, 'r2'))

    def test_refuses_stale_public_base_before_push(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            remote = root / 'remote.git'
            subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
            current = self.write(self.old, root / 'current.json')
            candidate = self.write(catalog([*self.old_rows, operator(100, revision=101)], 'r2'), root / 'candidate.json')
            packet = root / 'seed'
            packet.mkdir()
            (packet / 'operators.json').write_bytes(current.read_bytes())
            (packet / 'changes.json').write_text(json.dumps({'releaseId': 'r1',
                'candidateSha256': hashlib.sha256(current.read_bytes()).hexdigest()}))
            (packet / 'REVIEW.md').write_text('review')
            MODULE.PUBLISH['publish'](packet, str(remote), hashlib.sha256(current.read_bytes()).hexdigest(), True, 'main')
            result = MODULE.publish_additions(current, candidate, str(remote), 'main', True)
            self.assertIn('干员100', result)
            published = subprocess.run(['git', '--git-dir', str(remote), 'show', 'main:operators.json'],
                                       check=True, capture_output=True).stdout
            self.assertEqual(json.loads(published)['operators'][-1]['name'], '干员100')
            # The public branch moves after the candidate was downloaded.
            different = self.write(catalog([*self.old_rows, operator(101, revision=101)], 'other'), root / 'different.json')
            (packet / 'operators.json').write_bytes(different.read_bytes())
            (packet / 'changes.json').write_text(json.dumps({'releaseId': 'other',
                'candidateSha256': hashlib.sha256(different.read_bytes()).hexdigest()}))
            MODULE.PUBLISH['publish'](packet, str(remote), hashlib.sha256(different.read_bytes()).hexdigest(), True, 'main')
            with self.assertRaisesRegex(ValueError, '线上图鉴已变化'):
                MODULE.publish_additions(current, candidate, str(remote), 'main', True)

    def test_bundled_catalog_publishes_only_new_display_entry(self):
        bundled = json.loads((ROOT / 'data/prts_operator_reference.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            current = self.write(bundled, root / 'current.json')
            candidate = json.loads(current.read_text(encoding='utf-8'))
            candidate['releaseId'] += '-local-replay'
            candidate['operators'][0]['trait'] = '未审核数值，不应随图鉴新增发布'
            added = {**bundled['operators'][0], 'id': 'prts-op-0123456789abcdef',
                     'gameId': None, 'name': '本地测试干员（不发布）', 'aliases': [],
                     'trait': '仅用于本地链路验证',
                     'sourceRevision': max(row['sourceRevision'] for row in bundled['operators']) + 1}
            candidate['operators'].append(added)
            candidate = catalog(candidate['operators'], candidate['releaseId'])
            candidate_path = self.write(candidate, root / 'candidate.json')
            remote = root / 'remote.git'
            subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
            packet = root / 'seed'
            packet.mkdir()
            (packet / 'operators.json').write_bytes(current.read_bytes())
            (packet / 'changes.json').write_text(json.dumps({
                'releaseId': bundled['releaseId'],
                'candidateSha256': hashlib.sha256(current.read_bytes()).hexdigest()}))
            (packet / 'REVIEW.md').write_text('local replay')
            digest = hashlib.sha256(current.read_bytes()).hexdigest()
            MODULE.PUBLISH['publish'](packet, str(remote), digest, True, 'main')
            result = MODULE.publish_additions(current, candidate_path, str(remote), 'main', True)
            self.assertIn(added['name'], result)
            published = subprocess.run(['git', '--git-dir', str(remote), 'show', 'main:operators.json'],
                                       check=True, capture_output=True).stdout
            accepted = MODULE.PREPARE['read_catalog'](self.write(json.loads(published)))
            self.assertEqual(accepted['operators'][:len(bundled['operators'])], bundled['operators'])
            self.assertEqual(accepted['operators'][-1], added)

    def write(self, value, path=None):
        if path is None:
            folder = tempfile.mkdtemp()
            self.addCleanup(lambda: __import__('shutil').rmtree(folder))
            path = Path(folder) / 'catalog.json'
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return path


if __name__ == '__main__':
    unittest.main()
