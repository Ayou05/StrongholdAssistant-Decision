#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
input="$repo_root/src/ui/src/lib/openShopDecision.ts"
output="$repo_root/src/StrongholdAssistant.BadgeNight/DecisionBundle.js"
if [[ ! -f "$input" ]]; then echo "Missing decision source: $input" >&2; exit 2; fi
npm exec --yes --package=esbuild@0.28.2 -- esbuild "$input" --bundle --format=iife --global-name=StrongholdDecision --target=es2020 --outfile="$output"
python3 - "$input" "$output" <<'PY'
import hashlib
import sys
from pathlib import Path

source, bundle = map(Path, sys.argv[1:])
digest = hashlib.sha256()
for name in ('openShopDecision.ts', 'strategyRefresh.ts', 'shopRuleContext.ts', 'shopCapacity.ts', 'promotionRules.ts'):
    path = source.with_name(name)
    digest.update(name.encode('utf-8'))
    digest.update(b'\0')
    digest.update(path.read_bytes().replace(b'\r\n', b'\n'))
    digest.update(b'\0')
bundle.write_text(f'// decision-source-sha256: {digest.hexdigest()}\n' + bundle.read_text(encoding='utf-8'), encoding='utf-8')
PY
python3 "$repo_root/scripts/check-badge-decision-bundle.py"
