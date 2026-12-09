"""The embedded shop decision must change when any imported rule changes."""

import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/check-badge-decision-bundle.py'
spec = importlib.util.spec_from_file_location('check_badge_decision_bundle', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BundleSourceTests(unittest.TestCase):
    def test_imported_rule_change_invalidates_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            names = ('openShopDecision.ts', 'strategyRefresh.ts', 'shopRuleContext.ts', 'shopCapacity.ts', 'promotionRules.ts')
            originals = module.SOURCES, module.BUNDLE
            try:
                module.SOURCES = [root / name for name in names]
                for path in module.SOURCES:
                    path.write_text('// stable\n', encoding='utf-8')
                module.BUNDLE = root / 'DecisionBundle.js'
                module.BUNDLE.write_text(module.PREFIX + module.source_digest() + '\n', encoding='utf-8')
                module.main()
                module.SOURCES[0].write_bytes(b'// stable\r\n')
                module.main()
                module.SOURCES[-1].write_text('// changed capacity rule\n', encoding='utf-8')
                with self.assertRaisesRegex(SystemExit, '已过期'):
                    module.main()
            finally:
                module.SOURCES, module.BUNDLE = originals


if __name__ == '__main__':
    unittest.main()
