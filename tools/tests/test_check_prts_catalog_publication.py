import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/check-prts-catalog-publication.py'
SPEC = importlib.util.spec_from_file_location('check_prts_catalog_publication', SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def catalog(names, release):
    operators = [{'id': str(i), 'name': name} for i, name in enumerate(names)]
    digest = hashlib.sha256(json.dumps(operators, ensure_ascii=False, sort_keys=True,
                                      separators=(',', ':')).encode()).hexdigest()
    return {'schemaVersion': 1, 'releaseId': release,
            'operatorsSha256': digest, 'operators': operators}


class PublicationCheckTests(unittest.TestCase):
    def test_same_content_different_release_is_caught_up(self):
        with tempfile.TemporaryDirectory() as folder:
            local, public = [Path(folder) / name for name in ('local.json', 'public.json')]
            local.write_text(json.dumps(catalog(['甲', '乙'], 'new')), encoding='utf-8')
            public.write_text(json.dumps(catalog(['甲', '乙'], 'old')), encoding='utf-8')
            pending, message = MODULE.compare(local, public.as_uri())
            self.assertFalse(pending)
            self.assertIn('已同步', message)

    def test_missing_public_operator_stays_pending_without_new_prts_revision(self):
        with tempfile.TemporaryDirectory() as folder:
            local, public = [Path(folder) / name for name in ('local.json', 'public.json')]
            local.write_text(json.dumps(catalog(['甲', '乙'], 'new')), encoding='utf-8')
            public.write_text(json.dumps(catalog(['甲'], 'old')), encoding='utf-8')
            pending, message = MODULE.compare(local, public.as_uri())
            self.assertTrue(pending)
            self.assertIn('待发布', message)
            self.assertIn('new', message)

    def test_bad_public_digest_does_not_claim_caught_up(self):
        with tempfile.TemporaryDirectory() as folder:
            local, public = [Path(folder) / name for name in ('local.json', 'public.json')]
            local.write_text(json.dumps(catalog(['甲'], 'new')), encoding='utf-8')
            damaged = catalog(['甲'], 'old')
            damaged['operatorsSha256'] = '0' * 64
            public.write_text(json.dumps(damaged), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '摘要校验失败'):
                MODULE.compare(local, public.as_uri())


if __name__ == '__main__':
    unittest.main()
