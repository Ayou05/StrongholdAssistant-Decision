#!/usr/bin/env python3
"""Cheap PRTS revision check before installing a browser in scheduled CI."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

PAGES = Path(__file__).resolve().parents[1] / 'tools/data-etl/prts-pages.json'


def current_pages(titles):
    query = urlencode({
        'action': 'query', 'format': 'json', 'prop': 'info|revisions',
        'rvprop': 'ids', 'titles': '|'.join(titles),
    })
    with urlopen('https://prts.wiki/api.php?' + query, timeout=15) as response:
        pages = json.load(response)['query']['pages'].values()
    found = {page['title']: {
        'title': page['title'], 'revid': page['revisions'][0]['revid'],
        'touched': page['touched'],
    } for page in pages if 'missing' not in page and page.get('revisions')}
    if set(found) != set(titles):
        raise ValueError('PRTS 页面缺失，需完整抓取复核')
    return {'schemaVersion': 1, 'pages': [found[title] for title in titles]}


def revisions_changed(previous, current):
    """A cache purge may change `touched` without changing page content."""
    def revisions(snapshot):
        return {page['title']: page['revid'] for page in snapshot['pages']}
    return revisions(previous) != revisions(current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    previous = json.loads(args.state.read_text(encoding='utf-8'))
    try:
        targets = json.loads(PAGES.read_text(encoding='utf-8'))
        current = current_pages([unquote(urlsplit(page['url']).path.removeprefix('/w/'))
                                 for page in targets])
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.snapshot.write_text(json.dumps(current, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        changed = args.force or revisions_changed(previous, current)
        print('PRTS 页面有变化，完整抓取。' if changed else 'PRTS 页面未变，跳过浏览器抓取。')
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        # 预检失败不能让更新静默停止；完整抓取会给出具体错误与证据。
        changed = True
        print(f'PRTS 预检失败，改为完整抓取：{exc}')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            output.write(f'changed={str(changed).lower()}\n')


if __name__ == '__main__':
    main()
