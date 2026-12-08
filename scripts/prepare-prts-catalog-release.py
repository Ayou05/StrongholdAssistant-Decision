#!/usr/bin/env python3
"""Prepare a small, reviewable display catalog packet; never publish it."""

import argparse
import hashlib
import json
from pathlib import Path


DISPLAY_FIELDS = ('name', 'gameId', 'aliases', 'tier', 'covenants', 'trait')
FIELD_NAMES = {
    'name': '名称', 'gameId': '游戏编号', 'aliases': '别名',
    'tier': '阶级', 'covenants': '盟约归属', 'trait': '效果文字',
}


def read_catalog(path: Path) -> dict:
    document = json.loads(path.read_text(encoding='utf-8'))
    operators = document.get('operators')
    if document.get('schemaVersion') != 1 or not isinstance(operators, list) or len(operators) < 100:
        raise ValueError(f'{path}：图鉴格式不完整')
    ids = [entry.get('id') for entry in operators]
    if any(not entry_id or not entry.get('name') for entry_id, entry in zip(ids, operators)) or len(ids) != len(set(ids)):
        raise ValueError(f'{path}：干员编号或名称有误')
    digest = hashlib.sha256(json.dumps(operators, ensure_ascii=False, sort_keys=True,
                                      separators=(',', ':')).encode()).hexdigest()
    if digest != document.get('operatorsSha256'):
        raise ValueError(f'{path}：内容摘要不一致')
    return document


def make_packet(previous: dict, candidate: dict) -> tuple[str, dict]:
    old = {entry['id']: entry for entry in previous['operators']}
    new = {entry['id']: entry for entry in candidate['operators']}
    if len(new) * 10 < len(old) * 9:
        raise ValueError('新图鉴人数骤减，请先核对页面解析')
    added = [new[key] for key in new.keys() - old.keys()]
    removed = [old[key] for key in old.keys() - new.keys()]
    if removed:
        old_revision = max((entry.get('sourceRevision') or 0 for entry in old.values()), default=0)
        new_revision = max((entry.get('sourceRevision') or 0 for entry in new.values()), default=0)
        if not old_revision or new_revision <= old_revision:
            raise ValueError('有干员移除，但干员页修订号未前进，请先核对轮替')
    changes = {}
    for key in old.keys() & new.keys():
        fields = {field: {'before': old[key].get(field), 'after': new[key].get(field)}
                  for field in DISPLAY_FIELDS if old[key].get(field) != new[key].get(field)}
        if fields:
            changes[key] = {'name': new[key]['name'], 'fields': fields,
                            'sourceUrl': new[key].get('sourceUrl'),
                            'sourceRevision': new[key].get('sourceRevision')}
    added.sort(key=lambda entry: entry['name'])
    removed.sort(key=lambda entry: entry['name'])
    changes = dict(sorted(changes.items(), key=lambda row: row[1]['name']))
    details = {'previousReleaseId': previous.get('releaseId'),
               'releaseId': candidate.get('releaseId'),
               'added': added, 'removed': removed, 'modified': changes}
    lines = [
        '# PRTS 图鉴发布核对单', '',
        f"候选：`{candidate.get('releaseId', '未知')}`；此前：`{previous.get('releaseId', '未知')}`。",
        f"干员 {len(old)} → {len(new)}；新增 {len(added)}、移除 {len(removed)}、展示字段变化 {len(changes)}。",
        '',
        '**本次只准备图鉴资料；盟约、策略和战斗计算规则不随此包启用。**',
        '资料来源：[PRTS](https://prts.wiki/)；原站版权及使用条款见 [PRTS:版权](https://prts.wiki/w/PRTS:%E7%89%88%E6%9D%83)。',
        '',
    ]
    for label, entries in (('新增', added), ('移除', removed)):
        lines.append(f'## {label}（{len(entries)}）')
        lines.append('')
        lines.extend(f"- {entry['name']}（{entry['id']}）" for entry in entries)
        if not entries:
            lines.append('- 无')
        lines.append('')
    lines.extend(['## 其余变化', ''])
    for field in DISPLAY_FIELDS:
        names = [entry['name'] for entry in changes.values() if field in entry['fields']]
        if names:
            shown = '、'.join(names[:12]) + (f'，其余 {len(names) - 12} 名见 changes.json' if len(names) > 12 else '')
            lines.append(f"- {FIELD_NAMES[field]} {len(names)} 名：{shown}")
    if not changes:
        lines.append('- 无')
    lines.extend(['', '原值、新值和来源见 `changes.json`；待发布图鉴见 `operators.json`。',
                  '核对新增、移除和效果变化后，再把资料发布到玩家可读取的数据渠道。', ''])
    return '\n'.join(lines), details


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True, help='玩家当前使用的图鉴')
    parser.add_argument('--candidate', type=Path, required=True, help='维护者候选图鉴')
    parser.add_argument('--out', type=Path, required=True, help='输出审核目录')
    args = parser.parse_args()
    current, candidate = read_catalog(args.current), read_catalog(args.candidate)
    summary, details = make_packet(current, candidate)
    candidate_sha256 = hashlib.sha256(args.candidate.read_bytes()).hexdigest()
    details['candidateSha256'] = candidate_sha256
    summary += f'\n待发布文件 SHA-256：`{candidate_sha256}`。\n'
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'operators.json').write_bytes(args.candidate.read_bytes())
    (args.out / 'changes.json').write_text(json.dumps(details, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (args.out / 'REVIEW.md').write_text(summary, encoding='utf-8')
    print(f"已准备图鉴审核单：{args.out / 'REVIEW.md'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
