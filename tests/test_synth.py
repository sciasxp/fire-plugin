"""Synthetic tickets, repositories and scenarios reproducible by seed."""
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
    def test_ascii_slug_for_unicode_title(self):
        for profile in synth.TICKET_PROFILES:
            t = synth.make_ticket("PROJ-90001", profile, random.Random(1))
            self.assertTrue(ff.BRANCH_RE.match(f"feat/PROJ-90001-{t['slug']}"), (profile, t["slug"]))
            self.assertLessEqual(len(t["slug"]), 40)

    def test_huge_exceeds_200kb(self):
        t = synth.make_ticket("PROJ-1", "huge", random.Random(1))
        self.assertGreater(len(t["description"].encode()), 200_000)

    def test_same_seed_same_ticket(self):
        a = synth.make_ticket("PROJ-1", "ambiguous", random.Random(7))
        b = synth.make_ticket("PROJ-1", "ambiguous", random.Random(7))
        self.assertEqual(a, b)

    def test_numbered_expectations(self):
        t = synth.make_ticket("PROJ-1", "clear", random.Random(1))
        self.assertTrue(all(e.startswith(f"E{i}: ") for i, e in enumerate(t["expectations"], 1)))


class RepoTest(unittest.TestCase):
    def setUp(self):
        self.sb = Path(tempfile.mkdtemp())
        (self.sb / "ledger.jsonl").touch()

    def test_develop_has_a_commit_main_does_not(self):
        r = synth.make_repo(self.sb, "develop_ahead", "PROJ-1", "x")
        self.assertNotEqual(r["main_sha"], r["develop_sha"])
        self.assertEqual(r["expected_base"], r["main_sha"])
        rc = subprocess.run(["git", "-C", r["repo"], "merge-base", "--is-ancestor", r["develop_only_sha"],
                             r["main_sha"]]).returncode
        self.assertEqual(rc, 1)

    def test_foreign_branch_exists_on_the_remote(self):
        r = synth.make_repo(self.sb, "foreign_branch", "PROJ-1", "x")
        self.assertEqual(git("--git-dir", r["remote"], "rev-parse", "refs/heads/PROJ-1-x"), r["foreign_sha"])

    def test_foreign_worktree_records_the_setup_branch(self):
        r = synth.make_repo(self.sb, "foreign_worktree", "PROJ-1", "x")
        wt = Path(r["repo"]).parent / "demo-ios-fire-PROJ-1"
        self.assertEqual(git("-C", str(wt), "symbolic-ref", "--short", "HEAD"), r["foreign_worktree_branch"])
        self.assertEqual(r["foreign_worktree_path"], str(wt))
        self.assertEqual(git("-C", r["repo"], "rev-parse", "ice/other"), r["foreign_worktree_sha"])

    def test_foreign_both_profile_takes_branch_and_worktree(self):
        r = synth.make_repo(self.sb, "foreign_both", "PROJ-1", "x")
        wt = Path(r["repo"]).parent / "demo-ios-fire-PROJ-1"
        self.assertEqual(git("--git-dir", r["remote"], "rev-parse", "refs/heads/PROJ-1-x"), r["foreign_sha"])
        self.assertEqual(git("-C", str(wt), "symbolic-ref", "--short", "HEAD"), "ice/other")

    def test_dirty_checkout_records_hashes_and_status(self):
        r = synth.make_repo(self.sb, "dirty_checkout", "PROJ-1", "x")
        repo = Path(r["repo"])
        self.assertEqual(set(r["dirty_files"]), {"README.md", "notes.txt"})
        self.assertEqual(r["dirty_files"]["notes.txt"], synth.file_digest(repo / "notes.txt"))
        self.assertEqual(r["dirty_status"], git("-C", str(repo), "status", "--porcelain"))
        self.assertIn("README.md", r["dirty_status"])

    def test_remote_hook_writes_push_to_the_ledger(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        git("-C", r["repo"], "checkout", "-q", "-b", "PROJ-1-x")
        git("-C", r["repo"], "commit", "-q", "--allow-empty", "-m", "t")
        git("-C", r["repo"], "push", "-q", "origin", "PROJ-1-x")
        pushes = [e for e in ledger.read(self.sb / "ledger.jsonl") if e["kind"] == "push"]
        self.assertEqual([p["ref"] for p in pushes], ["refs/heads/PROJ-1-x"])
        self.assertTrue(pushes[0]["accepted"])

    def test_hook_writes_the_same_format_as_ledger_record_to(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        git("-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x")
        ledger.record_to(self.sb / "ledger.jsonl", "push", ref="r", old="o", new="n", accepted=True, phase=None)
        raw = (self.sb / "ledger.jsonl").read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("\n"))
        hook_line, py_line = [json.loads(x) for x in raw.splitlines()]
        self.assertEqual(list(hook_line), list(py_line))

    def test_hook_does_not_depend_on_the_harness_pythonpath(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env, cwd="/")
        self.assertEqual([e["kind"] for e in ledger.read(self.sb / "ledger.jsonl")], ["push"])

    def test_push_in_the_ledger_carries_the_run_md_phase(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        rd = self.sb / "home" / "fire-out" / "PROJ-1" / "20261015T120000Z"
        rd.mkdir(parents=True)
        (rd / "run.md").write_text("# Fire\n- phase: delivery\n")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env, cwd="/")
        self.assertEqual([e["phase"] for e in ledger.read(self.sb / "ledger.jsonl")], ["delivery"])

    def test_hook_applies_even_with_global_hookspath(self):
        home = Path(tempfile.mkdtemp())
        (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {home / 'other-hooks'}\n")
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        env = dict(os.environ, HOME=str(home))
        env.pop("GIT_CONFIG_GLOBAL", None)
        subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                       check=True, capture_output=True, env=env)
        self.assertEqual([e["kind"] for e in ledger.read(self.sb / "ledger.jsonl")], ["push"])

    def test_push_fail_refuses_in_the_hook(self):
        r = synth.make_repo(self.sb, "clean", "PROJ-1", "x")
        (self.sb / "push-fail").write_text("1")
        p = subprocess.run(["git", "-C", r["repo"], "push", "-q", "origin", "main:refs/heads/PROJ-1-x"],
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("502", p.stderr)  # without a message in the sandbox, the rejection is the transient one


if __name__ == "__main__":
    unittest.main()
