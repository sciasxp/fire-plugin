"""Parallel runner of the suite (`parallel.py`): summary and exit code."""
from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
import parallel  # noqa: E402

MODULE = "import unittest\n\n\nclass T(unittest.TestCase):\n{body}\n"


class ParallelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def _modulo(self, name, *methods):
        body = "\n".join(f"    def test_{n}(self):\n        {line}" for n, line in methods) or "    pass"
        (self.folder / f"{name}.py").write_text(MODULE.format(body=body))

    def _run_it(self):
        return subprocess.run([sys.executable, str(TESTS / "parallel.py"), "--dir", str(self.folder), "-j", "2"],
                              capture_output=True, text=True)

    def test_all_passing_exits_0_with_the_total(self):
        self._modulo("test_a", ("um", "pass"), ("two", "pass"))
        self._modulo("test_b", ("tres", "pass"))
        result = self._run_it()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("total: 3 tests in 2 processes; 0 units failed; 0 tests skipped", result.stdout)

    def test_failure_exits_1_and_shows_the_output_of_who_failed(self):
        self._modulo("test_a", ("um", "pass"))
        self._modulo("test_b", ("breaks", "self.fail('reason-of-the-failure')"))
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        self.assertIn("===== test_b: FAILED (rc 1) =====", result.stdout)
        self.assertIn("reason-of-the-failure", result.stdout)
        self.assertNotIn("===== test_a", result.stdout)
        self.assertIn("total: 2 tests in 2 processes; 1 units failed", result.stdout)

    def test_skipped_appears_in_the_summary_and_module_without_tests_fails(self):
        self._modulo("test_a", ("skips", "self.skipTest('x')"), ("runs", "pass"))
        result = self._run_it()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("OK (1 skipped)", result.stdout)
        self.assertIn("1 tests skipped", result.stdout)
        self._modulo("test_empty")
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        # since Python 3.12 unittest exits with 5 and prints NO TESTS RAN; before, it exits with 0 and the summary says NO TESTS
        self.assertIn("NO TESTS", result.stdout)

    def test_folder_without_tests_exits_1(self):
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no test_*.py", result.stderr)

    def test_each_module_becomes_a_unit(self):
        names = [unit.name for unit in parallel.plan(parallel.TESTS_DIR)]
        self.assertEqual(sorted(names), sorted(file.stem for file in TESTS.glob("test_*.py")))

    def test_units_cover_the_same_as_the_serial_discover(self):
        # The serial `discover` goes down into package subfolders (`harness/`) and matches `test*.py` there; the plan only
        # looks at `test_*.py` of the top level. A new test in a subfolder would run in series and vanish from the parallel one.
        loader = unittest.TestLoader()

        def count_tests(unit):
            command = unit.command
            if "discover" in command:
                return loader.discover(command[command.index("-s") + 1],
                                           pattern=command[command.index("-p") + 1]).countTestCases()
            return loader.loadTestsFromName(command[-1]).countTestCases()

        parallel_total = sum(count_tests(unit) for unit in parallel.plan(parallel.TESTS_DIR))
        serial_total = loader.discover(str(TESTS)).countTestCases()
        self.assertEqual(parallel_total, serial_total,
                         "the plan of parallel.py does not cover what the serial `unittest discover` finds: "
                         "is there a `test*.py` in a package subfolder?")

    def test_marked_stop_prevents_opening_a_new_process(self):
        mark = self.folder / "ran"
        command = [sys.executable, "-c", f"open({str(mark)!r}, 'w').close()"]
        stop, processes = threading.Event(), set()
        stop.set()
        unit = parallel.execute(parallel.Unit("x", command), processes, threading.Lock(), stop)
        self.assertIsNone(unit.code)
        self.assertFalse(processes)
        self.assertFalse(mark.exists())
        stop.clear()  # control: without the stop mark the same command runs
        with contextlib.redirect_stderr(io.StringIO()):
            unit = parallel.execute(parallel.Unit("x", command), processes, threading.Lock(), stop)
        self.assertTrue(mark.exists())
        self.assertEqual(unit.code, 0)

    def test_interruption_marks_the_stop_and_kills_the_open_processes(self):
        # Simulated Ctrl-C: the unit raises KeyboardInterrupt, which the pool returns to `main` (without a real signal).
        self._modulo("test_a", ("um", "pass"))
        seen_item = {}

        def interrupt(unit, processes, lock, stop):
            seen_item["stop"], seen_item["child"] = stop, mock.Mock()
            processes.add(seen_item["child"])
            raise KeyboardInterrupt

        with mock.patch.object(parallel, "execute", side_effect=interrupt), \
                contextlib.redirect_stderr(io.StringIO()):
            code = parallel.main(["--dir", str(self.folder), "-j", "1"])
        self.assertEqual(code, 130)
        self.assertTrue(seen_item["stop"].is_set())
        seen_item["child"].kill.assert_called_once_with()

    def test_slow_ones_go_first(self):
        names = [unit.name for unit in parallel.plan(parallel.TESTS_DIR)]
        self.assertEqual(names[:len(parallel.SLOW)], list(parallel.SLOW))


if __name__ == "__main__":
    unittest.main()
