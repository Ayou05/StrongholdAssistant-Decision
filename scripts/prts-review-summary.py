#!/usr/bin/env python3
"""Human-readable GitHub Actions summary of a PRTS candidate and catalog diff."""

import argparse
import difflib
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

from data_etl.update_brief import newest_notice
from prts_review_snapshot import enemy_delta
from prts_map_review_snapshot import map_delta


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def safe(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


HELP_PRIORITY_TOPICS = (
    ('未被击倒（或未能出场）', '其所属玩家等量的生命值'),
    ('联防阶段衍生的敌人不具有归属',),
    ('装备的初始计数', '干员的初始计数通常'),
    ('未被禁用的干员', '正在贡献激活计数的干员'),
    ('替换指令时玩家的策略', '策略及目标生命值不会变更'),
    ('未成功执行的指令不会冷却',),
    ('大于30万时', '大于等于30万'),
    ('装备已满时，无法购入装备',),
    ('初始计数', '刷新权重', '计数小于等于0', '调配池中的干员'),
    ('【奇迹】的二阶段', '刷新后将最右侧'),
    ('盟约“奇迹”到达100层', '盟约"奇迹"到达100层', '【奇迹】到达100层', '奇迹”到达100层'),
    ('获得1次晋升奖励', '高于调度中心等级1阶'),
    ('交换位置', '重新选择部署方向'),
    ('限伤机制', '30万'),
    ('调和', '所有核心盟约激活计数'),
    ('佩戴的装备无法手动卸除', '卸除至整备区'),
    ('整备区内的干员亦会参与', '同名干员同时', '临时层数'),
    ('自选加入的干员不会拥有任何特质', '特质的发动', '休整期结束时'),
    ('机变阶段', '16 秒独立决策', '悬赏通用规则'),
    ('非领袖敌人进入传送门', '传送门'),
    ('叠加层', '在调度中心出现'),
    ('免费刷新次数', '手动刷新时优先', '回合刷新'),
    ('冻结按钮', '冻结补给', '冻结后'),
    ('获得类', '晋升奖励', '干员晋升'),
    ('传送门', '全局总血池', '联防阶段'),
    ('奇迹', '等阶 ≤', '调度中心等级', '升级消耗'),
    ('剩余资金将清零', '资金消耗'),
    ('全局总血池', '领袖作战阶段没有联防阶段'),
    ('目前战场区干员和精锐情况',),
    ('已激活的盟约和层数',),
    ('点击任意玩家的头像', '再次点击玩家的头像可以前往观战'),
    ('使用的策略（不会显示指令）', '当前指令效果'),
    ('头像正下方显示玩家的生命值',),
    ('在全屏面板中，再次点击玩家的头像可以前往观战',),
)


def priority_indices(rows: list[str]) -> list[int]:
    selected: list[int] = []
    for terms in HELP_PRIORITY_TOPICS:
        match = next((index for term in terms for index, row in enumerate(rows)
                      if index not in selected and term in row), None)
        if match is not None:
            selected.append(match)
    selected.extend(index for index in range(len(rows)) if index not in selected)
    return selected


def disagreement_delta(current, known):
    """Report changes in unresolved conflicts, never treating a known conflict as approved."""
    def operator_key(row):
        return (tuple(sorted(row.get("operatorPageOnly", []))), tuple(sorted(row.get("covenantPageOnly", []))))

    current_ops = {row["name"]: row for row in current.get("operators", [])}
    known_ops = {row["name"]: row for row in known.get("operators", [])}
    changed_ops = [row for name, row in current_ops.items()
                   if name not in known_ops or operator_key(row) != operator_key(known_ops[name])]
    resolved_ops = [name for name in known_ops if name not in current_ops]
    current_unlisted = {(row["name"], row["covenant"]) for row in current.get("unlistedMembers", [])}
    known_unlisted = {(row["name"], row["covenant"]) for row in known.get("unlistedMembers", [])}
    return {
        "changedOperators": changed_ops,
        "unchangedOperators": len(current_ops) - len(changed_ops),
        "resolvedOperators": resolved_ops,
        "newUnlisted": sorted(current_unlisted - known_unlisted),
        "unchangedUnlisted": len(current_unlisted & known_unlisted),
        "resolvedUnlisted": sorted(known_unlisted - current_unlisted),
    }


class _CompareRows(HTMLParser):
    """Read only MediaWiki's changed cells, keeping each diff row together."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[str, str]] = []
        self.row = {'old': '', 'new': ''}
        self.side: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = {'old': '', 'new': ''}
        elif tag == 'td':
            classes = dict(attrs).get('class', '').split()
            self.side = 'old' if 'diff-deletedline' in classes else 'new' if 'diff-addedline' in classes else None
        elif tag == 'br' and self.side:
            self.row[self.side] += ' '

    def handle_data(self, data):
        if self.side:
            self.row[self.side] += data

    def handle_endtag(self, tag):
        if tag == 'td':
            self.side = None
        elif tag == 'tr' and (self.row['old'].strip() or self.row['new'].strip()):
            self.rows.append((self.row['old'].strip(), self.row['new'].strip()))


def without_exact_moves(rows: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """A page restructure must not report unchanged lines as new or deleted rules."""
    old_only = {old for old, new in rows if old and not new}
    new_only = {new for old, new in rows if new and not old}
    moved = old_only & new_only
    return [(old, new) for old, new in rows
            if not ((old in moved and not new) or (new in moved and not old))]


def prts_compare_delta(previous_revid: int, current_revid: int, limit: int = 7,
                       page_label: str = '帮助页') -> list[str]:
    """Use PRTS's own revision diff when the previous browser capture is absent."""
    query = urlencode({'action': 'compare', 'format': 'json', 'fromrev': previous_revid,
                       'torev': current_revid, 'prop': 'diff|ids'})
    try:
        with urlopen('https://prts.wiki/api.php?' + query, timeout=12) as response:
            payload = response.read(1_000_001)
        if len(payload) > 1_000_000:
            raise ValueError('PRTS 修订差异过大')
        result = json.loads(payload)['compare']
        if result.get('fromrevid') != previous_revid or result.get('torevid') != current_revid:
            raise ValueError('PRTS 修订号不一致')
        parser = _CompareRows()
        parser.feed(result.get('*', result.get('body', '')))
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return [f'{page_label}旧版正文未保存，PRTS 差异读取失败；请打开原文差异核对。']
    if not parser.rows:
        return ['PRTS 修订差异未列出正文变动；请打开原文核对页面结构。']
    def clip(value: str) -> str:
        return value[:135] + ('…' if len(value) > 135 else '')
    rows = without_exact_moves(parser.rows)
    if page_label == '帮助页':
        rows = [rows[index] for index in priority_indices([old + ' ' + new for old, new in rows])]
    lines = []
    for old, new in rows[:limit]:
        lines.append(f'PRTS 修订差异：旧「{clip(old)}」→ 新「{clip(new)}」' if old and new else
                     f'PRTS 修订差异：{"新稿" if new else "旧稿删去"}「{clip(new or old)}」')
    if len(rows) > limit:
        lines.append(f'另有 {len(rows) - limit} 处变动；见 PRTS 原文差异。')
    return lines


def help_page_delta(manifest_path: Path, previous_revid: int | None, limit: int = 7) -> list[str]:
    """Put decision-relevant help changes first, with a bounded review queue."""
    current = manifest_path.parent / 'sources/prts/help-v2.txt'
    if previous_revid is None or not current.is_file():
        return ['帮助页旧版或新版正文未保存；请打开 PRTS 原文差异核对。']
    manifest = load(manifest_path)
    help_ref = next((ref for ref in manifest.get('sourceRefs', [])
                     if ref.get('title') == '卫戍协议/帮助v2'), None)
    current_revid = help_ref.get('revid') if help_ref else None
    captures = []
    for candidate in manifest_path.parent.parent.glob('*/manifest.json'):
        if candidate == manifest_path:
            continue
        document = load(candidate)
        ref = next((ref for ref in document.get('sourceRefs', [])
                    if ref.get('title') == '卫戍协议/帮助v2'), None)
        revision = ref.get('revid') if ref else None
        path = candidate.parent / 'sources/prts/help-v2.txt'
        if (isinstance(revision, int) and path.is_file() and isinstance(current_revid, int)
                and previous_revid <= revision < current_revid):
            captures.append((revision, path))
    if not any(revision == previous_revid for revision, _ in captures):
        url = help_ref.get('url', '') if help_ref else ''
        if urlsplit(url).hostname == 'prts.wiki' and isinstance(current_revid, int):
            return prts_compare_delta(previous_revid, current_revid, limit)
        return ['帮助页旧版正文未保存；请打开 PRTS 原文差异核对。']
    base_revid, previous = max(captures, key=lambda item: item[0])
    before = previous.read_text(encoding='utf-8').splitlines()
    after = current.read_text(encoding='utf-8').splitlines()
    changes: list[tuple[str, str]] = []
    editorial_count = 0

    def without_sentence_ending_punctuation(value: str) -> str:
        # Only sentence-ending marks are safe to collapse. A decimal point or
        # minus sign inside a rule can change a calculation.
        return value.strip().rstrip('。！？；，,.;:').rstrip()

    def excerpt(old: str, new: str) -> str:
        common = 0
        for left, right in zip(old, new):
            if left != right:
                break
            common += 1
        start = max(0, common - 12)
        def clip(value: str) -> str:
            return ('…' if start else '') + value[start:start + 110] + ('…' if len(value) > start + 110 else '')
        return f'旧「{clip(old)}」→ 新「{clip(new)}」'

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        old_lines = before[i1:i2]
        new_lines = after[j1:j2]
        direct_pair = len(old_lines) == len(new_lines) == 1
        for index in range(max(len(old_lines), len(new_lines))):
            old = old_lines[index].strip() if index < len(old_lines) else '无'
            new = new_lines[index].strip() if index < len(new_lines) else '无'
            if not ((old.strip() and old != '无') or (new.strip() and new != '无')):
                continue
            if old != '无' and new != '无' and (without_sentence_ending_punctuation(old)
                                                     == without_sentence_ending_punctuation(new)):
                editorial_count += 1
                continue
            if direct_pair and difflib.SequenceMatcher(None, old, new).ratio() >= 0.45:
                shown = excerpt(old, new)
            else:
                value = new if new != '无' else old
                shown = ('新稿' if new != '无' else '旧稿删去') + f'「{value[:135]}{"…" if len(value) > 135 else ""}」'
            changes.append((old + ' ' + new, shown))
    # PRTS repeats some headings in its contents list and article body.
    seen: set[str] = set()
    unique_changes: list[tuple[str, str]] = []
    for raw, shown in changes:
        if shown not in seen:
            seen.add(shown)
            unique_changes.append((raw, shown))
    changes = unique_changes
    if not changes:
        if editorial_count:
            return [f'正文仅有 {editorial_count} 处句末标点改动；见 PRTS 原文差异。']
        return ['正文逐行未变；可能是页面格式或抓取结构变化，请核对原文。']
    # The first diff lines may be spelling edits. Give each gameplay area one
    # slot so a revised refresh or co-op rule is not buried below them.
    selected = priority_indices([raw for raw, _ in changes])
    shown = [changes[index][1] for index in selected[:limit]]
    remaining = []
    if len(changes) > limit:
        remaining.append(f'{len(changes) - limit} 处其他正文变动')
    if editorial_count:
        remaining.append(f'{editorial_count} 处句末标点改动')
    if remaining:
        shown.append('另有 ' + '、'.join(remaining) + '，见 PRTS 原文差异。')
    if base_revid != previous_revid:
        url = help_ref.get('url', '').split('?', 1)[0]
        link = f' [只看本次新增]({url}?diff={current_revid}&oldid={base_revid})' if url else ''
        shown.insert(0, f'与已保存的修订 {base_revid} 比较本次新增；更早的累计变化仍见上方完整差异。{link}')
    return shown


def equipment_page_delta(manifest_path: Path, previous_revid: int | None,
                         limit: int = 5) -> list[str]:
    """Compare gameplay fields with a saved release of the previous PRTS revision."""
    current = manifest_path.with_name('release.json')
    if previous_revid is None or not current.is_file():
        return ['装备页旧版或新版结构化稿未保存；请打开 PRTS 原文差异核对。']
    previous = None
    for candidate in manifest_path.parent.parent.glob('*/manifest.json'):
        if candidate == manifest_path:
            continue
        document = load(candidate)
        if any(ref.get('title') == '装备数据库' and ref.get('revid') == previous_revid
               for ref in document.get('sourceRefs', [])) and candidate.with_name('release.json').is_file():
            previous = candidate.with_name('release.json')
            break
    if previous is None:
        return ['上次修订的装备结构化稿未保存；请打开 PRTS 原文差异核对。']
    fields = ('tier', 'price', 'effect', 'advancedEffect', 'merges')
    before = {row['name']: row for row in load(previous)['entities']['equipment']}
    after = {row['name']: row for row in load(current)['entities']['equipment']}
    changes = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old is None or new is None:
            changes.append(f'{name}：' + ('新增' if old is None else '移除') + '装备条目。')
            continue
        for field in fields:
            if old.get(field) == new.get(field):
                continue
            label = {'tier': '阶级', 'price': '售价', 'effect': '基础效果',
                     'advancedEffect': '进阶效果', 'merges': '合成关系'}[field]
            def short(value):
                return str(value if value is not None else '无').split('“', 1)[0][:130]
            changes.append(f'{name} · {label}：旧「{short(old.get(field))}」→ 新「{short(new.get(field))}」。')
    old_text = previous.parent / 'sources/prts/equipment-database.txt'
    new_text = manifest_path.parent / 'sources/prts/equipment-database.txt'
    notes = []
    if old_text.is_file() and new_text.is_file():
        def page_notes(path: Path) -> dict[str, list[str]]:
            result: dict[str, list[str]] = {}
            owner = '装备'
            for line in path.read_text(encoding='utf-8').splitlines():
                if '阶\t' in line:
                    owner = line.split('\t')[-1].strip()
                note = line.split('\t', 1)[-1].strip() if line.startswith('备注\t') else line.strip()
                if note.startswith('※'):
                    result.setdefault(owner, []).append(note)
            return result

        def excerpt(value: str) -> str:
            return value[:100] + ('…' if len(value) > 100 else '')

        old_notes, new_notes = page_notes(old_text), page_notes(new_text)
        for owner in sorted(old_notes.keys() | new_notes.keys()):
            before, after = old_notes.get(owner, []), new_notes.get(owner, [])
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
                    None, before, after, autojunk=False).get_opcodes():
                if tag == 'equal':
                    continue
                paired = min(i2 - i1, j2 - j1) if tag == 'replace' else 0
                for offset in range(paired):
                    notes.append(f'{owner} · 备注：旧「{excerpt(before[i1 + offset])}」'
                                 f'→ 新「{excerpt(after[j1 + offset])}」。')
                notes.extend(f'{owner} · 移除备注「{excerpt(note)}」'
                             for note in before[i1 + paired:i2])
                notes.extend(f'{owner} · 新增备注「{excerpt(note)}」'
                             for note in after[j1 + paired:j2])
    changes.extend(notes)
    if not changes:
        return ['装备结构化字段未变；请核对原文修订中的说明文字。']
    return changes[:limit] + ([f'另有 {len(changes) - limit} 处，见候选包。']
                              if len(changes) > limit else [])


def update_log_correction(manifest_path: Path, previous_revid: int | None,
                          covenant_names: set[str], limit: int = 5) -> list[str] | None:
    """Show edited lines when the newest dated notice itself has not changed."""
    current = manifest_path.parent / 'sources/prts/update-log.txt'
    if previous_revid is None or not current.is_file():
        return None
    previous = None
    for candidate in manifest_path.parent.parent.glob('*/manifest.json'):
        if candidate == manifest_path:
            continue
        document = load(candidate)
        if any(ref.get('title') == '卫戍协议·规程/更新记录' and ref.get('revid') == previous_revid
               for ref in document.get('sourceRefs', [])):
            path = candidate.parent / 'sources/prts/update-log.txt'
            if path.is_file():
                previous = path
                break
    if previous is None:
        return None
    before_text, after_text = previous.read_text(encoding='utf-8'), current.read_text(encoding='utf-8')
    before_notice = newest_notice(before_text, covenant_names)
    after_notice = newest_notice(after_text, covenant_names)
    if not before_notice or not after_notice or before_notice['title'] != after_notice['title']:
        return None
    before, after = before_text.splitlines(), after_text.splitlines()
    changes = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        old = ' / '.join(line.strip() for line in before[i1:i2] if line.strip()) or '无'
        new = ' / '.join(line.strip() for line in after[j1:j2] if line.strip()) or '无'
        changes.append(f'旧「{old[:160]}」→ 新「{new[:160]}」。')
    return changes[:limit] + ([f'另有 {len(changes) - limit} 处，见原文差异。']
                              if len(changes) > limit else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--update-log", type=Path)
    parser.add_argument("--known-disagreements", type=Path,
                        help="已审阅过的冲突快照；仅收敛摘要，不放行计算")
    parser.add_argument("--previous-revisions", type=Path, help="上次成功抓取的 PRTS 修订号")
    parser.add_argument("--enemy-snapshot", type=Path, help="上次抓取的敌方结构化审阅快照")
    parser.add_argument("--map-snapshot", type=Path, help="上次抓取的地图适用范围审阅快照")
    parser.add_argument("--release", type=Path, help="本次候选包 release.json")
    args = parser.parse_args()
    manifest, review = load(args.manifest), load(args.review)
    if manifest["releaseId"] != review["releaseId"]:
        parser.error("候选包与差异报告的版本不一致")

    counts = manifest["counts"]
    print(f"## PRTS 候选包：`{safe(manifest['releaseId'])}`\n")
    print(f"抓取于 {safe(manifest['createdAt'])}；干员 {counts['operators']}、盟约 {counts['covenants']}、策略 {counts['strategies']}。")
    print("\n计算规则：" + ("数据检查可进入人工审核" if manifest["activatable"] else "暂不启用；待核实 " + "、".join(map(safe, manifest["blockers"]))) + "。")
    changed_pages = None
    if args.previous_revisions:
        previous = {row['title']: row['revid'] for row in load(args.previous_revisions)['pages']}
        def page_title(ref):
            return unquote(ref.get('url', '').split('/w/')[-1]).replace('_', ' ') or ref['title']
        changed_pages = [(ref['title'], previous.get(page_title(ref)), ref['revid'])
                         for ref in manifest.get('sourceRefs', [])
                         if ref.get('revid') is not None and previous.get(page_title(ref)) != ref['revid']]
        print("\n### 本轮 PRTS 页面变化\n")
        if changed_pages:
            source_urls = {ref['title']: ref.get('url') for ref in manifest.get('sourceRefs', [])}
            for title, before, after in changed_pages:
                link = (f" [查看 PRTS 原文差异]({source_urls[title]}?diff={after}&oldid={before})"
                        if before and source_urls.get(title) else "")
                print(f"- {safe(title)}：修订 {safe(before or '首次抓取')} → {safe(after)}。{link}")
                if title == '卫戍协议·规程' and isinstance(before, int):
                    for excerpt in prts_compare_delta(before, after, limit=3, page_label='规程主页'):
                        print(f'  - {safe(excerpt)}')
                if title == '卫戍协议/帮助v2':
                    for excerpt in help_page_delta(args.manifest, before):
                        print(f'  - {safe(excerpt)}')
                if title == '装备数据库':
                    for excerpt in equipment_page_delta(args.manifest, before):
                        print(f'  - {safe(excerpt)}')
        else:
            print("- 已抓取页面修订号均未变化（本次为强制复抓）。")
        if any(title == '敌方资料' for title, _, _ in changed_pages):
            if args.enemy_snapshot and args.release and args.enemy_snapshot.is_file():
                old = load(args.enemy_snapshot)
                enemy_revid = next((value for title, value in previous.items()
                                    if title.endswith('/敌方资料')), None)
                if old.get('sourceRevid') == enemy_revid:
                    delta = enemy_delta(load(args.release), old)
                    a, c, r = len(delta['added']), len(delta['changed']), len(delta['removed'])
                    print(f"- 敌方结构化记录：新增 {a}、变化 {c}、移除 {r}。")
                    for row in delta['added'][:8]:
                        print(f"  - 新增：{safe(row['name'])}。")
                    for row in delta['changed'][:8]:
                        print(f"  - 变化：{safe(row['after']['name'])}；字段 {safe('、'.join(row['fields']))}。")
                    for row in delta['removed'][:8]:
                        print(f"  - 移除：{safe(row['name'])}。")
                    if a + c + r > 24:
                        print(f"  - 另有 {a + c + r - 24} 项；见候选包及审阅快照。")
                    if not (a or c or r):
                        print("  - 解析出的记录未变；仍应核对原文修订，未解析的说明文字可能变化。")
                else:
                    print("- 旧敌方快照与上次修订号不符；请人工核对本次原文。")
            else:
                print("- 尚无敌方结构化快照；请人工核对本次原文。")
        if any(title == '卫戍协议·规程/战场一览' for title, _, _ in changed_pages):
            if args.map_snapshot and args.release and args.map_snapshot.is_file():
                old = load(args.map_snapshot)
                previous_revid = previous.get('卫戍协议·规程/战场一览')
                if old.get('sourceRevid') == previous_revid:
                    delta = map_delta(load(args.release), old)
                    a, c, r = len(delta['added']), len(delta['changed']), len(delta['removed'])
                    print(f"- 战场适用范围：新增 {a}、变化 {c}、移除 {r}。")
                    for row in delta['added'][:10]:
                        print(f"  - 新增 {safe(row['name'])}：{safe('；'.join(row['availability']))}。")
                    for row in delta['changed'][:10]:
                        print(f"  - {safe(row['after']['name'])}：旧「{safe('；'.join(row['before']['availability']))}」→ 新「{safe('；'.join(row['after']['availability']))}」。")
                    for row in delta['removed'][:10]:
                        print(f"  - 移除 {safe(row['name'])}。")
                    if a + c + r > 30:
                        print(f"  - 另有 {a + c + r - 30} 项；见候选包及审阅快照。")
                    if not (a or c or r):
                        print("  - 解析出的适用范围未变；仍应核对原文修订中的其他说明。")
                else:
                    print("- 旧地图快照与上次修订号不符；请人工核对本次原文。")
            else:
                print("- 尚无地图适用范围快照；请人工核对本次原文。")
    changed_titles = {title for title, _, _ in changed_pages} if changed_pages is not None else None
    structured_changed = changed_titles is None or any(
        title in changed_titles for title in ("S.W.E.E.P.盟约报告", "S.W.E.E.P.策略报告", "干员数据库", "PRTS盟约记录"))
    update_log_changed = changed_titles is None or "卫戍协议·规程/更新记录" in changed_titles
    if manifest.get("pendingUpdates"):
        updates = manifest["pendingUpdates"]
        print("\nPRTS 更新公告：" + "、".join(safe(x["title"]) for x in updates) + "。")
        if any(x["status"] == "pending-values" for x in updates):
            print("公告仍含未定数值；等待 PRTS 补齐。")
        if any(x["status"] == "awaiting-source-sync" for x in updates):
            print("公告已给出数值；等待干员、盟约、策略等结构化页面同步并由维护者审核，当前不启用新计算规则。")

    disagreements = manifest.get("sourceDisagreements", {})
    members = disagreements.get("operators", [])
    unlisted = disagreements.get("unlistedMembers", [])
    known = load(args.known_disagreements).get("sourceDisagreements", {}) if args.known_disagreements else None
    if members or unlisted or known and (known.get("operators") or known.get("unlistedMembers")):
        print(f"\n### PRTS 跨页冲突核对：仍有 {len(members)} 名干员、{len(unlisted)} 处未收录成员\n")
        delta = disagreement_delta(disagreements, known) if known is not None else None
        if delta and structured_changed:
            print(f"与已记录的待核冲突相比：{delta['unchangedOperators']} 名干员、"
                  f"{delta['unchangedUnlisted']} 处未收录成员原样未变；"
                  f"新增或变化 {len(delta['changedOperators']) + len(delta['newUnlisted'])} 项；"
                  f"旧冲突消失 {len(delta['resolvedOperators']) + len(delta['resolvedUnlisted'])} 项。")
        elif delta:
            print("本轮干员与盟约来源页未变；跨页冲突的完整清单保存在候选包中。")
        listed_members = (delta["changedOperators"] if delta else members[:5]) if structured_changed else []
        if listed_members:
            for row in listed_members[:12]:
                left = "、".join(map(safe, row["operatorPageOnly"])) or "—"
                right = "、".join(map(safe, row["covenantPageOnly"])) or "—"
                print(f"- {safe(row['name'])}：仅干员页 {left}；仅盟约页 {right}。")
            if len(listed_members) > 12:
                print(f"- 另有 {len(listed_members) - 12} 名见候选包 manifest.json。")
        if not delta and len(members) > 5:
            print(f"- 其余 {len(members) - 5} 名见候选包 manifest.json。")
        listed_unlisted = (delta["newUnlisted"] if delta else [(row["name"], row["covenant"]) for row in unlisted]) if structured_changed else []
        if listed_unlisted:
            print("- 盟约页已有、干员页未收录：" + "、".join(
                f"{safe(name)}（{safe(covenant)}）" for name, covenant in listed_unlisted[:12]))
        if structured_changed and delta and (delta["resolvedOperators"] or delta["resolvedUnlisted"]):
            resolved = delta["resolvedOperators"] + [f"{name}（{covenant}）" for name, covenant in delta["resolvedUnlisted"]]
            print("- 已从冲突列表消失，仍需核对来源：" + "、".join(map(safe, resolved[:12])) + "。")
        if members or unlisted:
            print("已知未变只是省去重复阅读，不代表冲突已核准；两页对齐前不启用新盟约归属计算。")
        else:
            print("页面冲突已消失，但计算规则仍需维护者核对后才发布。")

    if args.update_log:
        names = {row["name"] for row in review["categories"]["covenants"]}
        notice = newest_notice(args.update_log.read_text(encoding="utf-8"), names)
        if notice and update_log_changed:
            old_revision = next((before for title, before, _ in changed_pages or []
                                 if title == '卫戍协议·规程/更新记录'), None)
            correction = update_log_correction(args.manifest, old_revision, names)
            if correction is not None:
                print(f"\n### 更新记录补写：{safe(notice['title'])}\n")
                print('公告日期未变，本轮只需看以下文字改动：')
                for line in correction:
                    print(f'- {safe(line)}')
            else:
                print(f"\n### 更新记录修订涉及的公告：{safe(notice['title'])}\n")
                print('这是公告的原始日期；本轮页面修订可能只是补充说明，不代表上述调整发生在今天。')
                for label in ("新增干员", "轮替干员", "盟约", "策略", "盟约归属", "叠层相关", "经济相关", "装备", "敌人", "模式"):
                    entries = notice["groups"].get(label, [])
                    if entries:
                        limit = 16 if label not in ("模式", "敌人") else 3
                        listed = "、".join(map(safe, entries[:limit]))
                        suffix = f"等 {len(entries)} 项" if len(entries) > limit else ""
                        print(f"- {label}：{listed}{suffix}")
                print("这里只列受影响项；具体旧值、新值和来源截图在本次附件。")

    names = {"operators": "干员", "covenants": "盟约", "strategies": "策略"}
    print("\n### 与已审资料的待审差异（不代表本轮新变化）\n")
    if review.get('baselineReleaseIds'):
        print(("干员、策略和盟约成员对照已核对的 PRTS 资料；"
               + (f"盟约效果已有 {len(review.get('approvedCovenantEffectNames', []))} 项对照 12 月已审版本，其余仍对照旧规则。\n"
                  if review.get('approvedCovenantEffectNames') else "盟约效果仍对照旧规则。\n"))
              if review.get('baselineFieldReleaseIds', {}).get('covenants.memberIds') else
              "干员、策略对照已核对并进入运行目录的 PRTS 资料；盟约对照仍未批准替换的旧规则。\n")
    print("| 分类 | 新增 | 修改 | 移除 | 当前未映射到运行目录 |")
    print("| --- | ---: | ---: | ---: | ---: |")
    changed = []
    for kind, label in names.items():
        rows = review["categories"][kind]
        count = lambda state: sum(row["change"] == state for row in rows)
        missing = sum(row["catalogCoverage"] == "unmapped" for row in rows)
        print(f"| {label} | {count('added')} | {count('modified')} | {count('removed')} | {missing} |")
        changed.extend((label, row) for row in rows if row["change"] in ("added", "modified", "removed"))

    if changed and not structured_changed:
        print("\n本轮干员、盟约和策略来源页修订号未变；上表是此前积累的待审差异，完整条目仍在差异报告中。本轮请优先核对上方列出的页面原文。")
    elif changed:
        rules = [(label, row) for label, row in changed if (row.get("reviewFocus") or {}).get("kind") == "rule"]
        strategy_notes = [(label, row) for label, row in rules if (row.get("reviewFocus") or {}).get("noteOnly")]
        rules = [(label, row) for label, row in rules if not (row.get("reviewFocus") or {}).get("noteOnly")]
        rosters = [(label, row) for label, row in changed if (row.get("reviewFocus") or {}).get("kind") == "members"]
        tables = [(label, row) for label, row in changed if (row.get("reviewFocus") or {}).get("kind") == "table"]
        other = [(label, row) for label, row in changed if not row.get("reviewFocus")]
        print(f"\n审核重点：效果或数值 {len(rules)} 项、疑似 BUG 旧注释 {len(strategy_notes)} 项、成员归属 {len(rosters)} 项、仅页面名单/阶别排版 {len(tables)} 项、其他 {len(other)} 项。")
        if rules:
            print("\n### 计算规则文字变化：看新旧值后决定是否发布\n")
            for label, row in rules:
                focus = row["reviewFocus"]
                print(f"- **{label}「{safe(row['name'])}」**：旧「{safe(focus['ruleBefore'])}」→ 新「{safe(focus['ruleAfter'])}」。")
                if label == '盟约':
                    surface = '正文' if focus.get('reviewSurface') != 'notes' else '细则或说明'
                    print(f'  - {surface}变化。')
                    if focus.get('numbersRemoved') or focus.get('numbersAdded'):
                        print(f'  - 变动数字：旧「{safe("、".join(focus.get("numbersRemoved", [])) or "无")}"，'
                              f'新「{safe("、".join(focus.get("numbersAdded", [])) or "无")}」。'
                              '这里只列数字增删，不推断它们一一对应。')
                added, removed = focus.get("membersAdded", []), focus.get("membersRemoved", [])
                if added or removed:
                    print(f"  - 成员同时变化：新增 {('、'.join(map(safe, added)) or '无')}；移除 {('、'.join(map(safe, removed)) or '无')}。")
        if rosters:
            print("\n### 只变了盟约成员名单\n")
            for label, row in rosters:
                focus = row["reviewFocus"]
                added = "、".join(map(safe, focus["membersAdded"])) or "无"
                removed = "、".join(map(safe, focus["membersRemoved"])) or "无"
                print(f"- {safe(row['name'])}：新增 {added}；移除 {removed}。")
        if strategy_notes:
            print("\n### 疑似 BUG 旧注释删改：确认游戏行为是否变化\n")
            for _, row in strategy_notes:
                print(f"- {safe(row['name'])}：仅旧注释删改；完整原文见差异报告。")
        if tables:
            print("\n### 页面名单或阶别标记变化，规则正文未变\n")
            print("、".join(safe(row["name"]) for _, row in tables) + "。需与干员数据库核对，不当作数值改动。")
        if other:
            print("\n### 其他需要核对的条目\n")
            for label, row in other[:20]:
                fields = "、".join(map(safe, row["changedFields"])) or "—"
                print(f"- {label}「{safe(row['name'])}」：{safe(row['change'])}；变化字段：{fields}。")
            if len(other) > 20:
                print(f"- 还有 {len(other) - 20} 条，见完整差异报告。")
        print("\n上面的规则文字仅为便于速读的截断预览；正式审核以候选包中的 PRTS 原文、修订号和完整差异为准。")
    else:
        print("\n本次与已审基准相比，没有干员、盟约或策略条目变化。")
    print("\n原始页面、候选包、字段来源与完整差异见本次运行的 `prts-candidate-*` 附件。")


if __name__ == "__main__":
    main()
