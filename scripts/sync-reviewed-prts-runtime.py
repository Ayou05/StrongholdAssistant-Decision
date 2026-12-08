#!/usr/bin/env python3
"""Validate upstream operator/strategy tables against PRTS before staging runtime data."""

import argparse
import copy
import json
import re
import subprocess
from pathlib import Path


DISPLAY_ONLY = 'PRTS 图鉴已收录，游戏识别待验证'
ALLOWED_OPERATOR_FIELDS = {'normal', 'elite', 'additionalCovenants',
                           'previousCovenants', 'inShopPool', 'obtain', 'recognitionEnabled'}
ALLOWED_STRATEGY_FIELDS = {'description', 'initialHp'}


def compact(text: str) -> str:
    return re.sub(r'\s+', '', text)


def effect_body(text: str) -> str:
    # PRTS sometimes appends a separate explanatory note to a tier's trait.
    # Keep upstream's concise in-app wording, but verify its main rule verbatim.
    return text.split('\n（※', 1)[0].strip()


def unique_by_name(items: list[dict], label: str) -> dict[str, dict]:
    result = {item['name']: item for item in items}
    if len(result) != len(items):
        raise ValueError(f'{label}中有重名条目')
    return result


def stage(current_ops: dict, upstream_ops: dict, current_strategies: dict,
          upstream_strategies: dict, candidate: dict, update_log: str) -> tuple[dict, dict, dict]:
    if '调整' not in update_log:
        raise ValueError('PRTS 更新记录未包含调整公告')
    for document in (current_strategies, upstream_strategies):
        if not re.fullmatch(r'act3autochess/V\d+(?:_\d+)*', document['season']):
            raise ValueError('策略赛季版本格式需单独审核')
    if {key for key in current_strategies.keys() | upstream_strategies.keys()
        if key != 'strategies' and current_strategies.get(key) != upstream_strategies.get(key)} - {'season'}:
        raise ValueError('策略表头有未审核变化')
    old = unique_by_name(current_ops['operators'], '当前干员表')
    staged_ops = copy.deepcopy(upstream_ops)
    incoming = unique_by_name(staged_ops['operators'], '上游干员表')
    source = unique_by_name(candidate['entities']['operators'], 'PRTS 干员页')
    covenant = {item['id']: item for item in candidate['entities']['covenants']}
    labels = {key: value['name'] for key, value in covenant.items()}
    member_of = {item['id']: set() for item in candidate['entities']['operators']}
    for group in covenant.values():
        for member_id in group['memberIds']:
            if member_id not in member_of:
                raise ValueError(f"{group['name']} 的成员不在 PRTS 干员页")
            member_of[member_id].add(group['id'])
    if not old.keys() <= incoming.keys():
        raise ValueError('上游删除了本地干员，请单独审核轮替')
    new_names = incoming.keys() - old.keys()
    if not new_names <= source.keys():
        raise ValueError('上游新增干员不在 PRTS 候选中')
    for name in new_names | {name for name, item in old.items() if item.get('obtain') == DISPLAY_ONLY}:
        incoming[name]['obtain'] = DISPLAY_ONLY
        incoming[name]['inShopPool'] = False
        # 审过的实战存在性只开放识别候选；每次同步仍不自动放开推荐。
        if old.get(name, {}).get('recognitionEnabled') is True:
            incoming[name]['recognitionEnabled'] = True
        else:
            incoming[name].pop('recognitionEnabled', None)
    for item in source.values():
        if item['name'] not in incoming:
            continue  # PRTS 页面特有角色，等待单独映射。
        target = incoming[item['name']]
        if item['tierNum'] != target['tier']:
            raise ValueError(f"{item['name']} 阶级与 PRTS 不同")
        core_ids = set(item['coreCovenantIds'])
        all_ids = set(item['covenantIds'])
        if not core_ids <= all_ids or not all_ids <= covenant.keys():
            raise ValueError(f"{item['name']} 盟约编号不完整")
        if all_ids != member_of[item['id']]:
            raise ValueError(f"{item['name']} 干员页与盟约页不一致")
        if set(target['coreCovenants']) != {labels[key] for key in core_ids} or set(target['additionalCovenants']) != {labels[key] for key in all_ids - core_ids}:
            raise ValueError(f"{item['name']} 盟约归属与 PRTS 不同")
        parts = item['trait'].split('\n\n')
        if len(parts) not in (1, 2):
            raise ValueError(f"{item['name']} 特质阶级数无法核对")
        for index, variant in enumerate(('normal', 'elite')):
            traits = target[variant]['traits']
            if len(traits) != 1:
                raise ValueError(f"{item['name']} 有多条特质，需单独审核")
            expected = effect_body(parts[index] if len(parts) == 2 else parts[0])
            if compact(traits[0]['traitDescription']) != compact(expected):
                raise ValueError(f"{item['name']} {variant} 特质与 PRTS 不同")
    changed = []
    for name, before in old.items():
        after = incoming[name]
        fields = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
        if fields - ALLOWED_OPERATOR_FIELDS:
            raise ValueError(f'{name} 有额外字段变化：{sorted(fields - ALLOWED_OPERATOR_FIELDS)}')
        if name not in source and fields:
            if fields - {'inShopPool', 'obtain'} or name not in update_log:
                raise ValueError(f'{name} 不在当前 PRTS 干员页，不能直接更新')
        if fields:
            changed.append(name)
    old_strategies = {item['id']: item for item in current_strategies['strategies']}
    next_strategies = {item['id']: item for item in upstream_strategies['strategies']}
    source_strategies = {item['id']: item for item in candidate['entities']['strategies']}
    if old_strategies.keys() != next_strategies.keys():
        raise ValueError('策略编号集合变化，请单独审核')
    strategy_changes = []
    for key, before in old_strategies.items():
        after = next_strategies[key]
        fields = {field for field in before.keys() | after.keys() if before.get(field) != after.get(field)}
        if not fields:
            continue
        if fields - ALLOWED_STRATEGY_FIELDS or key not in source_strategies:
            raise ValueError(f'{key} 策略变化需要单独审核')
        prts = source_strategies[key]
        if after['initialHp'] != prts['initialHp'] or any(
            compact(line) not in compact(prts['effect']) for line in after['description'].split('\n')
        ):
            raise ValueError(f'{key} 策略内容与 PRTS 不同')
        strategy_changes.append(key)
    report = {'releaseId': candidate['releaseId'], 'strategySeason': upstream_strategies['season'],
              'existingOperatorsChanged': sorted(changed),
              'displayOnlyOperatorsAdded': sorted(new_names), 'strategiesChanged': sorted(strategy_changes),
              'calculationScope': 'operator memberships and trait text; four reviewed strategy fields',
              'recognitionEnabledForNewOperators': False,
              'otherRuleGatesRemain': 'economy, probability, waves, combat effects and recognition are not approved here'}
    return staged_ops, copy.deepcopy(upstream_strategies), report


def stage_extra(current_extra: dict, staged_ops: dict) -> dict:
    extra = copy.deepcopy(current_extra)
    operators = extra['operators']
    for item in staged_ops['operators']:
        if item.get('obtain') != DISPLAY_ONLY or item['name'] in operators:
            continue
        operators[item['name']] = {
            'equipSlots': {'normal': 2, 'elite': 2},
            'charId': '', 'skills': [], 'modules': [],
            'defaultSkill': '', 'defaultModule': None,
        }
    return extra


def stage_mock(current_mock: dict, staged_ops: dict, staged_strategies: dict,
               staged_extra: dict, covenant_ids: dict) -> dict:
    mock = copy.deepcopy(current_mock)
    entries = {item['name']: item for item in mock['operators']}
    for item in staged_ops['operators']:
        name = item['name']
        if name not in entries:
            if item.get('obtain') != DISPLAY_ONLY:
                continue  # Existing mock intentionally omits some special pieces.
            fields = staged_extra['operators'][name]
            entry = {'name': name, 'equipSlots': fields['equipSlots'],
                     'charId': fields['charId'], 'skills': [], 'modules': [],
                     'defaultSkill': '', 'defaultModule': None}
            mock['operators'].append(entry)
            entries[name] = entry
        entry = entries[name]
        entry.update({
            'tier': item['tier'], 'obtain': item.get('obtain'), 'diy': item.get('diy', False),
            'recognitionEnabled': item.get('recognitionEnabled', False),
            'core': [covenant_ids[name] for name in item['coreCovenants']],
            'extra': [covenant_ids[name] for name in item['additionalCovenants']],
            'normal': [{'type': trait['traitType'], 'text': trait['traitDescription']}
                       for trait in item['normal']['traits']],
            'elite': [{'type': trait['traitType'], 'text': trait['traitDescription']}
                      for trait in item['elite']['traits']],
        })
    strategies = {item['id']: item for item in staged_strategies['strategies']}
    for item in mock['strategies']:
        source = strategies[item['id']]
        item['description'] = source['description']
    return mock


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current-operators', type=Path, default=Path('data/operators.json'))
    parser.add_argument('--upstream-operators', type=Path)
    parser.add_argument('--current-strategies', type=Path, default=Path('data/strategies.json'))
    parser.add_argument('--current-extra', type=Path, default=Path('data/codex_extra.json'))
    parser.add_argument('--current-mock', type=Path, default=Path('src/ui/src/lib/mock/catalog.json'))
    parser.add_argument('--covenant-ids', type=Path, default=Path('data/covenant_ids.json'))
    parser.add_argument('--upstream-strategies', type=Path)
    parser.add_argument('--upstream-ref', default='origin/main', help='上游本地 Git 提交；运行前先 fetch')
    parser.add_argument('--release', type=Path, help='本次 PRTS 候选目录')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--update-log', type=Path)
    parser.add_argument('--out', type=Path, default=Path('out/prts-runtime-staged'))
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_text(encoding='utf-8'))
    if not args.release and not (args.candidate and args.update_log):
        parser.error('提供 --release，或同时提供 --candidate 和 --update-log')
    if bool(args.upstream_operators) != bool(args.upstream_strategies):
        parser.error('上游干员表和策略表须一起提供')
    candidate_path = args.candidate or args.release / 'release.json'
    update_path = args.update_log or args.release / 'sources/prts/update-log.txt'
    if args.upstream_operators:
        upstream_ops, upstream_strategies = read(args.upstream_operators), read(args.upstream_strategies)
        upstream_revision = 'provided-files'
    else:
        def git(*command: str) -> str:
            return subprocess.check_output(['git', *command], text=True).strip()
        upstream_revision = git('rev-parse', args.upstream_ref)
        upstream_ops = json.loads(git('show', f'{args.upstream_ref}:data/operators.json'))
        upstream_strategies = json.loads(git('show', f'{args.upstream_ref}:data/strategies.json'))
    operators, strategies, report = stage(read(args.current_operators), upstream_ops,
        read(args.current_strategies), upstream_strategies, read(candidate_path),
        update_path.read_text(encoding='utf-8'))
    extra = stage_extra(read(args.current_extra), operators)
    mock = stage_mock(read(args.current_mock), operators, strategies, extra, read(args.covenant_ids))
    report['upstreamRevision'] = upstream_revision
    args.out.mkdir(parents=True, exist_ok=True)
    for name, document in (('operators.json', operators), ('strategies.json', strategies),
                           ('codex_extra.json', extra), ('catalog.json', mock), ('review.json', report)):
        indent = 1 if name == 'catalog.json' else 2
        (args.out / name).write_text(json.dumps(document, ensure_ascii=False, indent=indent) + '\n', encoding='utf-8')
    print(f"已备好 {args.out}：干员变化 {len(report['existingOperatorsChanged'])}、新增展示 {len(report['displayOnlyOperatorsAdded'])}、策略变化 {len(report['strategiesChanged'])}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
