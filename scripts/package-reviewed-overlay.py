#!/usr/bin/env python3
"""Make a small, checked update from one Windows portable ZIP to another."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


MANAGED = {
    'ASPAssistant.Core.dll', 'StrongholdAssistant.dll', 'ASSETS.md', 'NOTICE',
    'HOST-REVISION.txt', 'UI-REVISION.txt', 'DATA-REVISION.txt',
    'UI-BUILD-RECEIPT.json', 'MANUAL-BUILD-RECEIPT.json', 'CANDIDATE-READ-ME.txt',
}


def package(base: Path, candidate: Path, output: Path, revision: str,
            ui_only: bool = False) -> tuple[int, str]:
    if output.exists():
        raise FileExistsError(output)
    with zipfile.ZipFile(base) as old, zipfile.ZipFile(candidate) as new:
        roots = {name.split('/', 1)[0] for name in new.namelist() if name.endswith('/StrongholdAssistant.exe')}
        if len(roots) != 1:
            raise ValueError('候选包缺少唯一的 Windows 启动文件')
        root = roots.pop() + '/'
        if root + 'StrongholdAssistant.exe' not in old.namelist():
            raise ValueError('旧包与候选包根目录不同')
        before = {item.filename: item for item in old.infolist()}
        after = {item.filename: item for item in new.infolist()}
        changed = [name for name, item in after.items() if name not in before
                   or (item.CRC, item.file_size) != (before[name].CRC, before[name].file_size)]
        receipt_names = (root + 'UI-BUILD-RECEIPT.json', root + 'MANUAL-BUILD-RECEIPT.json')
        if ui_only:
            # A prior build receipt may describe the base package. It is not
            # part of this UI-only update, but every runtime file must match.
            runtime_changes = [name for name in changed if not name.startswith(root + 'ui/')
                               and name not in (root + 'UI-REVISION.txt',
                                                *receipt_names)]
            runtime_removals = [name for name in before if name not in after
                                and not name.startswith(root + 'ui/')]
            if runtime_changes or runtime_removals:
                raise ValueError(f'纯界面更新发现运行文件变化：{(runtime_changes + runtime_removals)[:5]}')
        # The candidate may itself have been layered on another ZIP. Rebase
        # each receipt to the published ZIP the player will actually install.
        rebase_receipts = [name for name in receipt_names if name in changed]
        changed = [name for name in changed if name not in rebase_receipts]
        allowed = lambda name: name.startswith(root + 'ui/') or name.startswith(root + 'data/') and name.endswith('.json') \
            or name.removeprefix(root) in MANAGED
        unsupported = [name for name in changed if not allowed(name)]
        if unsupported:
            raise ValueError(f'候选包更改了更新包未覆盖的启动或运行文件：{unsupported[:5]}')
        if root + 'ui/index.html' not in changed:
            raise ValueError('更新包缺少界面入口变化')
        if ui_only:
            if any(not (name.startswith(root + 'ui/') or name == root + 'UI-REVISION.txt')
                   and name != root + 'UI-BUILD-RECEIPT.json'
                   for name in changed):
                raise ValueError('纯界面更新不能改动宿主或数据')
        elif root + 'StrongholdAssistant.dll' not in changed:
            raise ValueError('宿主更新包缺少主程序变化')
        readme = (
            f'仅适用于 {base.name}。\r\n'
            '先完整解压旧包，再将本更新包解压到同一位置，覆盖同名文件。\r\n'
            '当前是 Windows 实机待验收版本。重新解压旧包即可回退。\r\n'
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        with base.open('rb') as stream:
            base_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        receipts = {}
        for name in rebase_receipts:
            receipt = json.loads(new.read(name))
            receipt['baseZipSha256'] = base_digest
            receipt['scope'] = ('UI update over the named published ZIP; runtime files unchanged'
                                if ui_only else 'Cumulative update over the named published ZIP')
            receipts[name] = receipt
        with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as result:
            for name in changed:
                result.writestr(name, new.read(name))
            for name, receipt in receipts.items():
                result.writestr(name, json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
            result.writestr(root + 'REVIEW-REVISION.txt', revision + '\r\n')
            result.writestr(root + 'REVIEW-READ-ME.txt', readme)
        with zipfile.ZipFile(output) as result:
            if result.testzip() is not None or len(result.namelist()) != len(set(result.namelist())):
                raise ValueError('更新包完整性检查失败')
            if any(result.read(name) != new.read(name) for name in changed):
                raise ValueError('更新包内容与候选完整包不同')
            if any(json.loads(result.read(name)) != receipt for name, receipt in receipts.items()):
                raise ValueError('更新包底包收据不一致')
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(output.suffix + '.sha256').write_text(f'{digest}  {output.name}\n', encoding='ascii')
    return len(changed) + len(rebase_receipts), digest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--ui-only', action='store_true', help='只覆盖界面与 UI 版本标记')
    args = parser.parse_args()
    count, digest = package(args.base, args.candidate, args.output, args.revision, args.ui_only)
    print(f'{args.output} ({args.output.stat().st_size} bytes; {count} changed files; SHA-256 {digest})')
