#!/usr/bin/env python3
"""Overlay cross-built Host/Core DLLs onto a checked Windows portable package.

The existing launcher, native libraries, badge tool, UI, and reviewed data stay
in place. Only the two managed assemblies and two non-calculation PRTS snapshot
files can change. This creates a Windows playtest candidate, not a runtime test.
"""

import argparse
import hashlib
from pathlib import Path
import zipfile


HOST_FILES = ('ASPAssistant.Core.dll', 'StrongholdAssistant.dll')
SNAPSHOT_FILES = ('prts_enemy_review_snapshot.json', 'prts_source_revisions.json')


def package(source: Path, published: Path, data: Path, output: Path, revision: str,
            readme: Path | None = None) -> None:
    if output.exists():
        raise FileExistsError(output)
    with zipfile.ZipFile(source) as original:
        entries = original.namelist()
        root = next((name.split('/', 1)[0] for name in entries
                     if name.endswith('/StrongholdAssistant.exe')), None)
        if root is None:
            raise ValueError('Source ZIP has no Windows launcher')
        replacements = {f'{root}/{name}': published / name for name in HOST_FILES}
        replacements.update({f'{root}/data/{name}': data / name for name in SNAPSHOT_FILES})
        if any(not path.is_file() for path in replacements.values()):
            raise ValueError('Cross-built assemblies or PRTS snapshots are missing')
        if not replacements.keys() <= set(entries):
            raise ValueError('Source ZIP is missing a required entry')
        marker = f'{root}/HOST-REVISION.txt'
        readme_name = f'{root}/CANDIDATE-READ-ME.txt'
        if readme and (not readme.is_file() or readme_name not in entries):
            raise ValueError('Candidate readme is missing')
        with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED,
                             compresslevel=1, allowZip64=True) as result:
            for item in original.infolist():
                if item.filename == marker or (readme and item.filename == readme_name):
                    continue
                path = replacements.get(item.filename)
                if path is not None:
                    result.write(path, item.filename)
                else:
                    result.writestr(item, original.read(item))
            result.writestr(marker, revision + '\r\n')
            if readme:
                result.write(readme, readme_name)
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(output) as result:
        if result.testzip() is not None or len(result.namelist()) != len(set(result.namelist())):
            raise ValueError('Output ZIP failed integrity or duplicate-name check')
        for item in original.infolist():
            if item.filename not in replacements and item.filename != marker \
                    and not (readme and item.filename == readme_name):
                if item.CRC != result.getinfo(item.filename).CRC:
                    raise ValueError(f'Unexpected change: {item.filename}')
        for name, path in replacements.items():
            if result.read(name) != path.read_bytes():
                raise ValueError(f'Replacement differs from source: {name}')
        if result.read(marker).decode().strip() != revision:
            raise ValueError('Host revision marker differs')
        if readme and result.read(readme_name) != readme.read_bytes():
            raise ValueError('Candidate readme differs from source')
    with output.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    output.with_suffix(output.suffix + '.sha256').write_text(
        f'{digest}  {output.name}\n', encoding='ascii')
    print(f'{output} ({output.stat().st_size} bytes; SHA-256 {digest})')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('published', type=Path)
    parser.add_argument('data', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--readme', type=Path, help='replace the candidate instructions')
    args = parser.parse_args()
    package(args.source, args.published, args.data, args.output, args.revision, args.readme)
