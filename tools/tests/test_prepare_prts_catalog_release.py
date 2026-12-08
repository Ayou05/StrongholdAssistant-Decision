import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('prepare_prts_catalog_release',
    ROOT / 'scripts/prepare-prts-catalog-release.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class PrtsPublicationPacketTests(unittest.TestCase):
    def current(self):
        return module.read_catalog(ROOT / 'data/prts_operator_reference.json')

    def test_real_catalog_generates_small_readable_review(self):
        candidate = self.current()
        previous = json.loads(json.dumps(candidate))
        previous['releaseId'] = 'previous'
        newcomer = previous['operators'].pop()
        previous['operatorsSha256'] = hashlib.sha256(json.dumps(previous['operators'],
            ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            older = Path(directory) / 'older.json'
            older.write_text(json.dumps(previous, ensure_ascii=False), encoding='utf-8')
            validated = module.read_catalog(older)
            summary, details = module.make_packet(validated, candidate)
        self.assertIn('干员 143 → 144；新增 1', summary)
        self.assertIn(newcomer['name'], summary)
        self.assertEqual([newcomer['id']], [item['id'] for item in details['added']])
        self.assertNotIn('"trait":', summary)

    def test_corrupt_content_and_roster_loss_are_rejected(self):
        current = self.current()
        with tempfile.TemporaryDirectory() as directory:
            bad = Path(directory) / 'bad.json'
            damaged = json.loads(json.dumps(current))
            damaged['operators'][0]['name'] += '改'
            bad.write_text(json.dumps(damaged, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '摘要不一致'):
                module.read_catalog(bad)
        shortened = json.loads(json.dumps(current))
        shortened['operators'] = shortened['operators'][:100]
        with self.assertRaisesRegex(ValueError, '人数骤减'):
            module.make_packet(current, shortened)
        one_missing = json.loads(json.dumps(current))
        one_missing['operators'].pop()
        with self.assertRaisesRegex(ValueError, '修订号未前进'):
            module.make_packet(current, one_missing)


if __name__ == '__main__':
    unittest.main()
