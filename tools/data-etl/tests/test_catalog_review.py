"""Regression checks for the maintainer-facing PRTS change grouping."""

from pathlib import Path
import json
import runpy
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[3] / 'scripts' / 'prts-catalog-review.py'
APPROVED = Path(__file__).resolve().parents[1] / 'baseline' / 'approved-runtime.json'
FOCUS = runpy.run_path(str(SCRIPT))['review_focus']
REVIEW = runpy.run_path(str(SCRIPT))['review']
ALIGN = runpy.run_path(str(SCRIPT))['runtime_text_alignment']


class CatalogReviewFocusTests(unittest.TestCase):
    def test_runtime_text_alignment_distinguishes_documented_detail_from_mismatch(self):
        source = ('弹射到周围一定范围内的敌人造成伤害\n'
                  '※溅射效果判定半径1.7（中点判定）')
        self.assertEqual(ALIGN(source, [{'text': '弹射到周围一定范围内的敌人造成伤害'}]),
                         'exact')
        self.assertEqual(ALIGN(source, [{'text': '弹射到周围半径1.7内的敌人造成伤害'}]),
                         'documented-detail')
        self.assertEqual(ALIGN(source, [{'text': '弹射到周围半径2.0内的敌人造成伤害'}]),
                         'mismatch')

    def test_approved_member_snapshot_matches_reviewed_operator_membership(self):
        approved = json.loads(APPROVED.read_text(encoding='utf-8'))
        operators = approved['entities']['operators']
        known = {row['id'] for row in operators}
        for covenant in approved['entities']['covenants']:
            listed = set(covenant['memberIds']) & known
            from_operators = {row['id'] for row in operators
                              if covenant['id'] in row['covenantIds']}
            self.assertEqual(listed, from_operators, covenant['name'])

    def test_approved_effect_snapshot_is_present_in_runtime_effect_text(self):
        approved = json.loads(APPROVED.read_text(encoding='utf-8'))
        effects = json.loads((SCRIPT.parents[1] / 'data' / 'covenant_effects.json')
                             .read_text(encoding='utf-8'))['covenants']
        for row in approved['approvedCovenantEffects']['entities']:
            for effect in effects[row['name']]:
                self.assertIn(effect['text'], row['effect'], row['name'])

    def test_approved_members_do_not_hide_pending_covenant_effect(self):
        old = {'releaseId': 'old', 'entities': {
            'operators': [], 'strategies': [],
            'covenants': [{'id': 'cov', 'name': '盟约', 'effect': '旧规则\n盟约所属干员\n甲', 'memberIds': ['a']}],
        }}
        current = {'releaseId': 'new', 'entities': {
            'operators': [], 'strategies': [],
            'covenants': [{'id': 'cov', 'name': '盟约', 'effect': '新规则\n盟约所属干员\n乙', 'memberIds': ['b']}],
        }}
        approved = {'schemaVersion': 1, 'sourceReleaseId': 'approved',
                    'approvedCategories': ['operators', 'strategies'],
                    'approvedFields': {'covenants': ['memberIds']},
                    'approvedCovenantEffects': {'sourceReleaseId': 'effect-approved',
                        'entities': [{'id': 'cov', 'name': '盟约', 'effect': '中间规则\n盟约所属干员\n乙'}]},
                    'entities': {'operators': [], 'strategies': [],
                                 'covenants': [{'id': 'cov', 'name': '盟约', 'memberIds': ['b']}]}}
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ('operators', 'covenants', 'strategies'):
                (Path(tmp) / f'{kind}.json').write_text(
                    json.dumps({kind: current['entities'][kind]}), encoding='utf-8')
            report = REVIEW(current, Path(tmp), old, approved)
            self.assertEqual(report['categories']['covenants'][0]['changedFields'], ['effect'])
            self.assertEqual(report['categories']['covenants'][0]['reviewFocus']['kind'], 'rule')
            current['entities']['covenants'][0]['effect'] = '中间规则\n盟约所属干员\n乙'
            report = REVIEW(current, Path(tmp), old, approved)
        self.assertEqual(report['categories']['covenants'][0]['change'], 'unchanged')
        self.assertEqual(report['baselineFieldReleaseIds'], {
            'covenants.memberIds': 'approved', 'covenants.effectReviewed': 'effect-approved'})

    def test_approved_operator_and_strategy_do_not_hide_unapproved_covenant(self):
        old = {'releaseId': 'old', 'entities': {
            'operators': [{'id': 'op', 'name': '旧干员'}],
            'covenants': [{'id': 'cov', 'name': '盟约', 'effect': '旧规则'}],
            'strategies': [{'id': 'str', 'name': '策略', 'effect': '旧效果'}],
        }}
        current = {'releaseId': 'new', 'entities': {
            'operators': [{'id': 'op', 'name': '新干员'}],
            'covenants': [{'id': 'cov', 'name': '盟约', 'effect': '新规则'}],
            'strategies': [{'id': 'str', 'name': '策略', 'effect': '新效果'}],
        }}
        approved = {'schemaVersion': 1, 'sourceReleaseId': 'approved',
                    'approvedCategories': ['operators', 'strategies'],
                    'entities': {kind: current['entities'][kind]
                                 for kind in ('operators', 'strategies')}}
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ('operators', 'covenants', 'strategies'):
                (Path(tmp) / f'{kind}.json').write_text(
                    json.dumps({kind: current['entities'][kind]}), encoding='utf-8')
            report = REVIEW(current, Path(tmp), old, approved)
        self.assertEqual(report['baselineReleaseIds'], {
            'operators': 'approved', 'covenants': 'old', 'strategies': 'approved'})
        self.assertEqual(report['categories']['operators'][0]['change'], 'unchanged')
        self.assertEqual(report['categories']['strategies'][0]['change'], 'unchanged')
        self.assertEqual(report['categories']['covenants'][0]['change'], 'modified')

    def test_member_table_does_not_turn_into_rule_change(self):
        old = {'effect': '盟约数值 6%\n折叠\n盟约所属干员\nⅠ', 'memberIds': ['old']}
        new = {'effect': '盟约数值 6%\n折叠\n盟约所属干员\nⅡ', 'memberIds': ['new']}
        focus = FOCUS('covenants', new, old, {'old': '旧干员', 'new': '新干员'})
        self.assertEqual(focus['kind'], 'members')
        self.assertFalse(focus['ruleTextChanged'])
        self.assertEqual(focus['membersAdded'], ['新干员'])
        self.assertEqual(focus['membersRemoved'], ['旧干员'])

    def test_rule_change_shows_compact_old_and_new_values(self):
        old = {'effect': '很长的相同前缀' * 20 + '造成 6% 损伤\n折叠\n盟约所属干员\nⅠ', 'memberIds': []}
        new = {'effect': '很长的相同前缀' * 20 + '造成 20% 损伤\n折叠\n盟约所属干员\nⅠ', 'memberIds': []}
        focus = FOCUS('covenants', new, old, {})
        self.assertEqual(focus['kind'], 'rule')
        self.assertIn('6%', focus['ruleBefore'])
        self.assertIn('20%', focus['ruleAfter'])
        self.assertLess(len(focus['ruleBefore']), 100)
        self.assertEqual('main', focus['reviewSurface'])
        self.assertEqual(['6'], focus['numbersRemoved'])
        self.assertEqual(['20'], focus['numbersAdded'])

    def test_covenant_note_change_remains_in_review_with_changed_numbers(self):
        old = {'effect': '伤害 10%\n※溅射半径1.0\n折叠\n盟约所属干员\nⅠ', 'memberIds': []}
        new = {'effect': '伤害 10%\n※溅射半径1.7\n折叠\n盟约所属干员\nⅠ', 'memberIds': []}
        focus = FOCUS('covenants', new, old, {})
        self.assertEqual('rule', focus['kind'])
        self.assertEqual('notes', focus['reviewSurface'])
        self.assertEqual(['1.0'], focus['numbersRemoved'])
        self.assertEqual(['1.7'], focus['numbersAdded'])

    def test_table_tier_change_without_member_id_change_is_separate(self):
        old = {'effect': '正文\n折叠\n盟约所属干员\nⅠ', 'memberIds': ['same']}
        new = {'effect': '正文\n折叠\n盟约所属干员\nⅡ', 'memberIds': ['same']}
        self.assertEqual(FOCUS('covenants', new, old, {})['kind'], 'table')

    def test_removed_suspected_bug_note_is_separate_from_strategy_effect(self):
        old = {'effect': '造成20%伤害 ※其他玩家在无法查看到选择此策略的玩家场地的情况下，可受益于此策略的被动效果（疑似BUG）', 'initialHp': 25}
        new = {'effect': '造成20%伤害', 'initialHp': 25}
        focus = FOCUS('strategies', new, old, {})
        self.assertTrue(focus['noteOnly'])
        self.assertIn('疑似BUG', focus['ruleBefore'])
        self.assertNotIn('疑似BUG', focus['ruleAfter'])

    def test_real_strategy_change_is_not_demoted_by_removed_note(self):
        old = {'effect': '造成6%伤害 ※使用后，战斗中被选择干员不存在的情况下，场地上所有干员均可受益于技能效果（疑似BUG）', 'initialHp': 25}
        new = {'effect': '造成20%伤害', 'initialHp': 25}
        self.assertFalse(FOCUS('strategies', new, old, {})['noteOnly'])
        self.assertFalse(FOCUS('strategies', {'effect': '造成6%伤害', 'initialHp': 18}, old, {})['noteOnly'])
        self.assertFalse(FOCUS('strategies', {'effect': '造成6%伤害', 'initialHp': 25, 'cost': 2}, old, {})['noteOnly'])


if __name__ == '__main__':
    unittest.main()
