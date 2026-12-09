#!/usr/bin/env python3
"""Refresh PRTS privately, then stage a checked display catalog for the maintainer."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/prts_operator_reference.json'
REVIEW = ROOT / 'tools/data-etl/candidates/catalog-review.json'
SUMMARY = ROOT / 'tools/data-etl/candidates/review-summary.md'
CANDIDATES = ROOT / 'tools/data-etl/candidates/releases'


def names(rows: list[dict], limit: int = 6) -> str:
    selected = [row['name'] for row in rows]
    return '、'.join(selected[:limit]) + (f'等 {len(selected)} 项' if len(selected) > limit else '') or '无'


def reviewed_source_link(row: dict) -> str:
    """Point a rule reviewer to the captured PRTS revision, not a moving page."""
    name = row['name']
    source = ((row.get('provenance') or {}).get('effect') or {}).get('source') or {}
    url, revision = source.get('url'), source.get('revid')
    if not isinstance(url, str) or type(revision) is not int or revision <= 0:
        return name
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname != 'prts.wiki':
        return name
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query['oldid'] = str(revision)
    frozen = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))
    return f'[{name.replace("]", r"\\]")}]({frozen})'


def numeric_review_hint(row: dict) -> str | None:
    focus = row.get('reviewFocus') or {}
    old, new = focus.get('numbersRemoved') or [], focus.get('numbersAdded') or []
    if not old and not new:
        return None
    name = reviewed_source_link(row)
    if len(old) + len(new) > 6:
        return f'  - {name}：数字多处变化，请看完整新旧规则。'
    return f'  - {name}变动数字：旧 {"、".join(old) or "无"}；新 {"、".join(new) or "无"}。'


def rule_review_hint(row: dict) -> str:
    return numeric_review_hint(row) or f'  - {reviewed_source_link(row)}：文字调整，打开完整差异核对。'


def round_page_changes(summary: str) -> list[str]:
    """Reuse the revision-checked summary without replaying old baseline differences."""
    section = summary.split('### 本轮 PRTS 页面变化', 1)
    if len(section) != 2:
        return []
    lines = section[1].split('\n### ', 1)[0].splitlines()
    groups: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith('- '):
            groups.append((line, []))
        elif line.startswith('  - ') and groups:
            groups[-1][1].append(line)
    # Keep every page, including the tenth battlefield source, with its own
    # excerpt directly below it. Bound the details without moving their source.
    result = []
    other_left, map_left, help_left = 2, 3, 8
    for page, details in groups:
        result.append(page)
        if page.startswith('- 战场适用范围：'):
            selected = details[:map_left]
            map_left -= len(selected)
        elif page.startswith('- 卫戍协议/帮助v2：'):
            selected = details[:help_left]
            help_left -= len(selected)
            if details and details[-1].startswith('  - 另有 ') and details[-1] not in selected:
                selected.append(details[-1])
        else:
            selected = details[:other_left]
            other_left -= len(selected)
        result.extend(selected)
    return result


def announced_rule_preview(manifest: dict) -> list[str]:
    """Show a few explicit old/new announcement values without activating rules."""
    updates = [item for item in manifest.get('pendingUpdates', [])
               if item.get('status') == 'awaiting-source-sync'][:2]
    if not updates:
        return []
    lines = ['## 公告先行：尚未进入计算', '']
    for item in updates:
        evidence_lines = str(item.get('evidence') or '').splitlines()
        scope = next((line.split('<', 1)[0].strip() for line in evidence_lines
                      if '<' in line and line.split('<', 1)[0].strip()), '')
        lines.append(f"- {item.get('title') or item.get('date') or '待核公告'}{f' · {scope}' if scope else ''}")
        changes = [re.sub(r'\s{2,}', ' → ', line.strip())
                   for line in evidence_lines
                   if '  ' in line and '：' in line]
        lines.extend(f'  - {change[:180]}' for change in changes[:2])
    lines.extend(['', '这些是 PRTS 公告中的调整方向；结构化页面、经济和波次核对完成前，不启用新计算规则。', ''])
    return lines


def pending_source_label(manifest: dict) -> str:
    labels = {
        'covenant-report': '盟约页', 'strategy-report': '策略页',
        'operator-database': '干员页', 'equipment-database': '装备页',
    }
    waiting = {source for update in manifest.get('pendingUpdates', [])
               if update.get('status') == 'awaiting-source-sync'
               for source in update.get('awaitingSources', [])}
    if not waiting or any(source not in labels for source in waiting):
        return '更新公告与结构化页面待同步'
    return '更新公告仍待' + '、'.join(labels[source] for source in sorted(waiting)) + '同步'


def evidence_gap_guidance(blockers: list[str]) -> list[str]:
    """Keep unavailable battle evidence out of the routine PRTS page review queue."""
    if not {'waves-missing', 'maps-waves-missing'} & set(blockers):
        return []
    return [
        '## 另行补证的战斗资料', '',
        'PRTS 当前公开的是战场适用范围和敌人资料，没有可直接导入的逐回合出怪数量、顺序与路径表。'
        '这项缺口留给游戏画面和实战回放采样；本轮无需为它反复检查 PRTS 页面。'
        '图鉴新增仍可单独发布，计算规则继续按已核对的范围审核。', '',
    ]


def review_brief(catalog: dict, review: dict, manifest: dict, catalog_changed: bool,
                 round_summary: str = '', auto_publish_additions: bool = False,
                 recent_change: dict | None = None, first_stage: bool = False) -> str:
    release_id = review.get('releaseId')
    if release_id != manifest.get('releaseId'):
        raise ValueError('差异报告和抓取记录批次不一致')
    categories = review['categories']
    changed = {kind: [row for row in categories[kind] if row['change'] != 'unchanged']
               for kind in ('operators', 'covenants', 'strategies')}
    rules = {kind: [row for row in changed[kind] if (row.get('reviewFocus') or {}).get('kind') == 'rule']
             for kind in ('operators', 'covenants', 'strategies')}
    covenant_main = [row for row in rules['covenants']
                     if (row.get('reviewFocus') or {}).get('reviewSurface') != 'notes']
    covenant_notes = [row for row in rules['covenants']
                      if (row.get('reviewFocus') or {}).get('reviewSurface') == 'notes']
    covenant_numeric_notes = [row for row in covenant_notes if
                              (row.get('reviewFocus') or {}).get('numbersRemoved') or
                              (row.get('reviewFocus') or {}).get('numbersAdded')]
    covenant_other_notes = [row for row in covenant_notes if row not in covenant_numeric_notes]
    aligned_exact = [row for row in rules['covenants'] if row.get('runtimeTextAlignment') == 'exact']
    aligned_detail = [row for row in rules['covenants']
                      if row.get('runtimeTextAlignment') == 'documented-detail']
    text_gaps = [row for row in rules['covenants']
                 if row.get('runtimeTextAlignment') not in ('exact', 'documented-detail')]
    strategy_note_only = [row for row in rules['strategies']
                          if (row.get('reviewFocus') or {}).get('noteOnly')]
    strategy_effects = [row for row in rules['strategies'] if row not in strategy_note_only]
    members = [row for kind in ('operators', 'covenants', 'strategies') for row in changed[kind]
               if (row.get('reviewFocus') or {}).get('kind') == 'members']
    added = [row for row in changed['operators'] if row['change'] == 'added']
    removed = [row for row in changed['operators'] if row['change'] == 'removed']
    blockers = manifest.get('blockers', [])
    labels = {'pending-update': pending_source_label(manifest),
              'economy-unverified': '经济数值待核',
              'probability-unverified': '概率待核',
              'maps-waves-missing': '地图与逐回合出怪待补',
              'waves-missing': '逐回合出怪需实战补证'}
    lines = [
        '# PRTS 本次维护速览', '',
        f'规则审阅候选：`{release_id}`；已生成图鉴 {len(catalog["operators"])} 名。', '',
        ('**首次生成本机候选图鉴；是否需要发布请对照玩家在线图鉴。**'
         if first_stage else
         '**候选图鉴有新内容：下方列出新干员自动发布结果；已有条目的变化仍待审核。**'
         if catalog_changed and auto_publish_additions else
         '**图鉴有新内容：请审核后发布到玩家数据渠道。**' if catalog_changed else
         '**图鉴内容未变：本次无需重复发布。**'),
        ('计算规则继续保持现版；' + '、'.join(labels.get(item, item) for item in blockers) + '。'
         if blockers else '计算规则已通过数据预检，仍须维护者审核后单独发布。'), '',
        '## 本轮页面变化', '',
        *(round_page_changes(round_summary) or ['- 本轮页面修订详情见完整审核摘要。']),
        *(['', f"## 最近一次实际变化（{recent_change['checkedAt']} 核对）", '',
           *recent_change['lines'], '']
          if recent_change and '本次预检修订号未变' in round_summary else []),
        '', *announced_rule_preview(manifest), *evidence_gap_guidance(blockers),
        '## 与已审资料的待审差异', '',
        ('干员、策略和盟约成员对照已核对的 PRTS 资料；'
         + (f'盟约效果已有 {len(review.get("approvedCovenantEffectNames", []))} 项对照 12 月已审版本，其余仍对照旧规则。'
            if review.get('approvedCovenantEffectNames') else '盟约效果仍对照旧规则。')
         if review.get('baselineReleaseIds') else
         '以下项目对照现有已审基线。'), '',
        '以下是尚未审核发布的累计差异，不代表本轮新变化。', '',
        f'- 干员：新增 {len(added)}（{names(added)}）；移除 {len(removed)}（{names(removed)}）；其余变化 {len(changed["operators"]) - len(added) - len(removed)} 项。',
        f'- 盟约规则文字 {len(rules["covenants"])} 项：{names(rules["covenants"])}。',
        *([f'  - 正文改变 {len(covenant_main)} 项：{names(covenant_main)}；'
           f'细则数值变化 {len(covenant_numeric_notes)} 项：{names(covenant_numeric_notes)}；'
           f'其他细则变化 {len(covenant_other_notes)} 项：{names(covenant_other_notes)}。']
          if rules['covenants'] else []),
        *([f'  - 图鉴文字直接对应 PRTS {len(aligned_exact)} 项；另 {len(aligned_detail)} 项引用同页细则补充数值；'
           f'文字未对齐或未检测 {len(text_gaps)} 项：{names(text_gaps)}。'
           '战斗计算仍须另行验证。'] if rules['covenants'] else []),
        *(rule_review_hint(row) for row in rules['covenants'][:5]),
        f'- 策略效果或数值待核 {len(strategy_effects)} 项：{names(strategy_effects)}。',
        f'- 策略「疑似 BUG」旧注释删改 {len(strategy_note_only)} 项：{names(strategy_note_only)}；需确认游戏行为是否也改变。',
        f'- 仅成员归属变化 {len(members)} 项：{names(members)}。', '',
        '此页只用于决定先看哪里，不代替逐项核对。完整旧值、新值、PRTS 来源与截图见当前程序目录下 `tools/data-etl/candidates/review-summary.md`、`catalog-review.json` 和候选包；未审核的规则不会进入推荐。', '',
    ]
    return '\n'.join(lines)


def validated_catalog(source: Path) -> bytes:
    raw = source.read_bytes()
    document = json.loads(raw)
    operators = document.get('operators')
    if document.get('schemaVersion') != 1 or not isinstance(operators, list) or not operators:
        raise ValueError('PRTS 图鉴格式或条目无效')
    ids = [item['id'] for item in operators]
    if len(ids) != len(set(ids)) or any(not item.get('name') for item in operators):
        raise ValueError('PRTS 图鉴有重复编号或空名称')
    digest = hashlib.sha256(json.dumps(operators, ensure_ascii=False, sort_keys=True,
                                      separators=(',', ':')).encode()).hexdigest()
    if digest != document.get('operatorsSha256'):
        raise ValueError('PRTS 图鉴内容与校验值不一致')
    return raw


def validate_catalog_provenance(catalog: dict, manifest: dict) -> None:
    """The display catalog may keep an older release ID when its source page is unchanged."""
    pages = [page for page in manifest.get('sourceRefs', [])
             if page.get('title') == '干员数据库']
    if len(pages) != 1 or not isinstance(pages[0].get('revid'), int) or not pages[0].get('url'):
        raise ValueError('本轮抓取记录缺少唯一的 PRTS 干员数据库来源')
    page = pages[0]
    if any(row.get('sourceRevision') != page['revid'] or row.get('sourceUrl') != page['url']
           for row in catalog['operators']):
        raise ValueError('候选图鉴来源与本轮 PRTS 干员页修订不一致')


def stage(source: Path, destination: Path) -> bool:
    payload = validated_catalog(source)
    if destination.is_file():
        previous = json.loads(validated_catalog(destination))
        current = json.loads(payload)
        if len(current['operators']) * 10 < len(previous['operators']) * 9:
            raise ValueError('PRTS 图鉴人数骤减，请先核对页面解析，不覆盖上次候选')
    if destination.is_file() and destination.read_bytes() == payload:
        destination.chmod(0o600)
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.operators-', delete=False) as temporary:
        temporary.write(payload)
        path = Path(temporary.name)
    try:
        path.chmod(0o600)
        os.replace(path, destination)
    finally:
        path.unlink(missing_ok=True)
    return True


def publish_additions(candidate: Path, remote: str) -> str:
    """Run the additive-only publisher against the exact current public file."""
    with tempfile.TemporaryDirectory(prefix='stronghold-public-catalog-') as folder:
        checkout = Path(folder) / 'public'
        subprocess.run(['git', 'clone', '--quiet', '--depth=1', '--branch', 'main',
                        remote, str(checkout)], check=True, timeout=60)
        current = checkout / 'operators.json'
        command = [sys.executable, str(ROOT / 'scripts/auto-publish-prts-additions.py'),
                   '--current', str(current), '--candidate', str(candidate),
                   '--remote', remote, '--branch', 'main', '--push']
        return subprocess.run(command, cwd=ROOT, check=True, text=True,
                              stdout=subprocess.PIPE).stdout.strip()


def refresh_reference(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Retry only a moving-page capture; all other failures need review."""
    for attempt in range(2):
        refresh = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        print(refresh.stdout, end='', flush=True)
        if refresh.returncode != 75 or attempt == 1:
            return refresh
        print('抓取时 PRTS 页面有新修订，自动重新抓取一次。', flush=True)
    raise AssertionError('unreachable')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staging-dir', type=Path, required=True)
    parser.add_argument('--force', action='store_true', help='即使页面修订未变也完整复抓')
    parser.add_argument('--publish-additions-remote', help='通过该仓库 SSH 地址自动发布新增干员；规则仍待审')
    args = parser.parse_args()
    args.staging_dir.mkdir(parents=True, exist_ok=True)
    args.staging_dir.chmod(0o700)
    # A scheduled run and an operator-triggered run must not mutate the same
    # review/checkpoint files at once.
    with (args.staging_dir / '.update.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        command = [sys.executable, str(ROOT / 'scripts/update-prts-reference.py')]
        if args.force:
            command.append('--force')
        refresh = refresh_reference(command)
        refresh.check_returncode()
        catalog = json.loads(validated_catalog(SOURCE))
        review = json.loads(REVIEW.read_text(encoding='utf-8'))
        manifest = json.loads((CANDIDATES / review['releaseId'] / 'manifest.json').read_text(encoding='utf-8'))
        validate_catalog_provenance(catalog, manifest)
        destination = args.staging_dir / 'operators.json'
        first_stage = not destination.is_file()
        pending_change = not destination.is_file() or destination.read_bytes() != SOURCE.read_bytes()
        round_summary = ("### 本轮 PRTS 页面变化\n\n- 本次预检修订号未变，沿用上次审阅稿；没有重新抓取页面。\n"
                         if 'PRTS_REVISIONS_UNCHANGED' in refresh.stdout.splitlines()
                         else SUMMARY.read_text(encoding='utf-8'))
        recent_path = args.staging_dir / 'LAST-CHANGE.json'
        recent_change = None
        if 'PRTS_REVISIONS_UNCHANGED' in refresh.stdout.splitlines():
            if recent_path.is_file():
                saved = json.loads(recent_path.read_text(encoding='utf-8'))
                if isinstance(saved.get('checkedAt'), str) and isinstance(saved.get('lines'), list) \
                        and all(isinstance(line, str) for line in saved['lines']):
                    recent_change = saved
            elif SUMMARY.is_file():
                # The capture may have succeeded before a later staging or
                # publication error. A retry should retain that saved delta.
                lines = [line for line in round_page_changes(SUMMARY.read_text(encoding='utf-8'))
                         if not line.startswith('- 已抓取页面修订号均未变化')]
                if lines:
                    recent_change = {'checkedAt': str(manifest.get('createdAt', '时间未记录'))[:10],
                                     'lines': lines[:12]}
        else:
            lines = [line for line in round_page_changes(round_summary)
                     if not line.startswith('- 已抓取页面修订号均未变化')]
            if lines:
                recent_change = {'checkedAt': str(manifest.get('createdAt', '时间未记录'))[:10],
                                 'lines': lines[:12]}
        brief_text = review_brief(catalog, review, manifest, pending_change,
                                  round_summary, bool(args.publish_additions_remote), recent_change,
                                  first_stage)
        changed = stage(SOURCE, destination)
        if changed != pending_change:
            raise RuntimeError('图鉴更新状态在审核期间发生变化，请重试')
        publication_error = None
        if args.publish_additions_remote:
            try:
                publication = publish_additions(destination, args.publish_additions_remote)
            except Exception as exc:
                # Keep the newest candidate and review page visible even when
                # GitHub rejects a push or a new entry needs manual inspection.
                publication_error = exc
                reason = str(exc) if isinstance(exc, ValueError) else '发布渠道连接或写入失败，请查看服务日志'
                publication = f'自动发布未完成：{reason}。候选图鉴已保留，玩家在线图鉴未更新。'
            brief_text += f'## 玩家在线图鉴\n\n{publication}\n'
        brief = args.staging_dir / 'REVIEW-NOW.md'
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=brief.parent,
                                         prefix='.review-', delete=False) as temporary:
            temporary.write(brief_text)
            brief_tmp = Path(temporary.name)
        try:
            brief_tmp.chmod(0o600)
            os.replace(brief_tmp, brief)
        finally:
            brief_tmp.unlink(missing_ok=True)
        if recent_change and (not recent_path.is_file() or
                              'PRTS_REVISIONS_UNCHANGED' not in refresh.stdout.splitlines()):
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=args.staging_dir,
                                             prefix='.last-change-', delete=False) as temporary:
                json.dump(recent_change, temporary, ensure_ascii=False, indent=2)
                temporary.write('\n')
                recent_tmp = Path(temporary.name)
            try:
                recent_tmp.chmod(0o600)
                os.replace(recent_tmp, recent_path)
            finally:
                recent_tmp.unlink(missing_ok=True)
    print('维护者候选图鉴已更新。' if changed else '维护者候选图鉴内容未变。')
    print(f'本次维护速览：{brief}')
    if publication_error is not None:
        raise RuntimeError('玩家在线图鉴发布未完成；请查看本次维护速览') from publication_error
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
