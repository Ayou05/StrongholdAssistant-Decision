"""Run against checked-in images, with Pillow handling JPEG decode only."""
import csv
import os
from pathlib import Path
import struct
import subprocess

from PIL import Image

root = Path(__file__).resolve().parents[2]
project = Path(__file__).resolve().parent
samples = root / 'src/StrongholdAssistant.Tests/TestData/live398'
rows = list(csv.DictReader((samples / 'truth.tsv').open(), delimiter='\t'))
dotnet = os.environ.get('DOTNET', 'dotnet')
with subprocess.Popen([dotnet, str(project / 'bin/Debug/net8.0-windows/HudFrameReplay.dll')],
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=False) as proc:
    missed = []
    for row in rows:
        with Image.open(samples / (row['帧'] + '.jpg')) as image:
            proc.stdin.write(struct.pack('<ii', *image.size))
            proc.stdin.write(image.convert('RGB').tobytes())
            proc.stdin.flush()
        result = proc.stdout.readline().strip()
        assert result in (b'True', b'False')
        actual = result == b'True'
        expected = '战斗' in row['画面']
        if actual != expected:
            assert expected, (row['帧'], 'non-combat match')
            missed.append(row['帧'])
    # B-server 2.8.01: regulation 12 and speedy first shops are both rest
    # frames. The fast combat signature must not suppress their shop scan.
    new_shops = [root / 'docs/testing/evidence' / name for name in (
        'maa-closure-level12-20261203-first-shop.png',
        'maa-closure-speedy-20261203-first-shop.png',
    )]
    for path in new_shops:
        with Image.open(path) as image:
            proc.stdin.write(struct.pack('<ii', *image.size))
            proc.stdin.write(image.convert('RGB').tobytes())
            proc.stdin.flush()
        assert proc.stdout.readline().strip() == b'False', (path.name, 'rest frame classified as combat')
    proc.stdin.write(struct.pack('<i', 0))
    proc.stdin.close()
    assert proc.wait() == 0

assert set(missed) <= {'33', '41'}, missed
print(f'{len(rows)} archived frames; missed combat frames: {missed}; zero false positives')
print(f'{len(new_shops)} B-server 2.8.01 opening shops: zero combat false positives')
