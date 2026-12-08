#!/usr/bin/env python3
"""Publish verified new PRTS display entries, leaving existing rule changes for review."""

import argparse
import hashlib
import json
import runpy
import tempfile
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parent
PREPARE = runpy.run_path(str(SCRIPTS / 'prepare-prts-catalog-release.py'))
PUBLISH = runpy.run_path(str(SCRIPTS / 'publish-reviewed-prts-catalog.py'))


def additions_only(current: dict, candidate: dict) -> tuple[dict | None, list[str], list[str]]:
    old = {row['id']: row for row in current['operators']}
    new = {row['id']: row for row in candidate['operators']}
    removed = [row for row in current['operators'] if row['id'] not in new]
    newly_removed = [row for row in removed if row.get('reviewStatus') != 'pending-rotation']
    if len(removed) > 10:
        raise ValueError('一次轮替超过 10 名干员，请维护者核对抓取结果')
    if newly_removed and max((row.get('sourceRevision') or 0 for row in new.values()), default=0) <= max(
            (row.get('sourceRevision') or 0 for row in old.values()), default=0):
        raise ValueError('候选图鉴移除了干员，但 PRTS 修订号未前进')
    added = [row for row in candidate['operators'] if row['id'] not in old]
    if len(added) > 10:
        raise ValueError('一次新增超过 10 名干员，请核对抓取结果')
    old_names = {row['name'] for row in old.values()}
    old_game_ids = {row.get('gameId') for row in old.values() if row.get('gameId')}
    new_game_ids = [row.get('gameId') for row in added if row.get('gameId')]
    if len(new_game_ids) != len(set(new_game_ids)):
        raise ValueError('新增干员游戏编号重复，请核对抓取结果')
    if len({row['name'] for row in added}) != len(added):
        raise ValueError('新增干员名称重复，请核对抓取结果')
    old_revision = max((row.get('sourceRevision') or 0 for row in old.values()), default=0)
    for row in added:
        identity = row.get('gameId') or (row['id'].startswith('prts-op-') and
                                         len(row['id']) == 24 and
                                         all(char in '0123456789abcdef' for char in row['id'][8:]))
        if (row['name'] in old_names or not identity or row.get('gameId') in old_game_ids or
                (row.get('tier') is not None and
                 (type(row['tier']) is not int or not 1 <= row['tier'] <= 6)) or
                not isinstance(row.get('covenants'), list) or not row['covenants'] or
                not isinstance(row.get('trait'), str) or
                not row.get('sourceUrl', '').startswith('https://prts.wiki/') or
                not isinstance(row.get('sourceRevision'), int) or
                row['sourceRevision'] < old_revision):
            raise ValueError(f"新增干员 {row['name']} 的身份或 PRTS 来源待核对")
    merged = dict(candidate)
    merged['releaseId'] = str(candidate['releaseId']) + '-display-additions'
    # A rotated-out entry remains searchable until a maintainer confirms its removal.
    # Its old numbers and covenant membership never take candidate rule changes.
    merged['operators'] = [
        ({**row, 'reviewStatus': 'pending-rotation'} if row['id'] not in new else
         {key: value for key, value in row.items() if key != 'reviewStatus'})
        for row in current['operators']
    ] + added
    if merged['operators'] == current['operators']:
        return None, [], [row['name'] for row in removed]
    merged['operatorsSha256'] = hashlib.sha256(json.dumps(
        merged['operators'], ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()
    return merged, [row['name'] for row in added], [row['name'] for row in removed]


def publish_additions(current_path: Path, candidate_path: Path, remote: str,
                      branch: str, push: bool) -> str:
    current = PREPARE['read_catalog'](current_path)
    candidate = PREPARE['read_catalog'](candidate_path)
    merged, names, pending_removals = additions_only(current, candidate)
    if merged is None:
        pending = f"；轮替待审：{'、'.join(pending_removals)}" if pending_removals else ''
        return f'没有待发布的新干员或轮替标记{pending}；现有数值和盟约变化仍由维护者审核。'
    with tempfile.TemporaryDirectory(prefix='stronghold-prts-additions-') as folder:
        packet = Path(folder)
        source = packet / 'operators.json'
        source.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        summary, changes = PREPARE['make_packet'](current, merged)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        changes['candidateSha256'] = digest
        (packet / 'changes.json').write_text(json.dumps(changes, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (packet / 'REVIEW.md').write_text(summary, encoding='utf-8')
        result = PUBLISH['publish'](packet, remote, digest if push else None, push,
                                    branch, hashlib.sha256(current_path.read_bytes()).hexdigest())
    added_text = f"新增图鉴：{'、'.join(names)}。" if names else '本轮无新增干员。'
    pending_text = f"轮替待审：{'、'.join(pending_removals)}。" if pending_removals else ''
    return f'{added_text}{pending_text}{result}原有干员变化和计算规则仍待维护者审核。'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True, help='当前玩家在线图鉴的下载副本')
    parser.add_argument('--candidate', type=Path, required=True, help='本轮 PRTS 候选图鉴')
    parser.add_argument('--remote', required=True, help='独立公开图鉴仓库的 SSH 地址')
    parser.add_argument('--branch', default='main')
    parser.add_argument('--push', action='store_true', help='通过只增校验后发布')
    args = parser.parse_args()
    print(publish_additions(args.current, args.candidate, args.remote, args.branch, args.push))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
