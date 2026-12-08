"""A source-page edit must show its semantic impact without approving rules."""

from pathlib import Path
import json
import runpy
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
SUMMARY = ROOT / 'scripts/prts-review-summary.py'
SNAPSHOT = runpy.run_path(str(ROOT / 'scripts/prts_review_snapshot.py'))


class EnemyReviewSnapshotTests(unittest.TestCase):
    def test_ignores_provenance_but_reports_changed_enemy_fields(self):
        old = {'enemies': {'a': {'id': 'a', 'name': '甲', 'attributes': {'攻击力': '100'}}}}
        current = {'entities': {'enemies': [
            {'id': 'a', 'name': '甲', 'attributes': {'攻击力': '120'}, 'provenance': {'source': 'new'}},
            {'id': 'b', 'name': '乙', 'attributes': {}, 'provenance': {}},
        ]}}
        delta = SNAPSHOT['enemy_delta'](current, old)
        self.assertEqual(['乙'], [row['name'] for row in delta['added']])
        self.assertEqual(['attributes'], delta['changed'][0]['fields'])
        self.assertEqual([], delta['removed'])

    def test_page_revision_check_matches_titles_and_values(self):
        revisions = {'pages': [{'title': '卫戍协议/敌方资料', 'revid': 2}]}
        manifest = {'sourceRefs': [{'title': '敌方资料', 'revid': 2,
                                    'url': 'https://prts.wiki/w/卫戍协议/敌方资料'}]}
        self.assertTrue(SNAPSHOT['capture_matches_revisions'](revisions, manifest))
        manifest['sourceRefs'][0]['revid'] = 3
        self.assertFalse(SNAPSHOT['capture_matches_revisions'](revisions, manifest))

    def test_cli_guard_rejects_changed_capture_before_catalog_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            revisions = {'pages': [{'title': '卫戍协议/敌方资料', 'revid': 2}]}
            manifest = {'sourceRefs': [{'title': '敌方资料', 'revid': 3,
                                        'url': 'https://prts.wiki/w/卫戍协议/敌方资料'}]}
            for name, obj in [('revisions.json', revisions), ('manifest.json', manifest)]:
                (root / name).write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
            command = [sys.executable, str(ROOT / 'scripts/prts_review_snapshot.py'), '--verify',
                       str(root / 'revisions.json'), str(root / 'manifest.json')]
            changed = subprocess.run(command, text=True, capture_output=True)
            self.assertNotEqual(0, changed.returncode)
            self.assertIn('不发布图鉴', changed.stderr)
            manifest['sourceRefs'][0]['revid'] = 2
            (root / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
            matched = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(0, matched.returncode)

    def test_page_revision_with_unchanged_records_is_not_called_rule_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = {'releaseId': 'candidate', 'createdAt': '2026-12-03',
                        'counts': {'operators': 1, 'covenants': 1, 'strategies': 1},
                        'activatable': False, 'blockers': ['pending-update'],
                        'sourceRefs': [{'title': '敌方资料', 'revid': 2,
                                        'url': 'https://prts.wiki/w/卫戍协议/敌方资料'}]}
            release = {'entities': {'enemies': [{'id': 'a', 'name': '甲', 'attributes': {},
                                                'provenance': {'revid': 2}}]}}
            review = {'releaseId': 'candidate', 'categories': {
                kind: [] for kind in ('operators', 'covenants', 'strategies')}}
            revisions = {'pages': [{'title': '卫戍协议/敌方资料', 'revid': 1}]}
            enemy = {'schemaVersion': 1, 'sourceRevid': 1,
                     'enemies': {'a': {'id': 'a', 'name': '甲', 'attributes': {}}}}
            for name, obj in [('manifest.json', manifest), ('release.json', release),
                              ('review.json', review), ('revisions.json', revisions), ('enemy.json', enemy)]:
                (root / name).write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
            result = subprocess.run([sys.executable, str(SUMMARY), str(root / 'manifest.json'),
                                     str(root / 'review.json'), '--previous-revisions', str(root / 'revisions.json'),
                                     '--enemy-snapshot', str(root / 'enemy.json'), '--release', str(root / 'release.json')],
                                    text=True, capture_output=True, check=True)
            self.assertIn('修订 1 → 2', result.stdout)
            self.assertIn('新增 0、变化 0、移除 0', result.stdout)
            self.assertIn('未解析的说明文字可能变化', result.stdout)
            self.assertIn('计算规则：暂不启用', result.stdout)


if __name__ == '__main__':
    unittest.main()
