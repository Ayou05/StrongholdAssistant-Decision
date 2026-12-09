#!/usr/bin/env python3
"""Combine checked manual and BadgeNight ZIPs into one portable test folder.

The two programs remain separate. This assembler only nests the BadgeNight
bundle and adds a root launcher, so their own data and runtime files cannot
overwrite each other. A Windows game check is still required.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile


MANUAL_REQUIRED = ('StrongholdAssistant.exe', 'ui/index.html', 'HOST-REVISION.txt')
BADGE_REQUIRED = ('BadgeNight.exe', 'Run-Patched-BadgeNight.cmd', 'Collect-BadgeNight-Report.cmd',
                  'maa-patched/MaaCore.dll', 'BUILD-RECEIPT.json')
LAUNCHER = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'if "%~1"=="" (\r\n'
    '  call "Run-Patched-BadgeNight.cmd" --runs 1 --attempts 1\r\n'
    ') else (\r\n'
    '  call "Run-Patched-BadgeNight.cmd" %*\r\n'
    ')\r\n'
)
SMART_TEST_LAUNCHER = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'call "Run-Patched-BadgeNight.cmd" --runs 1 --attempts 1 --external-shop\r\n'
)
REPORT_COLLECTOR = (
    '@echo off\r\n'
    'cd /d "%~dp0BadgeNight"\r\n'
    'call "Collect-BadgeNight-Report.cmd"\r\n'
)
README = (
    'Windows x64 便携测试合集\r\n'
    '完整解压到新文件夹。手操辅助：运行 StrongholdAssistant.exe。\r\n'
    '自动刷角标短测只用于极速模拟：先在游戏里放弃已有存档并回到卫戍活动首页。\r\n'
    '双击 Run-BadgeNight.cmd 测原有自动路线；双击 Run-Smart-BadgeNight-Test.cmd 测新的买牌与刷新判断。两个入口默认都只跑一局。\r\n'
    '以上两个启动文件都在最外层；Run-Patched-BadgeNight.cmd 位于 BadgeNight 子文件夹。\r\n'
    '自动模式和手操侧栏是独立程序；不要同时控制游戏。\r\n'
    '测试结束后双击 Collect-BadgeNight-Report.cmd，桌面会生成最新一局报告 ZIP；请连同游戏结算截图一起发送。\r\n'
    '原始报告在 %LOCALAPPDATA%\\StrongholdAssistant\\BadgeNight\\nightly-runs\\。\r\n'
    '这是待 Windows 游戏实测的候选包。\r\n'
)


def sha256(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def checked_names(archive: ZipFile) -> set[str]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError('Source ZIP contains duplicate paths')
    for name in names:
        parts = name.removesuffix('/').split('/')
        if name.startswith('/') or '\\' in name or any(part in ('', '.', '..') for part in parts):
            raise ValueError(f'Unsafe ZIP path: {name}')
    return set(names)


def assemble(manual: Path, badge: Path, output: Path) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    with ZipFile(manual) as m, ZipFile(badge) as b:
        manual_names, badge_names = checked_names(m), checked_names(b)
        roots = {name.split('/', 1)[0] for name in manual_names if name.endswith('/StrongholdAssistant.exe')}
        if len(roots) != 1:
            raise ValueError('Manual ZIP must have one portable root')
        root = roots.pop()
        if any(not name.startswith(root + '/') for name in manual_names):
            raise ValueError('Manual ZIP has files outside its portable root')
        if any(root + '/' + name not in manual_names for name in MANUAL_REQUIRED):
            raise ValueError('Manual ZIP lacks the launcher, UI or source revision')
        if any(name not in badge_names for name in BADGE_REQUIRED):
            raise ValueError('BadgeNight ZIP lacks the launcher, patched MAA or receipt')
        if any(name.startswith(root + '/BadgeNight/') for name in manual_names):
            raise ValueError('Manual ZIP already contains a BadgeNight folder')
        receipt = {
            'manualZip': manual.name, 'manualSha256': sha256(manual),
            'manualSource': m.read(root + '/HOST-REVISION.txt').decode().strip(),
            'badgeZip': badge.name, 'badgeSha256': sha256(badge),
            'badgeBuildReceipt': json.loads(b.read('BUILD-RECEIPT.json')),
            'scope': 'package composition only; executable and data bytes unchanged',
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, 'x', compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as result:
            for item in m.infolist():
                if item.is_dir():
                    result.writestr(item, b'')
                else:
                    with m.open(item) as incoming, result.open(item, 'w') as outgoing:
                        shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            for item in b.infolist():
                destination = f'{root}/BadgeNight/{item.filename}'
                if item.is_dir():
                    result.writestr(destination, b'')
                else:
                    with b.open(item) as incoming, result.open(destination, 'w', force_zip64=True) as outgoing:
                        shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            result.writestr(f'{root}/Run-BadgeNight.cmd', LAUNCHER)
            result.writestr(f'{root}/Run-Smart-BadgeNight-Test.cmd', SMART_TEST_LAUNCHER)
            result.writestr(f'{root}/Collect-BadgeNight-Report.cmd', REPORT_COLLECTOR)
            result.writestr(f'{root}/COMBINED-READ-ME.txt', README)
            result.writestr(f'{root}/COMBINED-BUILD-RECEIPT.json',
                            json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    with ZipFile(output) as result, ZipFile(manual) as m, ZipFile(badge) as b:
        if bad := result.testzip():
            raise ValueError(f'Combined ZIP CRC failed: {bad}')
        names = checked_names(result)
        expected = {f'{root}/BadgeNight/{name}' for name in badge_names} | manual_names | {
            f'{root}/Run-BadgeNight.cmd', f'{root}/Run-Smart-BadgeNight-Test.cmd',
            f'{root}/Collect-BadgeNight-Report.cmd',
            f'{root}/COMBINED-READ-ME.txt',
            f'{root}/COMBINED-BUILD-RECEIPT.json',
        }
        if names != expected:
            raise ValueError('Combined ZIP has missing or extra paths')
        for name in MANUAL_REQUIRED:
            if result.read(f'{root}/{name}') != m.read(f'{root}/{name}'):
                raise ValueError(f'Manual file changed: {name}')
        for name in BADGE_REQUIRED:
            if result.read(f'{root}/BadgeNight/{name}') != b.read(name):
                raise ValueError(f'BadgeNight file changed: {name}')
    digest = sha256(output)
    output.with_suffix(output.suffix + '.sha256').write_text(f'{digest}  {output.name}\n', encoding='ascii')
    return {'output': str(output), 'bytes': output.stat().st_size,
            'entries': len(names), 'sha256': digest,
            'manualSha256': receipt['manualSha256'], 'badgeSha256': receipt['badgeSha256']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manual', type=Path)
    parser.add_argument('badge', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(assemble(args.manual, args.badge, args.output), ensure_ascii=False, indent=2))
