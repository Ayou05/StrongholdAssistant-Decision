import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/prepare-public-desktop-source.py'
spec = importlib.util.spec_from_file_location('prepare_public_desktop_source', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PublicDesktopSelectionTests(unittest.TestCase):
    def test_public_ci_builds_auxiliary_desktop_tools(self):
        self.assertIn('npm run check --prefix src/ui', module.SOURCE_CHECK)
        self.assertIn('Replay interface decisions', module.SOURCE_CHECK)
        self.assertIn('Replay collected match summary', module.SOURCE_CHECK)
        self.assertIn('dotnet build StrongholdAssistant.sln -c Release', module.SOURCE_CHECK)
        self.assertIn('./scripts/Check-WindowsRuntime.ps1', module.SOURCE_CHECK)
        self.assertIn('Run source-only decision and catalog tests', module.SOURCE_CHECK)
        self.assertIn('dotnet build src/StrongholdAssistant.BadgeNight/StrongholdAssistant.BadgeNight.csproj -c Release', module.SOURCE_CHECK)
        self.assertIn('dotnet build src/StrongholdAssistant.OpeningRecognizer/StrongholdAssistant.OpeningRecognizer.csproj -c Release', module.SOURCE_CHECK)

    def test_patch_author_keeps_attribution_without_exporting_mailbox(self):
        raw = b'From: Ayou05 <private@example.invalid>\nSubject: fix\n\n+From: Ayou05 <unchanged@example.invalid>\n'
        public = module.public_patch(raw)
        self.assertIn(b'From: Ayou05 <Ayou05@users.noreply.github.com>', public)
        self.assertNotIn(b'private@example.invalid', public)
        self.assertIn(b'+From: Ayou05 <unchanged@example.invalid>', public)

    def test_keeps_build_inputs_and_attributions(self):
        for path in ('src/ui/package-lock.json', 'src/plaza/shared/api.ts',
                     'src/StrongholdAssistant.Host/HostApi.cs', 'data/operators.json',
                     'src/StrongholdAssistant.BadgeNight/Program.cs',
                     'src/StrongholdAssistant.Cli/Program.cs',
                     'src/StrongholdAssistant.OpeningRecognizer/Program.cs',
                     'tools/BadgeNightStrategyReplay/Program.cs',
                     'data/models/garrison-sp3/sp3.onnx', 'branding/icon.ico',
                     'third_party_licenses/NotoSansSC-OFL.txt',
                     'third_party_licenses/MAA-v6.23.2-AGPL-3.0.txt', 'LICENSE.upstream',
                     '.github/workflows/maa-patched-windows.yml',
                     '.github/workflows/opening-runtime-smoke.yml',
                     'scripts/overnight/Check-OpeningRecognizer-Native.ps1',
                     'scripts/Check-WindowsRuntime.ps1', 'scripts/public-source-check.yml'):
            with self.subTest(path=path):
                self.assertTrue(module.included(path))

    def test_omits_history_captures_deployment_and_web_projects(self):
        for path in ('src/StrongholdAssistant.Tests/TestData/field-1.jpg',
                     'docs/testing/evidence/live-game.png', 'deploy/production.env',
                     'src/site/src/assets/shots/match.webp', 'src/plaza/site/.env',
                     '.omo/private.md', '../escape.txt', 'README.md',
                     '.github/workflows/mirrorchyan_release.yml',
                     '.github/workflows/fork-verify.yml',
                     '.github/workflows/prts-review.yml'):
            with self.subTest(path=path):
                self.assertFalse(module.included(path))


if __name__ == '__main__':
    unittest.main()
