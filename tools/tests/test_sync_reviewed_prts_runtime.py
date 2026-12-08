import copy
import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / 'tools/data-etl/candidates/releases/prts-r457234-r457276-t80.0.0-s726260261205'
SPEC = importlib.util.spec_from_file_location('sync_reviewed_prts_runtime',
    ROOT / 'scripts/sync-reviewed-prts-runtime.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


class ReviewedRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.published_ops = read(ROOT / 'data/operators.json')
        cls.published_strategies = read(ROOT / 'data/strategies.json')
        cls.published_extra = read(ROOT / 'data/codex_extra.json')
        cls.published_mock = read(ROOT / 'src/ui/src/lib/mock/catalog.json')
        cls.candidate = read(RELEASE / 'release.json')
        cls.update_log = (RELEASE / 'sources/prts/update-log.txt').read_text(encoding='utf-8')

    def older_inputs(self):
        old_ops = copy.deepcopy(self.published_ops)
        old_ops['operators'] = [item for item in old_ops['operators']
            if item['name'] not in {'截云', '诗怀雅', '镜匠'}]
        by_name = {item['name']: item for item in old_ops['operators']}
        by_name['拉普兰德']['additionalCovenants'] = []
        by_name['黑键']['additionalCovenants'] = ['精准']
        old_strategies = copy.deepcopy(self.published_strategies)
        old_strategies['season'] = 'act3autochess/V3_1'
        next(item for item in old_strategies['strategies']
            if item['id'] == 'band_bonus')['initialHp'] = 24
        return old_ops, old_strategies

    def stage(self, candidate=None, incoming=None):
        old_ops, old_strategies = self.older_inputs()
        return module.stage(old_ops, incoming or self.published_ops,
            old_strategies, self.published_strategies,
            candidate or self.candidate, self.update_log)

    def test_published_runtime_matches_prts_and_gates_new_recognition(self):
        ops, strategies, report = self.stage()
        self.assertEqual(['截云', '诗怀雅', '镜匠'], report['displayOnlyOperatorsAdded'])
        self.assertIn('拉普兰德', report['existingOperatorsChanged'])
        self.assertIn('黑键', report['existingOperatorsChanged'])
        self.assertEqual('act3autochess/V3_1_1', strategies['season'])
        by_name = {item['name']: item for item in ops['operators']}
        for name in report['displayOnlyOperatorsAdded']:
            self.assertEqual(module.DISPLAY_ONLY, by_name[name]['obtain'])
            self.assertFalse(by_name[name]['inShopPool'])
            self.assertFalse(by_name[name].get('recognitionEnabled', False))
            self.assertEqual('', self.published_extra['operators'][name]['charId'])
            self.assertEqual([], self.published_extra['operators'][name]['skills'])
        self.assertEqual(['独行'], by_name['拉普兰德']['additionalCovenants'])
        self.assertNotIn('精准', by_name['黑键']['additionalCovenants'])
        self.assertEqual(18, next(item for item in strategies['strategies']
            if item['id'] == 'band_bonus')['initialHp'])
        self.assertEqual(self.published_extra, module.stage_extra(self.published_extra, ops))
        mock = module.stage_mock(self.published_mock, ops, strategies, self.published_extra,
            read(ROOT / 'data/covenant_ids.json'))
        self.assertFalse(next(item for item in mock['operators'] if item['name'] == '镜匠')['recognitionEnabled'])
        self.assertEqual(True, next(item for item in self.published_mock['operators']
            if item['name'] == '镜匠')['recognitionEnabled'])
        mock_names = {item['name'] for item in mock['operators']}
        self.assertTrue({'截云', '诗怀雅', '镜匠'} <= mock_names)

    def test_reviewed_presence_survives_later_prts_sync_without_releasing_recommendation(self):
        ops, _, report = module.stage(self.published_ops, self.published_ops,
            self.published_strategies, self.published_strategies,
            self.candidate, self.update_log)
        by_name = {item['name']: item for item in ops['operators']}
        self.assertTrue(by_name['镜匠']['recognitionEnabled'])
        self.assertEqual(module.DISPLAY_ONLY, by_name['镜匠']['obtain'])
        self.assertFalse(by_name['镜匠']['inShopPool'])
        self.assertFalse(by_name['截云'].get('recognitionEnabled', False))
        self.assertFalse(by_name['诗怀雅'].get('recognitionEnabled', False))
        self.assertEqual([], report['displayOnlyOperatorsAdded'])

    def test_prts_membership_or_trait_disagreement_stops_sync(self):
        candidate = copy.deepcopy(self.candidate)
        lappland = next(item for item in candidate['entities']['operators'] if item['name'] == '拉普兰德')
        lappland['covenantIds'].remove('soloShip')
        with self.assertRaisesRegex(ValueError, '干员页与盟约页不一致'):
            self.stage(candidate=candidate)
        incoming = copy.deepcopy(self.published_ops)
        next(item for item in incoming['operators'] if item['name'] == '折光')['normal']['traits'][0]['traitDescription'] = '错误数值'
        with self.assertRaisesRegex(ValueError, '特质与 PRTS 不同'):
            self.stage(incoming=incoming)


if __name__ == '__main__':
    unittest.main()
