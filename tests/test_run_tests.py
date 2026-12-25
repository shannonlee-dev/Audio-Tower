"""scripts/run_tests.py gates the build: it must never pass a suite that did not all pass."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run_tests.py"
CASE = "import os, unittest\nclass {}(unittest.TestCase):\n    def test_it(self): {}\n"


class RunTestsTests(unittest.TestCase):
    def run_suite(self, **modules):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            for name in ("scripts", "tests"):
                (Path(folder) / name).mkdir()
            shutil.copy(RUNNER, Path(folder) / "scripts")
            for name, text in modules.items():
                (Path(folder) / "tests" / f"test_{name}.py").write_text(text)
            done = subprocess.run([sys.executable, str(Path(folder) / "scripts" / RUNNER.name),
                                   "-j", "2"], capture_output=True, text=True, timeout=60)
            return done.returncode, done.stdout

    def test_it_passes_only_when_every_test_ran_and_passed(self):
        good = CASE.format("Good", "pass")
        code, text = self.run_suite(a=good, b=CASE.format("Other", "self.skipTest('no')"))
        self.assertEqual(code, 0, text)
        self.assertIn("Ran 2 tests", text)
        self.assertIn("1 skipped", text)
        for bad, word in ((CASE.format("Bad", "self.fail('why it failed')"), "why it failed"),
                          ("import no_such_module\n", "no_such_module"),
                          (CASE.format("Dead", "os._exit(0)"), "test_b.Dead")):
            code, text = self.run_suite(a=good, b=bad)
            self.assertEqual(code, 1, text)
            self.assertIn(word, text)  # and says which
        self.assertEqual(self.run_suite()[0], 1)  # no test at all


if __name__ == "__main__":
    unittest.main()
