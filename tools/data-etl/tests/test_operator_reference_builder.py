from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[3] / 'scripts/build-prts-operator-reference.py'


def operator(name: str, revision: int) -> dict:
    return {
        'id': f'op-{name}', 'name': name, 'tierNum': 1, 'covenantIds': [], 'trait': '',
        'provenance': {'name': {'source': {'url': 'https://prts.wiki/w/test', 'revid': revision}}},
    }


class OperatorReferenceBuilderTests(unittest.TestCase):
    def build(self, directory: Path, current: list[dict], previous: list[dict]) -> tuple[subprocess.CompletedProcess, Path]:
        release = directory / 'release.json'
        manifest = directory / 'manifest.json'
        output = directory / 'reference.json'
        release.write_text(json.dumps({'releaseId': 'new', 'entities': {'operators': current}}), encoding='utf-8')
        manifest.write_text(json.dumps({'releaseId': 'new', 'createdAt': '2026-12-02T00:00:00Z'}), encoding='utf-8')
        output.write_text(json.dumps({'operators': [{
            'id': item['id'], 'sourceRevision': item['provenance']['name']['source']['revid']
        } for item in previous]}), encoding='utf-8')
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(release), str(manifest), str(output), '--only-if-content-changed'],
            text=True, capture_output=True, check=False,
        )
        return result, output

    def test_new_formal_revision_allows_roster_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            result, output = self.build(Path(temp),
                                        [operator(name, 11) for name in ('甲', '乙', '新甲', '新乙', '新丙')],
                                        [operator(name, 10) for name in ('甲', '乙', '旧甲', '旧乙')])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({row['name'] for row in json.loads(output.read_text())['operators']},
                             {'甲', '乙', '新甲', '新乙', '新丙'})

    def test_same_revision_cannot_drop_an_operator(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            result, output = self.build(Path(temp), [operator('乙', 10), operator('丙', 10)],
                                        [operator('甲', 10), operator('乙', 10)])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('without a newer operator-page revision', result.stderr)
            self.assertNotIn('name', output.read_text())

    def test_new_revision_still_rejects_mostly_empty_scrape(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            previous = [operator(str(index), 10) for index in range(10)]
            result, _ = self.build(Path(temp), [operator('0', 11)], previous)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('operator count fell', result.stderr)


if __name__ == '__main__':
    unittest.main()
