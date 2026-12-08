import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/data-etl/src'))
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('prts_review_summary', ROOT / 'scripts/prts-review-summary.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class EquipmentPageDeltaTests(unittest.TestCase):
    def test_effect_change_is_visible_without_provenance_noise(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            for label, revision, effect in (
                ('old', 10, '装备时销毁，获得0资金（持有时每回合+1）“引文”'),
                ('new', 11, '装备时销毁，获得1资金（持有时每回合+1）“引文”'),
            ):
                directory = releases / label
                directory.mkdir()
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '装备数据库', 'revid': revision}],
                }, ensure_ascii=False), encoding='utf-8')
                (directory / 'release.json').write_text(json.dumps({
                    'entities': {'equipment': [{
                        'name': '定期存折', 'tier': 3, 'price': 2,
                        'effect': effect, 'advancedEffect': '', 'merges': False,
                        'provenance': {'revid': revision},
                    }]},
                }, ensure_ascii=False), encoding='utf-8')
            changes = module.equipment_page_delta(releases / 'new/manifest.json', 10)
            self.assertEqual(len(changes), 1)
            self.assertIn('旧「装备时销毁，获得0资金', changes[0])
            self.assertIn('新「装备时销毁，获得1资金', changes[0])
            self.assertNotIn('引文', changes[0])
            self.assertIn('未保存', module.equipment_page_delta(releases / 'new/manifest.json', 9)[0])

    def test_old_dated_notice_correction_shows_only_edited_line(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            for label, revision, value in (('old', 20, '0资金'), ('new', 21, '1资金')):
                directory = releases / label
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '卫戍协议·规程/更新记录', 'revid': revision}],
                }, ensure_ascii=False), encoding='utf-8')
                (source / 'update-log.txt').write_text(
                    f'2026/12/02 调整 1.0.1\n\n装备调整：\n定期存折：装备时获得{value}\n',
                    encoding='utf-8')
            changes = module.update_log_correction(releases / 'new/manifest.json', 20, set())
            self.assertEqual(changes, ['旧「定期存折：装备时获得0资金」→ 新「定期存折：装备时获得1资金」。'])
            self.assertIsNone(module.update_log_correction(releases / 'new/manifest.json', 19, set()))

    def test_new_mechanic_note_is_shown_when_structured_fields_are_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            for label, revision, note in (
                ('old', 457473, ''),
                ('new', 458387, '※成功选择目标后，溅射伤害进入0.5秒内置冷却。\n'),
            ):
                directory = releases / label
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '装备数据库', 'revid': revision}],
                }, ensure_ascii=False), encoding='utf-8')
                (directory / 'release.json').write_text(json.dumps({
                    'entities': {'equipment': [{'name': '动能轰击弩', 'tier': 6,
                                               'price': 6, 'effect': '同一效果',
                                               'advancedEffect': '', 'merges': False}]},
                }, ensure_ascii=False), encoding='utf-8')
                (source / 'equipment-database.txt').write_text(
                    'Ⅵ阶\t动能轰击弩\n售价\t效果\n同一效果\n' + note,
                    encoding='utf-8')
            changes = module.equipment_page_delta(releases / 'new/manifest.json', 457473)
            self.assertEqual(1, len(changes))
            self.assertIn('动能轰击弩 · 新增备注', changes[0])
            self.assertIn('0.5秒内置冷却', changes[0])

    def test_changed_and_removed_notes_keep_the_old_value_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            for label, revision, note in (
                ('old', 100, '※溅射伤害有0.5秒内置冷却。\n※每次攻击加1层。\n'),
                ('new', 101, '※溅射伤害有0.6秒内置冷却。\n'),
            ):
                directory = releases / label
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '装备数据库', 'revid': revision}],
                }, ensure_ascii=False), encoding='utf-8')
                (directory / 'release.json').write_text(json.dumps({
                    'entities': {'equipment': [{'name': '动能轰击弩', 'tier': 6,
                                               'price': 6, 'effect': '同一效果',
                                               'advancedEffect': '', 'merges': False}]},
                }, ensure_ascii=False), encoding='utf-8')
                (source / 'equipment-database.txt').write_text(
                    'Ⅵ阶\t动能轰击弩\n售价\t效果\n同一效果\n' + note,
                    encoding='utf-8')
            changes = module.equipment_page_delta(releases / 'new/manifest.json', 100)
            self.assertEqual(2, len(changes))
            self.assertIn('旧「※溅射伤害有0.5秒内置冷却。」→ 新「※溅射伤害有0.6秒内置冷却。」', changes[0])
            self.assertIn('移除备注「※每次攻击加1层。」', changes[1])


if __name__ == '__main__':
    unittest.main()
