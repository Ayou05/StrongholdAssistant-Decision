import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "prepare-public-source.py"


class PreparePublicSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        self.write("src/App.cs", "class App {}\n")
        self.write("src/TestData/private.py", "captured player material\n")
        self.write("src/ui/public/assets/game/card.png", b"\x89PNG\r\n")
        self.write("data/operators.json", '{"game": true}\n')
        self.write("scripts/export.py", "print('source')\n")
        self.write("src/ui/package.json", '{"name":"example"}\n')
        self.write("src/ui/package-lock.json", '{"lockfileVersion":3}\n')
        self.write("patches/maa/feature.patch", "From: Ayou05 <private@example.invalid>\nSubject: feature\n")
        self.write("patches/maa/windows-bundle-manifest.json", '{"maa":"pinned"}\n')
        self.write("third_party_licenses/MAA-v6.23.2-AGPL-3.0.txt", "AGPL-3.0 license fixture\n")
        self.write("deploy/prts/private.sh", "PRIVATE=1\n")
        self.write(".gitignore", "out/\n")
        self.write("docs/howto.md", "prose is outside the source preview\n")
        self.write("LICENSE", "license text\n")
        self.write("NOTICE", "notice text\n")
        self.write("scripts/bad.py", b"x\0y")
        self.write("tools/huge.py", b"x" * 1_000_001)
        self.write("tools/binary.py", b"\xff\xfe\x00")
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"], check=True)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, rel, content):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo), *args], capture_output=True, text=True)

    def test_default_only_lists_validated_head_text_and_keeps_legal_files(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("List only. Nothing was copied, published, or pushed.", result.stdout)
        for expected in ("src/App.cs", "scripts/export.py", "LICENSE", "NOTICE",
                         "src/ui/package.json", "src/ui/package-lock.json",
                         "patches/maa/feature.patch", "patches/maa/windows-bundle-manifest.json", ".gitignore"):
            self.assertIn(expected, result.stdout)
        selected_lines = result.stdout.split("Excluded candidates:")[0]
        for excluded in ("src/TestData/private.py", "operators.json", "card.png", "docs/howto.md",
                         "deploy/prts/private.sh", "bad.py", "huge.py", "binary.py"):
            self.assertNotIn(excluded, selected_lines)
        self.assertIn("scripts/bad.py: contains NUL byte", result.stdout)
        self.assertIn("tools/huge.py: over 1000000 byte limit", result.stdout)
        self.assertEqual(list(self.repo.glob("preview*")), [])

    def test_copy_contains_only_hashed_validated_files_and_manifest(self):
        output = Path(self.temp.name) / "preview"
        result = self.run_tool("--copy", "--output", str(output))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((output / "SOURCE-PREVIEW-MANIFEST.json").read_text())
        paths = {item["path"] for item in manifest["files"]}
        self.assertEqual(paths, {"src/App.cs", "scripts/export.py", "LICENSE", "NOTICE", ".gitignore",
                                 "src/ui/package.json", "src/ui/package-lock.json",
                                 "patches/maa/feature.patch", "patches/maa/windows-bundle-manifest.json",
                                 "third_party_licenses/MAA-v6.23.2-AGPL-3.0.txt"})
        self.assertFalse(manifest["buildable"])
        self.assertEqual((output / "src/App.cs").read_text(), "class App {}\n")
        self.assertFalse((output / "data/operators.json").exists())
        self.assertFalse((output / "deploy/prts/private.sh").exists())
        self.assertEqual((output / "patches/maa/feature.patch").read_text(),
                         "From: Ayou05 <Ayou05@users.noreply.github.com>\nSubject: feature\n")
        self.assertEqual(len(next(item for item in manifest["files"] if item["path"] == "src/App.cs")["sha256"]), 64)

    def test_copy_requires_new_destination(self):
        output = Path(self.temp.name) / "exists"
        output.mkdir()
        result = self.run_tool("--copy", "--output", str(output))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("destination already exists", result.stderr)
        self.assertEqual(list(output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
