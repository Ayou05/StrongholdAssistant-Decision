import gzip
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / 'decision-replay/summarize_collection.py'
spec = importlib.util.spec_from_file_location('summarize_collection', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CollectionSummaryTests(unittest.TestCase):
    def test_joins_display_with_same_revision_and_keeps_observation_limits(self):
        events = [
            {'at': '2026-12-10T10:00:01Z', 'kind': 'shopAdvice', 'data': {
                'round': 1, 'lastScannedFrameAt': '2026-12-10T10:00:00Z',
                'advice': {'stateRevision': 7, 'status': 'ready', 'facts': {'round': 1}}}},
            {'at': '2026-12-10T10:00:02Z', 'kind': 'decisionDisplay', 'data': {
                'revision': 7, 'title': '先买第 2 格折桠', 'kind': 'guided'}},
            {'at': '2026-12-10T10:00:03Z', 'kind': 'shopAdvice', 'data': {
                'round': 1, 'advice': {'stateRevision': 8, 'status': 'unavailable'}}},
            {'at': '2026-12-10T10:00:04Z', 'kind': 'decisionDisplay', 'data': {
                'revision': 99, 'title': '先核对场上', 'kind': 'waiting'}},
            {'at': '2026-12-10T10:00:05Z', 'kind': 'shopAdvice', 'data': {
                'round': 2, 'advice': {'stateRevision': 10, 'status': 'ready'}}},
            {'at': '2026-12-10T10:00:06Z', 'kind': 'decisionDisplay', 'data': {
                'revision': 10, 'title': '先升到 3 级', 'kind': 'guided'}},
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'collection.zip'
            with ZipFile(path, 'w') as archive:
                archive.writestr('meta.json', json.dumps({'match': {'mode': '规程 14'}}))
                archive.writestr('rounds.jsonl', json.dumps({
                    'round': 1, 'start': {'money': 6}, 'end': {'money': 1},
                    'purchases': ['折桠'], 'refreshes': 1, 'upgraded': False,
                    'hpChange': None,
                }))
                # The product appends separate gzip members to this file.
                archive.writestr('log.jsonl.gz', b''.join(gzip.compress((json.dumps(item) + '\n').encode())
                                                     for item in events))
                archive.writestr('result.json', json.dumps({'cleared': False, 'reachedRound': 3}))
            report = module.summarize(path)
        self.assertEqual(report['evidence']['observedPurchaseCount'], 1)
        self.assertEqual(report['displayedDecisions'][0]['round'], 1)
        self.assertEqual(report['displayedDecisions'][0]['frameToDisplayMs'], 2000)
        self.assertIsNone(report['displayedDecisions'][1]['round'])
        text = module.readable(report)
        self.assertIn('画面观察到买入：折桠', text)
        self.assertIn('先买第 2 格折桠', text)
        self.assertIn('未能对上回合的界面建议', text)
        self.assertIn('第 2 回合：先升到 3 级', text)
        self.assertIn('不代表玩家照做', text)
        self.assertNotIn('错过折桠', text)

    def test_missing_logs_and_result_are_unknown_not_zero_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / 'rounds.jsonl').write_text(json.dumps({
                'round': 2, 'start': {'money': None}, 'end': {'money': 4},
                'purchases': None, 'refreshes': None, 'upgraded': None,
            }), encoding='utf-8')
            report = module.summarize(path)
        text = module.readable(report)
        self.assertIn('未保存结算', text)
        self.assertIn('资金 ? → 4', text)
        self.assertIn('没有可核对的“已显示建议”记录', text)
        self.assertNotIn('没有买牌', text)


if __name__ == '__main__':
    unittest.main()
