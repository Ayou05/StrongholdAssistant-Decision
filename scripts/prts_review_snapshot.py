#!/usr/bin/env python3
"""Keep the last captured enemy records for a small, review-only PRTS delta."""

import json
import sys
from pathlib import Path
from urllib.parse import unquote


def enemy_records(release):
    return {row['id']: {key: value for key, value in row.items()
                        if key not in ('provenance', 'source')}
            for row in release['entities']['enemies']}


def enemy_delta(current, previous):
    before = previous['enemies']
    after = enemy_records(current)
    return {
        'added': [after[key] for key in sorted(after.keys() - before.keys())],
        'removed': [before[key] for key in sorted(before.keys() - after.keys())],
        'changed': [{'before': before[key], 'after': after[key],
                     'fields': sorted(field for field in before[key].keys() | after[key].keys()
                                      if before[key].get(field) != after[key].get(field))}
                    for key in sorted(before.keys() & after.keys()) if before[key] != after[key]],
    }


def snapshot(release, manifest):
    source = next(ref for ref in manifest['sourceRefs'] if ref['title'] == '敌方资料')
    return {'schemaVersion': 1, 'sourceRevid': source['revid'],
            'enemies': enemy_records(release)}


def capture_matches_revisions(revisions, manifest):
    expected = {page['title']: page['revid'] for page in revisions['pages']}
    captured = {unquote(ref['url'].split('/w/')[-1]).replace('_', ' '): ref['revid']
                for ref in manifest['sourceRefs'] if ref.get('revid') is not None}
    return expected == captured


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--verify':
        revisions = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
        manifest = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
        if not capture_matches_revisions(revisions, manifest):
            raise SystemExit('抓取期间 PRTS 页面修订发生变化；不发布图鉴或推进修订检查点')
        print('PRTS 抓取修订号与预检一致。')
        raise SystemExit(0)
    if len(sys.argv) not in (4, 5):
        raise SystemExit('用法：prts_review_snapshot.py release.json manifest.json output.json [revisions.json] | --verify revisions.json manifest.json')
    release_path, manifest_path, output_path = map(Path, sys.argv[1:4])
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if len(sys.argv) == 5:
        revisions = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))
        if not capture_matches_revisions(revisions, manifest):
            raise SystemExit('抓取期间 PRTS 页面修订发生变化；不推进审阅快照和修订检查点')
    result = snapshot(json.loads(release_path.read_text(encoding='utf-8')), manifest)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                           encoding='utf-8')
