#!/usr/bin/env python3
"""Compare the installed calculation roster with a PRTS candidate before rule activation."""

import argparse
import json
from collections import Counter
from pathlib import Path


def compare(runtime: dict, candidate: dict) -> dict:
    operators = candidate['entities']['operators']
    covenants = candidate['entities']['covenants']
    by_name = {entry['name']: entry for entry in operators}
    if len(by_name) != len(operators):
        raise ValueError('PRTS 候选含重名干员，不能按名称核对运行目录')
    installed = runtime['operators']
    if len({entry['name'] for entry in installed}) != len(installed):
        raise ValueError('运行目录含重名干员，不能按名称核对')
    labels = {entry['id']: entry['name'] for entry in covenants}
    ids = {entry['id'] for entry in operators}
    for covenant in covenants:
        if not set(covenant['memberIds']) <= ids:
            raise ValueError(f"{covenant['name']} 的成员未出现在干员页")
    member_of = {entry['id']: set() for entry in operators}
    for covenant in covenants:
        for member_id in covenant['memberIds']:
            member_of[member_id].add(covenant['id'])
    changes = []
    for old in installed:
        new = by_name.get(old['name'])
        if new is None:
            continue
        core_ids = set(new['coreCovenantIds'])
        actual_ids = set(new['covenantIds'])
        if not core_ids <= actual_ids or actual_ids != member_of[new['id']]:
            raise ValueError(f"{new['name']} 的干员页与盟约页归属不一致")
        if not actual_ids <= labels.keys():
            raise ValueError(f"{new['name']} 的盟约编号未在盟约页找到")
        old_core = set(old['coreCovenants'])
        old_extra = set(old['additionalCovenants'])
        new_core = {labels[key] for key in core_ids}
        new_extra = {labels[key] for key in actual_ids - core_ids}
        if old_core == new_core and old_extra == new_extra:
            continue
        changes.append({
            'name': new['name'], 'gameId': new.get('gameId'),
            'coreRemoved': sorted(old_core - new_core),
            'coreAdded': sorted(new_core - old_core),
            'extraRemoved': sorted(old_extra - new_extra),
            'extraAdded': sorted(new_extra - old_extra),
        })
    old_names = {entry['name'] for entry in installed}
    source = operators[0]['provenance']['name']['source']
    covenant_source = covenants[0]['provenance']['name']['source']
    return {
        'releaseId': candidate['releaseId'],
        'source': {'operatorRevision': source['revid'], 'operatorUrl': source['url'],
                   'covenantRevision': covenant_source['revid'], 'covenantUrl': covenant_source['url']},
        'matched': len(old_names & by_name.keys()),
        'changed': sorted(changes, key=lambda item: item['name']),
        'candidateOnly': sorted(set(by_name) - old_names),
        'runtimeOnly': sorted(old_names - set(by_name)),
        'calculationRulesEnabled': False,
    }


def markdown(result: dict) -> str:
    changes = result['changed']
    lines = [
        '# PRTS 成员归属审核单', '',
        f"候选：`{result['releaseId']}`；同名匹配 {result['matched']} 名；归属差异 {len(changes)} 名。",
        '',
        '**此单只供维护者核对，未启用新版计算规则。** 运行目录没有游戏编号，当前以唯一名称匹配；成员变化还需结合效果和阵容计算审核。',
        '',
        f"干员页：[PRTS 修订 {result['source']['operatorRevision']}]({result['source']['operatorUrl']})；"
        f"盟约页：[PRTS 修订 {result['source']['covenantRevision']}]({result['source']['covenantUrl']})。",
        '', '## 需要审核的归属', '',
    ]
    for entry in changes:
        parts = []
        for field, label in (('coreRemoved', '核心移除'), ('coreAdded', '核心新增'),
                             ('extraRemoved', '额外移除'), ('extraAdded', '额外新增')):
            if entry[field]:
                parts.append(f"{label} {'、'.join(entry[field])}")
        lines.append(f"- {entry['name']}：{'；'.join(parts)}")
    lines.extend(['', '## 未匹配条目', '',
                  f"- PRTS 有、本地无：{len(result['candidateOnly'])} 名。{'、'.join(result['candidateOnly'])}",
                  f"- 本地有、PRTS 候选无：{len(result['runtimeOnly'])} 名。完整名单见 JSON。",
                  '', '审核后再更新计算目录及相关效果；新干员仍可先进入独立图鉴。', ''])
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=Path('data/operators.json'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = compare(json.loads(args.runtime.read_text(encoding='utf-8')),
                     json.loads(args.candidate.read_text(encoding='utf-8')))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'membership.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (args.out / 'REVIEW.md').write_text(markdown(result), encoding='utf-8')
    print(f"已生成 {args.out / 'REVIEW.md'}；{len(result['changed'])} 名待审")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
