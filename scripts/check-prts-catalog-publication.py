#!/usr/bin/env python3
"""Keep a reviewed display catalog pending until the public client feed catches up."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.request import urlopen


PUBLIC_URL = 'https://raw.githubusercontent.com/Ayou05/stronghold-prts-catalog/main/operators.json'


def catalog_identity(raw: bytes, source: str) -> tuple[str, str]:
    document = json.loads(raw)
    operators = document.get('operators')
    if document.get('schemaVersion') != 1 or not isinstance(operators, list) or not operators:
        raise ValueError(f'{source}：图鉴格式不完整')
    digest = hashlib.sha256(json.dumps(
        operators, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
    ).encode()).hexdigest()
    if document.get('operatorsSha256') != digest:
        raise ValueError(f'{source}：干员摘要校验失败')
    return digest, str(document.get('releaseId') or '未标批次')


def compare(local: Path, public_url: str) -> tuple[bool, str]:
    local_digest, local_release = catalog_identity(local.read_bytes(), str(local))
    with urlopen(public_url, timeout=15) as response:
        public_digest, public_release = catalog_identity(response.read(), public_url)
    if local_digest == public_digest:
        return False, f'公开图鉴已同步：{public_release}，干员摘要 {public_digest[:12]}。'
    return True, (
        f'公开图鉴待发布：本地候选 {local_release}（{local_digest[:12]}），'
        f'玩家在线图鉴 {public_release}（{public_digest[:12]}）。'
        '请核对审核包后发布；计算规则仍需单独审核。'
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local', type=Path, default=Path('data/prts_operator_reference.json'))
    parser.add_argument('--public-url', default=PUBLIC_URL)
    args = parser.parse_args()
    try:
        pending, message = compare(args.local, args.public_url)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        pending, message = True, f'公开图鉴同步状态无法核对：{exc}'
    print(message)
    if path := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(path, 'a', encoding='utf-8') as summary:
            summary.write(f'\n### 玩家在线图鉴\n\n{message}\n')
    return 1 if pending else 0


if __name__ == '__main__':
    raise SystemExit(main())
