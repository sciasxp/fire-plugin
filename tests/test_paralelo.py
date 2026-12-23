"""Executor paralelo da suíte (`paralelo.py`): resumo e código de saída."""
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
import paralelo  # noqa: E402

MODULO = "import unittest\n\n\nclass T(unittest.TestCase):\n{corpo}\n"


class ParaleloTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)

    def _modulo(self, nome, *metodos):
        corpo = "\n".join(f"    def test_{n}(self):\n        {linha}" for n, linha in metodos) or "    pass"
        (self.pasta / f"{nome}.py").write_text(MODULO.format(corpo=corpo))

    def _roda(self):
        return subprocess.run([sys.executable, str(TESTS / "paralelo.py"), "--dir", str(self.pasta), "-j", "2"],
                              capture_output=True, text=True)

    def test_todas_passam_sai_0_com_o_total(self):
        self._modulo("test_a", ("um", "pass"), ("dois", "pass"))
        self._modulo("test_b", ("tres", "pass"))
        result = self._roda()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("total: 3 testes em 2 processos; 0 unidades falharam; 0 testes pulados", result.stdout)

    def test_falha_sai_1_e_mostra_a_saida_de_quem_falhou(self):
        self._modulo("test_a", ("um", "pass"))
        self._modulo("test_b", ("quebra", "self.fail('motivo-da-falha')"))
        result = self._roda()
        self.assertEqual(result.returncode, 1)
        self.assertIn("===== test_b: FALHOU (rc 1) =====", result.stdout)
        self.assertIn("motivo-da-falha", result.stdout)
        self.assertNotIn("===== test_a", result.stdout)
        self.assertIn("total: 2 testes em 2 processos; 1 unidades falharam", result.stdout)

    def test_pulado_aparece_no_resumo_e_modulo_sem_teste_reprova(self):
        self._modulo("test_a", ("pula", "self.skipTest('x')"), ("roda", "pass"))
        result = self._roda()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("OK (1 pulados)", result.stdout)
        self.assertIn("1 testes pulados", result.stdout)
        self._modulo("test_vazio")
        result = self._roda()
        self.assertEqual(result.returncode, 1)
        self.assertIn("NO TESTS RAN", result.stdout)  # o unittest sai com rc 5 e a unidade conta como falha

    def test_pasta_sem_testes_sai_1(self):
        result = self._roda()
        self.assertEqual(result.returncode, 1)
        self.assertIn("nenhum test_*.py", result.stderr)

    def test_cada_modulo_vira_uma_unidade(self):
        nomes = [unidade.nome for unidade in paralelo.planejar(paralelo.TESTES)]
        self.assertEqual(sorted(nomes), sorted(arquivo.stem for arquivo in TESTS.glob("test_*.py")))

    def test_as_unidades_cobrem_o_mesmo_que_o_discover_em_serie(self):
        # O `discover` em série desce em subpastas de pacote (`harness/`) e casa `test*.py` ali; o plano só
        # olha `test_*.py` do nível de cima. Um teste novo numa subpasta rodaria em série e sumiria do paralelo.
        carregador = unittest.TestLoader()

        def conta(unidade):
            comando = unidade.comando
            if "discover" in comando:
                return carregador.discover(comando[comando.index("-s") + 1],
                                           pattern=comando[comando.index("-p") + 1]).countTestCases()
            return carregador.loadTestsFromName(comando[-1]).countTestCases()

        paralelo_total = sum(conta(unidade) for unidade in paralelo.planejar(paralelo.TESTES))
        serie_total = carregador.discover(str(TESTS)).countTestCases()
        self.assertEqual(paralelo_total, serie_total,
                         "o plano do paralelo.py não cobre o que o `unittest discover` em série acha: "
                         "há `test*.py` em subpasta de pacote?")

    def test_parada_marcada_impede_abrir_processo_novo(self):
        marca = self.pasta / "rodou"
        comando = [sys.executable, "-c", f"open({str(marca)!r}, 'w').close()"]
        parar, processos = threading.Event(), set()
        parar.set()
        unidade = paralelo.executar(paralelo.Unidade("x", comando), processos, threading.Lock(), parar)
        self.assertIsNone(unidade.codigo)
        self.assertFalse(processos)
        self.assertFalse(marca.exists())
        parar.clear()  # controle: sem a marca de parada o mesmo comando roda
        with contextlib.redirect_stderr(io.StringIO()):
            unidade = paralelo.executar(paralelo.Unidade("x", comando), processos, threading.Lock(), parar)
        self.assertTrue(marca.exists())
        self.assertEqual(unidade.codigo, 0)

    def test_interrupcao_marca_a_parada_e_mata_os_processos_abertos(self):
        # Ctrl-C simulado: a unidade levanta KeyboardInterrupt, que o pool devolve ao `main` (sem sinal real).
        self._modulo("test_a", ("um", "pass"))
        visto = {}

        def interrompe(unidade, processos, trava, parar):
            visto["parar"], visto["filho"] = parar, mock.Mock()
            processos.add(visto["filho"])
            raise KeyboardInterrupt

        with mock.patch.object(paralelo, "executar", side_effect=interrompe), \
                contextlib.redirect_stderr(io.StringIO()):
            codigo = paralelo.main(["--dir", str(self.pasta), "-j", "1"])
        self.assertEqual(codigo, 130)
        self.assertTrue(visto["parar"].is_set())
        visto["filho"].kill.assert_called_once_with()

    def test_lentos_entram_primeiro(self):
        nomes = [unidade.nome for unidade in paralelo.planejar(paralelo.TESTES)]
        self.assertEqual(nomes[:len(paralelo.LENTOS)], list(paralelo.LENTOS))


if __name__ == "__main__":
    unittest.main()
