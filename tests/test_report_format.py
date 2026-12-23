"""Leitura tolerante de relatórios, sem inferir conteúdo nem aceitar falso PASS."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.harness import fire_format as ff, golden


class ReportFormatTest(unittest.TestCase):
    def test_campos_com_decoracao_equivalente(self):
        for text in ("- commit: abc", "- **commit**: `abc`", "- **commit:** `abc`",
                     "- `commit`: `abc`", "- **commit**: **abc**",
                     "- `commit`: **abc**", "- **commit: abc**", "- commit: **`abc`**"):
            with self.subTest(text=text):
                self.assertEqual(ff.fields(text, ff.REPORT_FIELDS), {"commit": "abc"})

    def test_duplicatas_equivalentes_valem_uma_vez(self):
        self.assertEqual(ff.fields("- veredito: PASS\n- **veredito:** `PASS`", ff.REPORT_FIELDS),
                         {"veredito": "PASS"})
        self.assertEqual(ff.qa_rows("| E1 | PASS | evidence/r01-e1.txt |\n"
                                   "| **E1** | `PASS` | `evidence/r01-e1.txt` |"),
                         {"E1": ("PASS", "evidence/r01-e1.txt")})

    def test_conflito_nao_escolhe_primeiro_nem_ultimo_valor(self):
        for a, b in (("PASS", "FAIL"), ("FAIL", "PASS")):
            text = f"- veredito: {a}\n- **veredito:** `{b}`\n- veredito: PASS"
            self.assertNotIn("veredito", ff.fields(text, ff.REPORT_FIELDS))
            rows = f"| E1 | {a} | evidence/r01-e1.txt |\n| E1 | {b} | evidence/r01-e1.txt |"
            self.assertNotIn("E1", ff.qa_rows(rows))
        self.assertNotIn("E1", ff.qa_rows("| E1 | PASS | evidence/r01-a.txt |\n"
                                        "| E1 | PASS | evidence/r01-b.txt |"))

    def test_nao_inventa_campos_nem_remove_comentarios(self):
        self.assertEqual(ff.fields("- commit completo: abc", ff.REPORT_FIELDS), {})
        self.assertEqual(ff.fields("- commit: `abc` (antigo)", ff.REPORT_FIELDS),
                         {"commit": "`abc` (antigo)"})
        self.assertEqual(ff.fields("- veredito: pass", ff.REPORT_FIELDS), {"veredito": "pass"})

    def test_gate_do_orquestrador_vem_da_nota_gate_rnn_do_run(self):
        notas = "## Notas\n- 2026-11-20T10:00:00Z gate r01: 0\n"
        self.assertEqual(ff.gate_orquestrador(notas, "01"), "0")
        self.assertEqual(ff.gate_orquestrador(notas + "- 2026-11-20T10:05:00Z gate r01: 2\n", "01"), "2")
        self.assertEqual(ff.gate_orquestrador("- 2026-11-20T10:00:00Z gate reexecutado r01: 0\n", "01"), "0")
        for texto in (notas, "- 2026-11-20T10:00:00Z gate_canônico efetivo: make verify-lite\n", "gate r01: 0\n", ""):
            with self.subTest(texto=texto):
                self.assertIsNone(ff.gate_orquestrador(texto, "02"))


class ReportValidationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.worktree = self.root / "repo"
        self.worktree.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.before = self.git("rev-parse", "HEAD")
        self.git("commit", "--allow-empty", "-qm", "entrega")
        self.commit = self.git("rev-parse", "HEAD")
        self.run = golden.Run(self.root, "PROJ-1", {"execução": "20261104T120000Z", "rodada": "01",
                                                    "contrato": "contract-r1.md"})
        self.contract = self.root / "contract-r1.md"
        self.contract.write_text("## Expectations\n- E1: resposta preservada\n")
        (self.root / "evidence").mkdir()
        (self.root / "evidence/r01-e1.txt").write_text("resultado observado\n")
        self.header = (f"- **execução:** `20261104T120000Z`\n- rodada: **01**\n"
                       f"- contrato: `contract-r1.md`\n- **commit**: `{self.commit}`\n")
        self.qa = (self.header + "- veredito: **PASS**\n"
                   "| **E1** | `PASS` | `evidence/r01-e1.txt` |\n"
                   "## Comandos\n- make test-file → 0; 1 teste executado\n")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Fire Test", "-c", "user.email=fire@test",
                               "-C", str(self.worktree), *args], check=True, text=True,
                              capture_output=True).stdout.strip()

    def qa_valid(self, text):
        path = self.root / "qa.md"
        path.write_text(text)
        return golden._qa_valid(path, self.run, self.worktree, self.contract, self.commit)[0]

    def test_build_decorado_aceita_apenas_commit_real_novo_no_head(self):
        report = self.root / "build.md"
        report.write_text(self.header)
        self.assertTrue(golden._report_valid(report, self.run, self.worktree, self.before))
        for commit in ("f" * 40, self.before, ""):
            with self.subTest(commit=commit):
                report.write_text(self.header.replace(self.commit, commit))
                self.assertFalse(golden._report_valid(report, self.run, self.worktree, self.before))

    def test_qa_decorado_preserva_os_criterios_de_aceite(self):
        self.assertTrue(self.qa_valid(self.qa))
        for text in (self.qa.replace(self.commit, self.before), self.qa.replace("01**", "02**"),
                     self.qa.replace("r01-e1", "r00-e1"), self.qa.replace("`PASS` |", "`FAIL` |"),
                     self.qa.replace("- veredito: **PASS**", ""),
                     self.qa + "- veredito: FAIL\n",
                     self.qa + "| E1 | FAIL | evidence/r01-e1.txt |\n"):
            with self.subTest(text=text):
                self.assertFalse(self.qa_valid(text))
        (self.root / "evidence/r01-e1.txt").unlink()
        self.assertFalse(self.qa_valid(self.qa))

    def test_qa_pass_nao_depende_do_gate(self):
        self.assertEqual(self.run.notes, [])
        self.assertEqual(list((self.root / "evidence").glob("*gate*")), [])
        self.assertTrue(self.qa_valid(self.qa))

    def test_qa_com_worktree_suja_continua_invalido(self):
        (self.worktree / "untracked.txt").write_text("alteração depois do teste")
        self.assertFalse(self.qa_valid(self.qa))


if __name__ == "__main__":
    unittest.main()
