import gzip
import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/summarize_manual_collection.py'
spec = importlib.util.spec_from_file_location('manual_collection_summary', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ManualCollectionSummaryTests(unittest.TestCase):
    @staticmethod
    def shop_event(level, names, tiers, thirds=(), bought_slot=None):
        prices = {item['shopSlot']: item.get('price', 4) for item in thirds}
        cards = [{'kind': {'value': 'operator'}, 'card': {'value': {
                    'id': {'value': name}, 'name': {'value': name}}},
                  'tier': {'value': tier}, 'price': {'value': prices.get(i, 3)},
                  'bought': {'value': i == bought_slot}}
                 for i, (name, tier) in enumerate(zip(names, tiers))]
        confirmed = [{**item, 'name': names[item['shopSlot']], 'price': item.get('price', 4),
                      'normalCopies': 2} for item in thirds]
        return {'at': '2026-12-03T00:00:02Z', 'kind': 'shopAdvice', 'data': {
            'round': 1, 'state': {'round': {'value': 1}, 'level': {'value': level},
                                  'money': {'value': 12}, 'shop': cards},
            'advice': {'facts': {'shelfComplete': True, 'rosterFresh': True, 'money': 12,
                'visibleOffers': [{'shopSlot': i, 'name': name, 'price': prices.get(i, 3)}
                                  for i, name in enumerate(names) if i != bought_slot],
                'thirdCopies': confirmed}}}}

    def package(self, events):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'one-match.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('meta.json', json.dumps({'match': {'mode': '规程'}, 'context': {'theme': 'closure'}}))
            archive.writestr('rounds.jsonl', json.dumps({
                'round': 1, 'startAt': '2026-12-03T00:00:00Z', 'openingShop': {'0': '角峰'},
                'purchases': ['角峰'], 'refreshes': 1, 'restEnd': 'round-frames/01-rest-end.jpg',
            }))
            first = [json.dumps(row) for row in events[:1]]
            rest = [json.dumps(row) for row in events[1:]]
            archive.writestr('log.jsonl.gz', gzip.compress(('\n'.join(first) + '\n').encode())
                             + gzip.compress(('\n'.join(rest) + '\n').encode()))
            archive.writestr('result.json', json.dumps({'cleared': True, 'reachedRound': 1}))
        return path

    def test_concatenated_logs_capture_advice_latency_and_withdrawal(self):
        package = self.package([
            {'at': '2026-12-03T00:00:01Z', 'kind': 'recognize', 'data': {'milliseconds': 180, 'error': None}},
            {'at': '2026-12-03T00:00:02Z', 'kind': 'shopAdvice', 'data': {'round': 1,
                'advice': {'status': 'unavailable', 'facts': {'visibleOffers': [{'name': '角峰'}]}}}},
            {'at': '2026-12-03T00:00:03Z', 'kind': 'shopAdvice', 'data': {'round': 1,
                'advice': {'status': 'unavailable', 'facts': None}}},
        ])
        summary = module.summarize(package)
        self.assertEqual(3, summary['decisionEvents'] + summary['recognitionCount'])
        self.assertEqual(2.0, summary['rounds'][0]['firstAdviceSeconds'])
        self.assertEqual(1, summary['rounds'][0]['adviceUpdates'])
        self.assertEqual(1, summary['rounds'][0]['withdrawals'])
        self.assertIn('建议更新 / 撤回', module.render(summary))

    def test_older_package_does_not_claim_no_advice_was_shown(self):
        summary = module.summarize(self.package([]))
        self.assertEqual(0, summary['decisionEvents'])
        self.assertEqual(0, summary['displayCount'])
        self.assertIn('不能据此断定当时没有出现建议', module.render(summary))

    def test_display_receipts_separate_host_output_and_visible_recommendation(self):
        package = self.package([
            {'at': '2026-12-03T00:00:01Z', 'kind': 'shopAdvice', 'data': {'round': 1,
                'lastScannedFrameAt': '2026-12-03T00:00:00.800Z',
                'advice': {'stateRevision': 7, 'facts': {'visibleOffers': []}}}},
            {'at': '2026-12-03T00:00:01.120Z', 'kind': 'decisionDisplay', 'data': {
                'revision': 7, 'kind': 'guided', 'title': '先买甲'}},
            {'at': '2026-12-03T00:00:03Z', 'kind': 'shopAdvice', 'data': {'round': 1,
                'advice': {'stateRevision': 8, 'facts': None}}},
            {'at': '2026-12-03T00:00:03.075Z', 'kind': 'decisionDisplay', 'data': {
                'revision': 8, 'kind': 'waiting', 'title': '先重读商店'}},
        ])
        summary = module.summarize(package)
        self.assertEqual(1, summary['displayCount'])
        self.assertEqual(120, summary['displayMaxMs'])
        self.assertEqual(320, summary['frameToDisplayMaxMs'])
        self.assertEqual(1, summary['withdrawalDisplayCount'])
        self.assertEqual(75, summary['withdrawalDisplayMaxMs'])
        self.assertEqual(1.1, summary['rounds'][0]['firstActionableDisplaySeconds'])
        report = module.render(summary)
        self.assertIn('宿主首次产出', report)
        self.assertIn('侧栏首条推荐', report)
        self.assertIn('最近一次游戏抓帧到侧栏绘制', report)
        self.assertIn('不是屏幕录像测得的可见帧时间', report)

    def test_counts_distinct_complete_shelves_and_third_copy_opportunities_without_calling_them_odds(self):
        fifth = self.shop_event(5, ['甲', '乙', '丙', '丁', '戊', '己'], [1, 2, 3, 4, 5, 2],
                                [{'shopSlot': 1, 'targetId': '乙'}])
        sixth = self.shop_event(6, ['庚', '辛', '壬', '癸', '子', '丑'], [6, 5, None, 3, 4, 2])
        bought = self.shop_event(6, ['庚', '辛', '壬', '癸', '子', '丑'], [6, 5, None, 3, 4, 2], bought_slot=0)
        frame = {'at': '2026-12-03T00:00:04Z', 'kind': 'promotionCandidateFrame',
                 'data': {'round': 1, 'confirmed': False, 'frame': 'frames/001-promotion-candidate.jpg'}}
        summary = module.summarize(self.package([fifth, fifth, sixth, bought, frame]))
        self.assertEqual({'levelFiveShelves': 1, 'levelFiveThirdOffers': 1, 'levelSixShelves': 1,
                          'levelSixKnownOperatorSlots': 5, 'levelSixTierSixSlots': 1}, summary['shopEvidence'])
        report = module.render(summary)
        self.assertIn('五本读全', report)
        self.assertIn('不是商店出率', report)
        self.assertEqual(1, summary['promotionCandidateFrames'])
        self.assertIn('待核对，不等于已认出晋升奖励', report)

    def test_five_level_comparison_uses_observed_costs_and_keeps_missing_upgrade_unknown(self):
        fifth = self.shop_event(5, ['甲', '乙', '丙', '丁', '戊', '己'], [1, 2, 3, 4, 5, 2],
                                [{'shopSlot': 1, 'targetId': '乙', 'price': 4}])
        fifth['data']['state'].update({'money': {'value': 12}, 'upgradeCost': {'value': 9}})
        unknown = json.loads(json.dumps(fifth))
        unknown['data']['state']['upgradeCost']['value'] = None
        summary = module.summarize(self.package([fifth, fifth, unknown]))
        self.assertEqual(2, len(summary['fiveLevelChoices']))
        self.assertEqual('乙', summary['fiveLevelChoices'][0]['target'])
        self.assertEqual((8, 3), (summary['fiveLevelChoices'][0]['afterThird'],
                                  summary['fiveLevelChoices'][0]['afterUpgrade']))
        self.assertIsNone(summary['fiveLevelChoices'][1]['afterUpgrade'])
        report = module.render(summary)
        self.assertIn('买第三张后', report)
        self.assertIn('未读到', report)
        self.assertIn('没有确认玩家选了哪条路', report)

    def test_stale_third_copy_hints_are_not_counted_as_promotion_evidence(self):
        valid = self.shop_event(5, ['甲', '乙', '丙', '丁', '戊', '己'], [1, 2, 3, 4, 5, 2],
                                [{'shopSlot': 1, 'targetId': '乙', 'price': 4}])
        for change in ('roster', 'new_card', 'new_price', 'money', 'copy_count'):
            stale = json.loads(json.dumps(valid))
            state = stale['data']['state']
            facts = stale['data']['advice']['facts']
            if change == 'roster':
                facts['rosterFresh'] = False
            elif change == 'new_card':
                state['shop'][1]['card']['value'] = {'id': {'value': '庚'}, 'name': {'value': '庚'}}
            elif change == 'new_price':
                state['shop'][1]['price']['value'] = 5
            elif change == 'money':
                facts['money'] = 11
            else:
                facts['thirdCopies'][0]['normalCopies'] = 1
            summary = module.summarize(self.package([stale]))
            self.assertEqual(1, summary['shopEvidence']['levelFiveShelves'], change)
            self.assertEqual(0, summary['shopEvidence']['levelFiveThirdOffers'], change)
            self.assertEqual([], summary['fiveLevelChoices'], change)


if __name__ == '__main__':
    unittest.main()
