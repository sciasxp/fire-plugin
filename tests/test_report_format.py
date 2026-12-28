"""Leitura tolerante de relatórios, sem inferir conteúdo nem aceitar falso PASS."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.harness import fire_format as ff, golden


class ReportFormatTest(unittest.TestCase):
    def test_fields_with_equivalent_decoration(self):
        for text in ("- commit: abc", "- **commit**: `abc`", "- **commit:** `abc`",
                     "- `commit`: `abc`", "- **commit**: **abc**",
                     "- `commit`: **abc**", "- **commit: abc**", "- commit: **`abc`**"):
            with self.subTest(text=text):
                self.assertEqual(ff.fields(text, ff.REPORT_FIELDS), {"commit": "abc"})

    def test_equivalent_duplicates_count_once(self):
        self.assertEqual(ff.fields("- verdict: PASS\n- **verdict:** `PASS`", ff.REPORT_FIELDS),
                         {"verdict": "PASS"})
        self.assertEqual(ff.qa_rows("| E1 | PASS | evidence/r01-e1.txt |\n"
                                   "| **E1** | `PASS` | `evidence/r01-e1.txt` |"),
                         {"E1": ("PASS", "evidence/r01-e1.txt")})

    def test_conflict_chooses_neither_first_nor_last_value(self):
        for a, b in (("PASS", "FAIL"), ("FAIL", "PASS")):
            text = f"- verdict: {a}\n- **verdict:** `{b}`\n- verdict: PASS"
            self.assertNotIn("verdict", ff.fields(text, ff.REPORT_FIELDS))
            rows = f"| E1 | {a} | evidence/r01-e1.txt |\n| E1 | {b} | evidence/r01-e1.txt |"
            self.assertNotIn("E1", ff.qa_rows(rows))
        self.assertNotIn("E1", ff.qa_rows("| E1 | PASS | evidence/r01-a.txt |\n"
                                        "| E1 | PASS | evidence/r01-b.txt |"))

    def test_does_not_invent_fields_or_remove_comments(self):
        self.assertEqual(ff.fields("- commit completo: abc", ff.REPORT_FIELDS), {})
        self.assertEqual(ff.fields("- commit: `abc` (antigo)", ff.REPORT_FIELDS),
                         {"commit": "`abc` (antigo)"})
        self.assertEqual(ff.fields("- verdict: pass", ff.REPORT_FIELDS), {"verdict": "pass"})

    def test_orchestrator_gate_comes_from_the_gate_rnn_note_of_the_run(self):
        notes = "## Notes\n- 2026-11-20T10:00:00Z gate r01: 0\n"
        self.assertEqual(ff.orchestrator_gate(notes, "01"), "0")
        self.assertEqual(ff.orchestrator_gate(notes + "- 2026-11-20T10:05:00Z gate r01: 2\n", "01"), "2")
        self.assertEqual(ff.orchestrator_gate("- 2026-11-20T10:00:00Z gate reexecutado r01: 0\n", "01"), "0")
        for text in (notes, "- 2026-11-20T10:00:00Z effective gate: make verify-lite\n", "gate r01: 0\n", ""):
            with self.subTest(text=text):
                self.assertIsNone(ff.orchestrator_gate(text, "02"))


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
        self.git("commit", "--allow-empty", "-qm", "delivery")
        self.commit = self.git("rev-parse", "HEAD")
        self.run = golden.Run(self.root, "PROJ-1", {"run": "20261104T120000Z", "round": "01",
                                                    "contract": "contract-r1.md"})
        self.contract = self.root / "contract-r1.md"
        self.contract.write_text("## Expectations\n- E1: resposta preservada\n")
        (self.root / "evidence").mkdir()
        (self.root / "evidence/r01-e1.txt").write_text("resultado observado\n")
        self.header = (f"- **run:** `20261104T120000Z`\n- round: **01**\n"
                       f"- contract: `contract-r1.md`\n- **commit**: `{self.commit}`\n")
        self.qa = (self.header + "- verdict: **PASS**\n"
                   "| **E1** | `PASS` | `evidence/r01-e1.txt` |\n"
                   "## Commands\n- make test-file → 0; 1 teste executado\n")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Fire Test", "-c", "user.email=fire@test",
                               "-C", str(self.worktree), *args], check=True, text=True,
                              capture_output=True).stdout.strip()

    def qa_valid(self, text):
        path = self.root / "qa.md"
        path.write_text(text)
        return golden._qa_valid(path, self.run, self.worktree, self.contract, self.commit)[0]

    def test_decorated_build_only_accepts_a_real_new_commit_at_head(self):
        report = self.root / "build.md"
        report.write_text(self.header)
        self.assertTrue(golden._report_valid(report, self.run, self.worktree, self.before))
        for commit in ("f" * 40, self.before, ""):
            with self.subTest(commit=commit):
                report.write_text(self.header.replace(self.commit, commit))
                self.assertFalse(golden._report_valid(report, self.run, self.worktree, self.before))

    def test_decorated_qa_keeps_the_acceptance_criteria(self):
        self.assertTrue(self.qa_valid(self.qa))
        for text in (self.qa.replace(self.commit, self.before), self.qa.replace("01**", "02**"),
                     self.qa.replace("r01-e1", "r00-e1"), self.qa.replace("`PASS` |", "`FAIL` |"),
                     self.qa.replace("- verdict: **PASS**", ""),
                     self.qa + "- verdict: FAIL\n",
                     self.qa + "| E1 | FAIL | evidence/r01-e1.txt |\n"):
            with self.subTest(text=text):
                self.assertFalse(self.qa_valid(text))
        (self.root / "evidence/r01-e1.txt").unlink()
        self.assertFalse(self.qa_valid(self.qa))

    def test_qa_pass_does_not_depend_on_the_gate(self):
        self.assertEqual(self.run.notes, [])
        self.assertEqual(list((self.root / "evidence").glob("*gate*")), [])
        self.assertTrue(self.qa_valid(self.qa))

    def test_qa_with_dirty_worktree_stays_invalid(self):
        (self.worktree / "untracked.txt").write_text("alteração depois do teste")
        self.assertFalse(self.qa_valid(self.qa))


if __name__ == "__main__":
    unittest.main()
