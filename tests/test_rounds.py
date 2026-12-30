"""Accounting of the Fire round (`scripts/rounds.py`): `before`, `build` and `qa`."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import request  # noqa: E402
import rounds  # noqa: E402

SCRIPT = SCRIPTS / "rounds.py"
RUN_ID = "20261113T190702Z"
OTHER = "20261113T171210Z"
UDID = "2A2E3BC4-4C62-40CF-8DC8-30AAD232D4A7"
OTHER_UDID = "FA0BBF10-5BB9-4032-85AA-A5CEB553F993"
RUNTIME = "com.apple.CoreSimulator.SimRuntime.iOS-27-2"
ENVIRONMENT = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
TESTS_TEXT = "import XCTest\nfunc testUm() {}\nfunc testDois() {}\n"
GATE = f"make verify SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"
NOT_CHECKED = "not checked: -"
LOG_GATE = "evidence/r01-gate-orchestrator.txt"
QA_COMMAND = "make test-file ARQ=ATests → 0; 3 tests"  # what QA runs; the gate is the Orchestrator's
BREAK_TEST = f"make -C DemoAppTests test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"
QA_COMMANDS = f"- {QA_COMMAND}\n- checked {LOG_GATE} → 0\n"  # and the gate log, which the report cites


class Base(unittest.TestCase):
    @contextlib.contextmanager
    def in_profile(self, field: str, value: str):
        project_name = self.run_dir / "project.md"
        before = project_name.read_text()
        project_name.write_text(before.replace("\n- ", f"\n- {field}: {value}\n- ", 1))
        yield
        project_name.write_text(before)

    def full_queue(self) -> str:
        """Build queue that gives up without running the command."""
        queue = self.run_dir.parent / "fila-cheia"
        queue.write_text("#!/bin/sh\necho 'fila-cheia: sem vaga no prazo; nada rodou' >&2\nexit 75\n")
        queue.chmod(0o755)
        return str(queue)

    ONTOLOGY = False  # with True, the ontology is available at the base (without the note `unavailable at base`)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo, self.wt_root = root / "repo", root / "wt"
        self.wt = self.wt_root / "proj-fire-PROJ-1"
        self.run_dir = root / "out" / "PROJ-1" / RUN_ID
        self.inputs_dir = self.wt_root / f".fire-inputs-{RUN_ID}"
        for folder in (self.repo, self.run_dir / "evidence", self.inputs_dir):
            folder.mkdir(parents=True)
        self.git(self.repo, "init", "-q", "-b", "main")
        self.write_file(self.repo, "Sources/A.swift", "let a = 1\n")
        self.write_file(self.repo, "DemoAppTests/ATests.swift", TESTS_TEXT)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "base")
        self.base = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt), self.base)
        self.write_run_md()
        self.write_contract()
        (self.run_dir / "project.md").write_text(
            "- name: proj\n- platform: ios-simulator\n- base: main\n"
            "- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
            "- gate: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
            "- test_pattern: func test[A-Za-z0-9_]*\n- test_paths: *Tests*\n"
            + ("- ontology: yes\n" if self.ONTOLOGY else ""))

    def git(self, repo, *args) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                               "-C", str(repo), *args], check=True, capture_output=True, text=True,
                              env=ENVIRONMENT).stdout.strip()

    def write_file(self, base: Path, path: str, text: str):
        target = base / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def write_run_md(self, round_nn: str = "01", phase: str = "build"):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- repository: {self.repo}\n- base: main @ {self.base}\n"
            f"- worktree: {self.wt}\n- contract: contract-r1.md\n- phase: {phase}\n- round: {round_nn}\n\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} FIRE_WORKTREE_ROOT={self.wt_root}\n"
            + ("" if self.ONTOLOGY else "- 2026-11-13T19:07:30Z ontology: unavailable at base\n"))

    def write_contract(self, files=("Sources/", "DemoAppTests/"), knowledge="-", ontology="-"):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contract PROJ-1 r1\n## Intent\nx\n## Expectations\n- E1: opens\n- E2: sorts\n## Out of scope\n-\n"
            f"## Ontology\n{ontology}\n## Knowledge\n{knowledge}\n## Files\n"
            + "".join(f"- {a}\n" for a in files) + "## Decisions and gaps\n- design trigger: none\n")

    def run_script(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = rounds.main([sub, str(self.run_dir), *extra])
        return code, output.getvalue().splitlines()

    def make_commit(self, files: dict[str, str] | None = None) -> str:
        files = files if files is not None else {
            "Sources/A.swift": "let a = 2\n", "DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"}
        for path, text in files.items():
            self.write_file(self.wt, path, text)
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-q", "-m", "developer")
        return self.git(self.wt, "rev-parse", "HEAD")


class BeforeTest(Base):
    def test_writes_tests_and_checkout_and_does_not_overwrite(self):
        code, lines = self.run_script("before")
        self.assertEqual((code, lines), (0, ["ok", NOT_CHECKED]))
        tests = (self.run_dir / "tests-before-r01.txt").read_text()
        self.assertEqual(tests, "func testUm\nfunc testDois\n")
        self.assertEqual(
            (self.run_dir / "checkout-before-r01.txt").read_text(),
            f"- worktree: {self.base}\n- checkout: {self.base}\n- base: {self.base}\n## status\n\n")
        before = (self.run_dir / "checkout-before-r01.txt").read_text()
        code, lines = self.run_script("before")
        self.assertEqual(code, 1)
        self.assertEqual(lines[:2], [f"tests-before-r01.txt: already exists in {self.run_dir}; not overwritten",
                                       f"checkout-before-r01.txt: already exists in {self.run_dir}; not overwritten"])
        self.assertEqual((self.run_dir / "checkout-before-r01.txt").read_text(), before)

    def test_one_existing_file_prevents_writing_the_other(self):
        (self.run_dir / "checkout-before-r01.txt").write_text("old\n")
        code, lines = self.run_script("before")
        self.assertEqual(code, 1)
        self.assertEqual(lines[0], f"checkout-before-r01.txt: already exists in {self.run_dir}; not overwritten")
        self.assertFalse((self.run_dir / "tests-before-r01.txt").exists())

    def test_main_checkout_status_goes_in_the_file(self):
        self.write_file(self.repo, "loose.txt", "x")
        self.assertEqual(self.run_script("before")[0], 0)
        self.assertEqual(rounds.read_snapshot(self.run_dir / "checkout-before-r01.txt")["status"], "?? loose.txt")

    def test_test_list_uses_extended_regex(self):
        (self.run_dir / "project.md").write_text(
            (self.run_dir / "project.md").read_text().replace(
                "test_pattern: func test[A-Za-z0-9_]*", "test_pattern: func testU[a-z]+|func testD[a-z]+"))
        self.assertEqual(self.run_script("before")[0], 0)
        self.assertEqual((self.run_dir / "tests-before-r01.txt").read_text(), "func testUm\nfunc testDois\n")

    def test_uses_the_current_round(self):
        self.write_run_md(round_nn="03")
        self.assertEqual(self.run_script("before")[0], 0)
        self.assertTrue((self.run_dir / "tests-before-r03.txt").is_file())

    def test_does_not_touch_run_md_worktree_or_checkout(self):
        run_md = (self.run_dir / "run.md").read_text()
        self.run_script("before")
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_wrong_usage_and_unreadable_inputs_exit_2(self):
        self.assertEqual(rounds.main([]), 2)
        self.assertEqual(rounds.main(["before"]), 2)
        self.assertEqual(rounds.main(["before", str(self.run_dir), "extra"]), 2)
        self.assertEqual(rounds.main(["before", str(self.run_dir), "--report", "x.md"]), 2)
        self.assertEqual(rounds.main(["after", str(self.run_dir)]), 2)
        (self.run_dir / "project.md").unlink()
        self.assertEqual(self.run_script("before")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.run_script("before")[0], 2)

    def test_run_md_without_a_valid_round_exits_2(self):
        for bad_round in ("00", "1", "x"):
            self.write_run_md(round_nn=bad_round)
            self.assertEqual(self.run_script("before")[0], 2, bad_round)

    def test_cli(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "before", str(self.run_dir)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (0, f"ok\n{NOT_CHECKED}\n"), result.stderr)


class SensitiveTest(Base):
    def prepare(self, globs, files, round_nn="00"):
        project_name = self.run_dir / "project.md"
        project_name.write_text(re.sub(r"^- sensitive_paths: .*\n", "", project_name.read_text(), flags=re.M).replace(
            "- test_paths:", f"- sensitive_paths: {globs}\n- test_paths:", 1))
        self.write_run_md(round_nn=round_nn, phase="contract")
        self.write_contract(files=files)
        return self.run_script("sensitive")

    def test_lists_the_contract_files_that_match(self):
        self.assertEqual(self.prepare(".gitlab-ci.yml;App/New Login/*", (
            "Sources/A.swift", "App/New Login/Services/B.swift", ".gitlab-ci.yml", "AppTests/New Login/C.swift")),
            (0, ["- .gitlab-ci.yml", "- App/New Login/Services/B.swift"]))

    def test_declared_directory_counts_by_its_base_files_and_by_itself(self):
        self.assertEqual(self.prepare("Sources/A.swift", ("Sources/",)), (0, ["- Sources/A.swift"]))
        self.assertEqual(self.prepare("App/Login/*", ("App/Login/",)), (0, ["- App/Login/"]))
        self.assertEqual(self.prepare("Sources/Z.swift", ("Sources/",)), (0, ["-"]))

    def test_without_list_in_the_profile_nothing_is_sensitive(self):
        self.assertEqual(self.prepare("-", ("Sources/A.swift",)), (0, ["-"]))
        self.write_contract(files=("Sources/A.swift",))
        project_name = self.run_dir / "project.md"
        project_name.write_text(project_name.read_text().replace("- sensitive_paths: -\n", ""))
        self.assertEqual(self.run_script("sensitive"), (0, ["-"]))

    def test_unreadable_base_exits_2(self):
        self.prepare("Sources/*", ("Sources/",))
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(self.base, "a" * 40))
        self.assertEqual(self.run_script("sensitive"), (2, []))


class LightTest(Base):
    def light(self, contract):
        self.write_run_md(round_nn="00", phase="contract")
        (self.run_dir / "contract-r1.md").write_text(contract)
        return self.run_script("light")

    def contract(self, files=("Sources/A.swift",), expectations=1, trigger="- design trigger: none\n", context="x"):
        return (f"# Contract\n## Intent\nx\n## Context\n{context}\n## Expectations\n"
                + "".join(f"- E{n}: x\n" for n in range(1, expectations + 1))
                + "## Files\n" + "".join(f"- {file}\n" for file in files) + f"## Decisions and gaps\n{trigger}")

    def test_small_contract_fits_up_to_the_ceilings(self):
        self.assertEqual(self.light(self.contract()), (0, ["ok"]))
        files = ("Sources/A.swift", *(f"Sources/New{n}.swift" for n in range(4)))
        self.assertEqual(self.light(self.contract(files, 3)), (0, ["ok"]))

    def test_each_reason_leaves_light(self):
        table = "| mode | element | property | class | value | source |"
        for reason, contract in {
            "design trigger: security": self.contract(trigger="- design trigger: security\n"),
            "design trigger: missing": self.contract(trigger=""),
            "Appearance table: visual ticket": self.contract(context=table),
            "expectations: 4, from 1 to 3": self.contract(expectations=4),
            "expectations: 0, from 1 to 3": self.contract(expectations=0),
            "files: 6, from 1 to 5": self.contract([f"Sources/New{n}.swift" for n in range(6)]),
            "files: 0, from 1 to 5": self.contract(()),
            "directory in Files: Sources": self.contract(("Sources",)),
            "directory in Files: New/": self.contract(("New/",)),
        }.items():
            with self.subTest(reason=reason):
                self.assertEqual(self.light(contract), (1, [reason]))

    def test_sensitive_path_leaves_light(self):
        project_name = self.run_dir / "project.md"
        project_name.write_text(re.sub(r"^- sensitive_paths: .*\n", "", project_name.read_text(), flags=re.M).replace(
            "- test_paths:", "- sensitive_paths: Sources/*\n- test_paths:", 1))
        self.assertEqual(self.light(self.contract()), (1, ["sensitive path: Sources/A.swift"]))

    def test_unreadable_run_exits_2(self):
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.run_script("light")[0], 2)


class BuildBase(Base):
    red_test: str | None = None  # SHA of the test-only commit that `delivery` makes before the code

    def report(self, commit: str, name: str = "round-01-build.md", where: Path | None = None,
                  red: list[str] | None = None, **changes_map) -> Path:
        if red is None:
            red = [f"make test → 2; commit: {self.red_test}; testTres failed"] if self.red_test else \
                ["red: waived — no viable test"]
        fields = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md", "commit": commit}
        fields.update(changes_map)
        header = "".join(f"- {k}: {v}\n" for k, v in fields.items() if v is not None)
        target = (where or self.inputs_dir) / name
        target.write_text(
            f"# Build round 01\n{header}## Plan\nx\n## Red\n" + "".join(f"- {l}\n" for l in red) +
            "## Checks\n"
            f"- make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 tests\n"
            "## Obstacles\n-\n")
        return target

    def delivery(self, **changes_map) -> str:
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit()
        self.report(changes_map.pop("commit", commit), **changes_map)
        return commit

    def tdd(self, code: dict[str, str]) -> str:
        """Test-only commit (the red one, kept in `red_test`) and then the code one; returns the code one."""
        path = self.wt / "DemoAppTests/ATests.swift"
        self.red_test = super().make_commit({"DemoAppTests/ATests.swift": path.read_text() + "func testNovo() {}\n"})
        return super().make_commit(code)

    def make_commit(self, files: dict[str, str] | None = None) -> str:
        """Without files, the default delivery: first the test-only commit (the red one), then the code one."""
        if files is not None:
            return super().make_commit(files)
        self.red_test = super().make_commit({"DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"})
        return super().make_commit({"Sources/A.swift": "let a = 2\n"})

    def problems(self, lines: list[str]) -> list[str]:
        self.assertEqual(lines[-1][:12], "not checked:")
        return lines[:-1]


class BuildTest(BuildBase):
    def test_consistent_delivery_is_accepted_and_the_report_goes_to_the_run_dir(self):
        self.delivery()
        code, lines = self.run_script("build")
        self.assertEqual((code, lines), (0, ["ok", NOT_CHECKED]))
        self.assertTrue((self.run_dir / "round-01-build.md").is_file())
        self.assertFalse((self.inputs_dir / "round-01-build.md").exists())

    def test_report_already_in_the_run_dir_is_accepted(self):
        commit = self.delivery()
        (self.inputs_dir / "round-01-build.md").unlink()
        self.report(commit, where=self.run_dir)
        self.assertEqual(self.run_script("build"), (0, ["ok", NOT_CHECKED]))

    def test_report_in_both_places_is_not_moved(self):
        commit = self.delivery()
        self.report(commit, where=self.run_dir)
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines),
                         [f"round-01-build.md: exists in {self.inputs_dir} and in the run; not moved"])
        self.assertTrue((self.inputs_dir / "round-01-build.md").exists())

    def test_retry_by_report(self):
        commit = self.delivery()
        self.report(commit, name="round-01-build-retry.md")
        self.assertEqual(self.run_script("build", "--report", "round-01-build-retry.md"),
                         (0, ["ok", NOT_CHECKED]))
        self.assertTrue((self.run_dir / "round-01-build-retry.md").is_file())
        self.assertEqual(self.run_script("build", "--report", "round-02-build-retry.md")[0], 2)
        self.assertEqual(self.run_script("build", "--report", "../x.md")[0], 2)

    def test_missing_report(self):
        self.delivery()
        (self.inputs_dir / "round-01-build.md").unlink()
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), ["missing report: round-01-build.md"])

    def test_diverging_run_round_and_contract(self):
        for field, value in (("run", OTHER), ("round", "02"), ("contract", "contract-r2.md")):
            with self.subTest(field):
                self.setUp()
                self.delivery(**{field: value})
                expected = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md"}[field]
                code, lines = self.run_script("build")
                self.assertEqual(code, 1)
                self.assertEqual(self.problems(lines), [f"{field}: {value!r}, run.md has {expected!r}"])

    def test_missing_or_malformed_commit(self):
        self.delivery(commit=None)
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)), (1, ["commit: '' is not a full SHA"]))

    def test_nonexistent_commit(self):
        self.delivery(commit="a" * 40)
        code, lines = self.run_script("build")
        problems = "\n".join(self.problems(lines))
        self.assertEqual(code, 1)
        self.assertIn(f"commit: {'a' * 40} does not exist in the worktree", problems)

    def test_commit_other_than_head(self):
        self.assertEqual(self.run_script("before")[0], 0)
        old_file = self.make_commit()
        self.make_commit({"Sources/B.swift": "let b = 1\n"})
        self.report(old_file)
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        self.assertEqual(len(self.problems(lines)), 1)
        self.assertTrue(self.problems(lines)[0].startswith(f"commit: {old_file}, worktree HEAD is "))

    def test_head_is_not_new(self):
        self.assertEqual(self.run_script("before")[0], 0)
        self.report(self.base)
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), [f"worktree HEAD {self.base} is not new: it is the one from before the round"])

    def test_dirty_worktree(self):
        self.delivery()
        self.write_file(self.wt, "junk.txt", "x")
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, ["git status --porcelain of the worktree is not empty: ?? junk.txt"]))

    def round_2_after_the_fix(self, request_doc: bool) -> str:
        """Round 01 accepted, commit outside `## Files` and round 02 delivered; returns the result of its build."""
        self.delivery()
        self.assertEqual(self.run_script("build")[0], 0)
        if request_doc:
            self.write_file(self.run_dir, "requests/developer-r01-gate-1.md", "x")
        self.make_commit({"docs/README.md": "ontologia\n"})
        self.write_run_md(round_nn="02")
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.tdd({"Sources/A.swift": "let a = 3\n"})
        self.report(commit, "round-02-build.md", round="02")
        return self.run_script("build")

    def test_quick_fix_file_does_not_fail_the_next_round(self):
        code, lines = self.round_2_after_the_fix(request_doc=True)
        self.assertEqual((code, self.problems(lines)), (0, ["ok"]))

    def test_commit_outside_files_without_quick_fix_still_fails(self):
        code, lines = self.round_2_after_the_fix(request_doc=False)
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: docs/README.md"]))

    def test_round_after_the_quick_fix_still_checks_what_it_touches(self):
        self.delivery()
        self.assertEqual(self.run_script("build")[0], 0)
        self.write_file(self.run_dir, "requests/developer-r01-gate-1.md", "x")
        self.make_commit({"docs/README.md": "ontologia\n"})
        self.write_run_md(round_nn="02")
        self.assertEqual(self.run_script("before")[0], 0)
        self.report(self.tdd({"Package.swift": "x\n"}), "round-02-build.md", round="02")
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift"]))

    def test_diff_outside_files(self):
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n", "Sourcesx/B.swift": "y\n",
                                "DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"})
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift, Sourcesx/B.swift"]))

    def test_comment_after_the_path_in_files_does_not_fail(self):
        self.write_contract(files=("`Sources/` (only A.swift)", "DemoAppTests/ — new tests"))
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit({"Sources/A.swift": "let a = 2\n", "Package.swift": "x\n",
                                "DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"})
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, [f"diff {self.base[:12]}..HEAD outside ## Files: Package.swift"]))

    def test_accented_names_match_the_declared_files(self):
        # git quotes and escapes non-ASCII names by default ("Sources/A\\303\\247...")
        self.assertEqual(self.run_script("before")[0], 0)
        self.red_test = Base.make_commit(self, {"DemoAppTests/AçãoTests.swift": "func testN() {}\n"})
        self.report(Base.make_commit(self, {"Sources/Ação.swift": "let a = 2\n"}))
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"), lines)

    def test_declared_knowledge_must_be_in_the_diff(self):
        self.write_contract(files=("Sources/", "DemoAppTests/", "docs/"),
                             knowledge="- document: docs/x.md\n- adr: docs/adr.md")
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit({"Sources/A.swift": "let a = 2\n", "docs/adr.md": "adr\n"})
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual((code, self.problems(lines)),
                         (1, ["## Knowledge declares and the diff does not bring: docs/x.md"]))

    def test_changed_main_checkout(self):
        for label, change in (("main checkout HEAD", lambda: self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "y")),
                             ("local main", lambda: self.git(self.repo, "update-ref", "refs/heads/main", self.wt_head())),
                             ("main checkout git status --porcelain", lambda: self.write_file(self.repo, "new.txt", "x"))):
            with self.subTest(label):
                self.setUp()
                self.delivery()
                change()
                code, lines = self.run_script("build")
                problems = self.problems(lines)
                self.assertEqual(code, 1)
                self.assertTrue(any(p.startswith(f"main checkout changed: {label} was ") for p in problems),
                                problems)

    def wt_head(self) -> str:
        return self.git(self.wt, "rev-parse", "HEAD")

    def test_deleted_test_goes_to_the_orchestrator_with_names_and_counts(self):
        """Deciding whether the contract changes the behavior of the test is a judgment: the drop is not a hard problem."""
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\n"})
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            "not checked: tests of the before list with no counterpart after (2 before, 1 now; renaming is fine, "
            "removing only if the contract changes the test's behavior): func testDois"))

    def test_renamed_test_goes_to_the_orchestrator(self):
        self.assertEqual(self.run_script("before")[0], 0)
        commit = self.make_commit({"DemoAppTests/ATests.swift": "import XCTest\nfunc testUm() {}\nfunc testDoisB() {}\n"})
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], "ok")
        self.assertTrue(lines[-1].startswith("not checked: tests of the before list with no counterpart"))
        self.assertTrue(lines[-1].endswith("func testDois"))

    def write_checks(self, commit: str, *lines: str):
        (self.inputs_dir / "round-01-build.md").write_text(
            f"# Build round 01\n- run: {RUN_ID}\n- round: 01\n- contract: contract-r1.md\n- commit: {commit}\n"
            f"## Red\n- make test → 2; commit: {self.red_test}; testTres failed\n"
            "## Checks\n" + "".join(f"- {l}\n" for l in lines))

    def test_profile_check_without_the_run_destination(self):
        commit = self.delivery()
        self.write_checks(
            commit, "make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x' → 0; 3 tests",
            f"cd {self.wt} && make verify → 0; 3 tests")
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        destination = f"({RUN_ID} or the UDID recorded in environment.md)"
        self.assertEqual(self.problems(lines), [
            f"Checks: \"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-x'\" without this run's destination {destination}",
            f"Checks: 'cd {self.wt} && make verify' without this run's destination {destination}"])

    def test_gate_not_run_in_prose_does_not_fail_and_goes_to_the_orchestrator(self):
        """`make verify not run: …` used to open a retry for lack of a destination."""
        commit = self.delivery()
        self.write_checks(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 3 tests",
            "make verify not run: make test is the same target (verify: test); the gate stays with the Orchestrator.")
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertTrue(lines[-1].startswith("not checked: `## Checks` commands without a destination check"))
        self.assertIn("`make verify not run:", lines[-1])

    def test_make_of_another_target_is_not_a_profile_command_and_goes_to_the_orchestrator(self):
        """Real case PROJ-309 r04: a `make docs-sync` accepted in the real flow cannot open a retry."""
        commit = self.delivery()
        self.write_checks(
            commit, "make docs-sync → 0; diff of _docs/INDEX.md with 1 insertion",
            "make -s docs-sync → 0",
            f"make verify SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}' → 0; 1872 tests",
            "xcodebuild test -destination 'name=other' → 0",
            "git status --porcelain → empty")
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            "not checked: `## Checks` commands without a destination check (see whether they use a resource of another "
            "run): `make docs-sync`, `make -s docs-sync`, `xcodebuild test -destination 'name=other'`, "
            "`git status --porcelain`"))

    def test_resource_field_value_of_the_environment_counts_as_destination(self):
        commit = self.delivery()
        (self.run_dir / "environment.md").write_text(
            f"# Environment PROJ-1 {RUN_ID}\n- run: {RUN_ID}\n- worktree: {self.wt}\n"
            f"- deriveddata: WorkspacePath=/x/y.xcodeproj\n- simulator: {UDID} sim-fixo {RUNTIME}\n- teardown: pending\n")
        self.write_checks(
            commit, f"make test SIM_DESTINATION='platform=iOS Simulator,id={UDID}' → 0; 3 tests",
            f"make test SIM_DESTINATION='platform=iOS Simulator,id={OTHER_UDID}' → 0; 3 tests",
            f"make test SIM_DESTINATION='platform=iOS Simulator,OS={RUNTIME},name=sim-fixo' → 0; 3 tests",
            "make test SIM_DESTINATION='platform=iOS Simulator,name=x' PROJECT=/x/y.xcodeproj → 0; 3 tests")
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        problems = self.problems(lines)
        self.assertEqual(len(problems), 3)
        for excerpt in (OTHER_UDID, "name=sim-fixo", "PROJECT=/x/y.xcodeproj"):
            self.assertEqual(sum(excerpt in p for p in problems), 1, excerpt)
        self.assertFalse(any(f"id={UDID}" in p for p in problems))

    def test_without_platform_placeholder_does_not_check_destination(self):
        self.delivery()
        (self.run_dir / "project.md").write_text(
            (self.run_dir / "project.md").read_text().replace("- platform: ios-simulator\n", "- platform: jvm-gradle\n"))
        (self.inputs_dir / "round-01-build.md").write_text(
            (self.inputs_dir / "round-01-build.md").read_text().replace(f"name=fire-{RUN_ID}", "name=x"))
        self.assertEqual(self.run_script("build"), (0, ["ok", NOT_CHECKED]))

    def test_without_before_files(self):
        commit = self.make_commit()
        self.report(commit)
        code, lines = self.run_script("build")
        self.assertEqual(code, 1)
        self.assertEqual(self.problems(lines), [
            "checkout-before-r01.txt: missing; run `rounds.py before` before the request",
            "tests-before-r01.txt: missing; run `rounds.py before` before the request"])

    def test_never_writes_run_md_or_changes_the_checkout(self):
        self.delivery()
        run_md = (self.run_dir / "run.md").read_text()
        self.run_script("build")
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class RedTest(BuildBase):
    """`## Red`: a round that changes code needs the test-only commit before the code."""

    TEST_FILE = {"DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"}
    CODE = {"Sources/A.swift": "let a = 2\n"}

    def deliver(self, *commits: dict[str, str], red: list[str] | None) -> list[str]:
        self.assertEqual(self.run_script("before")[0], 0)
        shas = [Base.make_commit(self, c) for c in commits]
        self.report(shas[-1], red=red)
        return shas

    def build(self) -> tuple[int, list[str]]:
        code, lines = self.run_script("build")
        return code, lines[:-1] if lines[-1:] and lines[-1].startswith("not checked:") else lines

    def test_test_before_the_code_with_nonzero_exit(self):
        test_target, _ = self.deliver(self.TEST_FILE, self.CODE, red=[])
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 65; commit: {test_target}; testTres"])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_missing_section_fails_with_code_in_the_round(self):
        self.deliver(self.TEST_FILE, self.CODE, red=[])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("## Red missing or empty"))

    def test_exit_zero_is_not_red(self):
        test_target, _ = self.deliver(self.TEST_FILE, self.CODE, red=[])
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 0; commit: {test_target}; testTres"])
        self.assertEqual(self.build()[1], ["Red: 'make test' exited with 0; red is an exit code other than 0"])

    def test_mixed_commit_fails(self):
        self.assertEqual(self.run_script("before")[0], 0)
        mixed = Base.make_commit(self, {**self.TEST_FILE, **self.CODE})
        self.report(mixed, red=[f"make test → 65; commit: {mixed}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertEqual(lines, [f"Red: commit {mixed[:12]} touches code outside test_paths: Sources/A.swift"])

    def test_code_commit_before_the_test_fails(self):
        self.assertEqual(self.run_script("before")[0], 0)
        Base.make_commit(self, self.CODE)
        test_target = Base.make_commit(self, self.TEST_FILE)
        self.report(test_target, red=[f"make test → 65; commit: {test_target}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith(f"Red: commit {test_target[:12]} comes after the first code commit"))

    def test_commit_outside_the_round_fails(self):
        self.assertEqual(self.run_script("before")[0], 0)
        Base.make_commit(self, self.TEST_FILE)
        commit = Base.make_commit(self, self.CODE)
        other = "0" * 39 + "1"
        self.report(commit, red=[f"make test → 65; commit: {other}; testTres"])
        self.assertEqual(self.build()[1], [f"Red: commit {other[:12]} is not in {self.base[:12]}..HEAD"])

    def test_line_outside_the_template_fails(self):
        self.deliver(self.TEST_FILE, self.CODE, red=["failed before, passed after"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("Red: line outside the template"))

    def test_waiver_with_reason_goes_to_the_orchestrator(self):
        self.deliver(self.CODE, red=["red: waived — refactor without a behavior change"])
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertIn("red waived by the Developer: refactor without a behavior change", lines[-1])

    def test_test_changed_after_the_red_commit_goes_to_the_orchestrator(self):
        new = "DemoAppTests/Ação Tests.swift"
        strong, loose = {new: "func testN() { x == 2 }\n"}, {new: "func testN() { true }\n"}
        self.assertEqual(self.run_script("before")[0], 0)
        test_target = Base.make_commit(self, strong)
        for files, suffix in (({**self.CODE, **loose}, ""), ({new: None}, " (deleted)"), (strong, None)):
            with self.subTest(suffix=suffix):
                if files.get(new, "") is None:
                    self.git(self.wt, "rm", "-q", new)
                    self.git(self.wt, "commit", "-qm", "x")
                    head = self.git(self.wt, "rev-parse", "HEAD")
                else:
                    head = Base.make_commit(self, files)
                (self.run_dir / "round-01-build.md").unlink(missing_ok=True)
                self.report(head, red=[f"make test → 65; commit: {test_target}; testN"])
                code, lines = self.run_script("build")
                self.assertEqual((code, lines[0]), (0, "ok"), lines)
                if suffix is None:  # back to what the red commit had
                    self.assertNotIn("after the red commit", lines[-1])
                else:
                    self.assertIn(f"tests changed after the red commit (read the diff: loosening one to pass is not "
                                  f"allowed): `{new}` since `{test_target}`{suffix}", lines[-1])

    def test_test_only_round_does_not_require_the_section(self):
        self.deliver(self.TEST_FILE, red=[])
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_next_round_counts_from_the_head_before_it(self):
        self.deliver(self.TEST_FILE, self.CODE, red=[])
        test1 = self.git(self.wt, "rev-list", "--reverse", f"{self.base}..HEAD").split()[0]
        self.report(self.git(self.wt, "rev-parse", "HEAD"), red=[f"make test → 65; commit: {test1}; testTres"])
        self.assertEqual(self.build()[0], 0)
        self.write_run_md(round_nn="02")
        self.assertEqual(self.run_script("before")[0], 0)
        Base.make_commit(self, {"Sources/A.swift": "let a = 3\n"})
        self.report(self.git(self.wt, "rev-parse", "HEAD"), "round-02-build.md", round="02",
                       red=[f"make test → 65; commit: {test1}; testTres"])
        code, lines = self.build()
        self.assertEqual(code, 1)
        self.assertIn("is not in", lines[0])


class RedVerifyTest(BuildBase):
    """`red: verify`: build runs the command of `## Red` with the worktree at the test-only commit."""

    MAKEFILE = ("test:\n\tgrep -q 'let a = 2' ../Sources/A.swift\n"
                "verde:\n\ttrue\n"
                "slow:\n\tsleep 5\n"
                "none:\n\t@echo 'No test files found, exiting with code 1'; exit 1\n"
                "unloaded:\n\t@echo 'Error: Cannot find module'; echo '      Tests  no tests'; exit 1\n")
    DESTINATION = f"SIM_DESTINATION='platform=iOS Simulator,name=fire-{RUN_ID}'"

    def setUp(self):
        super().setUp()
        with (self.run_dir / "project.md").open("a") as project_name:
            project_name.write("- red: verify\n")

    def deliver(self, command: str) -> tuple[str, str]:
        self.assertEqual(self.run_script("before")[0], 0)
        test_target = Base.make_commit(self, {"DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n",
                                     "DemoAppTests/Makefile": self.MAKEFILE})
        code = Base.make_commit(self, {"Sources/A.swift": "let a = 2\n"})
        self.report(code, red=[f"{command} → 2; commit: {test_target}; testTres"])
        return test_target, code

    def build(self) -> tuple[int, list[str]]:
        code, lines = self.run_script("build")
        return code, lines[:-1] if lines[-1:] and lines[-1].startswith("not checked:") else lines

    def assert_worktree_de_volta(self, commit: str):
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD"), commit)
        self.assertEqual(self.git(self.wt, "symbolic-ref", "--short", "HEAD"), "feat/x")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")

    def test_test_that_fails_without_the_code_is_accepted_and_writes_evidence(self):
        test_target, code = self.deliver(f"make -C DemoAppTests test {self.DESTINATION}")
        self.assertEqual(self.build(), (0, ["ok"]))
        self.assert_worktree_de_volta(code)
        evidence = (self.run_dir / "round-01-build-red.txt").read_text()
        self.assertIn(f"- commit: {test_target}", evidence)
        self.assertIn("- code: 2", evidence)

    def test_test_that_passes_without_the_code_fails(self):
        test_target, code = self.deliver(f"make -C DemoAppTests verde {self.DESTINATION}")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("Red: ") and f"exits with 0 at commit {test_target[:12]}" in lines[0])
        self.assert_worktree_de_volta(code)

    def test_command_that_finds_no_test_fails(self):
        test_target, code = self.deliver(f"make -C DemoAppTests none {self.DESTINATION}")
        outcome, lines = self.build()
        self.assertEqual((outcome, len(lines)), (1, 1), lines)
        self.assertIn(f"ran no test at commit {test_target[:12]}: 'No test files found", lines[0])
        self.assert_worktree_de_volta(code)

    def test_test_that_does_not_load_without_the_code_is_accepted(self):
        self.deliver(f"make -C DemoAppTests unloaded {self.DESTINATION}")
        self.assertEqual(self.build(), (0, ["ok"]))

    def test_outputs_of_the_runners_without_a_test(self):
        for code, output in ((1, "\nNo test files found, exiting with code 1\n"), (1, "Error: No tests found.\nMake sure"),
                             (1, "\x1b[31mNo tests found, exiting with code 1\x1b[39m"), (5, "Ran 0 tests in 0.000s\n"),
                             (4, "==== no tests ran in 0.01s ====\n"), (1, "Could not find 't/none.test.mjs'\n"),
                             (1, "> No tests found for given includes: [A]\n"), (127, "sh: x: command not found\n")):
            with self.subTest(output=output):
                self.assertTrue(rounds.no_test_ran(code, output))
        for output in ("❯ a.test.ts (0 test)\nTest Files  1 failed (1)\n     Tests  no tests\n", "",
                       "Executed 3 tests, with 1 failure\nTest run with 0 tests in 0 suites passed\n",
                       "✖ says no tests found in an empty folder\n", "A.swift:1: error: cannot find 'b' in scope\n"):
            with self.subTest(output=output):
                self.assertIsNone(rounds.no_test_ran(1, output))

    def test_command_other_than_the_target_test_fails_without_running(self):
        _, code = self.deliver("false")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertTrue(lines[0].startswith("Red: 'false' is not the profile's test"))
        self.assertFalse((self.run_dir / "round-01-build-red.txt").exists())
        self.assert_worktree_de_volta(code)

    def test_command_without_the_run_destination_fails(self):
        self.deliver("make -C DemoAppTests test SIM_DESTINATION='platform=iOS Simulator,name=fire-other'")
        outcome, lines = self.build()
        self.assertEqual(outcome, 1)
        self.assertIn("without this run's destination", lines[0])

    def test_timeout_goes_to_the_orchestrator(self):
        _, code = self.deliver(f"make -C DemoAppTests slow {self.DESTINATION}")
        old, rounds.RED_TIMEOUT = rounds.RED_TIMEOUT, 1
        self.addCleanup(setattr, rounds, "RED_TIMEOUT", old)
        outcome, lines = self.run_script("build")
        self.assertEqual((outcome, lines[0]), (0, "ok"))
        self.assertIn("red not verified:", lines[-1])
        self.assert_worktree_de_volta(code)

    def test_no_queue_slot_goes_to_the_orchestrator(self):
        _, code = self.deliver(f"make -C DemoAppTests test {self.DESTINATION}")
        with self.in_profile("command_wrapper", self.full_queue()):
            outcome, lines = self.run_script("build")
        self.assertEqual((outcome, lines[0]), (0, "ok"))
        self.assertIn("red not verified: no slot in the wrapper", lines[-1])
        self.assert_worktree_de_volta(code)

    def test_command_with_the_target_test_words_in_order(self):
        ex = rounds.Run(self.run_dir)
        self.assertTrue(rounds.target_test_command(ex, f"cd {self.wt} && make test-x {self.DESTINATION}"))
        self.assertFalse(rounds.target_test_command(ex, f"{self.DESTINATION} make test-x"))
        self.assertFalse(rounds.target_test_command(ex, "make test-x"))


class BuildWithOntologyTest(BuildBase):
    ONTOLOGY = True

    def test_ontology_diff_goes_to_the_orchestrator_with_the_expected_result(self):
        self.write_contract(ontology="- creates: R1\n- changes: R2, R3\n- terms: Foo")
        self.delivery()
        code, lines = self.run_script("build")
        self.assertEqual((code, lines[0]), (0, "ok"))
        self.assertEqual(lines[-1], (
            f"not checked: `make -s ontology-diff BASE={self.base}` in the worktree, exit 0 and created=creates, "
            "changed=changes, retired=retires, terms_changed=terms (creates=R1 changes=R2,R3 retires=- terms=term_Foo), "
            "and `fingerprints_in_base: false` waives it"))

    def test_availability_comes_from_the_note_and_not_from_the_worktree_makefile(self):
        """Without a Makefile in the worktree, the absence of the note `unavailable at base` still calls for the `ontology-diff`."""
        self.assertFalse((self.wt / "Makefile").exists())
        self.delivery()
        self.assertTrue(self.run_script("build")[1][-1].startswith("not checked: `make -s ontology-diff BASE="))

    def test_unavailable_at_base_note_turns_off_the_item_even_with_the_target_in_the_makefile(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z ontology: unavailable at base\n")
        self.write_contract(files=("Sources/", "DemoAppTests/", "Makefile"), ontology="- unavailable at base")
        self.assertEqual(self.run_script("before")[0], 0)
        self.red_test = self.make_commit({"DemoAppTests/ATests.swift": TESTS_TEXT + "func testTres() {}\n"})
        commit = self.make_commit({"Sources/A.swift": "let a = 2\n", "Makefile": "ontology-diff:\n\t@true\n"})
        self.report(commit)
        self.assertEqual(self.run_script("build"), (0, ["ok", NOT_CHECKED]))


class GateCommandTest(Base):
    def gate(self, command: str, *, platform: bool = False):
        project_name = self.run_dir / "project.md"
        lines = [line for line in project_name.read_text().splitlines()
                  if not line.startswith("- gate:") and (platform or not line.startswith("- platform:"))]
        project_name.write_text("\n".join([*lines, f"- gate: {command}"]) + "\n")

    def matches_one(self) -> str:
        ex = rounds.Run(self.run_dir, "gate")
        command = rounds.gate_command(ex)
        self.assertIsNotNone(rounds.expected_gate(ex).fullmatch(rounds.normalize(command)), command)
        return command

    def test_with_platform_replaces_the_placeholder(self):
        self.assertEqual(self.matches_one(), GATE)

    def test_worktree_with_space_is_quoted(self):
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"(?m)^- worktree: .*$", "- worktree: /tmp/a b", run.read_text()))
        self.gate("make -C {WORKTREE} verify")
        self.assertEqual(self.matches_one(), "make -C '/tmp/a b' verify")
        import assemble
        ex = rounds.Run(self.run_dir, "gate", "test")
        with mock.patch.dict(ex.profile, {"test": "make -C {WORKTREE} test"}):
            self.assertEqual(assemble.effective_command(ex, "test"), "make -C '/tmp/a b' test")

    def test_worktree_quoted_according_to_the_profile_quotes(self):
        run = self.run_dir / "run.md"
        text = run.read_text()
        cases = [("make -C {WORKTREE} verify", "/tmp/a'b", 2),
                 ('make -C "{WORKTREE}" verify', "/tmp/a b", 2),
                 ('make -C "{WORKTREE}" verify', '/tmp/a"b $x', 2),
                 ("sh '{WORKTREE}/x.sh'", "/tmp/a'b", 1)]
        for gate, worktree, index in cases:
            with self.subTest(gate=gate, worktree=worktree):
                run.write_text(re.sub(r"(?m)^- worktree: .*$", lambda _: f"- worktree: {worktree}", text))
                self.gate(gate)
                command = self.matches_one()
                expected = worktree + ("/x.sh" if gate.startswith("sh") else "")
                # sh itself is the oracle: shlex does not remove the backslash of `\$` inside double quotes
                word = subprocess.run(["sh", "-c", f'set -- {command}; printf %s "${index + 1}"'],
                                         capture_output=True, text=True, check=True).stdout
                self.assertEqual(word, expected, command)

    def test_without_platform_does_not_replace_the_hyphen(self):
        self.gate("printf -- 'Executed 3 tests\\n'")
        self.assertEqual(self.matches_one(), "printf -- 'Executed 3 tests\\n'")

    def test_effective_gate_note_beats_the_profile(self):
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:08:00Z effective gate: printf -- x\n")
        self.assertEqual(self.matches_one(), "printf -- x")

    def test_worktree_becomes_the_worktree_path_with_and_without_platform(self):
        with self.subTest(platform=True):
            self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' WT={WORKTREE}",
                      platform=True)
            self.assertEqual(self.matches_one(), f"{GATE} WT={self.wt}")
        with self.subTest(platform=False):
            self.gate("ls {WORKTREE}")
            self.assertEqual(self.matches_one(), f"ls {self.wt}")

    def test_base_sha_becomes_the_base_sha_of_run_md(self):
        # on an epic base, the demo-ios gate compares conventions with the run's base, not with origin/main
        self.gate("make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' DDD_BASE_REF={BASE_SHA}",
                  platform=True)
        self.assertEqual(self.matches_one(), f"{GATE} DDD_BASE_REF={self.base}")

    def test_leftover_placeholder_raises_usage(self):
        self.gate("make verify DESTINO={OUTRO}")
        with self.assertRaisesRegex(request.Usage, r"\{OUTRO\}"):
            rounds.gate_command(rounds.Run(self.run_dir, "gate"))


def write_break(run_dir: Path, nn: str = "01", n: int = 1, old: str = "let a = 2", new: str = "let a = 7",
                path: str = "Sources/A.swift") -> str:
    """A patch as QA saves it; returns its line in `## Counterproof`."""
    patch = f"evidence/r{nn}-break-{n}.patch"
    (run_dir / patch).write_text(f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}\n+{new}\n")
    return f"- {BREAK_TEST}; patch: {patch}; testTres\n"


class QaBase(Base):
    def setUp(self):
        super().setUp()
        self.commit = self.make_commit()
        self.write_run_md(phase="qa")
        for name in ("e1", "e2"):
            (self.run_dir / "evidence" / f"r01-{name}.txt").write_text("ok\n")

    def report(self, name: str = "round-01-qa.md", verdict: str = "PASS", table: str | None = None,
                  commands: str | None = None, symptom: str = "", extra: str = "", counterproof: str | None = None,
                  **changes_map) -> Path:
        fields = {"run": RUN_ID, "round": "01", "contract": "contract-r1.md", "commit": self.commit,
                  "verdict": verdict}
        fields.update(changes_map)
        header = "".join(f"- {k}: {v}\n" for k, v in fields.items() if v is not None)
        table = table if table is not None else ("| E1 | PASS | evidence/r01-e1.txt |\n"
                                                    "| E2 | PASS | evidence/r01-e2.txt |\n")
        commands = commands if commands is not None else QA_COMMANDS
        if counterproof is None:
            counterproof = write_break(self.run_dir, name[6:8])
        target = self.run_dir / name
        target.write_text(f"# QA round 01\n{header}\n| Exp | Result | Evidence |\n|---|---|---|\n{table}\n"
                        f"## Commands\n{commands}## Symptom\n{symptom}## Counterproof\n{counterproof}## Observations\n- -\n{extra}")
        return target

    def outcome(self, *extra: str) -> tuple[int, list[str], list[str]]:
        code, lines = self.run_script("qa", *extra)
        self.assertEqual(lines[-1][:12], "not checked:")
        return code, lines[:-1], lines[-1:]


class QaTest(QaBase):
    def test_formal_pass(self):
        self.report()
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines, pending), (0, ["ok", "result: formal PASS"], [NOT_CHECKED]))

    def test_pass_does_not_depend_on_the_gate(self):
        """The canonical gate belongs to the review: the `PASS` holds without a note, without evidence and without citing the log."""
        self.report(commands=f"- {QA_COMMAND}\n")
        self.assertNotIn("gate r01", (self.run_dir / "run.md").read_text())
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_pass_with_backticks_and_bold_in_the_cells_and_the_command(self):
        self.report(verdict="`PASS`", table="| `E1` | **PASS** | `evidence/r01-e1.txt` |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       commands=f"- `{QA_COMMAND.split(' → ')[0]}` → 0; 42 tests\n- `cat {LOG_GATE}` → 0\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def defect(self, *problems: str, **kw):
        code, lines, pending = self.outcome()
        self.assertEqual(code, 1)
        self.assertEqual(lines, [*problems, "result: formal defect"])
        self.assertEqual(pending, [NOT_CHECKED])

    def test_missing_report(self):
        self.defect(f"missing report: {self.run_dir / 'round-01-qa.md'}")

    def test_verdict_not_uppercase(self):
        self.report(verdict="pass")
        self.defect("verdict: 'pass', expected PASS, FAIL or BLOCKED in capitals")

    def test_diverging_run_round_contract(self):
        for field, value, expected in (("run", OTHER, RUN_ID), ("round", "02", "01"),
                                       ("contract", "contract-r2.md", "contract-r1.md")):
            with self.subTest(field):
                self.report(**{field: value})
                self.defect(f"{field}: {value!r}, run.md has {expected!r}")

    def test_commit_other_than_head(self):
        self.report(commit=self.base)
        self.defect(f"commit: {self.base!r}, worktree HEAD is {self.commit}")

    def test_dirty_worktree_after_qa(self):
        self.report()
        self.write_file(self.wt, "junk.txt", "x")
        self.defect("git status --porcelain of the worktree is not empty: ?? junk.txt")

    def test_expectation_without_row_or_not_pass(self):
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.defect("E2: no row in the report table")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | FAIL | evidence/r01-e2.txt |\n")
        self.defect("E2: result 'FAIL', expected 'PASS'")

    def test_evidence_from_another_round_or_missing(self):
        self.report(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defect("E1: evidence 'evidence/r02-e1.txt', expected evidence/r01-<file>")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-missing.txt |\n")
        self.defect(f"E2: missing evidence: {self.run_dir / 'evidence/r01-missing.txt'}")
        self.report(table="| E1 | PASS | evidence/r01-../../x |\n| E2 | PASS | evidence/r01-e2.txt |\n")
        self.defect("E1: evidence 'evidence/r01-../../x', expected evidence/r01-<file>")

    def test_evidence_cell_with_several_files(self):
        """Real case PROJ-310 r03: `evidence/r03-e4.txt, evidence/r03-e4-mutations.txt` in a single cell."""
        (self.run_dir / "evidence" / "r01-e1-mutations.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r01-verify.log").write_text("ok\n")
        self.report(table="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-e1-mutations.txt |\n"
                              "| E2 | PASS | `evidence/r01-e2.txt` evidence/r01-verify.log |\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))
        self.report(table="| E1 | PASS | evidence/r01-e1.txt, evidence/r01-missing.log |\n"
                              "| E2 | PASS | evidence/r01-e2.txt, evidence/r02-other.txt |\n")
        self.defect(f"E1: missing evidence: {self.run_dir / 'evidence/r01-missing.log'}",
                     "E2: evidence 'evidence/r02-other.txt', expected evidence/r01-<file>")

    def test_zero_tests(self):
        self.report(commands=f"{QA_COMMANDS}- make test-x → 0; 0 tests run\n")
        self.defect("mention of zero tests: '- make test-x → 0; 0 tests run'")
        self.report(commands=f"{QA_COMMANDS}- {QA_COMMAND}, 0 tests failed\n- make y → 0; 10 tests\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_swift_testing_zero_tests_with_positive_count(self):
        """`swift test` prints the "0 tests" of the Swift Testing runner when the package only has XCTest; QA
        comments on the line and the reask used to cost ~US$ 0.25 per run. With a positive count in the report, it is not a defect."""
        for line in ('- The line "Test run with 0 tests" from Swift Testing is only the runner; the tests are XCTest.\n',
                      "- swift-testing: 0 tests (no suites)\n"):
            with self.subTest(line=line):
                self.report(extra=line)
                self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_swift_testing_zero_tests_without_positive_count(self):
        """Package with only Swift Testing that ran zero tests: no positive count, still a defect."""
        self.report(commands=f"- make test-file ARQ=ATests → 0\n- checked {LOG_GATE} → 0\n",
                       extra="- Swift Testing: 0 tests\n")
        self.defect("mention of zero tests: '- Swift Testing: 0 tests'")

    def test_swift_testing_zero_tests_with_count_only_outside_commands(self):
        """The count that exempts is that of a command run (`## Commands`); "the contract asks for 2 tests" does not count."""
        self.report(commands=f"- make test-file ARQ=ATests → 0\n- checked {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 tests\n- the contract asks for 2 tests\n")
        self.defect("mention of zero tests: '- SwiftTesting: 0 tests'")
        self.report(commands=f"- make test-file ARQ=ATests → 0; 1 test\n- checked {LOG_GATE} → 0\n",
                       extra="- SwiftTesting: 0 tests\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_fail_and_blocked_ask_for_no_reask(self):
        self.report(verdict="FAIL", table="| E1 | FAIL | evidence/r01-e1.txt |\n| E2 | PASS | evidence/r01-e2.txt |\n",
                       symptom="- E1: testSalvaOffline: does not save without a network\n- baseline: make verify: link error\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines), (1, ["result: FAIL", "fingerprint: E1: testSalvaOffline",
                                                 "fingerprint: baseline: make verify"]))
        self.assertEqual(pending, [NOT_CHECKED])
        self.report(verdict="BLOCKED", symptom="- E1: x: y\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines, pending), (1, ["result: BLOCKED"], [NOT_CHECKED]))

    def test_fail_without_symptom(self):
        self.report(verdict="FAIL")
        self.assertEqual(self.outcome()[:2], (1, ["result: FAIL", "fingerprint: -"]))

    def test_fail_repeats_fingerprint_of_a_previous_round(self):
        self.report(verdict="FAIL", symptom="- E1: testA: old symptom\n- E2: testB: other\n")
        self.write_run_md(round_nn="02", phase="qa")
        (self.run_dir / "round-01-qa-reask.md").write_text(
            "# QA\n- run: x\n- verdict: FAIL\n## Symptom\n- E1: testA: reask\n")
        self.report(name="round-02-qa.md", verdict="FAIL", round="02",
                       symptom="- E1: testA: new symptom\n- E2: testC: different\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines), (1, ["result: FAIL",
                                                "fingerprint: E1: testA; already appeared in the FAIL of round 01",
                                                "fingerprint: E2: testC"]))
        self.assertEqual(pending, ["not checked: equivalence of the symptom with the FAIL of a previous round"])

    def test_previous_pass_round_does_not_count(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n- verdict: PASS\n## Symptom\n- E1: testA: x\n")
        self.write_run_md(round_nn="02", phase="qa")
        self.report(name="round-02-qa.md", verdict="FAIL", round="02", symptom="- E1: testA: y\n")
        self.assertEqual(self.outcome()[:2], (1, ["result: FAIL", "fingerprint: E1: testA"]))

    def test_reask(self):
        self.report(name="round-01-qa-reask.md")
        self.assertEqual(self.outcome("--report", "round-01-qa-reask.md")[:2],
                         (0, ["ok", "result: formal PASS"]))
        self.assertEqual(self.run_script("qa", "--report", "round-01-qa-other.md")[0], 2)

    def test_profile_without_gate_or_missing_contract_exit_2(self):
        self.report()
        (self.run_dir / "contract-r1.md").unlink()
        self.assertEqual(self.run_script("qa")[0], 2)

    def test_never_writes_run_md_or_changes_the_worktree(self):
        self.report()
        run_md = (self.run_dir / "run.md").read_text()
        self.outcome()
        self.assertEqual((self.run_dir / "run.md").read_text(), run_md)
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class CounterproofTest(QaBase):
    """`## Counterproof`: what `qa` requires of the breaks, what `run_breaks` finds and what `review` does with it."""

    MAKEFILE = ("test:\n\t@grep -q 'let a = 2' ../Sources/A.swift || { echo 'testTres failed'; exit 1; }\n"
                "test-weak:\n\t@echo testTres ok\n"
                "test-broken:\n\t@echo 'does not compile'; exit 1\n"
                "test-slow:\n\t@sleep 5\n"
                "test-dirty:\n\t@touch ../junk\n")

    def setUp(self):
        super().setUp()
        self.commit = self.make_commit({"DemoAppTests/Makefile": self.MAKEFILE})

    def line(self, target: str = "test", **kw) -> str:
        return write_break(self.run_dir, **kw).replace("DemoAppTests test ", f"DemoAppTests {target} ")

    def defect(self, counterproof: str, *expected: str):
        self.report(counterproof=counterproof)
        self.assertEqual(self.outcome()[:2], (1, [*expected, "result: formal defect"]))

    def test_section_is_required_when_code_and_tests_change(self):
        self.defect("- -\n", "## Counterproof missing or empty: the delivery changes code and tests; give 1 to 3 breaks "
                    "or `waived — <reason>`")

    def test_not_required_without_a_change_in_tests(self):
        self.git(self.wt, "checkout", "-q", self.base, "--", "DemoAppTests/ATests.swift")
        self.git(self.wt, "rm", "-q", "DemoAppTests/Makefile")
        self.git(self.wt, "commit", "-q", "-m", "only code")
        self.commit = self.git(self.wt, "rev-parse", "HEAD")
        self.report(counterproof="- -\n")
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))

    def test_waiver_goes_to_the_orchestrator(self):
        self.report(counterproof="- waived — only documentation\n")
        code, lines, pending = self.outcome()
        self.assertEqual((code, lines), (0, ["ok", "result: formal PASS"]))
        self.assertIn("counterproof waived by QA: only documentation", pending[0])

    def test_break_that_does_not_serve_is_a_defect(self):
        patch = "evidence/r01-break-1.patch"
        self.defect(self.line(old="let a = 5"), f"Counterproof: {patch} does not apply at the HEAD")
        self.defect(self.line(path="DemoAppTests/ATests.swift", old="import XCTest", new="import Other"),
                    f"Counterproof: {patch} does not apply at the HEAD")
        self.defect("- false; patch: evidence/r02-break-1.patch; testTres\n",
                    "Counterproof: 'false' is not the profile's test (make <alvo> SIM_DESTINATION="
                    "'platform=iOS Simulator,name={SIMULATOR}')",
                    "Counterproof: evidence/r02-break-1.patch missing or from another round")
        self.defect(self.line().replace(RUN_ID, "other"), "Counterproof: \"make -C DemoAppTests test SIM_DESTINATION="
                    "'platform=iOS Simulator,name=fire-other'\" without this run's destination "
                    f"({RUN_ID} or the UDID recorded in environment.md)")
        self.defect("".join(self.line(n=n) for n in range(1, 5)), "Counterproof: 4 breaks, at most 3")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")

    def test_break_in_a_test_file_is_a_defect(self):
        self.commit = self.make_commit({"DemoAppTests/One.swift": "one\n"})
        self.defect(self.line(path="DemoAppTests/One.swift", old="one", new="two"),
                    "Counterproof: evidence/r01-break-1.patch touches files that are not code of the delivery: "
                    "DemoAppTests/One.swift")

    def run_breaks(self, *lines: str) -> list[str]:
        self.report(counterproof="".join(lines))
        results = rounds.run_breaks(rounds.Run(self.run_dir))
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD"), self.commit)
        self.assertEqual(rounds.break_results(rounds.Run(self.run_dir), self.commit), results)
        return [f"{name}: {outcome.split(';')[0]}" for name, outcome in results]

    def test_caught_survived_and_inconclusive(self):
        self.assertEqual(self.run_breaks(self.line(), self.line("test-weak", n=2), self.line("test-broken", n=3)),
                         ["break-1: caught", "break-2: survived",
                          "break-3: inconclusive: the command failed without citing the test"])
        self.assertIn("testTres failed", (self.run_dir / "evidence/r01-break-1.txt").read_text())
        self.assertEqual(rounds.break_results(rounds.Run(self.run_dir), self.base), [])

    def test_timeout_and_patch_that_no_longer_applies_are_inconclusive(self):
        with mock.patch.object(rounds, "RED_TIMEOUT", 1):
            self.assertEqual(self.run_breaks(self.line("test-slow"), self.line(n=2, old="let a = 5")),
                             ["break-1: inconclusive: more than 1 s",
                              "break-2: inconclusive: the patch does not apply at the HEAD"])

    def test_no_slot_and_dirty_worktree_leave_no_result(self):
        self.report(counterproof=self.line())
        with self.in_profile("command_wrapper", self.full_queue()), self.assertRaisesRegex(request.Usage, "no slot"):
            rounds.run_breaks(rounds.Run(self.run_dir))
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.report(counterproof=self.line("test-dirty"))
        with self.assertRaisesRegex(request.Usage, "worktree changed by the counterproof"):
            rounds.run_breaks(rounds.Run(self.run_dir))
        self.assertFalse((self.run_dir / "evidence/r01-counterproof.txt").exists())

    def test_review_needs_a_blocking_finding_for_a_survivor(self):
        self.run_breaks(self.line("test-weak"))
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("\n## Notes", f"- last validated commit: {self.commit}\n"
                                               "- next action: await Reviewer review-01 (full)\n\n## Notes", 1))
        row = "| F1 | {} | DemoAppTests/ATests.swift:1 | break-1: no assertion | assert the value |\n"
        for severity, code in (("minor", 1), ("blocking", 0)):
            (self.run_dir / "review-01.md").write_text(row.format(severity))
            outcome, lines = self.run_script("review")
            self.assertEqual(outcome, code, lines)
        (self.run_dir / "review-01.md").write_text("no findings\n")
        self.assertEqual(self.run_script("review")[1][0],
                         "break-1 survived in the counterproof and no blocking finding cites it")


class MergedTest(Base):
    """`rounds.py merged`: the branch was deleted by the merge and the base proves the publication."""

    def setUp(self):
        super().setUp()
        self.origin = self.repo.parent / "origin.git"
        self.git(self.repo, "clone", "-q", "--bare", str(self.repo), str(self.origin))
        self.git(self.repo, "remote", "add", "origin", str(self.origin))
        self.make_commit()
        self.commit = self.make_commit({"Sources/B.swift": "let b = 1\n"})
        self.validated(self.commit)
        # another delivery reaches the base first
        self.other = self.repo.parent / "other"
        self.git(self.repo, "clone", "-q", str(self.origin), str(self.other))
        self.publish("Sources/C.swift")

    def validated(self, commit: str):
        self.write_run_md()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("\n## Notes", f"- last validated commit: {commit}\n\n## Notes", 1))

    def publish(self, path: str | None = None):
        if path:
            self.write_file(self.other, path, "x\n")
            self.git(self.other, "add", "-A")
            self.git(self.other, "commit", "-q", "-m", path)
        self.git(self.other, "push", "-q", "origin", "main")
        return self.git(self.other, "rev-parse", "HEAD")

    def merge(self, *options: str) -> str:
        self.git(self.other, "fetch", "-q", str(self.repo), "feat/x")
        self.git(self.other, "merge", "-q", *options, "FETCH_HEAD")
        if "--squash" in options:
            self.git(self.other, "commit", "-q", "-m", "squash")
        return self.publish()

    def test_not_merged(self):
        code, lines = self.run_script("merged")
        self.assertEqual((code, len(lines)), (1, 1))
        self.assertIn("neither", lines[0])

    def test_merge_commit(self):
        sha = self.merge("--no-ff", "-m", "merge")
        self.assertEqual(self.run_script("merged"), (0, ["ok", f"merged: {sha} (origin/main contains {self.commit})"]))

    def test_squash_followed_by_another_commit(self):
        sha = self.merge("--squash")
        self.publish("Sources/D.swift")
        self.assertEqual(self.run_script("merged"),
                         (0, ["ok", f"merged: {sha} (same patch-id as {self.base}..{self.commit})"]))

    def test_partial_squash_is_not_proof(self):
        self.validated(self.make_commit({"Sources/E.swift": "let e = 1\n"}))
        self.git(self.other, "fetch", "-q", str(self.repo), "feat/x")
        self.git(self.other, "cherry-pick", self.commit)
        self.publish()
        self.assertEqual(self.run_script("merged")[0], 1)

    def test_run_without_a_delivery_is_not_proof(self):
        self.validated(self.base)
        self.assertEqual(self.run_script("merged")[0], 1)

    def test_unreachable_remote_is_not_proof(self):
        self.merge("--no-ff", "-m", "merge")
        self.git(self.repo, "remote", "set-url", "origin", str(self.origin) + "-gone")
        code, lines = self.run_script("merged")
        self.assertEqual(code, 1)
        self.assertIn("fetch", lines[0])


class SubmitTest(Base):
    """`rounds.py submit`: the handoff only appears with the gate at 0 and a review, both at the validated `HEAD`."""

    def setUp(self):
        super().setUp()
        self.commit = self.validated = self.make_commit()
        self.gate()
        self.review()
        self.qa_report()

    def qa_report(self, name: str = "round-01-qa.md", nn: str = "01", verdict: str = "PASS", commit: str | None = None,
                  contract: str = "contract-r1.md"):
        for e in ("e1", "e2"):
            (self.run_dir / "evidence" / f"r{nn}-{e}.txt").write_text("ok\n")
        (self.run_dir / name).write_text(
            f"# QA\n- run: {RUN_ID}\n- round: {nn}\n- contract: {contract}\n- commit: {commit or self.commit}\n"
            f"- verdict: {verdict}\n\n| E1 | {verdict} | evidence/r{nn}-e1.txt |\n| E2 | PASS | evidence/r{nn}-e2.txt |\n"
            f"## Commands\n- {QA_COMMAND}\n## Symptom\n" + ("- E1: testUm: x\n" if verdict == "FAIL" else ""))

    def test_without_the_qa_pass(self):
        (self.run_dir / "round-01-qa.md").unlink()
        self.defect(f"no QA report with the PASS of the worktree HEAD {self.commit}")
        self.qa_report(commit=self.base)
        self.defect(f"no QA report with the PASS of the worktree HEAD {self.commit}")
        self.qa_report(verdict="FAIL")
        self.defect("QA r01: result: FAIL", "QA r01: fingerprint: E1: testUm")
        self.qa_report()
        (self.run_dir / "evidence" / "r01-e2.txt").unlink()
        self.defect(f"QA r01: E2: missing evidence: {self.run_dir / 'evidence/r01-e2.txt'}")

    def test_qa_reask_wins(self):
        self.qa_report(contract="other.md")
        self.defect("QA r01: contract: 'other.md', run.md has 'contract-r1.md'")
        self.qa_report("round-01-qa-reask.md")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def test_quick_fix_rests_on_the_pass_before_it(self):
        passed, self.commit = self.commit, self.make_commit({"Sources/A.swift": "let a = 9\n"})
        self.validated = self.commit
        self.gate()
        self.review()
        self.defect(f"no QA report with the PASS of the worktree HEAD {self.commit}")
        with (self.run_dir / "run.md").open("a") as run:
            run.write(f"- 2026-11-13T19:41:00Z quick fix r01: {passed}..{self.commit}\n")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def test_abandoned_adjustment_rests_on_the_pass_of_the_earlier_round(self):
        self.qa_report("round-02-qa.md", "02", "FAIL", commit=self.base, contract="contract-r2.md")
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 02").replace("contract-r1.md", "contract-r2.md")
                       .replace("gate r01", "gate r02"))
        (self.run_dir / "evidence/r01-gate-orchestrator.txt").rename(self.run_dir / "evidence/r02-gate-orchestrator.txt")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def gate(self, code: str = "0", note: str | None = "gate r01", log: str | None = "ok\n",
             commit: str | None = "HEAD", command: str | None = GATE):
        """The Orchestrator's gate (`modes/review.md`): the note in `## Notes` and the round's evidence, which starts
        with `commit: <SHA>` and `$ <command>`; `log=""` writes the empty file and `log=None` does not write it."""
        file = self.run_dir / "evidence" / "r01-gate-orchestrator.txt"
        file.unlink(missing_ok=True)
        self.write_run_md(phase="review")  # restarts `## Notes`, without the note of the previous gate
        run_file = self.run_dir / "run.md"
        run_file.write_text(run_file.read_text().replace(
            "\n## Notes", f"- last validated commit: {self.validated}\n\n## Notes", 1))
        if log:
            header = (f"commit: {self.commit if commit == 'HEAD' else commit}\n" if commit else "")
            file.write_text(header + (f"$ {command}\n" if command else "") + log)
        elif log is not None:
            file.write_text("")
        if note is not None:
            with (self.run_dir / "run.md").open("a") as run:
                run.write(f"- 2026-11-13T19:40:00Z {note}: {code}\n")

    def review(self, name: str = "review-01.md", commit: str | None = None):
        (self.run_dir / name).write_text(f"# Review\n- commit: {commit or self.commit}\n- verdict: APPROVE\n")

    def defect(self, *problems: str):
        code, lines = self.run_script("submit")
        self.assertEqual((code, lines), (1, list(problems)))

    def test_gate_and_review_at_head_allow(self):
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def test_without_review(self):
        (self.run_dir / "review-01.md").unlink()
        self.defect("no review-NN.md: submission requires a review")

    def test_review_of_another_commit(self):
        self.review(commit=self.base)
        self.defect(f"review-01.md is from commit {self.base!r}, worktree HEAD is {self.commit}")

    def test_the_last_review_counts_and_the_retry_wins(self):
        self.review(commit=self.base)
        self.review("review-01-retry.md")
        self.assertEqual(self.run_script("submit")[0], 0)
        self.review("review-02.md", commit=self.base)
        self.defect(f"review-02.md is from commit {self.base!r}, worktree HEAD is {self.commit}")

    def test_new_commit_after_the_review_refuses(self):
        old_file, new = self.commit, self.make_commit({"Sources/A.swift": "let a = 9\n"})
        self.defect(f"Orchestrator gate with commit {old_file!r}, worktree HEAD is {new}",
                     f"last validated commit {old_file!r}, worktree HEAD is {new}",
                     f"review-01.md is from commit {old_file!r}, worktree HEAD is {new}",
                     f"no QA report with the PASS of the worktree HEAD {new}")

    def test_dirty_worktree(self):
        self.write_file(self.wt, "junk.txt", "x")
        self.defect("git status --porcelain of the worktree is not empty: ?? junk.txt")

    def test_missing_orchestrator_gate(self):
        file = self.run_dir / "evidence" / "r01-gate-orchestrator.txt"
        self.gate(note=None)
        self.defect("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(log=None)
        self.defect(f"Orchestrator gate without {file} (missing or empty)")
        self.gate(log="")
        self.defect(f"Orchestrator gate without {file} (missing or empty)")
        self.gate(note=None, log=None)
        self.defect("Orchestrator gate without the note `gate r01: <code>` in ## Notes",
                     f"Orchestrator gate without {file} (missing or empty)")

    def test_nonzero_orchestrator_gate_is_not_valid(self):
        self.gate(code="2")  # the last note of the round counts
        self.defect("Orchestrator gate → code 2, expected 0")
        self.gate(code="0")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def test_gate_note_from_an_old_run_and_from_another_round(self):
        self.gate(note="gate reexecutado r01")  # the note of the old re-execution does not count as the gate's
        self.defect("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(note="gate r02")  # the note of another round does not count
        self.defect("Orchestrator gate without the note `gate r01: <code>` in ## Notes")
        self.gate(note="effective gate", code=GATE)  # another note, not the gate's
        self.defect("Orchestrator gate without the note `gate r01: <code>` in ## Notes")

    def test_gate_log_test_count_is_left_to_the_reviewer(self):
        """The real log mixes counters (xcsift, Swift Testing, empty bundle): the script does not scan it."""
        self.gate(log="✔ Test run with 0 tests passed after 0.001 seconds.\npassed_tests: 1891\n")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))

    def test_gate_of_another_head(self):
        """The evidence carries the SHA of the HEAD evaluated: a gate of another commit does not count."""
        self.gate(commit=self.base)
        self.defect(f"Orchestrator gate with commit {self.base!r}, worktree HEAD is {self.commit}")
        self.gate(commit=None)
        self.defect("Orchestrator gate without the line `commit: <SHA>` in the evidence")

    def test_gate_with_command_or_destination_of_another_run(self):
        """From the gate removed from QA: the command of the evidence is the run's `gate`, with its destination."""
        self.gate(command="make verify-lite")
        self.defect("Orchestrator gate with command 'make verify-lite', expected the run's gate")
        self.gate(command=None)
        self.defect("Orchestrator gate without the line `$ <command>` in the evidence")
        self.gate(command=GATE.replace(RUN_ID, OTHER))
        self.defect(f"Orchestrator gate with destination 'fire-{OTHER}', which is not from this run "
                     f"({RUN_ID} or the UDID recorded in environment.md)")
        self.gate(command=GATE.replace(f"name=fire-{RUN_ID}", f"id={UDID}"))
        self.defect("Orchestrator gate with command "
                     f"{GATE.replace(f'name=fire-{RUN_ID}', f'id={UDID}')!r}, expected the run's gate")

    def test_gate_destination_may_be_a_resource_field_value(self):
        """The destination `environment.md` records for the run (here the UDID) counts like the RUN_ID."""
        (self.run_dir / "environment.md").write_text(f"- worktree: {self.wt}\n- simulator: {UDID}\n- teardown: x\n")
        self.gate(command=GATE.replace(f"fire-{RUN_ID}", UDID))
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))
        self.gate(command=GATE.replace(f"fire-{RUN_ID}", OTHER_UDID))
        self.defect(f"Orchestrator gate with destination {OTHER_UDID!r}, which is not from this run "
                     f"({RUN_ID} or the UDID recorded in environment.md)")

    def test_effective_gate_of_the_note_replaces_the_profile_one(self):
        self.gate(command="make verify-lite")
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-13T19:41:00Z effective gate: make verify-lite\n")
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))


class ReducedQaTest(QaBase):
    """Reduced QA (stage 5): round 02 only changes tests on top of the commit with the `PASS` of round 01."""

    def setUp(self):
        super().setUp()
        self.report()  # PASS of r01 at the validated commit
        self.previous = self.commit
        self.new = self.make_commit({"DemoAppTests/ATests.swift": TESTS_TEXT + "func testQuatro() {}\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        (self.run_dir / "evidence" / "r02-discriminates.txt").write_text("without the substance it fails; with the substance it passes\n")
        self.prepare()

    def prepare(self, note: str | None = None, contract: str = "contract-r1.md"):
        """Run in r02 with the Orchestrator's gate (r02) and the note of the reduced QA."""
        notes = note if note is not None else f"- 2026-11-14T10:00:00Z reduced qa r02: {self.previous}..{self.new}\n"
        self.write_run_md(round_nn="02", phase="qa")
        text = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contract)
        (self.run_dir / "run.md").write_text(text + notes + "- 2026-11-14T10:05:00Z gate r02: 0\n")
        (self.run_dir / "evidence" / "r02-gate-orchestrator.txt").write_text(f"commit: {self.new}\n$ {GATE}\nok\n")

    def reduced(self, table: str | None = None, **changes_map):
        table = table if table is not None else ("| E1 | PASS | evidence/r02-e1.txt |\n"
                                                    "| E2 | PASS | inherited r01 |\n")
        self.report("round-02-qa.md", table=table, commands=QA_COMMANDS.replace("r01", "r02"),
                       **{"round": "02", "commit": self.new, **changes_map})

    def defect(self, *expected_ones: str):
        code, lines = self.run_script("qa")
        self.assertEqual(code, 1)
        self.assertEqual(lines[-2], "result: formal defect")
        for expected in expected_ones:
            self.assertIn(expected, lines)

    def test_formal_pass_with_inherited_expectation(self):
        self.reduced()
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_inherited_without_the_note(self):
        self.prepare(note="")
        self.reduced()
        self.defect("reduced qa: without the note `reduced qa r02: <previous SHA>..<SHA>` in ## Notes")

    def test_diff_that_touches_production(self):
        self.new = self.make_commit({"Sources/A.swift": "let a = 3\n"})
        self.prepare()
        self.reduced()
        self.defect("reduced qa: the diff touches files outside test_paths: Sources/A.swift")

    def test_without_counterproof(self):
        (self.run_dir / "evidence" / "r02-discriminates.txt").unlink()
        self.reduced()
        code, lines = self.run_script("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("reduced qa: missing or empty counterproof") for l in lines))

    def test_no_expectation_with_its_own_evidence(self):
        self.reduced(table="| E1 | PASS | inherited r01 |\n| E2 | PASS | inherited r01 |\n")
        self.defect("reduced qa: no expectation with evidence from the round itself")

    def test_inherited_from_a_round_without_inherited_pass(self):
        self.reduced(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | inherited r03 |\n")
        self.defect("E2: inherited from r03, but the inherited PASS is r01's")

    def test_inherited_expectation_without_pass_in_the_source_round(self):
        self.commit = self.previous
        self.report(table="| E1 | PASS | evidence/r01-e1.txt |\n")
        self.reduced()
        self.defect("E2: no PASS in r01")

    def test_note_that_does_not_end_at_head(self):
        self.prepare(note=f"- 2026-11-14T10:00:00Z reduced qa r02: {self.previous}..{self.previous}\n")
        self.reduced()
        code, lines = self.run_script("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith(f"reduced qa: the note ends at {self.previous}") for l in lines))

    def test_starting_point_without_pass_report(self):
        self.prepare(note=f"- 2026-11-14T10:00:00Z reduced qa r02: {self.base}..{self.new}\n")
        self.reduced()
        self.defect(f"reduced qa: no PASS report of a previous round with commit {self.base}")

    def test_contract_changed_since_the_inherited_pass(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.prepare(contract="contract-r2.md")
        self.reduced(contract="contract-r2.md")
        self.defect("reduced qa: the contract changed since the inherited PASS")

    def test_without_inherited_the_round_follows_the_full_qa(self):
        (self.run_dir / "evidence" / "r02-e2.txt").write_text("ok\n")
        self.reduced(table="| E1 | PASS | evidence/r02-e1.txt |\n| E2 | PASS | evidence/r02-e2.txt |\n")
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))


class ProportionalQaTest(QaBase):
    """Proportional QA (stage 5, step 7): round 02 fixes a minor finding of review-01 on top of the `PASS` of r01."""

    ADJUST = '- 2026-12-08T10:00:00Z adjustment review-01: "fix F1"\n'
    INHERITANCE = "- E2: the diff only touches Sources/A.swift, outside the flow of E2\n"

    def setUp(self):
        super().setUp()
        self.report()  # PASS of r01 at the validated commit
        self.previous = self.commit
        self.new = self.make_commit({"Sources/A.swift": "let a = 3\n"})
        (self.run_dir / "evidence" / "r02-e1.txt").write_text("ok\n")
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n")
        self.prepare()

    def review(self, lines: str):
        (self.run_dir / "review-01.md").write_text(
            f"# Review 01\n- run: {RUN_ID}\n- review: 01\n- commit: {self.previous}\n- verdict: REQUEST-CHANGES\n\n"
            f"| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n{lines}")

    def prepare(self, note: str | None = None, decision: str | None = None, round_nn: str = "02",
                 contract: str = "contract-r1.md"):
        notes = note if note is not None else (
            f"- 2026-12-08T10:01:00Z proportional qa r{round_nn}: {self.previous}..{self.new} (review-01)\n")
        self.write_run_md(round_nn=round_nn, phase="qa")
        text = (self.run_dir / "run.md").read_text().replace("contract-r1.md", contract)
        (self.run_dir / "run.md").write_text(text + notes + f"- 2026-12-08T10:05:00Z gate r{round_nn}: 0\n\n"
                                             "## Decisions\n" + (self.ADJUST if decision is None else decision))
        (self.run_dir / "evidence" / f"r{round_nn}-gate-orchestrator.txt").write_text(
            f"commit: {self.new}\n$ {GATE}\nok\n")

    def proportional(self, table: str | None = None, inheritance: str | None = None, round_nn: str = "02", **changes_map):
        table = table if table is not None else (f"| E1 | PASS | evidence/r{round_nn}-e1.txt |\n"
                                                    "| E2 | PASS | inherited r01 |\n")
        self.report(f"round-{round_nn}-qa.md", table=table, commands=QA_COMMANDS.replace("r01", f"r{round_nn}"),
                       extra="\n## Inheritance\n" + (self.INHERITANCE if inheritance is None else inheritance),
                       **{"round": round_nn, "commit": self.new, **changes_map})

    def defect(self, *expected_ones: str):
        code, lines = self.run_script("qa")
        self.assertEqual(code, 1, lines)
        self.assertEqual(lines[-2], "result: formal defect")
        for expected in expected_ones:
            self.assertIn(expected, lines)

    def test_formal_pass_with_production_fix(self):
        self.proportional()
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_inherited_without_line_in_inheritance(self):
        self.proportional(inheritance="")
        self.defect("proportional qa: E2 inherited without a reason in ## Inheritance")

    def test_inheritance_without_reason(self):
        self.proportional(inheritance="- E2:\n")
        self.defect("proportional qa: E2 inherited without a reason in ## Inheritance")

    def test_selected_blocking_finding(self):
        self.review("| F1 | blocking | Sources/A.swift:1 | x | y |\n")
        self.proportional()
        self.defect("proportional qa: the selection of review-01 includes blocking")

    def test_blocking_in_the_singular_does_not_select(self):
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01: "fix F1 (it is not blocking)"\n')
        self.proportional()
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_inheritance_with_id_in_backticks(self):
        self.proportional(inheritance="- `E2`: the diff only touches Sources/A.swift\n")
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_selection_by_text_with_blocking_findings(self):
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n| F2 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01: "Fix all the blocking"\n')
        self.proportional()
        self.defect("proportional qa: the selection of review-01 includes blocking")

    def test_the_last_adjustment_decision_counts(self):
        self.review("| F1 | minor | Sources/A.swift:1 | x | y |\n| F2 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T09:00:00Z adjustment review-01: "fix F2"\n' + self.ADJUST)
        self.proportional()
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_without_adjustment_decision(self):
        self.prepare(decision="")
        self.proportional()
        self.defect("proportional qa: without the decision `adjustment review-01` in ## Decisions")

    def test_nonexistent_review(self):
        (self.run_dir / "review-01.md").unlink()
        self.proportional()
        self.defect("proportional qa: missing review-01.md")

    def test_review_retry_beats_the_base_name(self):
        (self.run_dir / "review-01-retry.md").write_text(
            (self.run_dir / "review-01.md").read_text().replace("| F1 | minor |", "| F1 | blocking |"))
        self.proportional()
        self.defect("proportional qa: the selection of review-01 includes blocking")

    def test_only_the_retry_exists(self):
        (self.run_dir / "review-01.md").rename(self.run_dir / "review-01-retry.md")
        self.proportional()
        self.assertEqual(self.run_script("qa"), (0, ["ok", "result: formal PASS", NOT_CHECKED]))

    def test_selection_without_ids(self):
        self.review("| F1 | blocking | Sources/A.swift:1 | x | y |\n")
        self.prepare(decision='- 2026-12-08T10:00:00Z adjustment review-01 (pilot): "Fix a selection"\n')
        self.proportional()
        self.defect("proportional qa: the selection of review-01 reaches no finding")

    def test_later_adjustment_from_another_origin(self):
        self.prepare(decision=self.ADJUST + '- 2026-12-08T11:00:00Z adjustment final (pilot): "fix the text"\n')
        self.proportional()
        self.defect("proportional qa: the last adjustment decision is `adjustment final`, not `adjustment review-01`")

    def test_fail_after_the_inherited_pass(self):
        self.report("round-02-qa.md", verdict="FAIL", round="02", commit=self.new)
        self.prepare(round_nn="03")
        self.proportional(round_nn="03")
        self.defect("proportional qa: FAIL in r02 after the PASS inherited from r01")

    def test_diff_with_test_requires_counterproof(self):
        self.new = self.make_commit({"DemoAppTests/ATests.swift": TESTS_TEXT + "func testQuatro() {}\n"})
        self.prepare()
        self.proportional()
        code, lines = self.run_script("qa")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("proportional qa: missing or empty counterproof") for l in lines), lines)

    def test_contract_changed(self):
        (self.run_dir / "contract-r2.md").write_text((self.run_dir / "contract-r1.md").read_text())
        self.prepare(contract="contract-r2.md")
        self.proportional(contract="contract-r2.md")
        self.defect("proportional qa: the contract changed since the inherited PASS")

    def test_without_the_round_note(self):
        self.prepare(note=f"- 2026-12-08T10:01:00Z proportional qa r03: {self.previous}..{self.new} (review-01)\n")
        self.proportional()
        self.defect("reduced qa: without the note `reduced qa r02: <previous SHA>..<SHA>` in ## Notes")


class ObstaclesTest(Base):
    def report(self, name: str, *lines: str):
        body = "".join(f"- {l}\n" for l in lines) or "-\n"
        (self.run_dir / name).write_text(f"# Round\n- run: {RUN_ID}\n## Obstacles\n{body}## Observations\n- -\n")

    def obstacles(self, role: str) -> tuple[int, list[str]]:
        return self.run_script("obstacles", role)

    def test_round_01_prints_only_hyphen(self):
        self.report("round-01-build.md", "make x → error; workaround: y; source: z")
        self.assertEqual(self.obstacles("Developer"), (0, ["-"]))
        self.assertEqual(self.obstacles("QA"), (0, ["-"]))

    def test_round_03_brings_previous_rounds_without_duplicates_most_recent_first(self):
        self.write_run_md(round_nn="03")
        self.report("round-01-qa.md", "old → a", "repeated → b", "none", "-")
        self.report("round-02-qa.md", "new → c", "repeated → b")
        self.report("round-03-qa.md", "in force → d")
        self.assertEqual(self.obstacles("QA"), (0, ["- new → c", "- repeated → b", "- old → a"]))

    def test_retry_report_wins(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-qa.md", "original → a")
        self.report("round-01-qa-reask.md", "redone → b")
        self.assertEqual(self.obstacles("QA"), (0, ["- redone → b"]))

    def test_cap_of_ten_lines(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-qa.md", *[f"step {i} → error" for i in range(15)])
        code, lines = self.obstacles("QA")
        self.assertEqual((code, len(lines)), (0, 10))
        self.assertEqual(lines[0], "- step 0 → error")

    def test_developer_discards_and_counts_expectations_id_and_run_dir(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-build.md", "test of E2 fails → x", f"opens {self.run_dir}/a → y", "make z → w")
        self.assertEqual(self.obstacles("Developer"), (0, ["- make z → w", "discarded: 2"]))

    def test_qa_keeps_line_with_expectations_id(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-qa.md", "E1 does not run → x")
        self.assertEqual(self.obstacles("QA"), (0, ["- E1 does not run → x"]))

    def test_roles_do_not_mix(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-build.md", "do build → a")
        self.report("round-01-qa.md", "do qa → b")
        self.assertEqual(self.obstacles("Developer"), (0, ["- do build → a"]))
        self.assertEqual(self.obstacles("QA"), (0, ["- do qa → b"]))

    def test_line_starting_with_none_is_ignored(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-qa.md", "None.", "NONE today", "none; all good", "real → error",
                       "None of the simulators free → simctl failed")
        self.assertEqual(self.obstacles("QA"),
                         (0, ["- real → error", "- None of the simulators free → simctl failed"]))

    def test_qa_discards_and_counts_line_the_request_would_refuse(self):
        self.write_run_md(round_nn="02")
        self.report("round-01-qa.md", "cites contract-r2.md → x", "placeholder {DEVICE} → y", "real → error")
        self.assertEqual(self.obstacles("QA"), (0, ["- real → error", "discarded: 2"]))

    def test_previous_report_not_utf8_exits_2(self):
        self.write_run_md(round_nn="02")
        (self.run_dir / "round-01-qa.md").write_bytes(b"## Obst\xc3\xa1culos\n- \xff\n")
        self.assertEqual(self.obstacles("QA")[0], 2)

    def test_wrong_usage_and_unreadable_run_md_exit_2(self):
        self.assertEqual(self.run_script("obstacles", "Orchestrator")[0], 2)
        self.assertEqual(self.run_script("obstacles")[0], 2)
        (self.run_dir / "run.md").unlink()
        self.assertEqual(self.obstacles("QA")[0], 2)


class QaAppearanceTest(QaBase):
    """Informative visual acceptance: with the `class` column in the contract, `qa` computes the round's measurements and compares them
    with QA's verdict, without changing the result."""

    TABLE = ("## Context\n| mode | element | property | class | value | source |\n| --- | --- | --- | --- | --- | --- |\n"
              "| all | A | height | fixed | 50 | t |\n\n- variants: -\n")

    def measurements(self, height: float = 50, commit: str | None = None):
        data = {"format": "fire-measurements/1", "commit": commit or self.commit, "platform": "ios", "variant": {},
                 "screen": {"width": 400, "height": 800}, "safe_area": {"top": 50, "base": 30},
                 "elements": {"A": {"frame": [16, 400, 368, height], "role": "control"}}}
        (self.run_dir / "evidence" / "r01-measurements-padrao.json").write_text(json.dumps(data))

    def with_table(self):
        contract = self.run_dir / "contract-r1.md"
        contract.write_text(contract.read_text().replace("## Expectations", self.TABLE + "## Expectations"))

    def test_without_class_column_prints_nothing(self):
        self.report()
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS"]))
        self.assertFalse((self.run_dir / "round-01-qa-appearance.txt").exists())

    def test_approved(self):
        self.with_table()
        self.measurements()
        self.report()
        self.assertEqual(self.outcome()[:2], (0, ["ok", "result: formal PASS",
                                                    "appearance: validator approved; QA PASS (informative)"]))

    def test_divergence_does_not_fail(self):
        self.with_table()
        self.measurements(height=60)
        self.report()
        code, lines, _ = self.outcome()
        self.assertEqual(code, 0)
        self.assertEqual(lines[:2], ["ok", "result: formal PASS"])
        self.assertIn("measured 60.0, expected 50.0", lines[2])
        self.assertEqual(lines[3:], ["appearance: validator failed; QA PASS (informative)",
                                      "appearance: divergence: QA PASS with a failed or unmeasured row"])
        record_text = (self.run_dir / "round-01-qa-appearance.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(record_text, lines[2:])

    def test_commit_of_another_round_and_without_file(self):
        self.with_table()
        self.measurements(commit="f" * 40)
        self.report(verdict="FAIL", symptom="- E1: x: y\n")
        lines = self.outcome()[1]
        self.assertTrue(any("commit 'ffff" in l for l in lines), lines)
        self.assertEqual(lines[-1], "appearance: validator failed; QA FAIL (informative)")
        (self.run_dir / "evidence" / "r01-measurements-padrao.json").unlink()
        self.assertIn("appearance: no measurements file", self.outcome()[1])


class ReviewTest(Base):
    """`rounds.py review`: every `Location` of `review-NN.md` cites a `path:line` that exists at the validated commit."""

    def prepare(self, locations: list[str]) -> str:
        commit = self.make_commit()
        run = (self.run_dir / "run.md").read_text()
        (self.run_dir / "run.md").write_text(
            run.replace("- phase: build", "- phase: review").replace(
                "\n## Notes", f"- last validated commit: {commit}\n- next action: await Reviewer review-01 (full)\n\n## Notes", 1))
        lines = "".join(f"| F{i} | minor | {loc} | x | y |\n" for i, loc in enumerate(locations, 1))
        (self.run_dir / "review-01.md").write_text(
            "# Review 01\n- verdict: REQUEST-CHANGES\n\n| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n"
            + lines)
        return commit

    def test_existing_citation_passes(self):
        self.prepare(["Sources/A.swift:1", "`DemoAppTests/ATests.swift:2-3`", "Sources/A.swift:1; Sources/A.swift:1"])
        code, output = self.run_script("review")
        self.assertEqual((code, output[0]), (0, "ok"), output)

    def test_path_with_spaces_passes(self):
        self.write_file(self.wt, "Demo App/My File.swift", "let a = 1\nlet b = 2\n")
        self.prepare(["Demo App/My File.swift:1", "`Demo App/My File.swift:1-2`; Demo App/My File.swift:2"])
        code, output = self.run_script("review")
        self.assertEqual((code, output[0]), (0, "ok"), output)

    def test_path_with_spaces_still_needs_an_existing_file_and_line(self):
        self.write_file(self.wt, "Demo App/My File.swift", "let a = 1\n")
        self.prepare(["Demo App/My File.swift:9", "see Demo App/My File.swift:1", "Demo App/My File.swift"])
        code, output = self.run_script("review")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("F1: Demo App/My File.swift:9 is outside the file") for l in output), output)
        self.assertTrue(any(l.startswith("F2: see Demo App/My File.swift does not exist") for l in output), output)
        self.assertTrue(any(l.startswith("F3: Location without path:line") for l in output), output)

    def test_location_without_line_missing_file_and_line_outside_fail(self):
        self.prepare(["Sources/A.swift", "Sources/Missing.swift:1", "Sources/A.swift:99"])
        code, output = self.run_script("review")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("F1: Location without path:line") for l in output), output)
        self.assertTrue(any(l.startswith("F2: Sources/Missing.swift does not exist") for l in output), output)
        self.assertTrue(any(l.startswith("F3: Sources/A.swift:99 is outside the file") for l in output), output)

    def test_retry_reads_the_retry_report_and_refuses_another_name(self):
        self.prepare(["Sources/A.swift"])
        (self.run_dir / "review-01-retry.md").write_text(
            "| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n| F1 | minor | Sources/A.swift:1 | x | y |\n")
        self.assertEqual(self.run_script("review", "--report", "review-01-retry.md")[0], 0)
        self.assertEqual(self.run_script("review", "--report", "review-02.md")[0], 2)

    def test_without_reviewer_next_action_exits_2(self):
        self.make_commit()
        self.assertEqual(self.run_script("review")[0], 2)


if __name__ == "__main__":
    unittest.main()
