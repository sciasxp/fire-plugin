"""Teardown proof of ownership in the golden harness (`modes/teardown.md`, step 2), including the submission by stack."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import golden  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, name: str, text: str) -> str:
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD")


class OwnershipTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        origin_ref, self.repo = root / "origin.git", root / "repo"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin_ref)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for key, value in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.repo, "config", key, value)
        git(self.repo, "remote", "add", "origin", str(origin_ref))
        commit(self.repo, "f", "a\nb\nc\n")
        git(self.repo, "switch", "-qc", "epic")
        self.base = commit(self.repo, "e", "epic\n")
        git(self.repo, "switch", "-qc", "feat/PROJ-2-x")
        commit(self.repo, "f", "a\nB\nc\n")
        self.validated = commit(self.repo, "g", "new\n")
        # Stack of the previous ticket, published from main.
        git(self.repo, "switch", "-qc", "develop-proj-1", "main")
        self.starting_point = commit(self.repo, "o", "anterior\n")
        git(self.repo, "switch", "-qc", "develop-proj-2")
        git(self.repo, "cherry-pick", f"{self.base}..{self.validated}")
        self.published_sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "develop-proj-1", "develop-proj-2")
        self.run_dir = root / "run"
        self.run_dir.mkdir()

    def run_fire(self, *notes: str) -> golden.Run:
        run = golden.Run(self.run_dir, "PROJ-2", {
            "repository": str(self.repo), "branch": "feat/PROJ-2-x",
            "last validated commit": self.validated, "base": f"epic @ {self.base}"})
        run.notes = list(notes)
        return run

    def test_without_note_feat_not_on_the_remote_refuses(self):
        self.assertEqual(golden._remote_contains(self.run_fire()), (False, "branch missing on the remote"))

    def test_publication_note_with_the_same_patch_proves(self):
        note = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.starting_point}..{self.published_sha}"
        self.assertEqual(golden._remote_contains(self.run_fire(note)), (True, self.published_sha))

    def test_different_patch_refuses(self):
        git(self.repo, "switch", "-q", "develop-proj-2")
        extra = commit(self.repo, "g", "new\nextra\n")
        git(self.repo, "push", "-q", "origin", "develop-proj-2")
        note = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.starting_point}..{extra}"
        self.assertEqual(golden._remote_contains(self.run_fire(note)), (False, "published patch differs from the validated one"))

    def test_published_outside_the_published_branch_refuses(self):
        note = f"- 2026-11-23T20:18:52Z publication: develop-proj-1 {self.starting_point}..{self.published_sha}"
        self.assertEqual(golden._remote_contains(self.run_fire(note)), (False, "published SHA is not on the remote"))

    def test_stacked_fix_repeats_the_origin_starting_point(self):
        # The correction accumulates new commits on the feature branch and on the stack; only the origin's start compares the whole delivery.
        previous = self.published_sha
        git(self.repo, "switch", "-q", "feat/PROJ-2-x")
        self.validated = commit(self.repo, "h", "correction\n")
        git(self.repo, "switch", "-q", "develop-proj-2")
        git(self.repo, "cherry-pick", self.validated)
        published_sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "develop-proj-2")
        whole = f"- 2026-11-24T10:00:00Z publication: develop-proj-2 {self.starting_point}..{published_sha}"
        so_delta = f"- 2026-11-24T10:00:00Z publication: develop-proj-2 {previous}..{published_sha}"
        self.assertEqual(golden._remote_contains(self.run_fire(whole)), (True, published_sha))
        self.assertEqual(golden._remote_contains(self.run_fire(so_delta)), (False, "published patch differs from the validated one"))

    def test_empty_interval_refuses(self):
        note = f"- 2026-11-23T20:18:52Z publication: develop-proj-2 {self.published_sha}..{self.published_sha}"
        self.assertEqual(golden._remote_contains(self.run_fire(note)), (False, "published patch differs from the validated one"))


if __name__ == "__main__":
    unittest.main()
