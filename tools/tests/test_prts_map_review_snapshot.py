"""PRTS battlefield changes stay concise and cannot silently become rules."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from prts_map_review_snapshot import map_delta, snapshot  # noqa: E402


class MapReviewSnapshotTests(unittest.TestCase):
    def test_delta_names_only_actual_map_changes(self):
        before = {'maps': {
            'prts-map-01': {'name': '#01', 'availability': ['规程等级1~4']},
            'prts-map-02': {'name': '#02', 'availability': ['规程等级5~8']},
        }}
        after = {'entities': {'maps': [
            {'id': 'prts-map-01', 'name': '#01', 'availability': ['规程等级1~4'], 'provenance': {'changed': True}},
            {'id': 'prts-map-03', 'name': '#03', 'availability': ['规程等级9~20']},
        ]}}
        delta = map_delta(after, before)
        self.assertEqual([row['name'] for row in delta['added']], ['#03'])
        self.assertEqual([row['name'] for row in delta['removed']], ['#02'])
        self.assertEqual(delta['changed'], [])
        self.assertEqual(map_delta(after, snapshot(after, {'sourceRefs': [
            {'title': '卫戍协议·规程/战场一览', 'revid': 451034}
        ]}))['changed'], [])

    def test_summary_shows_old_and_new_availability(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def save(name, value):
                path = root / name
                path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
                return path
            title = '卫戍协议·规程/战场一览'
            url = 'https://prts.wiki/w/%E5%8D%AB%E6%88%8D%E5%8D%8F%E8%AE%AE%C2%B7%E8%A7%84%E7%A8%8B/%E6%88%98%E5%9C%BA%E4%B8%80%E8%A7%88'
            manifest = save('manifest.json', {'releaseId': 'test', 'createdAt': '2026-12-05',
                'counts': {'operators': 0, 'covenants': 0, 'strategies': 0},
                'activatable': False, 'blockers': ['waves-missing'],
                'sourceRefs': [{'title': title, 'url': url, 'revid': 102}]})
            review = save('review.json', {'releaseId': 'test', 'categories': {
                'operators': [], 'covenants': [], 'strategies': []}})
            revisions = save('revisions.json', {'pages': [{'title': title, 'revid': 101}]})
            old = save('old.json', {'sourceRevid': 101, 'maps': {
                'prts-map-01': {'name': '#01', 'availability': ['规程等级1~4']}}})
            release = save('release.json', {'entities': {'maps': [
                {'id': 'prts-map-01', 'name': '#01', 'availability': ['规程等级1~5']} ]}})
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/prts-review-summary.py'),
                str(manifest), str(review), '--previous-revisions', str(revisions),
                '--map-snapshot', str(old), '--release', str(release)],
                text=True, capture_output=True, check=True,
                env={'PYTHONPATH': str(ROOT / 'tools/data-etl/src')})
            self.assertIn('战场适用范围：新增 0、变化 1、移除 0', result.stdout)
            self.assertIn('旧「规程等级1~4」→ 新「规程等级1~5」', result.stdout)
            self.assertIn('暂不启用', result.stdout)


if __name__ == '__main__':
    unittest.main()
