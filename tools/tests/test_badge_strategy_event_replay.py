"""Exercise the public replay command with the event shape written by BadgeNight."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'src/StrongholdAssistant.BadgeNight/StrongholdAssistant.BadgeNight.csproj'


class BadgeStrategyEventReplayTests(unittest.TestCase):
    def test_wrapped_and_bare_callbacks_keep_game_count_and_settlement(self):
        dotnet = shutil.which('dotnet')
        if not dotnet:
            self.skipTest('.NET SDK unavailable')
        with tempfile.TemporaryDirectory() as folder:
            temporary = Path(folder)
            events = [
                {'what': 'StrongholdStrategy', 'details': {'name': '策略甲', 'passed': 5, 'target': 6}},
                {'at': '2026-12-08T00:01:00Z', 'id': 20003,
                 'details': {'what': 'StrongholdSettlement',
                             'details': {'strategy': '策略甲', 'cleared': True}}},
                {'at': '2026-12-08T00:02:00Z', 'id': 20003,
                 'details': {'what': 'StrongholdStrategy',
                             'details': {'name': '策略乙', 'passed': 2, 'target': 6}}},
                {'what': 'StrongholdSettlement', 'details': {'strategy': '策略乙', 'cleared': False}},
                {'at': '2026-12-08T00:03:00Z', 'id': 20003,
                 'details': {'what': 'StrongholdStrategiesCompleted', 'details': {}}},
            ]
            source = temporary / 'events.jsonl'
            source.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in events),
                              encoding='utf-8')
            output = temporary / 'report'
            subprocess.run([dotnet, 'run', '--project', str(PROJECT), '-c', 'Release', '--',
                            '--replay-strategy-events', str(source), str(output)],
                           cwd=ROOT, check=True, capture_output=True, text=True)
            report = json.loads((output / 'strategy-progress.json').read_text(encoding='utf-8'))
            strategies = {row['strategy']: row for row in report['strategies']}
            self.assertEqual((strategies['策略甲']['gamePassedAtLastSelection'],
                              strategies['策略甲']['projectedGamePasses']), (5, 6))
            self.assertEqual((strategies['策略乙']['attempts'],
                              strategies['策略乙']['clears'],
                              strategies['策略乙']['projectedGamePasses']), (1, 0, 2))
            self.assertTrue(report['maaStrongholdStrategiesCompleted'])
            self.assertTrue(report['projectedGamePassesAreNotGridReadback'])
            self.assertEqual(report['independentStrategyGridReadback'], 'unverified')


if __name__ == '__main__':
    unittest.main()
