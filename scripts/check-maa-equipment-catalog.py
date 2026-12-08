#!/usr/bin/env python3
"""Keep MAA's observation names equal to the reviewed bundled equipment list."""

import argparse
import json
from pathlib import Path


def check(source: Path, maa_config: Path) -> int:
    expected = [row['name'] for row in json.loads(source.read_text(encoding='utf-8'))['equipment']]
    actual = json.loads(maa_config.read_text(encoding='utf-8'))['equipment_names']
    if len(expected) != len(set(expected)) or len(actual) != len(set(actual)) or set(expected) != set(actual):
        missing, extra = sorted(set(expected) - set(actual)), sorted(set(actual) - set(expected))
        raise ValueError(f'MAA 装备名与随包目录不同；缺少 {missing}，多出 {extra}')
    print(f'MAA 商店观测可核对 {len(actual)} 件随包装备')
    return len(actual)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('maa_config', type=Path)
    args = parser.parse_args()
    check(args.source, args.maa_config)


if __name__ == '__main__':
    main()
