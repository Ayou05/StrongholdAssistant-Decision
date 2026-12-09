#!/usr/bin/env python3
"""Turn one exported local collection into a cautious, readable match replay."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import gzip
import json
from pathlib import Path
from typing import Callable, Iterator
from zipfile import ZipFile


@contextmanager
def source(path: Path) -> Iterator[tuple[Callable[[str], bool], Callable[[str], bytes]]]:
    if path.is_dir():
        yield (lambda name: (path / name).exists(), lambda name: (path / name).read_bytes())
    else:
        with ZipFile(path) as archive:
            names = set(archive.namelist())
            yield (lambda name: name in names, archive.read)


def rows(raw: bytes) -> list[dict]:
    return [json.loads(line) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]


def when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None


def summarize(path: Path) -> dict:
    with source(path) as (has, read):
        meta = json.loads(read('meta.json')) if has('meta.json') else {}
        rounds = rows(read('rounds.jsonl')) if has('rounds.jsonl') else []
        result = json.loads(read('result.json')) if has('result.json') else None
        events = rows(gzip.decompress(read('log.jsonl.gz'))) if has('log.jsonl.gz') else []

    by_revision: dict[int, tuple[int | None, datetime | None]] = {}
    displays: list[dict] = []
    for event in events:
        data = event.get('data') or {}
        if event.get('kind') == 'shopAdvice':
            advice = data.get('advice') or {}
            revision = advice.get('stateRevision')
            if isinstance(revision, int):
                facts = advice.get('facts') or {}
                round_number = data.get('round') or facts.get('round')
                by_revision[revision] = (round_number if isinstance(round_number, int) else None,
                                         when(data.get('lastScannedFrameAt')))
        elif event.get('kind') == 'decisionDisplay':
            revision = data.get('revision')
            round_number, frame_at = by_revision.get(revision, (None, None))
            displayed_at = when(event.get('at'))
            delay = None
            if frame_at and displayed_at:
                elapsed = int((displayed_at - frame_at).total_seconds() * 1000)
                if 0 <= elapsed <= 60_000:
                    delay = elapsed
            displays.append({
                'round': round_number, 'at': event.get('at'), 'title': data.get('title'),
                'kind': data.get('kind'), 'revision': revision, 'frameToDisplayMs': delay,
            })

    return {
        'match': (meta.get('match') or {}), 'result': result,
        'rounds': sorted(rounds, key=lambda item: item.get('round') or 0),
        'displayedDecisions': displays,
        'evidence': {
            'hasRoundRows': bool(rounds), 'hasDisplayEvents': bool(displays),
            'hasResult': result is not None,
            'observedPurchaseCount': sum(len(row.get('purchases') or []) for row in rounds),
        },
    }


def readable(report: dict) -> str:
    match = report['match']
    result = report['result']
    outcome = ('通关' if result.get('cleared') is True else '失败' if result.get('cleared') is False
               else '结果未确认') if result else '未保存结算'
    title = f"# 本局决策回放 · {match.get('mode') or '模式未读到'}"
    lines = [title, '', f"结算：{outcome}；到达回合：{result.get('reachedRound') if result else '未确认'}。", '']
    decisions = report['displayedDecisions']
    for round_row in report['rounds']:
        number = round_row.get('round')
        start = (round_row.get('start') or {}).get('money')
        end = (round_row.get('end') or {}).get('money')
        money = f'资金 {start if start is not None else "?"} → {end if end is not None else "?"}'
        changes = []
        purchases = round_row.get('purchases') or []
        if purchases:
            changes.append('画面观察到买入：' + '、'.join(purchases))
        if round_row.get('refreshes'):
            changes.append(f"画面观察到刷新 {round_row['refreshes']} 次")
        if round_row.get('upgraded') is True:
            changes.append('画面观察到升本')
        if round_row.get('hpChange') is not None:
            changes.append(f"下回合开头血量变化 {round_row['hpChange']:+d}")
        lines.extend([f"## 第 {number} 回合", '', money + ('；' + '；'.join(changes) if changes else '') + '。', ''])
        seen = [item for item in decisions if item['round'] == number]
        if seen:
            lines.append('侧栏确实显示过：')
            for item in seen:
                at = when(item['at'])
                clock = at.strftime('%H:%M:%S') if at else '时间未知'
                delay = f"；画面至显示 {item['frameToDisplayMs']} ms" if item['frameToDisplayMs'] is not None else ''
                lines.append(f"- {clock} {item['title'] or '标题未保存'}{delay}")
            lines.append('')
        else:
            lines.extend(['本回合没有可核对的“已显示建议”记录。', ''])
    saved_rounds = {row.get('round') for row in report['rounds']}
    unmatched = [item for item in decisions if item['round'] is not None
                 and item['round'] not in saved_rounds]
    if unmatched:
        lines.extend(['## 只有建议、没有回合账的记录', ''])
        lines.extend(f"- 第 {item['round']} 回合：{item['title'] or '标题未保存'}" for item in unmatched)
        lines.append('')
    unknown = [item for item in decisions if item['round'] is None]
    if unknown:
        lines.extend(['## 未能对上回合的界面建议', ''])
        lines.extend(f"- {item['title'] or '标题未保存'}" for item in unknown)
        lines.append('')
    lines.extend(['观察到的买牌与刷新可能漏记；建议显示过，也不代表玩家照做。'
                  '本摘要不推断未记录动作、漏怪原因或路线收益。', ''])
    return '\n'.join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', type=Path, help='采集 ZIP 或解压后的目录')
    parser.add_argument('--output', type=Path, help='保存 Markdown；默认输出到终端')
    parser.add_argument('--json-output', type=Path, help='另存结构化摘要')
    args = parser.parse_args()
    report = summarize(args.collection)
    text = readable(report)
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    else:
        print(text)
    if args.json_output:
        args.json_output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
