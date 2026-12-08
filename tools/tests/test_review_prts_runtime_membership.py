import copy
import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'review_prts_runtime_membership', ROOT / 'scripts/review-prts-runtime-membership.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
CANDIDATE = ROOT / 'tools/data-etl/candidates/releases/prts-r457234-r457276-t80.0.0-s726260261205/release.json'


class RuntimeMembershipReviewTests(unittest.TestCase):
    def setUp(self):
        self.runtime = json.loads((ROOT / 'data/operators.json').read_text(encoding='utf-8'))
        self.candidate = json.loads(CANDIDATE.read_text(encoding='utf-8'))

    def test_current_candidate_agrees_on_membership_without_enabling_other_rules(self):
        result = module.compare(self.runtime, self.candidate)
        self.assertEqual(142, result['matched'])
        self.assertEqual(0, len(result['changed']))
        self.assertFalse(result['calculationRulesEnabled'])
        self.assertIn('盟约·辅助干员', result['candidateOnly'])
        self.assertIn('0 名', module.markdown(result))

    def test_old_memberships_are_reported_as_changes(self):
        runtime = copy.deepcopy(self.runtime)
        by_name = {entry['name']: entry for entry in runtime['operators']}
        by_name['拉普兰德']['additionalCovenants'] = []
        by_name['黑键']['additionalCovenants'] = ['精准']
        result = module.compare(runtime, self.candidate)
        changed = {entry['name']: entry for entry in result['changed']}
        self.assertEqual(['独行'], changed['拉普兰德']['extraAdded'])
        self.assertEqual(['精准'], changed['黑键']['extraRemoved'])

    def test_cross_page_disagreement_blocks_review(self):
        candidate = copy.deepcopy(self.candidate)
        target = next(item for item in candidate['entities']['operators'] if item['name'] == '拉普兰德')
        target['covenantIds'].remove('soloShip')
        with self.assertRaisesRegex(ValueError, '干员页与盟约页'):
            module.compare(self.runtime, candidate)

    def test_duplicate_name_blocks_unreliable_match(self):
        runtime = copy.deepcopy(self.runtime)
        runtime['operators'].append(copy.deepcopy(runtime['operators'][0]))
        with self.assertRaisesRegex(ValueError, '重名干员'):
            module.compare(runtime, self.candidate)


if __name__ == '__main__':
    unittest.main()
