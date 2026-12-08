#!/usr/bin/env python3
"""Build a display-only PRTS operator catalog from an ETL candidate."""

import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--only-if-content-changed', action='store_true')
    args = parser.parse_args()
    release = json.loads(args.release.read_text(encoding='utf-8'))
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    if release['releaseId'] != manifest['releaseId']:
        parser.error('release and manifest IDs differ')
    rows = []
    for item in release['entities']['operators']:
        source = item.get('provenance', {}).get('name', {}).get('source', {})
        rows.append({
            'id': item['id'],
            'gameId': item.get('gameId'),
            'name': item['name'],
            'aliases': item.get('aliases', []),
            'tier': item.get('tierNum'),
            'covenants': item.get('covenantIds', []),
            'trait': item.get('trait', ''),
            'sourceUrl': source.get('url'),
            'sourceRevision': source.get('revid'),
        })
    rows.sort(key=lambda item: (item['tier'] or 0, item['name'], item['id']))
    ids = [item['id'] for item in rows]
    if len(ids) != len(set(ids)):
        parser.error('PRTS operator IDs contain duplicates; review the scrape before publishing')
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    document = {
        'schemaVersion': 1,
        'releaseId': release['releaseId'],
        'fetchedAt': manifest['createdAt'],
        'operatorsSha256': digest,
        'operators': rows,
    }
    if args.only_if_content_changed and args.output.is_file():
        old = json.loads(args.output.read_text(encoding='utf-8'))
        previous = old.get('operators', [])
        if not isinstance(previous, list):
            parser.error('existing PRTS operator catalog has no operator list')
        # Roster rotations may retire old operators. A partial scrape must not
        # look like a rotation when the formal PRTS operator page has not moved.
        missing_ids = {item['id'] for item in previous} - set(ids)
        if missing_ids:
            old_revision = max((item.get('sourceRevision') or 0 for item in previous), default=0)
            new_revision = max((item.get('sourceRevision') or 0 for item in rows), default=0)
            if not old_revision or new_revision <= old_revision:
                parser.error(f'{len(missing_ids)} PRTS operators disappeared without a newer operator-page revision')
        if previous and len(rows) < len(previous) * 0.8:
            parser.error(f'PRTS operator count fell from {len(previous)} to {len(rows)}; review the scrape before publishing')
        if old.get('operatorsSha256') == digest:
            print(f'PRTS reference unchanged: {len(rows)} entries')
            return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"PRTS reference: {len(rows)} entries -> {args.output}")


if __name__ == '__main__':
    main()
