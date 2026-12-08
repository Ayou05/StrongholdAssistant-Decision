"""A no-change PRTS check must still refresh the maintainer report format."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/update-prts-reference.py'
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location('update_prts_reference', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CachedReviewTests(unittest.TestCase):
    def test_changed_revision_is_pinned_for_browser_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidates = root / 'tools/data-etl/candidates'
            packet = candidates / 'releases/test-release'
            packet.mkdir(parents=True)
            (packet / 'release.json').write_text('{"releaseId":"test-release"}')
            (packet / 'manifest.json').write_text('{"releaseId":"test-release"}')
            data = root / 'data'
            data.mkdir()
            revision = data / 'prts_source_revisions.json'
            revision.write_text('{"pages":[]}')
            captured_env = []

            def fake_run(*args, env=None, stdout=None):
                if str(args[0]).endswith('prts-revision-preflight.py'):
                    (candidates / 'current-revisions.json').write_text('{"pages":[]}')
                    Path(env['GITHUB_OUTPUT']).write_text('changed=true\n')

            def fake_capture(command, **kwargs):
                captured_env.append(kwargs['env'])
                return SimpleNamespace(returncode=0, stdout='candidate: test-release activatable=False\n')

            with patch.object(module, 'ROOT', root), patch.object(module, 'ETL', root / 'tools/data-etl'), \
                    patch.object(module, 'CANDIDATES', candidates), patch.object(module, 'STATE', revision), \
                    patch.object(module, 'REFERENCE', data / 'prts_operator_reference.json'), \
                    patch.object(module, 'ENEMY_SNAPSHOT', data / 'enemy.json'), \
                    patch.object(module, 'MAP_SNAPSHOT', data / 'map.json'), \
                    patch.object(module, 'run', side_effect=fake_run), \
                    patch.object(module.subprocess, 'run', side_effect=fake_capture), \
                    patch.object(module, 'write_review'), \
                    patch.object(module, 'checkpoint_matches_capture', return_value=True), \
                    patch.object(sys, 'argv', ['update-prts-reference.py']):
                self.assertEqual(0, module.main())
            self.assertEqual(str(candidates / 'current-revisions.json'),
                             captured_env[0]['PRTS_EXPECTED_REVISIONS'])

    def test_unchanged_revisions_rebuild_saved_review_without_republishing_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidates = root / 'tools/data-etl/candidates'
            packet = candidates / 'releases/test-release'
            packet.mkdir(parents=True)
            (packet / 'release.json').write_text('{"releaseId":"test-release"}')
            (packet / 'manifest.json').write_text('{"releaseId":"test-release"}')
            (candidates / 'catalog-review.json').write_text('{"releaseId":"test-release","old":true}')
            (candidates / 'review-summary.md').write_text('old summary')
            data = root / 'data'
            data.mkdir()
            reference = data / 'prts_operator_reference.json'
            revision = data / 'prts_source_revisions.json'
            reference.write_text('unchanged catalog')
            revision.write_text('unchanged revisions')
            calls = []

            def fake_run(*args, env=None, stdout=None):
                calls.append(str(args[0]))
                if str(args[0]).endswith('prts-catalog-review.py'):
                    Path(args[-1]).write_text(json.dumps({'releaseId': 'test-release',
                        'categories': {'covenants': [{'name': '甲', 'reviewFocus': {
                            'reviewSurface': 'notes'}}]}}))
                elif str(args[0]).endswith('prts-review-summary.py'):
                    stdout.write('fresh review summary')

            with patch.object(module, 'ROOT', root), patch.object(module, 'ETL', root / 'tools/data-etl'), \
                    patch.object(module, 'CANDIDATES', candidates), patch.object(module, 'STATE', revision), \
                    patch.object(module, 'REFERENCE', reference), patch.object(module, 'run', side_effect=fake_run), \
                    patch.object(sys, 'argv', ['update-prts-reference.py']):
                self.assertEqual(0, module.main())
            self.assertIn('prts-revision-preflight.py', calls[0])
            self.assertTrue(calls[1].endswith('prts-catalog-review.py'))
            self.assertTrue(calls[2].endswith('prts-review-summary.py'))
            self.assertEqual('notes', json.loads((candidates / 'catalog-review.json').read_text())
                             ['categories']['covenants'][0]['reviewFocus']['reviewSurface'])
            self.assertEqual('fresh review summary', (candidates / 'review-summary.md').read_text())
            self.assertEqual('unchanged catalog', reference.read_text())
            self.assertEqual('unchanged revisions', revision.read_text())


if __name__ == '__main__':
    unittest.main()
