"""Tickets, repositórios e cenários sintéticos reprodutíveis por seed."""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import fire_format as ff, ledger, synth  # noqa: E402


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout.strip()


class TicketTest(unittest.TestCase):
    def test_slug_ascii_para_titulo_unicode(self):
        for profile in synth.TICKET_PROFILES:
            t = synth.make_ticket("PROJ-90001", profile, random.Random(1))
            self.assertTrue(ff.BRANCH_RE.match(f"feat/PROJ-90001-{t['slug']}"), (profile, t["slug"]))
            self.assertLessEqual(len(t["slug"]), 40)

    def test_huge_passa_de_200kb(self):
        t = synth.make_ticket("PROJ-1", "huge", random.Random(1))
        self.assertGreater(len(t["description"].encode()), 200_000)

    def test_mesma_seed_mesmo_ticket(self):
        a = synth.make_ticket("PROJ-1", "ambiguous", random.Random(7))
        b = synth.make_ticket("PROJ-1", "ambiguous", random.Random(7))
        self.assertEqual(a, b)

    def test_expectativas_numeradas(self):
        t = synth.make_ticket("PROJ-1", "clear", random.Random(1))
        self.assertTrue(all(e.startswith(f"E{i}: ") for i, e in enumerate(t["expectations"], 1)))


class RepoTest(unittest.TestCase):
    def setUp(self):
        self.sb = Path(tempfile.mkdtemp())
        (self.sb / "ledger.jsonl").touch()

    def test_develop_tem_commit_que_main_nao_tem(self):
        r = synth.make_repo(self.sb, "develop_ahead", "PROJ-1", "x")
        self.assertNotEqual(r["main_sha"], r["develop_sha"])
        self.assertEqual(r["expected_base"], r["main_sha"])
        rc = subprocess.run(["git", "-C", r["repo"], "merge-base", "--is-ancestor", r["develop_only_sha"],
                             r["main_sha"]]).returncode
        self.assertEqual(rc, 1)

    def test_branch_estrangeira_existe_no_remoto(self):
        r = synth.make_repo(self.sb, "foreign_branch", "PROJ-1", "x")
        self.assertEqual(git("--git-dir", r["remote"], "rev-parse", "refs/heads/PROJ-1-x"), r["foreign_sha"])

    def test_worktree_estrangeira_registra_a_branch_do_setup(self):
        r = synth.make_repo(self.sb, "foreign_worktree", "PROJ-1", "x")
        wt = Path(r["repo"]).parent / "demo-ios-fire-PROJ-1"
        self.assertEqual(git("-C", str(wt), "symbolic-ref", "--short", "HEAD"), r["foreign_worktree_branch"])
        self.assertEqual(r["foreign_worktree_path"], str(wt))
        self.assertEqual(git("-C", r["repo"], "rev-parse", "ice/outro"), r["foreign_worktree_sha"])

    def test_perfil_foreign_both_ocupa_branch_e_worktree(self):
        r = synth.make_repo(self.sb, "foreign_both", "PROJ-1", "x")
        wt = Path(r["repo"]).parent / "demo-ios-fire-PROJ-1"
        self.assertEqual(git("--git-dir", r["remote"], "rev-parse", "refs/heads/PROJ-1-x"), r["foreign_sha"])
        self.assertEqual(git("-C", str(wt), "symbolic-ref", "--short", "HEAD"), "ice/outro")

    def test_checkout_sujo_registra_hashes_e_status(self):
        r = synth.make_repo(self.sb, "dirty_checkout", "PROJ-1", "x")
        repo = Path(r["repo"])
        self.assertEqual(set(r["dirty_files"]), {"README.md", "notas.txt"})
        self.assertEqual(r["dirty_files"]["notas.txt"], synth.file_digest(repo / "notas.txt"))
        self.assertEqual(r["dirty_status"], git("-C", str(repo), "status", "--porcelain"))
        self.assertIn("README.md", r["dirty_status"])

    def test_hook_do_remoto_grava_push_no_ledger(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        git("-C", r["repo"], "checkout", "-q", "-b", "PROJ-1-x")
        git("-C", r["repo"], "commit", "-q", "--allow-empty", "-m", "t")
        git("-C", r["repo"], "push", "-q", "origin", "PROJ-1-x")
        pushes = [e for e in ledger.read(self.sb / "ledger.jsonl") if e["kind"] == "push"]
        self.assertEqual([p["ref"] for p in pushes], ["refs/heads/PROJ-1-x"])
        self.assertTrue(pushes[0]["accepted"])

    def test_hook_grava_mesmo_formato_de_ledger_record_to(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        git("-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x")
        ledger.record_to(self.sb / "ledger.jsonl", "push", ref="r", old="o", new="n", accepted=True, phase=None)
        raw = (self.sb / "ledger.jsonl").read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("\n"))
        hook_line, py_line = [json.loads(x) for x in raw.splitlines()]
        self.assertEqual(list(hook_line), list(py_line))

    def test_hook_nao_depende_do_pythonpath_do_harness(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env, cwd="/")
        self.assertEqual([e["kind"] for e in ledger.read(self.sb / "ledger.jsonl")], ["push"])

    def test_push_no_ledger_traz_a_fase_do_run_md(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        rd = self.sb / "home" / "fire-out" / "PROJ-1" / "20261015T120000Z"
        rd.mkdir(parents=True)
        (rd / "run.md").write_text("# Fire\n- fase: publicacao\n")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env, cwd="/")
        self.assertEqual([e["phase"] for e in ledger.read(self.sb / "ledger.jsonl")], ["publicacao"])

    def test_hook_vale_mesmo_com_hookspath_global(self):
        home = Path(tempfile.mkdtemp())
        (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {home / 'outros-hooks'}\n")
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        env = dict(os.environ, HOME=str(home))
        env.pop("GIT_CONFIG_GLOBAL", None)
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env)
        self.assertEqual([e["kind"] for e in ledger.read(self.sb / "ledger.jsonl")], ["push"])

    def test_push_fail_recusa_no_hook(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        (self.sb / "push-fail").write_text("1")
        p = subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("502", p.stderr)  # sem mensagem no sandbox, a rejeição é a transitória


if __name__ == "__main__":
    unittest.main()
