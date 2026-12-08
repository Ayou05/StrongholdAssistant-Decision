#!/usr/bin/env python3
"""Review PRTS changes and their coverage in the bundled Stronghold catalog."""

import argparse
from collections import Counter
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ('operators', 'covenants', 'strategies')
COMPARABLE_FIELDS = {
    'operators': ('name', 'tierNum', 'covenantIds', 'trait'),
    'covenants': ('name', 'activation', 'kind', 'effect', 'memberIds'),
    'strategies': ('name', 'initialHp', 'mode', 'effect', 'cost', 'cooldown'),
}

# These PRTS notes describe suspected cross-player/selection bugs. Their
# removal may still reflect a real fix, so keep them in the review queue, but
# do not mix note-only edits with changes to the strategy's stated effect.
SUSPECTED_BUG_NOTE = re.compile(
    r'\s*※(?:其他玩家在无法查看到选择此策略的玩家场地的情况下，'
    r'(?:若其已激活阿戈尔，则也可受益于此策略的被动效果|可受益于此策略的被动效果)'
    r'|使用后，战斗中被选择干员不存在的情况下，场地上所有干员均可受益于技能效果)'
    r'（疑似BUG）'
)


def load_json(path):
    with path.open(encoding='utf-8') as source:
        return json.load(source)


def identity(kind, item):
    if kind == 'operators':
        return item.get('gameId') or item.get('id')
    return item.get('id')


def changed_fields(kind, current, previous):
    return [
        field for field in COMPARABLE_FIELDS[kind]
        if current.get(field) != previous.get(field)
    ]


def effect_body(kind, item):
    text = item.get('effect') or ''
    # The covenant parser retains the collapsible member table after the rule.
    # Its tier labels change when roster rows change, even if the rule does not.
    if kind == 'covenants' and '盟约所属干员' in text:
        return text.split('盟约所属干员', 1)[0].strip().removesuffix('折叠').strip()
    return text.strip()


def without_suspected_bug_notes(text):
    cleaned = ' '.join(SUSPECTED_BUG_NOTE.sub('', text).split())
    return re.sub(r'\s*※', '※', cleaned)


def focused_excerpts(before, after, limit=260):
    old, new = ' '.join(before.split()), ' '.join(after.split())
    prefix = 0
    while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    while suffix < min(len(old), len(new)) - prefix and old[-suffix - 1] == new[-suffix - 1]:
        suffix += 1

    def window(text):
        start = max(0, prefix - 24)
        end = min(len(text), len(text) - suffix + 24)
        segment = text[start:end]
        if len(segment) > limit:
            segment = segment[:limit].rstrip() + '…'
        return ('…' if start else '') + segment + ('…' if end < len(text) and not segment.endswith('…') else '')

    return window(old), window(new)


def changed_numbers(before, after):
    """List changed numeric tokens; do not infer that unrelated tokens correspond."""
    numbers = lambda text: Counter(re.findall(r'(?<![\d.])\d+(?:\.\d+)?', text))
    old, new = numbers(before), numbers(after)
    return list((old - new).elements())[:12], list((new - old).elements())[:12]


def runtime_text_alignment(source_effect, runtime_clauses):
    """Check display wording against PRTS; this does not validate combat simulation."""
    if not runtime_clauses:
        return 'unavailable'
    derived = False
    for clause in runtime_clauses:
        text = clause.get('text', '')
        if not text:
            return 'mismatch'
        if text in source_effect:
            continue
        radius = re.search(r'半径(\d+(?:\.\d+)?)内', text)
        if (radius and text.replace(radius.group(0), '一定范围内') in source_effect
                and f'判定半径{radius.group(1)}' in source_effect):
            derived = True
            continue
        return 'mismatch'
    return 'documented-detail' if derived else 'exact'


def review_focus(kind, current, previous, operator_names):
    if previous is None:
        return None
    before, after = effect_body(kind, previous), effect_body(kind, current)
    rule_changed = before != after
    old_members = set(previous.get('memberIds') or []) if kind == 'covenants' else set()
    new_members = set(current.get('memberIds') or []) if kind == 'covenants' else set()
    members_added = [operator_names.get(id, id) for id in sorted(new_members - old_members)]
    members_removed = [operator_names.get(id, id) for id in sorted(old_members - new_members)]
    table_only = kind == 'covenants' and current.get('effect') != previous.get('effect') and not rule_changed
    old_preview, new_preview = focused_excerpts(before, after) if rule_changed else (None, None)
    if kind == 'covenants' and (rule_changed or members_added or members_removed or table_only):
        old_main = ' '.join(before.split('※', 1)[0].split())
        new_main = ' '.join(after.split('※', 1)[0].split())
        numeric_before, numeric_after = changed_numbers(before, after)
        return {
            'kind': 'rule' if rule_changed else 'members' if members_added or members_removed else 'table',
            'ruleTextChanged': rule_changed,
            'membersAdded': members_added,
            'membersRemoved': members_removed,
            'tableOnlyEffectChange': table_only,
            'ruleBefore': old_preview,
            'ruleAfter': new_preview,
            'reviewSurface': 'main' if old_main != new_main else 'notes' if rule_changed else None,
            'numbersRemoved': numeric_before,
            'numbersAdded': numeric_after,
        }
    if kind == 'strategies' and rule_changed:
        note_only = (all(current.get(field) == previous.get(field)
                         for field in COMPARABLE_FIELDS['strategies'] if field != 'effect') and
                     without_suspected_bug_notes(before) == without_suspected_bug_notes(after))
        return {'kind': 'rule', 'ruleTextChanged': True,
                'noteOnly': note_only,
                'ruleBefore': old_preview, 'ruleAfter': new_preview}
    return None


def review(current, bundled_dir, previous=None, approved_runtime=None):
    if approved_runtime is not None:
        if (approved_runtime.get('schemaVersion') != 1 or
            set(approved_runtime.get('approvedCategories', [])) != {'operators', 'strategies'} or
            not approved_runtime.get('sourceReleaseId') or
            any(not isinstance(approved_runtime.get('entities', {}).get(kind), list)
                for kind in ('operators', 'strategies'))):
            raise ValueError('已审运行资料基线不完整，只能包含干员和策略')
        approved_fields = approved_runtime.get('approvedFields', {})
        if approved_fields and (approved_fields != {'covenants': ['memberIds']} or
            not isinstance(approved_runtime.get('entities', {}).get('covenants'), list) or
            any(not row.get('id') or not isinstance(row.get('memberIds'), list)
                for row in approved_runtime['entities']['covenants'])):
            raise ValueError('已审盟约成员基线格式不完整')
        effects = approved_runtime.get('approvedCovenantEffects', {})
        if effects and (not effects.get('sourceReleaseId') or
            not isinstance(effects.get('entities'), list) or
            any(not row.get('id') or not isinstance(row.get('effect'), str)
                for row in effects['entities'])):
            raise ValueError('已审盟约效果基线格式不完整')
    approved_members = {row['id']: row['memberIds'] for row in
                        approved_runtime['entities'].get('covenants', [])} if approved_runtime else {}
    approved_effects = {row['id']: row['effect'] for row in
                        approved_runtime.get('approvedCovenantEffects', {}).get('entities', [])} if approved_runtime else {}
    effect_path = bundled_dir / 'covenant_effects.json'
    runtime_effects = load_json(effect_path).get('covenants', {}) if effect_path.exists() else {}
    result = {
        'schemaVersion': 1,
        'releaseId': current['releaseId'],
        'previousReleaseId': previous['releaseId'] if previous else None,
        'baselineReleaseIds': {
            kind: (approved_runtime['sourceReleaseId'] if approved_runtime and kind != 'covenants'
                   else previous['releaseId'] if previous else None)
            for kind in KINDS
        },
        'baselineFieldReleaseIds': {
            **({'covenants.memberIds': approved_runtime['sourceReleaseId']} if approved_members else {}),
            **({'covenants.effectReviewed': approved_runtime['approvedCovenantEffects']['sourceReleaseId']}
               if approved_effects else {}),
        },
        'approvedCovenantEffectNames': [row['name'] for row in
            approved_runtime.get('approvedCovenantEffects', {}).get('entities', [])]
            if approved_runtime else [],
        'categories': {},
    }
    operator_names = {
        item['id']: item['name']
        for release in (previous, current) if release
        for item in release['entities']['operators']
    }
    for kind in KINDS:
        prior = approved_runtime if approved_runtime and kind != 'covenants' else previous
        bundled = load_json(bundled_dir / f'{kind}.json')[kind]
        bundled_names = {item['name'] for item in bundled}
        previous_items = {
            identity(kind, item): item
            for item in prior['entities'][kind]
        } if prior else {}
        current_items = current['entities'][kind]
        rows = []
        for item in current_items:
            stable_id = identity(kind, item)
            before = previous_items.get(stable_id)
            if kind == 'covenants' and before and stable_id in approved_members:
                before = {**before, 'memberIds': approved_members[stable_id]}
            if kind == 'covenants' and before and stable_id in approved_effects:
                before = {**before, 'effect': approved_effects[stable_id]}
            fields = changed_fields(kind, item, before) if before else []
            if (kind == 'covenants' and stable_id in approved_members and 'effect' in fields
                and effect_body(kind, item) == effect_body(kind, before)):
                fields.remove('effect')
            change = ('unknown' if prior is None else 'added' if before is None
                      else 'modified' if fields else 'unchanged')
            rows.append({
                'stableId': stable_id,
                'name': item['name'],
                'change': change,
                'changedFields': fields,
                'catalogCoverage': 'covered' if item['name'] in bundled_names else 'unmapped',
                'provenance': item.get('provenance'),
                'reviewFocus': review_focus(kind, item, before, operator_names) if fields else None,
                **({'runtimeTextAlignment': runtime_text_alignment(
                    item.get('effect', ''), runtime_effects.get(item['name']))}
                   if kind == 'covenants' and 'effect' in fields else {}),
            })
        current_ids = {identity(kind, item) for item in current_items}
        for stable_id, item in previous_items.items():
            if stable_id not in current_ids:
                rows.append({
                    'stableId': stable_id,
                    'name': item['name'],
                    'change': 'removed',
                    'changedFields': [],
                    'catalogCoverage': 'covered' if item['name'] in bundled_names else 'unmapped',
                    'provenance': item.get('provenance'),
                })
        result['categories'][kind] = rows
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path, help='current PRTS release.json')
    parser.add_argument('--previous', type=Path, help='previous PRTS release.json')
    parser.add_argument('--approved-runtime', type=Path,
                        help='已核对的干员、策略资料与盟约成员基线，不覆盖盟约效果规则基线')
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    current = load_json(args.release)
    previous = load_json(args.previous) if args.previous else None
    approved_runtime = load_json(args.approved_runtime) if args.approved_runtime else None
    report = review(current, args.data_dir, previous, approved_runtime)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"PRTS {report['releaseId']} -> {args.output}")
    for kind, rows in report['categories'].items():
        changes = [row for row in rows if row['change'] not in ('unchanged', 'unknown')]
        unmapped = [row for row in rows if row['catalogCoverage'] == 'unmapped']
        change_summary = str(len(changes)) if previous else 'unknown (pass --previous)'
        print(f'{kind}: changes={change_summary} unmapped={len(unmapped)}')


if __name__ == '__main__':
    main()
