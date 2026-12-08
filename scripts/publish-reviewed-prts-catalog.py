#!/usr/bin/env python3
"""Publish a reviewed display catalog to the dedicated Git branch.

Prepare the packet first with prepare-prts-catalog-release.py. This command
never copies calculation rules. A push requires the SHA-256 of the exact file
the maintainer reviewed. The repository may stay private during testing.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


DEFAULT_BRANCH = 'catalog'
README = '''# 卫戍助手 PRTS 展示图鉴

`operators.json` 是维护者核对后从 [PRTS](https://prts.wiki/) 整理的展示资料；每条记录保留原页面地址和修订号。
其中的 PRTS 文字依照原站[版权与署名、相同方式共享条款](https://prts.wiki/w/PRTS:%E7%89%88%E6%9D%83)提供；字段筛选与格式整理属于本项目的修改。
盟约、策略和战斗计算规则不在此分支发布，也不会随图鉴更新自动启用。
本数据仓库不包含助手代码；助手的 Apache-2.0 许可不替代上面的数据来源条款。
'''


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(['git', *args], cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


def read_catalog(path: Path) -> dict:
    document = json.loads(path.read_text(encoding='utf-8'))
    entries = document.get('operators')
    if document.get('schemaVersion') != 1 or not isinstance(entries, list) or len(entries) < 100:
        raise ValueError(f'{path}：图鉴格式不完整')
    ids = [entry.get('id') for entry in entries]
    if any(not entry_id or not entry.get('name') for entry_id, entry in zip(ids, entries)) or len(ids) != len(set(ids)):
        raise ValueError(f'{path}：干员编号或名称有误')
    digest = hashlib.sha256(json.dumps(entries, ensure_ascii=False, sort_keys=True,
                                      separators=(',', ':')).encode()).hexdigest()
    if digest != document.get('operatorsSha256'):
        raise ValueError(f'{path}：图鉴内容摘要不一致')
    return document


def publish(packet: Path, remote: str, approved_sha256: str | None, push: bool,
            branch: str = DEFAULT_BRANCH, expected_current_sha256: str | None = None) -> str:
    if not branch or any(char not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for char in branch):
        raise ValueError('图鉴分支名只允许字母、数字、横线和下划线')
    source = packet / 'operators.json'
    if not (packet / 'REVIEW.md').is_file() or not (packet / 'changes.json').is_file():
        raise ValueError('请先生成含 REVIEW.md 和 changes.json 的审核包')
    candidate = read_catalog(source)
    changes = json.loads((packet / 'changes.json').read_text(encoding='utf-8'))
    if changes.get('releaseId') != candidate.get('releaseId'):
        raise ValueError('审核单与待发布图鉴不是同一批次')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if changes.get('candidateSha256') != digest:
        raise ValueError('审核后图鉴文件发生变化，请重新生成审核包')
    if not push:
        return f"待发布：{candidate['releaseId']}，{len(candidate['operators'])} 名，文件 SHA-256 {digest}。核对 REVIEW.md 后带 --push --approve-sha256 发布。"
    if approved_sha256 != digest:
        raise ValueError(f'审核摘要不匹配；当前文件 SHA-256 为 {digest}')
    try:
        remote_url = git('remote', 'get-url', remote)
    except subprocess.CalledProcessError:
        remote_url = remote

    with tempfile.TemporaryDirectory(prefix='stronghold-catalog-') as folder:
        checkout = Path(folder)
        git('init', '--initial-branch', branch, cwd=checkout)
        git('remote', 'add', 'origin', remote_url, cwd=checkout)
        existing = git('ls-remote', '--heads', 'origin', branch, cwd=checkout)
        if expected_current_sha256 and not existing:
            raise ValueError('线上图鉴分支不存在，请先核对发布地址')
        if existing:
            git('fetch', '--depth=1', 'origin', branch, cwd=checkout)
            git('checkout', '-B', branch, 'FETCH_HEAD', cwd=checkout)
            previous_path = checkout / 'operators.json'
            if previous_path.is_file():
                if expected_current_sha256 and hashlib.sha256(previous_path.read_bytes()).hexdigest() != expected_current_sha256:
                    raise ValueError('线上图鉴已变化，请重新读取后再发布新增干员')
                previous = read_catalog(previous_path)
                old_revision = max((row.get('sourceRevision') or 0 for row in previous['operators']), default=0)
                new_revision = max((row.get('sourceRevision') or 0 for row in candidate['operators']), default=0)
                if new_revision < old_revision:
                    raise ValueError('待发布图鉴的 PRTS 修订号比线上旧')
                if len(candidate['operators']) * 10 < len(previous['operators']) * 9:
                    raise ValueError('待发布图鉴人数骤减，未覆盖线上版本')
                if source.read_bytes() == previous_path.read_bytes():
                    return f'线上已有同一份图鉴：{candidate["releaseId"]}；无需发布。'
        (checkout / 'operators.json').write_bytes(source.read_bytes())
        (checkout / 'README.md').write_text(README, encoding='utf-8')
        git('add', 'operators.json', 'README.md', cwd=checkout)
        git('-c', 'user.name=Stronghold Catalog', '-c', 'user.email=stronghold-catalog@users.noreply.github.com',
            'commit', '-m', f"PRTS display catalog {candidate['releaseId']}", cwd=checkout)
        git('push', 'origin', f'HEAD:refs/heads/{branch}', cwd=checkout)
        published = git('rev-parse', 'HEAD', cwd=checkout)
    return f'已发布图鉴 {candidate["releaseId"]}（{len(candidate["operators"])} 名），提交 {published}。'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path, help='prepare-prts-catalog-release.py 生成的审核目录')
    parser.add_argument('--remote', default='dev', help='Git 远端名或地址；默认当前仓库的 dev')
    parser.add_argument('--branch', default=DEFAULT_BRANCH, help='图鉴分支；独立数据仓库可用 main')
    parser.add_argument('--approve-sha256', help='审核后填入待发布 operators.json 的 SHA-256')
    parser.add_argument('--push', action='store_true', help='审核通过后推送图鉴分支')
    args = parser.parse_args()
    print(publish(args.packet, args.remote, args.approve_sha256, args.push, args.branch))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
