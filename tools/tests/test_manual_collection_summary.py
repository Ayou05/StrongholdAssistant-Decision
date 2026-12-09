import gzip
import importlib.util
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/summarize_manual_collection.py'
spec = importlib.util.spec_from_file_location('manual_collection_summary', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ManualCollectionSummaryTests(unittest.TestCase):
    def test_guide_signature_matches_the_ui_for_stages_and_substitutes(self):
        lineup = {'goals': [{'id': 'yan', 'level': 2}],
                  'members': [{'name': '甲', 'key': True, 'elite': True,
                               'equipment': [{'name': '装备甲', 'priority': True}]}],
                  'equipment': ['装备乙'], 'groups': [{'need': 1, 'members': [
                      {'name': '乙'}, {'name': '丙', 'transform': 'yan'}]}],
                  'stages': [{'fromRound': 1, 'toRound': 3, 'goals': [],
                              'members': [{'name': '丁'}], 'equipment': [], 'groups': []}],
                  'upgrades': [{'round': 4, 'level': 3}], 'strategyId': 'strategy-a'}
        code = "import { lineupEvidenceKey } from './src/ui/src/lib/lineupEvidence.ts'; process.stdout.write(lineupEvidenceKey(JSON.parse(await (async () => { let s=''; for await (const c of process.stdin) s+=c; return s })())));"
        js = subprocess.run(['node', '--input-type=module', '-e', code],
                            input=json.dumps(lineup, ensure_ascii=False), text=True,
                            capture_output=True, check=True,
                            cwd=SCRIPT.parents[1]).stdout
        self.assertEqual(js, module.guide_content_key(lineup))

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

    def package(self, events, round_rows=None, result=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'one-match.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('meta.json', json.dumps({'match': {'mode': '规程'}, 'context': {'theme': 'closure'}}))
            default_round = {
                'round': 1, 'startAt': '2026-12-03T00:00:00Z', 'openingShop': {'0': '角峰'},
                'purchases': ['角峰'], 'refreshes': 1, 'restEnd': 'round-frames/01-rest-end.jpg',
            }
            archive.writestr('rounds.jsonl', '\n'.join(json.dumps(row, ensure_ascii=False)
                for row in (round_rows if round_rows is not None else [default_round])))
            first = [json.dumps(row) for row in events[:1]]
            rest = [json.dumps(row) for row in events[1:]]
            archive.writestr('log.jsonl.gz', gzip.compress(('\n'.join(first) + '\n').encode())
                             + gzip.compress(('\n'.join(rest) + '\n').encode()))
            archive.writestr('result.json', json.dumps(result if result is not None else {
                'cleared': True, 'reachedRound': max((row.get('round') or 0 for row in
                    (round_rows if round_rows is not None else [default_round])), default=0)}))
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
        self.assertIn('不能据此判断本局没有设目标', module.render(summary))

    def test_route_changes_and_edited_guide_are_not_credited_to_original_post(self):
        original = {'id': 'one', 'name': '第一套', 'goals': [{'id': 'yan', 'level': 1}],
                    'members': [{'name': '甲', 'key': True}], 'equipment': [],
                    'groups': [], 'stages': [], 'upgrades': [], 'strategyId': None}
        original['origin'] = {'kind': 'skland', 'id': 'post-1', 'sourceVersion': 'V3_1_1',
                              'contentKey': module.guide_content_key(original)}
        changed = json.loads(json.dumps(original, ensure_ascii=False))
        changed['members'][0]['name'] = '乙'
        events = [
            {'at': '2026-12-03T00:00:00Z', 'kind': 'targetLineup', 'data': {
                'round': 1, 'lineupId': 'one', 'lineup': original, 'modeId': 'N12',
                'strategyId': None, 'dataFingerprint': 'rules-a'}},
            {'at': '2026-12-03T00:00:10Z', 'kind': 'targetLineup', 'data': {
                'round': 2, 'lineupId': 'one', 'lineup': changed, 'modeId': 'N12',
                'strategyId': None, 'dataFingerprint': 'rules-a'}},
        ]
        summary = module.summarize(self.package(events))
        self.assertEqual([True, False], [item['originalContent'] for item in summary['targets']])
        self.assertEqual(['post-1', 'post-1'], [item['sourceId'] for item in summary['targets']])
        self.assertIn('本局曾换打法或修改阵容', module.render(summary))

    def test_single_selected_guide_is_still_only_a_candidate_for_review(self):
        lineup = {'id': 'one', 'name': '单一路线', 'goals': [], 'members': [{'name': '甲'}],
                  'equipment': [], 'strategyId': None}
        lineup['origin'] = {'kind': 'skland', 'id': 'post-2', 'sourceVersion': 'V3_1_1',
                            'contentKey': module.guide_content_key(lineup)}
        summary = module.summarize(self.package([{'at': '2026-12-03T00:00:00Z',
            'kind': 'targetLineup', 'data': {'round': 1, 'lineup': lineup}}]))
        self.assertTrue(summary['targets'][0]['originalContent'])
        self.assertIn('还需核对实际操作、难度和结算', module.render(summary))

    def test_stage_coverage_uses_selected_snapshot_and_only_observed_units(self):
        lineup = {'id': 'one', 'name': '炎开局', 'goals': [], 'members': [{'name': '甲'}, {'name': '乙'}],
                  'equipment': [], 'strategyId': None,
                  'stages': [{'name': '开局', 'fromRound': 1, 'toRound': 2,
                              'members': [{'name': '甲'}], 'groups': [{'need': 1, 'members': [
                                  {'name': '乙'}, {'name': '丙'}]}]}]}
        event = {'at': '2026-12-03T00:00:00Z', 'kind': 'targetLineup',
                 'data': {'round': 1, 'lineup': lineup}}
        rounds = [{'round': 1, 'endAt': '2026-12-03T00:00:03Z', 'units': [
            {'zone': 'board', 'operator': '甲', 'confirmed': True},
            {'zone': 'bench', 'operator': '丙', 'confirmed': False},
            {'zone': 'board', 'operator': None}]},
            {'round': 2, 'endAt': '2026-12-03T00:00:10Z', 'units': [
                {'zone': 'board', 'operator': '甲'}]},
            {'round': 3, 'endAt': '2026-12-03T00:00:20Z', 'units': [
                {'zone': 'board', 'operator': '甲'}, {'zone': 'bench', 'operator': '乙'}]}]
        summary = module.summarize(self.package([event], rounds))
        self.assertEqual([(2, 2), (1, 2), (2, 2)],
                         [(item['matched'], item['required']) for item in summary['guideCoverage']])
        self.assertEqual(1, summary['guideCoverage'][0]['unresolvedCells'])
        self.assertIn('这里仅对照场上和备战区识别到的干员名单', module.render(summary))

    def test_stage_coverage_follows_the_latest_target_without_crediting_the_old_one(self):
        first = {'id': 'first', 'name': '原路线', 'members': [{'name': '甲'}],
                 'goals': [], 'equipment': [], 'strategyId': None}
        second = {'id': 'second', 'name': '转阵路线', 'members': [{'name': '乙'}],
                  'goals': [], 'equipment': [], 'strategyId': None}
        events = [{'at': '2026-12-03T00:00:00Z', 'kind': 'targetLineup',
                   'data': {'lineup': first}},
                  {'at': '2026-12-03T00:00:05Z', 'kind': 'targetLineup',
                   'data': {'lineup': second}}]
        rounds = [{'round': 1, 'endAt': '2026-12-03T00:00:10Z', 'units': [
            {'zone': 'board', 'operator': '甲'}]}]
        summary = module.summarize(self.package(events, rounds))
        self.assertEqual('转阵路线', summary['guideCoverage'][0]['targetName'])
        self.assertEqual(0, summary['guideCoverage'][0]['matched'])
        self.assertIn('本局曾换打法或修改阵容', module.render(summary))

    def test_early_failure_does_not_score_the_unreached_final_formation(self):
        lineup = {'id': 'one', 'name': '后期成型', 'goals': [],
                  'members': [{'name': '六阶核心'}], 'equipment': [], 'strategyId': None,
                  'stages': [{'fromRound': 1, 'toRound': 1, 'members': [{'name': '前期卡'}]}]}
        event = {'at': '2026-12-03T00:00:00Z', 'kind': 'targetLineup',
                 'data': {'lineup': lineup}}
        rounds = [{'round': 1, 'endAt': '2026-12-03T00:00:03Z', 'units': [
            {'zone': 'board', 'operator': '前期卡'}]},
            {'round': 2, 'endAt': '2026-12-03T00:00:09Z', 'units': [
                {'zone': 'board', 'operator': '前期卡'}]}]
        failed = module.summarize(self.package([event], rounds,
            result={'cleared': False, 'reachedRound': 2}))
        self.assertEqual([1], [row['round'] for row in failed['guideCoverage']])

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
