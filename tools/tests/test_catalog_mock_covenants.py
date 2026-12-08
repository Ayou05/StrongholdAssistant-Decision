import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class MockCovenantParityTests(unittest.TestCase):
    def test_development_preview_uses_reviewed_runtime_effect_text(self):
        runtime = json.loads((ROOT / 'data/covenant_effects.json').read_text(encoding='utf-8'))['covenants']
        mock = json.loads((ROOT / 'src/ui/src/lib/mock/catalog.json').read_text(encoding='utf-8'))['covenants']
        self.assertEqual(set(runtime), {row['name'] for row in mock})
        for row in mock:
            with self.subTest(covenant=row['name']):
                self.assertEqual(runtime[row['name']], row['effects'])


if __name__ == '__main__':
    unittest.main()
