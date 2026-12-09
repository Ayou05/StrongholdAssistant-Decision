#!/usr/bin/env python3
"""Summarize one exported local match collection for manual-play acceptance."""

import argparse
import gzip
import hashlib
import json
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median


def rows(raw: bytes):
    return [json.loads(line) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]


def timestamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')) if value else None


def guide_content_key(lineup):
    """Match the UI's gameplay-content signature for a saved route snapshot."""
    def member(item):
        return [item.get('name'), bool(item.get('elite')), bool(item.get('key')),
                item.get('transform') or '',
                [[gear.get('name'), bool(gear.get('priority'))] for gear in item.get('equipment') or []]]

    def part(item):
        return [
            [[goal.get('id'), goal.get('level')] for goal in item.get('goals') or []],
            [member(value) for value in item.get('members') or []],
            item.get('equipment') or [],
            [[group.get('need'), [member(value) for value in group.get('members') or []]]
             for group in item.get('groups') or []],
        ]

    value = [part(lineup),
             [[stage.get('fromRound'), stage.get('toRound'), part(stage)]
              for stage in lineup.get('stages') or []],
             lineup.get('upgrades') or [], lineup.get('strategyId')]
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def target_events(events):
    timeline = []
    for event in events:
        if event.get('kind') != 'targetLineup':
            continue
        data = event.get('data') or {}
        lineup = data.get('lineup')
        origin = (lineup or {}).get('origin') or {}
        content = guide_content_key(lineup) if lineup else None
        timeline.append({
            'at': event.get('at'), 'round': data.get('round'),
            'name': lineup.get('name') if lineup else None,
            'source': origin.get('kind') if origin else 'local' if lineup else None,
            'sourceId': origin.get('id') if origin else None,
            'sourceVersion': origin.get('sourceVersion') if origin else None,
            'originalContent': origin.get('contentKey') == content if origin else None,
            'contentDigest': hashlib.sha256(content.encode()).hexdigest()[:12] if content else None,
            'modeId': data.get('modeId'), 'strategyId': data.get('strategyId'),
            'dataFingerprint': data.get('dataFingerprint'),
            'lineup': lineup,
        })
    return timeline


def guide_coverage(round_rows, targets, result):
    """Show observed holdings against the selected stage, without inferring a win."""
    if not round_rows or not targets:
        return []
    last_round = max((row.get('round') or 0 for row in round_rows), default=0)
    timeline = sorted((item for item in targets if timestamp(item.get('at'))),
                      key=lambda item: timestamp(item['at']))
    observations = []
    for row in round_rows:
        end = timestamp(row.get('endAt'))
        if not end or not isinstance(row.get('units'), list):
            continue
        selected = next((item for item in reversed(timeline) if timestamp(item['at']) <= end), None)
        lineup = selected.get('lineup') if selected else None
        if not lineup:
            continue
        number = row.get('round')
        stage = next((item for item in lineup.get('stages') or []
                      if item.get('fromRound', 0) <= number <= item.get('toRound', 0)), None)
        if stage is None:
            # A failed or incomplete run has not necessarily reached its final
            # formation. Only compare it on a cleared final observation.
            if number != last_round or not result or result.get('cleared') is not True \
                    or (result.get('reachedRound') or 0) > number:
                continue
            stage = lineup
            label = '本局末次记录'
        else:
            label = stage.get('name') or f"第 {number} 回合阶段"
        fixed = {item.get('name') for item in stage.get('members') or [] if item.get('name')}
        groups = stage.get('groups') or []
        required = len(fixed) + sum(max(0, group.get('need') or 0) for group in groups)
        if required == 0:
            continue
        units = [item for item in row['units'] if item.get('zone') in ('board', 'bench')]
        held = {item.get('operator') for item in units if item.get('operator')}
        matched = len(fixed & held) + sum(min(group.get('need') or 0,
            len(held & {item.get('name') for item in group.get('members') or []})) for group in groups)
        observations.append({
            'round': number, 'stage': label, 'matched': matched, 'required': required,
            'unresolvedCells': sum(not item.get('operator') for item in units),
            'targetName': selected['name'],
        })
    return observations


def confirmed_third_offers(state, facts):
    """Keep promotion evidence only when roster, money and this exact shelf agree."""
    money = (state.get('money') or {}).get('value')
    if facts.get('rosterFresh') is not True or not isinstance(money, int) or facts.get('money') != money:
        return []
    cards = state.get('shop') or []
    visible = {offer.get('shopSlot'): offer for offer in facts.get('visibleOffers') or []}
    confirmed = []
    for item in facts.get('thirdCopies') or []:
        slot, target, name, price = (item.get(field) for field in ('shopSlot', 'targetId', 'name', 'price'))
        if (not isinstance(slot, int) or not 0 <= slot < len(cards) or not target or not name
                or not isinstance(price, int) or price < 0 or price > money
                or item.get('normalCopies') != 2):
            continue
        card = cards[slot]
        entity = (card.get('card') or {}).get('value') or {}
        offer = visible.get(slot)
        if ((card.get('kind') or {}).get('value') != 'operator'
                or (card.get('bought') or {}).get('value') is not False
                or (card.get('price') or {}).get('value') != price
                or (entity.get('id') or {}).get('value') != target
                or (entity.get('name') or {}).get('value') != name
                or not offer or offer.get('name') != name or offer.get('price') != price):
            continue
        confirmed.append((slot, target, name, price))
    return confirmed


def observed_shop(event):
    """Only fully read, unsold shelves are comparable shop exposures."""
    data = event.get('data') or {}
    state = data.get('state') or {}
    advice = data.get('advice') or {}
    facts = advice.get('facts') or {}
    level = (state.get('level') or {}).get('value')
    round_number = (state.get('round') or {}).get('value')
    cards = state.get('shop') or []
    if level not in (5, 6) or round_number is None or len(cards) != 6 or not facts.get('shelfComplete'):
        return None
    names = []
    known_tiers = []
    for card in cards:
        kind = (card.get('kind') or {}).get('value')
        entity = (card.get('card') or {}).get('value') or {}
        name = (entity.get('name') or {}).get('value')
        bought = (card.get('bought') or {}).get('value')
        if kind not in ('operator', 'equipment') or not name or bought is not False:
            return None
        names.append((kind, name))
        if kind == 'operator':
            known_tiers.append((card.get('tier') or {}).get('value'))
    thirds = tuple(sorted(confirmed_third_offers(state, facts)))
    return round_number, level, tuple(names), tuple(known_tiers), thirds


def five_level_choices(events):
    """Inspectable immediate costs, without treating a later result as causal proof."""
    seen = set()
    choices = []
    for event in events:
        sample = observed_shop(event)
        if sample is None or sample[1] != 5:
            continue
        number, _, names, _, thirds = sample
        data = event['data']
        state = data['state']
        money = (state.get('money') or {}).get('value')
        upgrade = (state.get('upgradeCost') or {}).get('value')
        for slot, target, display, price in thirds:
            key = (number, names, slot, target, money, upgrade)
            if key in seen:
                continue
            seen.add(key)
            choices.append({
                'round': number, 'target': display, 'money': money,
                'thirdPrice': price, 'upgradeCost': upgrade,
                'afterThird': money - price if isinstance(money, int) else None,
                'afterUpgrade': money - upgrade if isinstance(money, int) and isinstance(upgrade, int) else None,
            })
    return choices


def summarize(package: Path):
    with zipfile.ZipFile(package) as archive:
        names = set(archive.namelist())
        meta = json.loads(archive.read('meta.json'))
        rounds = rows(archive.read('rounds.jsonl')) if 'rounds.jsonl' in names else []
        events = rows(gzip.decompress(archive.read('log.jsonl.gz'))) if 'log.jsonl.gz' in names else []
        result = json.loads(archive.read('result.json')) if 'result.json' in names else None

    advice = defaultdict(list)
    displays = {}
    recognition = []
    promotion_frames = 0
    shelves = {}
    third_opportunities = set()
    for event in events:
        data = event.get('data') or {}
        if event.get('kind') == 'shopAdvice' and data.get('round') is not None:
            advice[int(data['round'])].append(event)
            sample = observed_shop(event)
            if sample is not None:
                round_number, level, names, tiers, thirds = sample
                key = (round_number, level, names)
                shelves.setdefault(key, tiers)
                if level == 5:
                    third_opportunities.update((key, slot, operator) for slot, operator, _, _ in thirds)
        elif event.get('kind') == 'decisionDisplay' and isinstance(data.get('revision'), int):
            displays.setdefault(data['revision'], event)
        elif event.get('kind') == 'recognize':
            recognition.append(data)
        elif event.get('kind') == 'promotionCandidateFrame' and data.get('frame'):
            promotion_frames += 1

    round_reports = []
    display_delays = []
    withdrawal_delays = []
    frame_to_display = []
    for item in rounds:
        number = item['round']
        changes = advice[number]
        first = next((event for event in changes if (event.get('data') or {}).get('advice', {}).get('facts') is not None), None)
        start = timestamp(item.get('startAt'))
        seen = timestamp(first.get('at')) if first else None
        latency = round((seen - start).total_seconds(), 1) if start and seen and seen >= start else None
        rendered = []
        for event in changes:
            advice_data = (event.get('data') or {}).get('advice') or {}
            display = displays.get(advice_data.get('stateRevision'))
            published_at, displayed_at = timestamp(event.get('at')), timestamp(display.get('at')) if display else None
            if not (published_at and displayed_at and displayed_at >= published_at):
                continue
            delay = round((displayed_at - published_at).total_seconds() * 1000)
            rendered.append((display, delay))
            (withdrawal_delays if advice_data.get('facts') is None else display_delays).append(delay)
            frame_at = timestamp((event.get('data') or {}).get('lastScannedFrameAt'))
            if frame_at and frame_at <= published_at:
                frame_to_display.append(round((displayed_at - frame_at).total_seconds() * 1000))
        first_display = min((timestamp(event.get('at')) for event, _ in rendered), default=None)
        first_action = min((timestamp(event.get('at')) for event, _ in rendered
                            if (event.get('data') or {}).get('kind') in ('guided', 'model', 'pivot', 'route', 'plan')),
                           default=None)
        def since_start(at):
            return round((at - start).total_seconds(), 1) if start and at and at >= start else None
        round_reports.append({
            'round': number,
            'openingCards': len(item.get('openingShop') or {}),
            'purchases': item.get('purchases') or [],
            'refreshes': item.get('refreshes'),
            'firstAdviceSeconds': latency,
            'firstDisplaySeconds': since_start(first_display),
            'firstActionableDisplaySeconds': since_start(first_action),
            'adviceUpdates': sum((event.get('data') or {}).get('advice', {}).get('facts') is not None for event in changes),
            'withdrawals': sum((event.get('data') or {}).get('advice', {}).get('facts') is None for event in changes),
            'endFrame': bool(item.get('restEnd')),
        })

    durations = sorted(float(item['milliseconds']) for item in recognition if item.get('milliseconds') is not None)
    level_six_tiers = [tier for (_, level, _), tiers in shelves.items() if level == 6 for tier in tiers]
    choices = five_level_choices(events)
    targets = target_events(events)
    coverage = guide_coverage(rounds, targets, result)
    return {
        'mode': (meta.get('match') or {}).get('mode'),
        'theme': (meta.get('context') or {}).get('theme'),
        'rounds': round_reports,
        'decisionEvents': sum(len(changes) for changes in advice.values()),
        'recognitionCount': len(recognition),
        'recognitionErrors': sum(bool(item.get('error')) for item in recognition),
        'recognitionMedianMs': median(durations) if durations else None,
        'recognitionMaxMs': max(durations) if durations else None,
        'displayCount': len(display_delays),
        'displayMedianMs': median(display_delays) if display_delays else None,
        'displayMaxMs': max(display_delays) if display_delays else None,
        'withdrawalDisplayCount': len(withdrawal_delays),
        'withdrawalDisplayMedianMs': median(withdrawal_delays) if withdrawal_delays else None,
        'withdrawalDisplayMaxMs': max(withdrawal_delays) if withdrawal_delays else None,
        'frameToDisplayCount': len(frame_to_display),
        'frameToDisplayMedianMs': median(frame_to_display) if frame_to_display else None,
        'frameToDisplayMaxMs': max(frame_to_display) if frame_to_display else None,
        'promotionCandidateFrames': promotion_frames,
        'fiveLevelChoices': choices,
        'shopEvidence': {
            'levelFiveShelves': sum(level == 5 for _, level, _ in shelves),
            'levelFiveThirdOffers': len(third_opportunities),
            'levelSixShelves': sum(level == 6 for _, level, _ in shelves),
            'levelSixKnownOperatorSlots': sum(tier is not None for tier in level_six_tiers),
            'levelSixTierSixSlots': sum(tier == 6 for tier in level_six_tiers),
        },
        'result': result,
        'targets': targets,
        'guideCoverage': coverage,
    }


def render(summary):
    lines = [
        '# 手操短测回放摘要', '',
        f"模式：{summary['mode'] or '未读到'}；游戏主题：{summary['theme'] or '未读到'}。",
        f"共记录 {len(summary['rounds'])} 回合、{summary['decisionEvents']} 次商店建议变化。",
        f"场上认人 {summary['recognitionCount']} 次，失败 {summary['recognitionErrors']} 次"
        + (f"，耗时中位数 {summary['recognitionMedianMs']:.0f}、最慢 {summary['recognitionMaxMs']:.0f} 毫秒。" if summary['recognitionMedianMs'] is not None else '。'),
    ]
    targets = summary['targets']
    lines.extend(['', '## 本局追过的打法', ''])
    if not targets:
        lines.append('没有目标切换记录；旧版采集包没有这一项，不能据此判断本局没有设目标。')
    else:
        lines.extend(['| 记录时刻 | 回合 | 目标 | 来源与版本 | 原攻略内容 |',
                      '|---|---:|---|---|---|'])
        for entry in targets:
            source = ('森空岛' if entry['source'] == 'skland' else '阵容广场'
                      if entry['source'] == 'plaza' else '自编') if entry['name'] else '—'
            version = entry['sourceVersion'] or '未标版本'
            original = ('与导入时相同' if entry['originalContent'] is True else '已改动'
                        if entry['originalContent'] is False else '—')
            lines.append(f"| {entry['at'] or '—'} | {entry['round'] or '—'} | "
                         f"{entry['name'] or '取消目标'} | {source} · {version} | {original} |")
        distinct = {entry['contentDigest'] for entry in targets if entry['contentDigest']}
        if len(distinct) > 1:
            lines.append('本局曾换打法或修改阵容，结算不能直接归给某一篇原攻略。')
        elif any(entry['originalContent'] is False for entry in targets):
            lines.append('目标阵容与导入时的攻略内容不同，成绩不能归给原帖。')
        else:
            lines.append('选中目标只证明助手追踪过这套打法；还需核对实际操作、难度和结算，才能用于攻略审核。')
    coverage = summary['guideCoverage']
    if coverage:
        lines.extend(['', '### 记录到的阶段成型情况', '',
                      '| 回合 | 目标阶段 | 已持有 / 要求 | 未认出格子 |',
                      '|---:|---|---:|---:|'])
        for item in coverage[-5:]:
            lines.append(f"| {item['round']} | {item['stage']} | {item['matched']}/{item['required']} | "
                         f"{item['unresolvedCells']} |")
        if len(coverage) > 5:
            lines.append(f"其余 {len(coverage) - 5} 次阶段对照保留在原始采集记录中。")
        lines.append('这里仅对照场上和备战区识别到的干员名单；未读到的格子、精锐、装备、站位和实际操作仍需复核。')
    lines.extend(['', '| 回合 | 开店认出 | 买牌 | 刷新 | 宿主首次产出 | 侧栏首次绘制 | 侧栏首条推荐 | 建议更新 / 撤回 | 休整末帧 |',
        '|---:|---:|---:|---:|---:|---:|---:|---:|---|',
    ])
    for item in summary['rounds']:
        first = f"{item['firstAdviceSeconds']:.1f} 秒" if item['firstAdviceSeconds'] is not None else '未记录'
        display = f"{item['firstDisplaySeconds']:.1f} 秒" if item['firstDisplaySeconds'] is not None else '未记录'
        action = f"{item['firstActionableDisplaySeconds']:.1f} 秒" if item['firstActionableDisplaySeconds'] is not None else '未记录'
        refreshes = str(item['refreshes']) if item['refreshes'] is not None else '未读到'
        lines.append(f"| {item['round']} | {item['openingCards']} 张 | {len(item['purchases'])} 张 | {refreshes} | {first} | {display} | {action} | "
                     f"{item['adviceUpdates']} / {item['withdrawals']} | {'有' if item['endFrame'] else '缺'} |")
    lines.extend(['', f"宿主发出建议到侧栏绘制：{summary['displayCount']} 次；"
        + (f"中位数 {summary['displayMedianMs']:.0f}、最慢 {summary['displayMaxMs']:.0f} 毫秒。" if summary['displayCount'] else '未记录。'),
        f"宿主撤回到侧栏绘制新状态：{summary['withdrawalDisplayCount']} 次；"
        + (f"中位数 {summary['withdrawalDisplayMedianMs']:.0f}、最慢 {summary['withdrawalDisplayMaxMs']:.0f} 毫秒。" if summary['withdrawalDisplayCount'] else '未记录。'),
        f"最近一次游戏抓帧到侧栏绘制：{summary['frameToDisplayCount']} 次；"
        + (f"中位数 {summary['frameToDisplayMedianMs']:.0f}、最慢 {summary['frameToDisplayMaxMs']:.0f} 毫秒。" if summary['frameToDisplayCount'] else '未记录。')])
    result = summary['result']
    if result:
        cleared = result.get('cleared')
        lines.extend(['', f"结算：{'通关' if cleared is True else '未通关' if cleared is False else '结果未读到'}；"
                      f"到达第 {result.get('reachedRound') or '—'} 回合。"])
    else:
        lines.extend(['', '结算：未记录。'])
    if not summary['decisionEvents']:
        lines.extend(['', '提示：此包没有商店建议事件；旧版采集包也会如此，不能据此断定当时没有出现建议。'])
    evidence = summary['shopEvidence']
    lines.extend(['', '## 五本与六本的实局观察', '',
        f"五本读全且尚未买牌的不同商店：{evidence['levelFiveShelves']} 组；其中观察到可买的第三张：{evidence['levelFiveThirdOffers']} 次。",
        f"六本读全且尚未买牌的不同商店：{evidence['levelSixShelves']} 组；"
        f"已认出等阶的干员位 {evidence['levelSixKnownOperatorSlots']} 个，其中六阶 {evidence['levelSixTierSixSlots']} 个。",
        f"第三张出现后自动留存的切页候选画面：{summary['promotionCandidateFrames']} 张（待核对，不等于已认出晋升奖励）。",
        '这些是本局可追溯的画面观察次数，不是商店出率或指定核心命中率；'
        '缺失的画面、买后商店和晋升临时三选一不计入；持有同名卡没认全时，第三张机会也可能漏记。'])
    if summary['fiveLevelChoices']:
        lines.extend(['', '### 当时确实可以比较的账', '',
            '| 回合 | 可合成干员 | 当前资金 | 买第三张后 | 直接升六本后 |',
            '|---:|---|---:|---:|---:|'])
        for choice in summary['fiveLevelChoices'][:20]:
            def shown(value):
                return str(value) if value is not None else '未读到'
            lines.append(f"| {choice['round']} | {choice['target']} | {shown(choice['money'])} | "
                         f"{shown(choice['afterThird'])}（花 {choice['thirdPrice']}） | "
                         f"{shown(choice['afterUpgrade'])}（花 {shown(choice['upgradeCost'])}） |")
        if len(summary['fiveLevelChoices']) > 20:
            lines.append(f"其余 {len(summary['fiveLevelChoices']) - 20} 次比较保留在原始采集记录中。")
        lines.extend(['', '这里记录的是当时两种操作的即时余额；没有确认玩家选了哪条路，'
                      '也没有把切页候选图算成拿到有用六阶的结果。'])
    lines.extend(['', '侧栏绘制时间由界面在下一次绘制机会后回报；不是屏幕录像测得的可见帧时间。'
        '最近一次抓帧也不等于游戏画面刚发生变化的时刻；完整时延仍需录像对照。'
        '“宿主首次产出”从本回合开始算，也不是开店画面出现后的完整耗时。'
        '“建议更新 / 撤回”是宿主消息次数；是否正确仍需结合游戏画面核对。'])
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path, help='助手导出的本局采集 ZIP')
    parser.add_argument('--output', type=Path, help='将摘要另存为 Markdown')
    args = parser.parse_args()
    report = render(summarize(args.package))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding='utf-8')
    else:
        print(report, end='')


if __name__ == '__main__':
    main()
