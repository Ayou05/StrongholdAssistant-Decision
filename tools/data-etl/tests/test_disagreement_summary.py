"""Previously seen PRTS page conflicts remain blocking but do not flood each review."""

from pathlib import Path
import json
import runpy
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[3] / 'scripts' / 'prts-review-summary.py'
sys.path.insert(0, str(SCRIPT.parent))
DELTA = runpy.run_path(str(SCRIPT))['disagreement_delta']


class DisagreementSummaryTests(unittest.TestCase):
    def test_help_page_only_change_keeps_old_rule_diff_out_of_current_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = {
                'releaseId': 'review-one', 'createdAt': '2026-12-05T00:00:00Z',
                'counts': {'operators': 1, 'covenants': 1, 'strategies': 0},
                'activatable': False, 'blockers': ['economy-unverified'],
                'sourceRefs': [
                    {'title': '干员数据库', 'revid': 1, 'url': 'https://prts.wiki/w/记录/干员数据库'},
                    {'title': 'S.W.E.E.P.盟约报告', 'revid': 2, 'url': 'https://prts.wiki/w/记录/盟约报告'},
                    {'title': '卫戍协议/帮助v2', 'revid': 4, 'url': 'https://prts.wiki/w/卫戍协议/帮助v2'},
                ],
            }
            review = {'releaseId': 'review-one', 'categories': {
                'operators': [], 'strategies': [],
                'covenants': [{'name': '炎', 'change': 'modified', 'catalogCoverage': 'mapped',
                               'changedFields': ['effect'], 'reviewFocus': {
                                   'kind': 'rule', 'ruleBefore': '旧数值', 'ruleAfter': '新数值'}}],
            }}
            revisions = {'pages': [
                {'title': '记录/干员数据库', 'revid': 1},
                {'title': '记录/盟约报告', 'revid': 2},
                {'title': '卫戍协议/帮助v2', 'revid': 3},
            ]}
            for name, value in [('manifest.json', manifest), ('review.json', review),
                                ('revisions.json', revisions)]:
                (root / name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
            command = [sys.executable, str(SCRIPT), str(root / 'manifest.json'),
                       str(root / 'review.json'), '--previous-revisions', str(root / 'revisions.json')]
            output = subprocess.run(command, text=True, capture_output=True, check=True).stdout
            self.assertIn('帮助v2：修订 3 → 4', output)
            self.assertIn('此前积累的待审差异', output)
            self.assertNotIn('旧「旧数值」', output)
            revisions['pages'][1]['revid'] = 1
            (root / 'revisions.json').write_text(json.dumps(revisions, ensure_ascii=False), encoding='utf-8')
            changed = subprocess.run(command, text=True, capture_output=True, check=True).stdout
            self.assertIn('旧「旧数值」→ 新「新数值」', changed)

    def test_unchanged_conflicts_are_counted_without_being_approved(self):
        known = {
            'operators': [{'name': '甲', 'operatorPageOnly': [], 'covenantPageOnly': ['炎', '萨尔贡']}],
            'unlistedMembers': [{'name': '乙', 'covenant': '炎'}],
        }
        current = {
            'operators': [{'name': '甲', 'operatorPageOnly': [], 'covenantPageOnly': ['萨尔贡', '炎']}],
            'unlistedMembers': [{'name': '乙', 'covenant': '炎'}],
        }
        delta = DELTA(current, known)
        self.assertEqual(1, delta['unchangedOperators'])
        self.assertEqual(1, delta['unchangedUnlisted'])
        self.assertEqual([], delta['changedOperators'])
        self.assertEqual([], delta['newUnlisted'])

    def test_changed_and_resolved_conflicts_are_visible(self):
        known = {
            'operators': [
                {'name': '甲', 'operatorPageOnly': [], 'covenantPageOnly': ['炎']},
                {'name': '旧冲突', 'operatorPageOnly': ['坚守'], 'covenantPageOnly': []},
            ],
            'unlistedMembers': [{'name': '旧成员', 'covenant': '炎'}],
        }
        current = {
            'operators': [
                {'name': '甲', 'operatorPageOnly': ['炎'], 'covenantPageOnly': []},
                {'name': '新冲突', 'operatorPageOnly': [], 'covenantPageOnly': ['坚守']},
            ],
            'unlistedMembers': [{'name': '新成员', 'covenant': '萨尔贡'}],
        }
        delta = DELTA(current, known)
        self.assertEqual(['甲', '新冲突'], [row['name'] for row in delta['changedOperators']])
        self.assertEqual(['旧冲突'], delta['resolvedOperators'])
        self.assertEqual([('新成员', '萨尔贡')], delta['newUnlisted'])
        self.assertEqual([('旧成员', '炎')], delta['resolvedUnlisted'])

    def test_maintainer_report_lists_only_new_conflicts_but_keeps_blocker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = {
                'releaseId': 'review-one', 'createdAt': '2026-12-03T00:00:00Z',
                'counts': {'operators': 2, 'covenants': 1, 'strategies': 1},
                'activatable': False, 'blockers': ['source-disagreement'],
                'sourceDisagreements': {'operators': [
                    {'name': '旧冲突', 'operatorPageOnly': [], 'covenantPageOnly': ['炎']},
                    {'name': '新冲突', 'operatorPageOnly': ['炎'], 'covenantPageOnly': []},
                ], 'unlistedMembers': []},
            }
            review = {'releaseId': 'review-one', 'categories': {
                kind: [] for kind in ('operators', 'covenants', 'strategies')}}
            known = {'sourceDisagreements': {'operators': [manifest['sourceDisagreements']['operators'][0]],
                                             'unlistedMembers': []}}
            for name, value in [('manifest.json', manifest), ('review.json', review), ('known.json', known)]:
                (root / name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
            output = subprocess.run([sys.executable, str(SCRIPT), str(root / 'manifest.json'),
                                     str(root / 'review.json'), '--known-disagreements', str(root / 'known.json')],
                                    text=True, capture_output=True, check=True).stdout
            self.assertIn('计算规则：暂不启用', output)
            self.assertIn('新增或变化 1 项', output)
            self.assertIn('- 新冲突：', output)
            self.assertNotIn('- 旧冲突：', output)


if __name__ == '__main__':
    unittest.main()
