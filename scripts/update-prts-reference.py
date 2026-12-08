#!/usr/bin/env python3
"""One command to refresh the PRTS review and the display-only operator catalog."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from prts_review_snapshot import capture_matches_revisions


ROOT = Path(__file__).resolve().parents[1]
ETL = ROOT / 'tools/data-etl'
CANDIDATES = ETL / 'candidates'
STATE = ROOT / 'data/prts_source_revisions.json'
REFERENCE = ROOT / 'data/prts_operator_reference.json'
ENEMY_SNAPSHOT = ROOT / 'data/prts_enemy_review_snapshot.json'
MAP_SNAPSHOT = ROOT / 'data/prts_map_review_snapshot.json'


class RevisionChanged(RuntimeError):
    """The saved review is useful, but its pages no longer match preflight."""


def run(*args, env=None, stdout=None):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, env=env,
                   stdout=stdout, check=True)


def checkpoint_matches_capture(snapshot, manifest):
    """Never checkpoint a page revision that the browser did not capture."""
    return capture_matches_revisions(snapshot, manifest)


def write_review(release: Path, env: dict) -> None:
    """Rebuild the maintainer report from a saved release, without changing the catalog."""
    manifest = release.with_name('manifest.json')
    report = CANDIDATES / 'catalog-review.json'
    summary = CANDIDATES / 'review-summary.md'
    if not release.is_file() or not manifest.is_file():
        raise RuntimeError(f'已保存的候选包不完整：{release}')
    with tempfile.TemporaryDirectory(dir=CANDIDATES, prefix='.review-refresh-') as temp:
        review_tmp = Path(temp) / 'catalog-review.json'
        summary_tmp = Path(temp) / 'review-summary.md'
        run(ROOT / 'scripts/prts-catalog-review.py', release,
            '--previous', ETL / 'baseline/release.json',
            '--approved-runtime', ETL / 'baseline/approved-runtime.json', '--output', review_tmp)
        with summary_tmp.open('w', encoding='utf-8') as output:
            run(ROOT / 'scripts/prts-review-summary.py', manifest, review_tmp,
                '--update-log', ETL / 'review/text/update-log.txt',
                '--known-disagreements', ETL / 'known-disagreements.json',
                '--previous-revisions', STATE, '--enemy-snapshot', ENEMY_SNAPSHOT,
                '--map-snapshot', MAP_SNAPSHOT,
                '--release', release, env=env, stdout=output)
        if json.loads(review_tmp.read_text(encoding='utf-8')).get('releaseId') != json.loads(
                manifest.read_text(encoding='utf-8')).get('releaseId'):
            raise RuntimeError('重算的差异报告与已保存候选包批次不一致')
        os.replace(review_tmp, report)
        os.replace(summary_tmp, summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--force', action='store_true', help='即使页面修订号未变也重新抓取')
    parser.add_argument('--from-review', action='store_true', help='只使用已保存的审阅稿，不访问浏览器或推进修订检查点')
    args = parser.parse_args()
    snapshot_path = CANDIDATES / 'current-revisions.json'
    changed = args.from_review
    if not args.from_review:
        snapshot_path.unlink(missing_ok=True)
        with tempfile.NamedTemporaryFile(prefix='prts-preflight-', delete=False) as output:
            output_path = Path(output.name)
        try:
            env = os.environ.copy()
            env['GITHUB_OUTPUT'] = str(output_path)
            command = [ROOT / 'scripts/prts-revision-preflight.py', '--state', STATE,
                       '--snapshot', snapshot_path]
            if args.force:
                command.append('--force')
            run(*command, env=env)
            changed = 'changed=true' in output_path.read_text(encoding='utf-8').splitlines()
        finally:
            output_path.unlink(missing_ok=True)
    if not changed:
        if (CANDIDATES / 'catalog-review.json').is_file():
            previous_review = json.loads((CANDIDATES / 'catalog-review.json').read_text(encoding='utf-8'))
            release_id = previous_review.get('releaseId')
            if not release_id or '/' in release_id or '..' in release_id:
                raise RuntimeError('已保存的审核批次编号无效')
            env = os.environ.copy()
            env['PYTHONPATH'] = str(ETL / 'src')
            write_review(CANDIDATES / 'releases' / release_id / 'release.json', env)
        print('PRTS_REVISIONS_UNCHANGED')
        return 0

    env = os.environ.copy()
    env['PYTHONPATH'] = str(ETL / 'src')
    if not args.from_review and snapshot_path.is_file():
        env['PRTS_EXPECTED_REVISIONS'] = str(snapshot_path)
    result = subprocess.run(
        [sys.executable, '-m', 'data_etl', '--from-review' if args.from_review else '--update'],
        cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, check=False)
    print(result.stdout, end='', flush=True)
    if result.returncode:
        raise RuntimeError('抓取或候选包生成失败，见上方具体原因')
    release_ids = [line.split(' ', 2)[1] for line in result.stdout.splitlines()
                   if line.startswith('candidate: ')]
    if len(release_ids) != 1:
        raise RuntimeError('没有取得本次生成的候选包编号')
    release = CANDIDATES / 'releases' / release_ids[0] / 'release.json'
    if not release.is_file():
        raise RuntimeError(f'本次候选包不存在：{release}')
    manifest = release.with_name('manifest.json')
    write_review(release, env)
    # A page changing during capture leaves a useful review draft, but cannot
    # update the player-facing reference or advance the revision checkpoint.
    if not args.from_review:
        if not snapshot_path.is_file():
            raise RuntimeError('缺少预检修订号；审阅稿已保存，图鉴和检查点保持原版，下次重新抓取')
        snapshot = json.loads(snapshot_path.read_text(encoding='utf-8'))
        captured = json.loads(manifest.read_text(encoding='utf-8'))
        if not checkpoint_matches_capture(snapshot, captured):
            raise RevisionChanged('抓取期间页面修订发生变化；审阅稿已保存，图鉴和检查点保持原版，可以重新抓取')
    else:
        snapshot = captured = None

    # Publish the reference only after the complete scrape, review and revision check succeeded.
    run(ROOT / 'scripts/build-prts-operator-reference.py', release, manifest,
        REFERENCE, '--only-if-content-changed')

    if snapshot is not None:
        run(ROOT / 'scripts/prts_review_snapshot.py', release, manifest, ENEMY_SNAPSHOT, snapshot_path)
        run(ROOT / 'scripts/prts_map_review_snapshot.py', release, manifest, MAP_SNAPSHOT, snapshot_path)
        shutil.copyfile(snapshot_path, STATE)
    print(f'审阅摘要：{CANDIDATES / "review-summary.md"}')
    print('图鉴已按 PRTS 正式干员页核对；影响推荐的规则仍须维护者审核发布。')
    return 0


def cli() -> int:
    try:
        return main()
    except RevisionChanged as exc:
        print(f'PRTS 更新未完成：{exc}', file=sys.stderr)
        return 75
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'PRTS 更新未完成：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(cli())
