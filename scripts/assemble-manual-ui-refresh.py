#!/usr/bin/env python3
"""Put the current built sidebar into an existing complete Windows portable ZIP."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


PREFIX = 'StrongholdAssistant-candidate/'
UI_PREFIX = PREFIX + 'ui/'


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--ui', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f'输出文件已存在：{args.output}')
    ui_files = sorted(path for path in args.ui.rglob('*') if path.is_file())
    if not any(path.name == 'index.html' for path in ui_files):
        parser.error('侧栏构建缺少 index.html')
    current_ui = {path.relative_to(args.ui).as_posix() for path in ui_files}
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    receipt = {
        'source': source,
        'baseZipSha256': digest(args.base),
        'scope': 'ui refresh; non-ui files and omitted static assets/data files copied from the base ZIP',
    }
    ui_receipt = {
        'uiSource': source,
        'baseZipSha256': receipt['baseZipSha256'],
        'scope': 'UI refresh over the named base ZIP; runtime files unchanged',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.base) as old, ZipFile(args.output, 'w', ZIP_DEFLATED, compresslevel=6, allowZip64=True) as new:
        retained_static = set()
        for info in old.infolist():
            if info.filename.startswith(UI_PREFIX):
                relative = info.filename[len(UI_PREFIX):]
                if not (relative.startswith('assets/data/') and relative not in current_ui):
                    continue
                retained_static.add(relative)
            if info.filename in {
                PREFIX + 'MANUAL-BUILD-RECEIPT.json', PREFIX + 'UI-BUILD-RECEIPT.json', PREFIX + 'UI-REVISION.txt'
            }:
                continue
            with old.open(info) as incoming, new.open(info, 'w') as outgoing:
                shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
        for path in ui_files:
            new.write(path, UI_PREFIX + path.relative_to(args.ui).as_posix())
        new.writestr(PREFIX + 'UI-REVISION.txt', source + '\r\n')
        new.writestr(PREFIX + 'MANUAL-BUILD-RECEIPT.json', json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
        new.writestr(PREFIX + 'UI-BUILD-RECEIPT.json', json.dumps(ui_receipt, ensure_ascii=False, indent=2) + '\n')
    with ZipFile(args.base) as old, ZipFile(args.output) as new:
        if bad := new.testzip():
            raise ValueError(f'候选 ZIP 文件损坏：{bad}')
        names = new.namelist()
        if len(names) != len(set(names)):
            raise ValueError('候选 ZIP 路径重复')
        for info in old.infolist():
            if info.filename.startswith(UI_PREFIX) and info.filename[len(UI_PREFIX):] not in retained_static:
                continue
            if info.filename in {
                PREFIX + 'MANUAL-BUILD-RECEIPT.json', PREFIX + 'UI-BUILD-RECEIPT.json', PREFIX + 'UI-REVISION.txt'
            }:
                continue
            with old.open(info) as left, new.open(info.filename) as right:
                if hashlib.sha256(left.read()).digest() != hashlib.sha256(right.read()).digest():
                    raise ValueError(f'非侧栏文件改变：{info.filename}')
        packaged_ui = {name[len(UI_PREFIX):] for name in names if name.startswith(UI_PREFIX) and not name.endswith('/')}
        if packaged_ui != current_ui | retained_static:
            raise ValueError('包内侧栏文件与当前构建不一致')
        if new.read(PREFIX + 'UI-REVISION.txt').decode().strip() != source:
            raise ValueError('侧栏版本标记与当前源码不一致')
        if json.loads(new.read(PREFIX + 'UI-BUILD-RECEIPT.json')) != ui_receipt:
            raise ValueError('界面收据与当前源码或底包不一致')
    print(json.dumps({'output': str(args.output), 'source': source, 'baseZipSha256': receipt['baseZipSha256'],
        'bundleSha256': digest(args.output), 'bundleBytes': args.output.stat().st_size,
        'entries': len(names), 'uiFiles': len(ui_files)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
