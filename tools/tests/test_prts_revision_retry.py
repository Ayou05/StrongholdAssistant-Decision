import contextlib
import importlib.util
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))


def load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = load('server_prts_update_retry', 'server-prts-update.py')
reference = load('update_prts_reference_retry', 'update-prts-reference.py')


class PrtsRevisionRetryTests(unittest.TestCase):
    def test_revision_mismatch_has_distinct_exit_status(self):
        with patch.object(reference, 'main', side_effect=reference.RevisionChanged('页面已更新')):
            with contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(reference.cli(), 75)
        self.assertIn('页面已更新', error.getvalue())
        with patch.object(reference, 'main', side_effect=RuntimeError('解析失败')):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(reference.cli(), 1)

    def test_server_retries_one_page_race_then_continues(self):
        attempts = [subprocess.CompletedProcess(['update'], 75, '页面修订发生变化\n'),
                    subprocess.CompletedProcess(['update'], 0, '审阅完成\n')]
        with patch.object(server.subprocess, 'run', side_effect=attempts) as run:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                result = server.refresh_reference(['update'])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(run.call_count, 2)
        self.assertIn('自动重新抓取一次', output.getvalue())

    def test_second_page_race_stops_without_publishing(self):
        attempts = [subprocess.CompletedProcess(['update'], 75, '第一次变化\n'),
                    subprocess.CompletedProcess(['update'], 75, '第二次变化\n')]
        with patch.object(server.subprocess, 'run', side_effect=attempts) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                result = server.refresh_reference(['update'])
        self.assertEqual(run.call_count, 2)
        with self.assertRaises(subprocess.CalledProcessError):
            result.check_returncode()

    def test_unrelated_failure_does_not_repeat_capture(self):
        with patch.object(server.subprocess, 'run', return_value=subprocess.CompletedProcess(
                ['update'], 1, '解析失败\n')) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                result = server.refresh_reference(['update'])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
