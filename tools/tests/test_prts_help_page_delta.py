import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/data-etl/src'))
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('prts_review_summary', ROOT / 'scripts/prts-review-summary.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class HelpPageDeltaTests(unittest.TestCase):
    def test_missing_old_capture_uses_prts_revision_diff_without_pairing_deletions(self):
        with tempfile.TemporaryDirectory() as folder:
            current = Path(folder) / 'new'
            source = current / 'sources/prts'
            source.mkdir(parents=True)
            (source / 'help-v2.txt').write_text('新正文', encoding='utf-8')
            (current / 'manifest.json').write_text(json.dumps({'sourceRefs': [{
                'title': '卫戍协议/帮助v2', 'revid': 458388,
                'url': 'https://prts.wiki/w/卫戍协议/帮助v2'}]}, ensure_ascii=False), encoding='utf-8')
            diff = ('<tr><td class="diff-deletedline"><div>全局总血池 + 本地实体血量</div></td>'
                    '<td class="diff-addedline"><div>全局生命值 + 本地生命值</div></td></tr>'
                    '<tr><td class="diff-deletedline"><div>依赖血量比例的机制受影响</div></td>'
                    '<td class="diff-side-added"></td></tr>')
            payload = json.dumps({'compare': {'fromrevid': 458386, 'torevid': 458388, '*': diff}}).encode()
            with patch.object(module, 'urlopen', return_value=io.BytesIO(payload)) as fetch:
                changes = module.help_page_delta(current / 'manifest.json', 458386)
            self.assertEqual(2, len(changes))
            self.assertIn('旧「全局总血池 + 本地实体血量」→ 新「全局生命值 + 本地生命值」', changes[0])
            self.assertIn('旧稿删去「依赖血量比例的机制受影响」', changes[1])
            self.assertIn('fromrev=458386', fetch.call_args.args[0])

    def test_prts_diff_failure_keeps_manual_review_link(self):
        with patch.object(module, 'urlopen', side_effect=OSError('offline')):
            self.assertIn('差异读取失败', module.prts_compare_delta(458386, 458388)[0])
            self.assertIn('规程主页旧版', module.prts_compare_delta(
                457202, 458392, page_label='规程主页')[0])

    def test_prts_diff_fallback_prioritizes_shop_pool_rule(self):
        diff = ('<tr><td class="diff-deletedline"><div>撤回按钮改名</div></td>'
                '<td class="diff-addedline"><div>撤回按钮新名称</div></td></tr>'
                '<tr><td class="diff-deletedline"></td>'
                '<td class="diff-addedline"><div>调配池计数决定刷新权重。</div></td></tr>')
        payload = json.dumps({'compare': {'fromrevid': 10, 'torevid': 11, '*': diff}}).encode()
        with patch.object(module, 'urlopen', return_value=io.BytesIO(payload)):
            changes = module.prts_compare_delta(10, 11, limit=1)
        self.assertIn('调配池计数', changes[0])
        self.assertIn('另有 1 处', changes[1])

    def test_help_rewrite_omits_exact_moves_and_surfaces_coop_rules(self):
        rows = [
            ('', '策略决定初始生命值。'),
            ('晋升会获得奖励。', ''),
            ('', '联合模拟下，干员的初始计数为2倍，装备的初始计数不变。'),
            ('', '晋升会获得奖励。'),
            ('', '未被击倒的敌人扣除其所属玩家等量的生命值，每回合至多10点。'),
            ('策略决定初始生命值。', ''),
            ('按钮在左侧。', '按钮移至右侧。'),
        ]
        diff = ''.join('<tr><td class="diff-deletedline"><div>' + old + '</div></td>'
                       '<td class="diff-addedline"><div>' + new + '</div></td></tr>'
                       for old, new in rows)
        payload = json.dumps({'compare': {'fromrevid': 10, 'torevid': 11, '*': diff}}).encode()
        with patch.object(module, 'urlopen', return_value=io.BytesIO(payload)):
            changes = module.prts_compare_delta(10, 11, limit=2)
        self.assertIn('其所属玩家', changes[0])
        self.assertIn('装备的初始计数不变', changes[1])
        self.assertNotIn('晋升会获得奖励', '\n'.join(changes))
        self.assertIn('另有 1 处', changes[-1])

    def test_prts_diff_surfaces_both_miracle_conditions_before_layout_edits(self):
        rows = [
            ('按钮移到右侧', '按钮移到左侧'),
            ('盟约“奇迹”到达100层以上时，保证至少刷新出1名等于调度中心等级的干员。', ''),
            ('', '【奇迹】的二阶段效果会在刷新后将最右侧栏位总是替换为等于调度中心等级的干员。'),
            ('奖励使用叠加层', '奖励使用浮层'),
        ]
        diff = ''.join('<tr><td class="diff-deletedline"><div>' + old + '</div></td>'
                       '<td class="diff-addedline"><div>' + new + '</div></td></tr>'
                       for old, new in rows)
        payload = json.dumps({'compare': {'fromrevid': 458393, 'torevid': 458438,
                                          '*': diff}}).encode()
        with patch.object(module, 'urlopen', return_value=io.BytesIO(payload)):
            changes = module.prts_compare_delta(458393, 458438, limit=2)
        self.assertIn('二阶段效果', changes[0])
        self.assertIn('最右侧栏位', changes[0])
        self.assertIn('到达100层以上', changes[1])
        self.assertIn('另有 2 处', changes[2])

    def test_protocol_page_change_has_bounded_source_excerpt(self):
        diff = ('<tr><td class="diff-deletedline"><div>旧帮助入口</div></td>'
                '<td class="diff-addedline"><div>新帮助入口</div></td></tr>')
        payload = json.dumps({'compare': {'fromrevid': 457202, 'torevid': 458392,
                                          '*': diff}}).encode()
        with patch.object(module, 'urlopen', return_value=io.BytesIO(payload)):
            lines = module.prts_compare_delta(457202, 458392, limit=3,
                                              page_label='规程主页')
        self.assertEqual(['PRTS 修订差异：旧「旧帮助入口」→ 新「新帮助入口」'], lines)

    def test_changed_instructions_show_bounded_old_and_new(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            old = releases / 'old'
            new = releases / 'new'
            for directory, revision, lines in (
                (old, 10, '相同\n召唤物能提供\n相同2\nY 模组占位\n结尾\n'),
                (new, 11, '相同\n召唤物不提供\n相同2\nX 模组占位\n结尾\n'),
            ):
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(lines, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '卫戍协议/帮助v2', 'revid': revision}]
                }, ensure_ascii=False), encoding='utf-8')
            changes = module.help_page_delta(new / 'manifest.json', 10, limit=1)
            self.assertEqual(len(changes), 2)
            self.assertIn('旧「召唤物能提供」→ 新「召唤物不提供」', changes[0])
            self.assertIn('另有 1 处', changes[1])
            self.assertIn('旧版正文未保存', module.help_page_delta(new / 'manifest.json', 9)[0])

    def test_gameplay_changes_come_before_cosmetic_edits_without_false_pairing(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / 'old'
            new = Path(folder) / 'new'
            for directory, revision, lines in (
                (old, 10, '相同\n甲，\n相同2\n乙，\n相同3\n旧的商店说明\n旧的联防说明\n结尾\n'),
                (new, 11, '相同\n甲。\n相同2\n乙。\n相同3\n免费刷新次数可以跨回合保留。\n冻结按钮保留非空栏位。\n全局总血池分离计算。\n结尾\n'),
            ):
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(lines, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '卫戍协议/帮助v2', 'revid': revision}]
                }, ensure_ascii=False), encoding='utf-8')
            changes = module.help_page_delta(new / 'manifest.json', 10, limit=3)
            self.assertEqual(4, len(changes))
            self.assertIn('免费刷新次数', changes[0])
            self.assertIn('冻结按钮', changes[1])
            self.assertIn('全局总血池', changes[2])
            self.assertTrue(all('旧「旧的' not in row for row in changes[:3]))
            self.assertIn('另有', changes[3])

    def test_shop_pool_rule_is_visible_before_layout_rewrite(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / 'old'
            new = Path(folder) / 'new'
            for directory, revision, body in (
                (old, 10, '相同\n标题旧写法\n相同2\n帮助页布局说明\n结尾\n'),
                (new, 11, '相同\n标题新写法\n相同2\n帮助页布局说明调整\n'
                 '调配池中的干员按剩余计数决定刷新权重。\n结尾\n'),
            ):
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(body, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '卫戍协议/帮助v2', 'revid': revision}]
                }, ensure_ascii=False), encoding='utf-8')
            changes = module.help_page_delta(new / 'manifest.json', 10, limit=1)
            self.assertIn('调配池', changes[0])
            self.assertIn('另有', changes[1])

    def test_unrelated_single_line_replacement_is_not_called_old_new_rule(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / 'old'
            new = Path(folder) / 'new'
            for directory, revision, line in (
                (old, 10, '右侧场地的玩家，其部署方向左右镜像变化。'),
                (new, 11, '敌方领袖的生命值采用全局总血池与本地实体血量。'),
            ):
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(line + '\n', encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({
                    'sourceRefs': [{'title': '卫戍协议/帮助v2', 'revid': revision}]
                }, ensure_ascii=False), encoding='utf-8')
            changes = module.help_page_delta(new / 'manifest.json', 10)
            self.assertEqual(1, len(changes))
            self.assertTrue(changes[0].startswith('新稿「敌方领袖'))

    def test_new_help_revision_is_separated_from_already_captured_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            base = '固定正文\n'
            rows = (
                ('old', 10, base),
                ('captured', 11, base + '免费刷新次数能够跨回合保留。\n'),
                ('current', 12, base + '免费刷新次数能够跨回合保留。\n'
                 '限伤机制：超过30万伤害直接取消。\n'
                 '同名干员同时参与激活只算一人。\n'
                 '机变阶段有独立决策时间。\n'
                 '调度中心叠加层隐藏普通货架。\n'),
            )
            for name, revision, body in rows:
                directory = releases / name
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(body, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({'sourceRefs': [{
                    'title': '卫戍协议/帮助v2', 'revid': revision,
                    'url': 'https://prts.wiki/w/help-v2'}]}), encoding='utf-8')
            changes = module.help_page_delta(releases / 'current/manifest.json', 10, limit=3)
            self.assertIn('已保存的修订 11', changes[0])
            self.assertIn('diff=12&oldid=11', changes[0])
            self.assertIn('限伤机制', changes[1])
            self.assertIn('同名干员', changes[2])
            self.assertIn('机变阶段', changes[3])
            self.assertIn('另有 1 处', changes[4])
            self.assertNotIn('免费刷新次数', '\n'.join(changes))

    def test_teammate_panel_fields_outrank_repeated_table_of_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            releases = Path(folder)
            old = ('1.4\t策略区\n1.5\t被隐藏的待部署区\n'
                   '正文\n策略区\n在休整期显示策略。\n被隐藏的待部署区\n')
            new = ('1.4\t信息栏\n1.5\t指令区\n1.6\t玩家区\n1.7\t被隐藏的待部署区\n'
                   '正文\n信息栏\n左上角显示难度。\n指令区\n点击展开显示当前指令效果。\n'
                   '玩家区\n点击任意玩家的头像会展开全屏玩家面板。\n'
                   '已激活的盟约和层数\n目前战场区干员和精锐情况\n'
                   '使用的策略（不会显示指令）\n被隐藏的待部署区\n')
            for name, revision, body in (('old', 458384, old), ('new', 458385, new)):
                directory = releases / name
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(body, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({'sourceRefs': [{
                    'title': '卫戍协议/帮助v2', 'revid': revision,
                }]}), encoding='utf-8')
            changes = module.help_page_delta(releases / 'new/manifest.json', 458384)
            shown = '\n'.join(changes)
            self.assertIn('已激活的盟约和层数', shown)
            self.assertIn('目前战场区干员和精锐情况', shown)
            self.assertIn('点击任意玩家的头像', shown)
            self.assertIn('使用的策略（不会显示指令）', shown)
            self.assertLessEqual(sum('1.4\\t信息栏' in line for line in changes), 1)

    def test_harmony_and_promotion_rules_come_before_punctuation(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / 'old'
            new = Path(folder) / 'new'
            for directory, revision, body in (
                (old, 458385, '资金结算等\n【调和】只提升已有核心盟约计数。\n'
                 '干员晋升时装备自动卸除。\n限伤机制：超过30万伤害取消。\n'),
                (new, 458386, '资金结算等。\n【调和】使所有核心盟约计数额外+1。\n'
                 '干员晋升时装备自动卸除至整备区。\n限伤机制：大于等于30万伤害取消。\n'),
            ):
                source = directory / 'sources/prts'
                source.mkdir(parents=True)
                (source / 'help-v2.txt').write_text(body, encoding='utf-8')
                (directory / 'manifest.json').write_text(json.dumps({'sourceRefs': [{
                    'title': '卫戍协议/帮助v2', 'revid': revision,
                }]}), encoding='utf-8')
            changes = module.help_page_delta(new / 'manifest.json', 458385, limit=3)
            self.assertIn('限伤机制', changes[0])
            self.assertIn('调和', changes[1])
            self.assertIn('卸除至整备区', changes[2])
            self.assertIn('1 处句末标点改动', changes[3])


if __name__ == '__main__':
    unittest.main()
