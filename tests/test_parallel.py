"""Executor parallel da suíte (`parallel.py`): resumo e código de saída."""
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

MODULO = "import unittest\n\n\nclass T(unittest.TestCase):\n{body}\n"


class ParallelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def _modulo(self, name, *methods):
        body = "\n".join(f"    def test_{n}(self):\n        {line}" for n, line in methods) or "    pass"
        (self.folder / f"{name}.py").write_text(MODULO.format(body=body))

    def _run_it(self):
        return subprocess.run([sys.executable, str(TESTS / "parallel.py"), "--dir", str(self.folder), "-j", "2"],
                              capture_output=True, text=True)

    def test_all_passing_exits_0_with_the_total(self):
        self._modulo("test_a", ("um", "pass"), ("dois", "pass"))
        self._modulo("test_b", ("tres", "pass"))
        result = self._run_it()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("total: 3 testes em 2 processos; 0 unidades falharam; 0 testes pulados", result.stdout)

    def test_failure_exits_1_and_shows_the_output_of_who_failed(self):
        self._modulo("test_a", ("um", "pass"))
        self._modulo("test_b", ("quebra", "self.fail('motivo-da-falha')"))
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        self.assertIn("===== test_b: FALHOU (rc 1) =====", result.stdout)
        self.assertIn("motivo-da-falha", result.stdout)
        self.assertNotIn("===== test_a", result.stdout)
        self.assertIn("total: 2 testes em 2 processos; 1 unidades falharam", result.stdout)

    def test_skipped_appears_in_the_summary_and_module_without_tests_fails(self):
        self._modulo("test_a", ("pula", "self.skipTest('x')"), ("roda", "pass"))
        result = self._run_it()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("OK (1 pulados)", result.stdout)
        self.assertIn("1 testes pulados", result.stdout)
        self._modulo("test_vazio")
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        self.assertIn("NO TESTS RAN", result.stdout)  # o unittest sai com rc 5 e a unidade conta como falha

    def test_folder_without_tests_exits_1(self):
        result = self._run_it()
        self.assertEqual(result.returncode, 1)
        self.assertIn("nenhum test_*.py", result.stderr)

    def test_each_module_becomes_a_unit(self):
        names = [unit.name for unit in parallel.plan(parallel.TESTS_DIR)]
        self.assertEqual(sorted(names), sorted(file.stem for file in TESTS.glob("test_*.py")))

    def test_units_cover_the_same_as_the_serial_discover(self):
        # O `discover` em série desce em subpastas de pacote (`harness/`) e casa `test*.py` ali; o plano só
        # olha `test_*.py` do nível de cima. Um teste novo numa subpasta rodaria em série e sumiria do parallel.
        loader = unittest.TestLoader()

        def count_tests(unit):
            command = unit.command
            if "discover" in command:
                return loader.discover(command[command.index("-s") + 1],
                                           pattern=command[command.index("-p") + 1]).countTestCases()
            return loader.loadTestsFromName(command[-1]).countTestCases()

        parallel_total = sum(count_tests(unit) for unit in parallel.plan(parallel.TESTS_DIR))
        serie_total = loader.discover(str(TESTS)).countTestCases()
        self.assertEqual(parallel_total, serie_total,
                         "o plano do parallel.py não cobre o que o `unittest discover` em série acha: "
                         "há `test*.py` em subpasta de pacote?")

    def test_marked_stop_prevents_opening_a_new_process(self):
        mark = self.folder / "rodou"
        command = [sys.executable, "-c", f"open({str(mark)!r}, 'w').close()"]
        stop, processes = threading.Event(), set()
        stop.set()
        unit = parallel.execute(parallel.Unit("x", command), processes, threading.Lock(), stop)
        self.assertIsNone(unit.code)
        self.assertFalse(processes)
        self.assertFalse(mark.exists())
        stop.clear()  # controle: sem a marca de parada o mesmo comando roda
        with contextlib.redirect_stderr(io.StringIO()):
            unit = parallel.execute(parallel.Unit("x", command), processes, threading.Lock(), stop)
        self.assertTrue(mark.exists())
        self.assertEqual(unit.code, 0)

    def test_interruption_marks_the_stop_and_kills_the_open_processes(self):
        # Ctrl-C simulado: a unidade levanta KeyboardInterrupt, que o pool devolve ao `main` (sem sinal real).
        self._modulo("test_a", ("um", "pass"))
        seen_item = {}

        def interrupt(unit, processes, lock, stop):
            seen_item["parar"], seen_item["filho"] = stop, mock.Mock()
            processes.add(seen_item["filho"])
            raise KeyboardInterrupt

        with mock.patch.object(parallel, "execute", side_effect=interrupt), \
                contextlib.redirect_stderr(io.StringIO()):
            code = parallel.main(["--dir", str(self.folder), "-j", "1"])
        self.assertEqual(code, 130)
        self.assertTrue(seen_item["parar"].is_set())
        seen_item["filho"].kill.assert_called_once_with()

    def test_slow_ones_go_first(self):
        names = [unit.name for unit in parallel.plan(parallel.TESTS_DIR)]
        self.assertEqual(names[:len(parallel.SLOW)], list(parallel.SLOW))


if __name__ == "__main__":
    unittest.main()
