#!/usr/bin/env python3
"""Assemble the opt-in Windows badge test bundle from reviewed public builds."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


OFFICIAL_SHA256 = 'a368dea09acca7c4ea2ad85cab0ba7c196c0b15b4bf2f5e023cf1552e42df6b3'
EQUIPMENT_CATALOG = Path(__file__).resolve().parents[1] / 'data/equipment.json'
RESOURCE_PATHS = {
    'StrongholdProtocol.json': 'resource/tasks/StrongholdProtocol/StrongholdProtocol.json',
    'purchase.json': 'resource/stronghold_protocol/regulation/purchase.json',
    'tier_badges.json': 'resource/stronghold_protocol/regulation/tier_badges.json',
}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def receipt(path: Path) -> dict[str, str]:
    lines = [line.split('=', 1) for line in path.read_text(encoding='utf-8').splitlines() if '=' in line]
    return dict(lines)


def checked_equipment_names(catalog_path: Path, artifact: Path) -> int:
    """Keep the MAA reader's shop names aligned with the reviewed assistant catalog."""
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    purchase = json.loads((artifact / 'purchase.json').read_text(encoding='utf-8'))
    expected = {row['name'] for row in catalog['equipment']}
    actual = set(purchase['equipment_names'])
    if not expected or expected != actual:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ValueError(f'MAA 商店装备目录与助手图鉴不一致；缺少 {missing[:5]}，多出 {extra[:5]}')
    return len(expected)


def assemble(official: Path, artifact: Path, managed: Path, output: Path,
             maa_source: str, assistant_source: str) -> dict:
    if digest(official) != OFFICIAL_SHA256:
        raise ValueError('MAA v6.23.2 官方 ZIP 摘要不符')
    source = receipt(artifact / 'SOURCE-AND-SHA256.txt')
    core = artifact / 'MaaCore.dll'
    if source.get('source') != maa_source or source.get('MaaCore.dll.sha256') != digest(core):
        raise ValueError('公开 MAA 构建物与源码提交或 DLL 摘要不符')
    if not (artifact / 'LICENSE-MAA-AGPL-3.0.txt').is_file():
        raise ValueError('公开 MAA 构建物缺少许可文件')
    equipment_count = checked_equipment_names(EQUIPMENT_CATALOG, artifact)
    if output.exists():
        raise FileExistsError(f'输出文件已存在：{output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='badge-bundle-', dir=output.parent) as folder:
        bundle = Path(folder) / 'bundle'
        maa = bundle / 'maa-patched'
        maa.mkdir(parents=True)
        with zipfile.ZipFile(official) as archive:
            for entry in archive.infolist():
                name = Path(entry.filename)
                if name.is_absolute() or '..' in name.parts:
                    raise ValueError('MAA 官方 ZIP 含无效路径')
            archive.extractall(maa)
        if not (maa / 'MaaCore.dll').is_file():
            raise ValueError('MAA 官方 ZIP 缺少 MaaCore.dll')
        shutil.copy2(core, maa / 'MaaCore.dll')
        shutil.copy2(artifact / 'LICENSE-MAA-AGPL-3.0.txt', maa / 'LICENSE')
        for name, target in RESOURCE_PATHS.items():
            if not (maa / target).is_file():
                raise ValueError(f'MAA 官方 ZIP 缺少 {target}')
            shutil.copy2(artifact / name, maa / target)
        (maa / 'STRONGHOLD-EXTERNAL-SHOP-V1').write_text('External shop request v1; opt-in only.\n')
        for name in ('BadgeNight.exe', '带补丁测试包说明.md',
                     'LICENSE', 'LICENSE.upstream', 'NOTICE', 'ASSETS.md'):
            shutil.copy2(managed / name, bundle / name)
        for name in ('data', 'recognizer'):
            shutil.copytree(managed / name, bundle / name,
                            ignore=(lambda directory, names: [n for n in names if n != 'win-x64']
                                    if Path(directory).name == 'runtimes' else []))
        (bundle / 'Run-Patched-BadgeNight.cmd').write_text(
            '@echo off\r\ncd /d "%~dp0"\r\nBadgeNight.exe --maa-dir "%~dp0maa-patched" %*\r\n',
            encoding='ascii')
        shutil.copy2(Path(__file__).resolve().parent / 'overnight/Collect-BadgeNight-Report.cmd',
                     bundle / 'Collect-BadgeNight-Report.cmd')
        manifest = {
            'purpose': 'Windows x64 opt-in badge test bundle; game execution unverified',
            'assistantSource': assistant_source,
            'maaSource': maa_source,
            'officialMaa': 'v6.23.2',
            'officialMaaZipSha256': OFFICIAL_SHA256,
            'patchedCoreSha256': digest(maa / 'MaaCore.dll'),
            'badgeNightSha256': digest(bundle / 'BadgeNight.exe'),
            'openingRecognizerSha256': digest(bundle / 'recognizer/OpeningRecognizer.exe'),
            'equipmentNames': equipment_count,
        }
        (bundle / 'BUILD-RECEIPT.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                             allowZip64=True) as archive:
            for path in sorted(bundle.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(bundle).as_posix())
        with zipfile.ZipFile(output) as archive:
            if bad := archive.testzip():
                raise ValueError(f'候选 ZIP 文件损坏：{bad}')
        manifest['bundleSha256'] = digest(output)
        manifest['bundleBytes'] = output.stat().st_size
        return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--official', type=Path, required=True)
    parser.add_argument('--artifact', type=Path, required=True)
    parser.add_argument('--managed', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--maa-source', required=True)
    parser.add_argument('--assistant-source', required=True)
    args = parser.parse_args()
    current_source = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).resolve().parents[1], text=True).strip()
    if args.assistant_source != current_source:
        parser.error(f'助手源码提交不匹配；当前为 {current_source}')
    print(json.dumps(assemble(args.official, args.artifact, args.managed, args.output,
                              args.maa_source, args.assistant_source), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
