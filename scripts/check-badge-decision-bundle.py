#!/usr/bin/env python3
"""Fail a Windows build if BadgeNight embeds an older shop decision source."""

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / 'src/ui/src/lib' / name for name in (
    'openShopDecision.ts', 'strategyRefresh.ts', 'shopRuleContext.ts', 'shopCapacity.ts', 'promotionRules.ts')]
BUNDLE = ROOT / 'src/StrongholdAssistant.BadgeNight/DecisionBundle.js'
PREFIX = '// decision-source-sha256: '


def source_digest() -> str:
    digest = hashlib.sha256()
    for path in SOURCES:
        digest.update(path.name.encode('utf-8'))
        digest.update(b'\0')
        digest.update(path.read_bytes().replace(b'\r\n', b'\n'))
        digest.update(b'\0')
    return digest.hexdigest()


def main() -> None:
    first = BUNDLE.read_text(encoding='utf-8').splitlines()[0]
    expected = source_digest()
    if first != PREFIX + expected:
        raise SystemExit('BadgeNight 商店决策脚本已过期；先运行 scripts/build-badge-decision-bundle.sh 再打包。')
    print('BadgeNight shop decision bundle matches sidebar source.')


if __name__ == '__main__':
    main()
