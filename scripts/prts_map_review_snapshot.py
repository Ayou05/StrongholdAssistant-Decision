#!/usr/bin/env python3
"""Keep the last captured PRTS battlefield index for a concise review delta."""

import json
import sys
from pathlib import Path

from prts_review_snapshot import capture_matches_revisions


SOURCE_TITLE = '卫戍协议·规程/战场一览'


def map_records(release):
    return {row['id']: {'name': row['name'], 'availability': row['availability']}
            for row in release['entities']['maps']}


def map_delta(current, previous):
    before = previous['maps']
    after = map_records(current)
    return {
        'added': [after[key] for key in sorted(after.keys() - before.keys())],
        'removed': [before[key] for key in sorted(before.keys() - after.keys())],
        'changed': [{'before': before[key], 'after': after[key]}
                    for key in sorted(before.keys() & after.keys()) if before[key] != after[key]],
    }


def snapshot(release, manifest):
    source = next(ref for ref in manifest['sourceRefs'] if ref['title'] == SOURCE_TITLE)
    return {'schemaVersion': 1, 'sourceRevid': source['revid'],
            'maps': map_records(release)}


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5):
        raise SystemExit('用法：prts_map_review_snapshot.py release.json manifest.json output.json [revisions.json]')
    release_path, manifest_path, output_path = map(Path, sys.argv[1:4])
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if len(sys.argv) == 5:
        revisions = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))
        if not capture_matches_revisions(revisions, manifest):
            raise SystemExit('抓取期间 PRTS 页面修订发生变化；不推进地图审阅快照')
    result = snapshot(json.loads(release_path.read_text(encoding='utf-8')), manifest)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                           encoding='utf-8')
