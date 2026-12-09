import importlib.util
import hashlib
import json
import stat
import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/server-prts-update.py'
spec = importlib.util.spec_from_file_location('server_prts_update', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ServerPrtsUpdateTests(unittest.TestCase):
    def test_tenth_changed_page_and_map_delta_reach_first_review_brief(self):
        pages = '\n'.join(f'- 页面{i}：修订 {i} → {i + 1}。' for i in range(1, 10))
        summary = ('### 本轮 PRTS 页面变化\n\n' + pages + '\n'
            '- 卫戍协议·规程/战场一览：修订 451034 → 451035。\n'
            '- 战场适用范围：新增 0、变化 1、移除 0。\n'
            '  - #01：旧「规程等级1~4」→ 新「规程等级1~5」。\n'
            '  - #02：旧「规程等级5~8」→ 新「规程等级6~8」。\n'
            '\n### 与已审资料的待审差异\n')
        lines = module.round_page_changes(summary)
        self.assertIn('- 卫戍协议·规程/战场一览：修订 451034 → 451035。', lines)
        self.assertIn('- 战场适用范围：新增 0、变化 1、移除 0。', lines)
        self.assertIn('  - #01：旧「规程等级1~4」→ 新「规程等级1~5」。', lines)

    def test_page_excerpt_stays_under_its_source(self):
        summary = ('### 本轮 PRTS 页面变化\n\n'
                   '- 装备数据库：修订 10 → 11。\n'
                   '  - 定期存折：旧「获得0」→ 新「获得1」。\n'
                   '- 更新记录：修订 20 → 21。\n')
        self.assertEqual(module.round_page_changes(summary), [
            '- 装备数据库：修订 10 → 11。',
            '  - 定期存折：旧「获得0」→ 新「获得1」。',
            '- 更新记录：修订 20 → 21。',
        ])

    def test_help_changes_keep_seven_priority_lines_and_omission_count(self):
        details = ''.join(f'  - 关键规则{i}。\n' for i in range(7))
        summary = ('### 本轮 PRTS 页面变化\n\n'
                   '- 卫戍协议/帮助v2：修订 10 → 11。\n' + details
                   + '  - 另有 51 处变动，见 PRTS 原文差异。\n'
                   '- 更新记录：修订 20 → 21。\n\n### 下一节\n')
        lines = module.round_page_changes(summary)
        self.assertEqual(10, len(lines))
        self.assertIn('  - 关键规则6。', lines)
        self.assertIn('  - 另有 51 处变动，见 PRTS 原文差异。', lines)
        self.assertEqual('- 更新记录：修订 20 → 21。', lines[-1])

    def document(self):
        operators = [{'id': 'a', 'name': '甲', 'tier': 6,
                      'sourceRevision': 11, 'sourceUrl': 'https://example.test/operators'}]
        import hashlib
        digest = hashlib.sha256(json.dumps(operators, ensure_ascii=False, sort_keys=True,
                                           separators=(',', ':')).encode()).hexdigest()
        return {'schemaVersion': 1, 'releaseId': 'test', 'operatorsSha256': digest,
                'operators': operators}

    def test_valid_catalog_is_staged_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source.json', root / 'public/operators.json'
            source.write_text(json.dumps(self.document(), ensure_ascii=False), encoding='utf-8')
            self.assertTrue(module.stage(source, destination))
            self.assertFalse(module.stage(source, destination))
            self.assertEqual('甲', json.loads(destination.read_text())['operators'][0]['name'])
            self.assertEqual(0o600, stat.S_IMODE(destination.stat().st_mode))

    def test_unchanged_operator_page_can_keep_older_catalog_release_id(self):
        catalog = self.document()
        review = {'releaseId': 'new-review', 'categories': {
            'operators': [], 'covenants': [], 'strategies': []}}
        manifest = {'releaseId': 'new-review', 'blockers': [], 'sourceRefs': [{
            'title': '干员数据库', 'revid': 11, 'url': 'https://example.test/operators'}]}
        module.validate_catalog_provenance(catalog, manifest)
        self.assertIn('本次无需重复发布', module.review_brief(catalog, review, manifest, False))
        first = module.review_brief(catalog, review, manifest, True, first_stage=True)
        self.assertIn('首次生成本机候选图鉴', first)
        self.assertNotIn('图鉴有新内容：请审核后发布', first)
        with self.assertRaisesRegex(ValueError, '来源与本轮'):
            module.validate_catalog_provenance(catalog, {**manifest, 'sourceRefs': [{
                'title': '干员数据库', 'revid': 12, 'url': 'https://example.test/operators'}]})

    def test_invalid_catalog_cannot_replace_last_staged_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source.json', root / 'operators.json'
            source.write_text(json.dumps(self.document(), ensure_ascii=False), encoding='utf-8')
            module.stage(source, destination)
            before = destination.read_bytes()
            damaged = self.document()
            damaged['operators'][0]['name'] = '错误内容'
            source.write_text(json.dumps(damaged, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ValueError):
                module.stage(source, destination)
            self.assertEqual(before, destination.read_bytes())

    def test_sudden_roster_loss_keeps_last_staged_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source.json', root / 'operators.json'
            whole = self.document()
            whole['operators'] = [{'id': str(i), 'name': f'干员{i}'} for i in range(20)]
            smaller = {**whole, 'operators': whole['operators'][:17]}
            import hashlib
            for document in (whole, smaller):
                document['operatorsSha256'] = hashlib.sha256(json.dumps(
                    document['operators'], ensure_ascii=False, sort_keys=True,
                    separators=(',', ':')).encode()).hexdigest()
            source.write_text(json.dumps(whole, ensure_ascii=False), encoding='utf-8')
            module.stage(source, destination)
            before = destination.read_bytes()
            source.write_text(json.dumps(smaller, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '人数骤减'):
                module.stage(source, destination)
            self.assertEqual(before, destination.read_bytes())

    def test_brief_separates_unchanged_catalog_from_unreviewed_rules(self):
        catalog = self.document()
        review = {'releaseId': 'new-review', 'categories': {
            'operators': [{'name': '乙', 'change': 'added'}],
            'covenants': [{'name': '炎', 'change': 'modified',
                           'reviewFocus': {'kind': 'rule', 'ruleBefore': 'A' * 800, 'ruleAfter': 'B' * 800}}],
            'strategies': [
                {'name': '复奏', 'change': 'modified', 'reviewFocus': {'kind': 'rule'}},
                {'name': '旧注释策略', 'change': 'modified', 'reviewFocus': {'kind': 'rule', 'noteOnly': True}},
            ],
        }}
        manifest = {'releaseId': 'new-review', 'blockers': ['pending-update']}
        brief = module.review_brief(
            catalog, review, manifest, False,
            '### 本轮 PRTS 页面变化\n\n- 帮助页：修订 3 → 4。\n'
            '  - 旧「召唤物占位」→ 新「召唤物不占位」。\n\n### 待审差异\n- 旧规则。')
        self.assertIn('图鉴内容未变：本次无需重复发布', brief)
        auto_brief = module.review_brief({**catalog, 'releaseId': 'new-review'}, review, manifest, True,
                                         auto_publish_additions=True)
        self.assertIn('新干员自动发布结果', auto_brief)
        self.assertIn('已有条目的变化仍待审核', auto_brief)
        self.assertNotIn('请审核后发布到玩家数据渠道', auto_brief)
        self.assertIn('本轮页面变化', brief)
        self.assertIn('帮助页：修订 3 → 4', brief)
        self.assertIn('旧「召唤物占位」→ 新「召唤物不占位」', brief)
        self.assertNotIn('旧规则。', brief)
        self.assertIn('不代表本轮新变化', brief)
        self.assertIn('盟约规则文字 1 项：炎', brief)
        self.assertIn('文字未对齐或未检测 1 项：炎', brief)
        self.assertIn('策略效果或数值待核 1 项：复奏', brief)
        self.assertIn('策略「疑似 BUG」旧注释删改 1 项：旧注释策略', brief)
        self.assertIn('更新公告与结构化页面待同步', brief)
        self.assertNotIn('A' * 80, brief)
        self.assertLessEqual(len(brief.splitlines()), 28)
        with self.assertRaisesRegex(ValueError, '批次不一致'):
            module.review_brief(catalog, review, {**manifest, 'releaseId': 'other'}, True)

    def test_brief_names_the_only_page_still_waiting(self):
        catalog = self.document()
        review = {'releaseId': 'new-review', 'categories': {
            'operators': [], 'covenants': [], 'strategies': []}}
        manifest = {'releaseId': 'new-review', 'blockers': ['pending-update'],
                    'pendingUpdates': [{'status': 'awaiting-source-sync',
                                        'awaitingSources': ['equipment-database']}]}
        brief = module.review_brief(catalog, review, manifest, False)
        self.assertIn('更新公告仍待装备页同步', brief)
        self.assertNotIn('盟约页同步', brief)

    def test_brief_distinguishes_main_rule_and_numeric_note_change(self):
        catalog = self.document()
        review = {'releaseId': 'test', 'categories': {
            'operators': [], 'strategies': [], 'covenants': [
                {'name': '卡西米尔', 'change': 'modified', 'reviewFocus': {
                    'kind': 'rule', 'reviewSurface': 'main',
                    'numbersRemoved': ['65'], 'numbersAdded': ['55']}},
                {'name': '伊比利亚', 'change': 'modified', 'reviewFocus': {
                    'kind': 'rule', 'reviewSurface': 'notes',
                    'numbersRemoved': ['1.0'], 'numbersAdded': ['1.7']}},
                {'name': '乌萨斯', 'change': 'modified', 'reviewFocus': {
                    'kind': 'rule', 'reviewSurface': 'notes',
                    'numbersRemoved': [], 'numbersAdded': []}},
            ]}}
        brief = module.review_brief(catalog, review, {'releaseId': 'test', 'blockers': []}, False)
        self.assertIn('正文改变 1 项：卡西米尔；细则数值变化 1 项：伊比利亚；其他细则变化 1 项：乌萨斯', brief)
        self.assertIn('卡西米尔变动数字：旧 65；新 55', brief)
        self.assertIn('伊比利亚变动数字：旧 1.0；新 1.7', brief)
        self.assertIn('未审核的规则不会进入推荐', brief)
        self.assertEqual('  - 叙拉古：数字多处变化，请看完整新旧规则。',
                         module.numeric_review_hint({'name': '叙拉古', 'reviewFocus': {
                             'numbersRemoved': ['6', '30', '0.2', '1'],
                             'numbersAdded': ['3', '10', '5000']}}))

    def test_wave_gap_is_explained_without_blocking_catalog_review(self):
        catalog = self.document()
        review = {'releaseId': 'test', 'categories': {
            'operators': [], 'covenants': [], 'strategies': []}}
        manifest = {'releaseId': 'test', 'blockers': ['waves-missing']}
        brief = module.review_brief(catalog, review, manifest, False)
        self.assertIn('逐回合出怪需实战补证', brief)
        self.assertIn('本轮无需为它反复检查 PRTS 页面', brief)
        self.assertIn('图鉴新增仍可单独发布', brief)
        self.assertIn('计算规则继续保持现版', brief)
        without_gap = module.review_brief(catalog, review, {**manifest, 'blockers': []}, False)
        self.assertNotIn('另行补证的战斗资料', without_gap)

    def test_rule_brief_links_to_captured_prts_revision(self):
        source = {'url': 'https://prts.wiki/w/rules?view=table', 'revid': 457327}
        row = {'name': '叙拉古', 'change': 'modified',
               'provenance': {'effect': {'source': source}},
               'reviewFocus': {'kind': 'rule', 'numbersRemoved': ['65'], 'numbersAdded': ['55']}}
        review = {'releaseId': 'test', 'categories': {
            'operators': [], 'covenants': [row], 'strategies': []}}
        brief = module.review_brief(self.document(), review,
                                    {'releaseId': 'test', 'blockers': []}, False)
        self.assertIn('[叙拉古](https://prts.wiki/w/rules?view=table&oldid=457327)变动数字：旧 65；新 55', brief)
        self.assertEqual('叙拉古', module.reviewed_source_link({
            **row, 'provenance': {'effect': {'source': {
                'url': 'https://example.com/w/rules', 'revid': 457327}}}}))
        self.assertIn('文字调整，打开完整差异核对', module.rule_review_hint({
            **row, 'reviewFocus': {'kind': 'rule'}}))

    def test_announced_values_are_visible_but_not_called_active_rules(self):
        lines = module.announced_rule_preview({'pendingUpdates': [{
            'title': '2026/12/02 调整 1.0.1', 'status': 'awaiting-source-sync',
            'evidence': '盟约调整：\n炎<在场6名不同干员>：\n附加随机元素损伤比例：6%  20%\n恢复速度：(40+0.3×层数)%  (80+1.5×层数)%',
        }]})
        self.assertIn('调整 1.0.1 · 炎', '\n'.join(lines))
        self.assertIn('附加随机元素损伤比例：6% → 20%', '\n'.join(lines))
        self.assertIn('恢复速度：(40+0.3×层数)% → (80+1.5×层数)%', '\n'.join(lines))
        self.assertIn('不启用新计算规则', '\n'.join(lines))
        self.assertEqual(module.announced_rule_preview({'pendingUpdates': [{
            'title': '旧公告', 'status': 'reviewed', 'evidence': '旧值  新值',
        }]}), [])

    def test_publish_failure_keeps_new_candidate_and_actionable_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, review, summary = (root / name for name in ('source.json', 'review.json', 'summary.md'))
            source.write_text(json.dumps(self.document(), ensure_ascii=False), encoding='utf-8')
            review.write_text(json.dumps({'releaseId': 'test', 'categories': {
                'operators': [], 'covenants': [], 'strategies': []}}), encoding='utf-8')
            summary.write_text('### 本轮 PRTS 页面变化\n\n- 无。\n', encoding='utf-8')
            packet = root / 'candidates/test'
            packet.mkdir(parents=True)
            (packet / 'manifest.json').write_text(json.dumps({
                'releaseId': 'test', 'blockers': [], 'sourceRefs': [{
                    'title': '干员数据库', 'revid': 11, 'url': 'https://example.test/operators'}]}), encoding='utf-8')
            outgoing = root / 'outgoing'
            with patch.object(module, 'SOURCE', source), patch.object(module, 'REVIEW', review), \
                    patch.object(module, 'SUMMARY', summary), patch.object(module, 'CANDIDATES', root / 'candidates'), \
                    patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess(
                        ['update'], 0, 'PRTS_REVISIONS_UNCHANGED\n')), patch.object(module, 'publish_additions',
                    side_effect=ValueError('新增干员身份待核对')), patch('sys.argv', [
                    'server-prts-update.py', '--staging-dir', str(outgoing),
                    '--publish-additions-remote', 'git@example.test:catalog.git']):
                with self.assertRaisesRegex(RuntimeError, '发布未完成'):
                    module.main()
            self.assertEqual(json.loads((outgoing / 'operators.json').read_text())['operators'][0]['name'], '甲')
            brief = (outgoing / 'REVIEW-NOW.md').read_text(encoding='utf-8')
            self.assertIn('自动发布未完成：新增干员身份待核对', brief)
            self.assertIn('候选图鉴已保留，玩家在线图鉴未更新', brief)
            self.assertIn('本次预检修订号未变，沿用上次审阅稿', brief)

    def test_new_operator_flows_through_server_to_local_public_catalog(self):
        # Use the shipped 144-entry catalog and a local Git remote. This covers
        # the scheduled server's handoff to the real additive publisher without
        # uploading a fictitious operator to the player-facing repository.
        current = json.loads((SCRIPT.parents[1] / 'data/prts_operator_reference.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            remote = root / 'public.git'
            seed = root / 'seed'
            subprocess.run(['git', 'init', '--bare', str(remote)], check=True, capture_output=True)
            subprocess.run(['git', 'init', '-b', 'main', str(seed)], check=True, capture_output=True)
            (seed / 'operators.json').write_text(json.dumps(current, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            subprocess.run(['git', '-C', str(seed), 'add', 'operators.json'], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(seed), '-c', 'user.name=Catalog Test',
                            '-c', 'user.email=catalog-test@users.noreply.github.com',
                            'commit', '-m', 'Seed published catalog'], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(seed), 'remote', 'add', 'origin', str(remote)], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(seed), 'push', 'origin', 'main'], check=True, capture_output=True)

            candidate = json.loads(json.dumps(current, ensure_ascii=False))
            candidate['releaseId'] += '-server-test'
            revision = max(row['sourceRevision'] for row in current['operators']) + 1
            for row in candidate['operators']:
                row['sourceRevision'] = revision
            candidate['operators'][0]['trait'] = '未审数值，不得自动发布'
            added = {**candidate['operators'][0], 'id': 'prts-op-0123456789abcdef',
                     'gameId': None, 'name': '本地演练干员（不会上传）', 'aliases': [],
                     'trait': '仅用于本地测试'}
            candidate['operators'].append(added)
            candidate['operatorsSha256'] = hashlib.sha256(json.dumps(
                candidate['operators'], ensure_ascii=False, sort_keys=True,
                separators=(',', ':')).encode()).hexdigest()
            source = root / 'source.json'
            source.write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            review = root / 'review.json'
            review.write_text(json.dumps({'releaseId': candidate['releaseId'], 'categories': {
                'operators': [{'name': added['name'], 'change': 'added'}],
                'covenants': [], 'strategies': []}}, ensure_ascii=False), encoding='utf-8')
            summary = root / 'summary.md'
            summary.write_text('### 本轮 PRTS 页面变化\n\n- 干员数据库：修订前进。\n', encoding='utf-8')
            packets = root / 'candidates'
            packet = packets / candidate['releaseId']
            packet.mkdir(parents=True)
            (packet / 'manifest.json').write_text(json.dumps({
                'releaseId': candidate['releaseId'], 'blockers': [], 'sourceRefs': [{
                    'title': '干员数据库', 'revid': revision,
                    'url': added['sourceUrl']}]}, ensure_ascii=False), encoding='utf-8')
            outgoing = root / 'outgoing'
            with patch.object(module, 'SOURCE', source), patch.object(module, 'REVIEW', review), \
                    patch.object(module, 'SUMMARY', summary), patch.object(module, 'CANDIDATES', packets), \
                    patch.object(module, 'refresh_reference', return_value=subprocess.CompletedProcess(
                        ['update'], 0, 'PRTS 页面有变化，完整抓取。\n')), patch('sys.argv', [
                        'server-prts-update.py', '--staging-dir', str(outgoing),
                        '--publish-additions-remote', str(remote)]):
                self.assertEqual(module.main(), 0)
            public = json.loads(subprocess.run(['git', '--git-dir', str(remote), 'show', 'main:operators.json'],
                                               check=True, capture_output=True).stdout)
            self.assertEqual(public['operators'][:len(current['operators'])], current['operators'])
            self.assertEqual(public['operators'][-1], added)
            self.assertEqual(len(public['operators']), len(current['operators']) + 1)
            self.assertEqual(json.loads((outgoing / 'operators.json').read_text())['operators'][0]['trait'],
                             '未审数值，不得自动发布')
            brief = (outgoing / 'REVIEW-NOW.md').read_text(encoding='utf-8')
            self.assertIn('新增图鉴：本地演练干员（不会上传）', brief)
            self.assertIn('原有干员变化和计算规则仍待维护者审核', brief)

    def test_recent_real_change_survives_later_unchanged_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, review, summary = (root / name for name in ('source.json', 'review.json', 'summary.md'))
            source.write_text(json.dumps(self.document(), ensure_ascii=False), encoding='utf-8')
            review.write_text(json.dumps({'releaseId': 'test', 'categories': {
                'operators': [], 'covenants': [], 'strategies': []}}), encoding='utf-8')
            summary.write_text('### 本轮 PRTS 页面变化\n\n'
                               '- 装备数据库：修订 10 → 11。\n'
                               '  - 定期存折：旧「获得0资金」→ 新「获得1资金」。\n'
                               '\n### 与已审资料的待审差异\n', encoding='utf-8')
            packet = root / 'candidates/test'
            packet.mkdir(parents=True)
            (packet / 'manifest.json').write_text(json.dumps({
                'releaseId': 'test', 'createdAt': '2026-12-07T10:00:00Z', 'blockers': [],
                'sourceRefs': [{'title': '干员数据库', 'revid': 11, 'url': 'https://example.test/operators'}]
            }), encoding='utf-8')
            outgoing = root / 'outgoing'
            results = [subprocess.CompletedProcess(['update'], 0, 'PRTS 页面有变化，完整抓取。\n'),
                       subprocess.CompletedProcess(['update'], 0, 'PRTS_REVISIONS_UNCHANGED\n')]
            with patch.object(module, 'SOURCE', source), patch.object(module, 'REVIEW', review), \
                    patch.object(module, 'SUMMARY', summary), patch.object(module, 'CANDIDATES', root / 'candidates'), \
                    patch.object(module.subprocess, 'run', side_effect=results), patch('sys.argv', [
                    'server-prts-update.py', '--staging-dir', str(outgoing)]):
                module.main()
                module.main()
            saved = json.loads((outgoing / 'LAST-CHANGE.json').read_text(encoding='utf-8'))
            self.assertEqual(saved['checkedAt'], '2026-12-07')
            self.assertIn('获得1资金', '\n'.join(saved['lines']))
            brief = (outgoing / 'REVIEW-NOW.md').read_text(encoding='utf-8')
            self.assertIn('本次预检修订号未变', brief)
            self.assertIn('最近一次实际变化（2026-12-07 核对）', brief)
            self.assertIn('定期存折：旧「获得0资金」→ 新「获得1资金」', brief)

    def test_retry_after_capture_failure_keeps_saved_page_delta(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, review, summary = (root / name for name in ('source.json', 'review.json', 'summary.md'))
            source.write_text(json.dumps(self.document(), ensure_ascii=False), encoding='utf-8')
            review.write_text(json.dumps({'releaseId': 'new-review', 'categories': {
                'operators': [], 'covenants': [], 'strategies': []}}), encoding='utf-8')
            summary.write_text('### 本轮 PRTS 页面变化\n\n'
                               '- 装备数据库：修订 10 → 11。\n'
                               '  - 定期存折：旧「获得0资金」→ 新「获得1资金」。\n', encoding='utf-8')
            packet = root / 'candidates/new-review'
            packet.mkdir(parents=True)
            (packet / 'manifest.json').write_text(json.dumps({
                'releaseId': 'new-review', 'createdAt': '2026-12-07T10:00:00Z', 'blockers': [],
                'sourceRefs': [{'title': '干员数据库', 'revid': 11, 'url': 'https://example.test/operators'}]
            }), encoding='utf-8')
            outgoing = root / 'outgoing'
            with patch.object(module, 'SOURCE', source), patch.object(module, 'REVIEW', review), \
                    patch.object(module, 'SUMMARY', summary), patch.object(module, 'CANDIDATES', root / 'candidates'), \
                    patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess(
                        ['update'], 0, 'PRTS_REVISIONS_UNCHANGED\n')), patch('sys.argv', [
                    'server-prts-update.py', '--staging-dir', str(outgoing)]):
                module.main()
            brief = (outgoing / 'REVIEW-NOW.md').read_text(encoding='utf-8')
            self.assertIn('首次生成本机候选图鉴', brief)
            self.assertIn('最近一次实际变化（2026-12-07 核对）', brief)
            self.assertIn('定期存折：旧「获得0资金」→ 新「获得1资金」', brief)
            self.assertTrue((outgoing / 'LAST-CHANGE.json').is_file())
            summary.write_text('### 本轮 PRTS 页面变化\n\n'
                               '- 已抓取页面修订号均未变化（本次为强制复抓）。\n', encoding='utf-8')
            no_change = root / 'fresh-without-change'
            with patch.object(module, 'SOURCE', source), patch.object(module, 'REVIEW', review), \
                    patch.object(module, 'SUMMARY', summary), patch.object(module, 'CANDIDATES', root / 'candidates'), \
                    patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess(
                        ['update'], 0, 'PRTS_REVISIONS_UNCHANGED\n')), patch('sys.argv', [
                    'server-prts-update.py', '--staging-dir', str(no_change)]):
                module.main()
            self.assertNotIn('最近一次实际变化', (no_change / 'REVIEW-NOW.md').read_text(encoding='utf-8'))
            self.assertFalse((no_change / 'LAST-CHANGE.json').exists())


if __name__ == '__main__':
    unittest.main()
