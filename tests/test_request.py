"""Check of the request to the Developer and to QA against `run.md` (`scripts/request.py`)."""
from __future__ import annotations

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
import assemble  # noqa: E402
import request  # noqa: E402

SCRIPT = SCRIPTS / "request.py"
RUN_ID = "20261113T190702Z"
OLD = "20261113T171210Z"


class RequestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.worktree = root / "wt" / "proj-fire-PROJ-1"
        self.worktree.mkdir(parents=True)
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        git = lambda *a: subprocess.run(["git", "-C", str(self.worktree), *a], check=True,
                                        capture_output=True, text=True, env=environment)
        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.head = git("rev-parse", "HEAD").stdout.strip()
        self.run_dir = root / "out" / "PROJ-1" / RUN_ID
        self.run_dir.mkdir(parents=True)
        self.inputs_dir = root / "wt" / f".fire-inputs-{RUN_ID}"
        self.write_run_md(phase="build")

    def write_run_md(self, phase: str, authorization: bool = True):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- phase: {phase}\n- round: 01\n"
            f"- contract: contract-r1.md\n- worktree: {self.worktree}\n\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n")
        (self.run_dir / "project.md").write_text(
            "- name: proj\n" + ("- execution_authorization: contract\n" if authorization else ""))

    def developer(self, **changes_map) -> str:
        output = changes_map.pop("output", self.inputs_dir / "round-01-build.md")
        fields = {"role": "Developer", "run": RUN_ID, "phase": "build", "round": "01",
                  "contract": "contract-r1.md", "directory": str(self.worktree), "output": str(output),
                  "criteria": f"report written; then answer FIRE-DONE {output} or FIRE-BLOCKED {output}"}
        fields.update(changes_map)
        header = "\n".join(f"{k}: {v}" for k, v in fields.items() if v is not None)
        return (f"{header}\n\nImplement the ticket. {request.WORK_ONLY}\n\n"
                f"{request.AUTHORIZATION['Developer']}\n\n# Build round 01\n- contract: contract-r1.md\n")

    def qa(self, **changes_map) -> str:
        output = changes_map.pop("output", self.run_dir / "round-01-qa.md")
        fields = {"role": "QA", "run": RUN_ID, "phase": "qa", "round": "01",
                  "contract": "contract-r1.md", "directory": str(self.worktree), "output": str(output),
                  "commit": self.head, "criteria": f"then answer FIRE-DONE {output}"}
        fields.update(changes_map)
        header = "\n".join(f"{k}: {v}" for k, v in fields.items())
        return (f"{header}\n\nValidate. Contract: {self.run_dir}/contract-r1.md. {request.WORK_ONLY}\n\n"
                f"{request.AUTHORIZATION['QA']}\nGate: ./gradlew assembleDebug\n")

    def test_consistent_developer_request_passes(self):
        self.assertEqual(request.check(self.run_dir, self.developer()), [])

    def test_developer_retry_passes(self):
        text = self.developer(output=self.inputs_dir / "round-01-build-retry.md")
        self.assertEqual(request.check(self.run_dir, text), [])

    def test_consistent_qa_request_passes(self):
        self.write_run_md(phase="qa")
        self.assertEqual(request.check(self.run_dir, self.qa()), [])

    def round_02_with_obstacle(self, role: str) -> str:
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
        name = "build" if role == "Developer" else "qa"
        (self.run_dir / f"round-01-{name}.md").write_text(
            "# R\n## Obstacles\n- make test-ui does not accept RESULT_BUNDLE → error; workaround: x\n")
        return "make test-ui does not accept RESULT_BUNDLE → error; workaround: x"

    def test_request_without_the_previous_obstacle_is_reported_and_with_it_passes(self):
        line = self.round_02_with_obstacle("Developer")
        output = self.inputs_dir / "round-02-build.md"
        without = self.developer(round="02", output=output, criteria=f"FIRE-DONE {output}")
        problems = request.check(self.run_dir, without)
        self.assertEqual(problems, [f"missing obstacle from a previous round: {line}"])
        self.assertEqual(request.check(self.run_dir, without + f"\nObstacles: {line}\n"), [])

    def test_retry_does_not_require_the_obstacle(self):
        self.round_02_with_obstacle("Developer")
        output = self.inputs_dir / "round-02-build-retry.md"
        retry = self.developer(round="02", output=output, criteria=f"FIRE-DONE {output}")
        self.assertEqual(request.check(self.run_dir, retry), [])

    def test_reask_does_not_require_the_obstacle(self):
        self.write_run_md(phase="qa")
        self.round_02_with_obstacle("QA")
        output = self.run_dir / "round-02-qa-reask.md"
        reask = self.qa(round="02", output=output, criteria=f"FIRE-DONE {output}")
        self.assertEqual(request.check(self.run_dir, reask), [])

    def test_line_the_request_would_refuse_does_not_block_and_is_counted(self):
        refused_ones = ["cites contract-r2.md → x", "placeholder {DEVICE} → y",
                     "folder .fire-inputs-20260101T000000Z → z", "None today."]
        for role in ("Developer", "QA"):
            name = "build" if role == "Developer" else "qa"
            run = self.run_dir / "run.md"
            run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
            (self.run_dir / f"round-01-{name}.md").write_text(
                "# R\n## Obstacles\n" + "".join(f"- {l}\n" for l in [*refused_ones, "make ok → ok"]))
            lines, discarded = request.obstacles(self.run_dir, role, request.read_run(self.run_dir)[0])
            self.assertEqual((lines, discarded), (["make ok → ok"], 3), role)
            output = (self.inputs_dir / "round-02-build.md") if role == "Developer" else self.run_dir / "round-02-qa.md"
            if role == "QA":
                self.write_run_md(phase="qa")
                run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
            text = (self.developer if role == "Developer" else self.qa)(
                round="02", output=output, criteria=f"FIRE-DONE {output}") + "\nmake ok → ok\n"
            self.assertEqual(request.check(self.run_dir, text), [], role)

    def test_previous_report_not_utf8_exits_2(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 02"))
        (self.run_dir / "round-01-build.md").write_bytes(b"# R\n## Obst\xc3\xa1culos\n- \xff\xfe\n")
        file = self.run_dir / "requests" / "developer-r02.md"
        file.parent.mkdir()
        output = self.inputs_dir / "round-02-build.md"
        file.write_text(self.developer(round="02", output=output, criteria=f"FIRE-DONE {output}"))
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                               capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("not UTF-8", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_qa_requires_the_qa_obstacle(self):
        self.write_run_md(phase="qa")
        line = self.round_02_with_obstacle("QA")
        output = self.run_dir / "round-02-qa.md"
        without = self.qa(round="02", output=output, criteria=f"FIRE-DONE {output}")
        self.assertEqual(request.check(self.run_dir, without), [f"missing obstacle from a previous round: {line}"])
        self.assertEqual(request.check(self.run_dir, without + line), [])

    def test_round_01_requires_no_obstacle(self):
        (self.run_dir / "round-01-build.md").write_text("# R\n## Obstacles\n- something → error\n")
        self.assertEqual(request.check(self.run_dir, self.developer()), [])

    def test_copy_from_another_run_is_refused(self):
        """The defect of the PROJ-301 requalification: request copied from the previous run."""
        old_file = self.developer(contract="contract-r2.md").replace(RUN_ID, OLD)
        problems = "\n".join(request.check(self.run_dir, old_file))
        for excerpt in ("run:", "contract: 'contract-r2.md'", "output:",
                       "cited contract is not the one in force: contract-r2.md", f"path of another run: {OLD}"):
            self.assertIn(excerpt, problems)

    def test_old_contract_in_the_free_text_is_refused(self):
        text = self.developer() + "\n- contract: contract-r2.md\n"
        self.assertEqual(request.check(self.run_dir, text),
                         ["cited contract is not the one in force: contract-r2.md"])

    def test_phase_other_than_the_run_one_is_refused(self):
        self.write_run_md(phase="worktree")
        self.assertEqual(request.check(self.run_dir, self.developer()),
                         ["phase: 'build', run.md has phase 'worktree'"])

    def test_qa_with_commit_other_than_head_is_refused(self):
        self.write_run_md(phase="qa")
        problems = request.check(self.run_dir, self.qa(commit="a" * 40))
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("commit: "))

    def test_missing_fields_and_commit_on_the_developer(self):
        problems = request.check(self.run_dir, self.developer(round=None, commit=self.head))
        self.assertIn("round: missing", problems)
        self.assertIn("commit: only the request to QA and Reviewer carries a commit", problems)

    def test_developer_receives_no_run_dir_or_placeholder(self):
        text = self.developer() + f"\nSee {self.run_dir}/ticket.md and run make SIMULATOR_DEVICE={{SIMULATOR}} ${{HOME}}\n"
        self.assertEqual(request.check(self.run_dir, text),
                         ["the request to the Developer cites the run_dir", "unreplaced placeholder: {SIMULATOR}"])

    def test_developer_receives_no_expectations_id(self):
        (self.run_dir / "contract-r1.md").write_text(
            "# Contract PROJ-1 r1\n## Intent\nProduct error code E42.\n"
            "## Expectations\n- E1: opens\n- E18: sorts\n## Files\n- a.swift\n")
        text = self.developer() + "\nThe order of E18 does not change; error E42 stays. See E1.\n"
        self.assertEqual(request.check(self.run_dir, text),
                         ["the request to the Developer cites an Expectations ID: E1, E18"])
        self.assertEqual(request.check(self.run_dir, self.developer()), [])

    def test_required_literal_texts(self):
        text = self.developer().replace(request.WORK_ONLY, "").replace(request.AUTHORIZATION["Developer"], "")
        self.assertEqual(len(request.check(self.run_dir, text)), 2)
        self.write_run_md(phase="build", authorization=False)
        self.assertEqual(len(request.check(self.run_dir, text)), 1)

    def test_request_file_outside_requests_is_refused(self):
        """Developer and QA: the file is `<run_dir>/requests/<role in lowercase>-rNN.md`, with `-retry`/`-reask`."""
        requests = self.run_dir / "requests"
        expected = requests / "developer-r01.md"
        output = self.inputs_dir / "round-01-build.md"
        self.assertEqual(request.check(self.run_dir, self.developer(), expected), [])
        for wrong in (self.run_dir / "request.txt", requests / "Developer-r01.md", requests / "developer-r02.md",
                       requests / "qa-r01.md", requests / "developer-r01-reask.md",
                       requests / "developer-r01-retry.md",
                       self.run_dir / "requests" / "x" / ".." / ".." / "p.md"):
            problems = request.check(self.run_dir, self.developer(), wrong)
            self.assertEqual(problems, [f"file: {str(wrong)!r}, expected {str(expected)!r} (output: {str(output)!r})"])
        self.write_run_md(phase="qa")
        self.assertEqual(request.check(self.run_dir, self.qa(), requests / "qa-r01.md"), [])
        for wrong in (requests / "developer-r01.md", requests / "qa-r01-retry.md", requests / "qa-r01-reask.md"):
            self.assertEqual(len(request.check(self.run_dir, self.qa(), wrong)), 1)

    def test_file_suffix_follows_the_output(self):
        """`-retry`/`-reask` in the file if and only if the `output:` is the redone report."""
        requests = self.run_dir / "requests"
        retry = self.developer(output=self.inputs_dir / "round-01-build-retry.md")
        self.assertEqual(request.check(self.run_dir, retry, requests / "developer-r01-retry.md"), [])
        problems = request.check(self.run_dir, retry, requests / "developer-r01.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("developer-r01-retry.md", problems[0])
        self.write_run_md(phase="qa")
        reask = self.qa(output=str(self.run_dir / "round-01-qa-reask.md"))
        self.assertEqual(request.check(self.run_dir, reask, requests / "qa-r01-reask.md"), [])
        problems = request.check(self.run_dir, reask, requests / "qa-r01.md")
        self.assertEqual(len(problems), 1)
        self.assertIn("qa-r01-reask.md", problems[0])

    def test_cli(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        for text, code, output in ((self.developer(), 0, f"ok\nsend: {self.inputs_dir / 'request-developer-r01.md'}\n"),
                                     (self.developer(phase="qa"), 1, "phase: 'qa', run.md has phase 'build'\n"),
                                     (self.developer(role="Explorer"), 2, "")):
            file.write_text(text)
            result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                                   capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (code, output), result.stderr)

    def test_cli_shows_the_path_to_send_and_copies_the_developer_one_to_inputs(self):
        """Exit 0 prints `send: <path>`: the Developer receives the copy in `<inputs>`, never the `run_dir`."""
        requests = self.run_dir / "requests"
        requests.mkdir()
        for name, text, copied in (
                ("developer-r01.md", self.developer(), self.inputs_dir / "request-developer-r01.md"),
                ("developer-r01-retry.md", self.developer(output=self.inputs_dir / "round-01-build-retry.md"),
                 self.inputs_dir / "request-developer-r01-retry.md")):
            file = requests / name
            file.write_text(text)
            result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                                   capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout), (0, f"ok\nsend: {copied}\n"), result.stderr)
            self.assertEqual(copied.read_text(), text)
            self.assertNotIn(str(self.run_dir), str(copied))
        self.write_run_md(phase="qa")
        file = requests / "qa-r01.md"
        file.write_text(self.qa())
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                               capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (0, f"ok\nsend: {file.resolve()}\n"), result.stderr)
        self.assertFalse((self.inputs_dir / "request-qa-r01.md").exists())

    def test_cli_refused_request_does_not_copy(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        file.write_text(self.developer(phase="qa"))
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                               capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("send:", result.stdout)
        self.assertFalse((self.inputs_dir / "request-developer-r01.md").exists())

    def test_cli_refuses_file_outside_requests_and_other_roles_stay_out_of_scope(self):
        outside = self.run_dir.parent / "request.txt"
        for text, code in ((self.developer(), 1), (self.developer(role="Explorer"), 2)):
            outside.write_text(text)
            result = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(outside)],
                                   capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn("role out of scope", result.stderr)

    def test_complete_output_replaces_only_in_the_header_criteria(self):
        output = self.inputs_dir / "round-01-build.md"
        literal = self.developer(criteria="report written; then answer FIRE-DONE <output> or FIRE-BLOCKED <output>")
        new = request.complete_output(literal)
        self.assertIn(f"criteria: report written; then answer FIRE-DONE {output} or FIRE-BLOCKED {output}\n", new)
        self.assertEqual(request.check(self.run_dir, new), [])
        body = request.complete_output(literal + "\nCite <output> in the report.\n")
        self.assertTrue(body.endswith("\nCite <output> in the report.\n"))
        self.assertNotIn("FIRE-DONE <output>", body)
        for equal in (self.developer(output=None, criteria="FIRE-DONE <output>").replace("output: None\n", ""), self.developer()):
            with self.subTest(equal.splitlines()[-1]):
                self.assertEqual(request.complete_output(equal), equal)

    def test_cli_with_literal_output_in_the_criteria_passes_and_rewrites_the_file(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        file.write_text(self.developer(criteria="then answer FIRE-DONE <output>"))
        result = self.run_script(file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = file.read_text()
        self.assertIn(f"criteria: then answer FIRE-DONE {self.inputs_dir / 'round-01-build.md'}\n", text)
        self.assertNotIn("<output>", text)
        self.assertEqual((self.inputs_dir / "request-developer-r01.md").read_text(), text)
        self.assertEqual(self.run_script(file).returncode, 0)
        self.assertEqual(file.read_text(), text)
        notes = re.findall(r"^- \S+ request developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notes), 1)

    def test_cli_refused_does_not_rewrite_and_completes_after_the_fix(self):
        """Refused because of another field, the file keeps `<output>`, which takes the corrected `output:` on the next try."""
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        wrong = self.inputs_dir / "round-02-build.md"
        original = self.developer(output=wrong, criteria="then answer FIRE-DONE <output>")
        file.write_text(original)
        self.assertEqual(self.run_script(file).returncode, 1)
        self.assertEqual(file.read_text(), original)
        file.write_text(original.replace(f"output: {wrong}", f"output: {self.inputs_dir / 'round-01-build.md'}"))
        result = self.run_script(file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"FIRE-DONE {self.inputs_dir / 'round-01-build.md'}\n", file.read_text())

    def test_cli_criteria_with_another_path_stays_refused(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        original = self.developer(criteria="then answer FIRE-DONE /other/round-01-build.md")
        file.write_text(original)
        result = self.run_script(file)
        self.assertEqual(result.returncode, 1)
        self.assertIn("criteria: does not cite FIRE-DONE with the output\n", result.stdout)
        self.assertEqual(file.read_text(), original)

    def without_literals(self, text: str, role: str = "Developer") -> str:
        return text.replace(request.WORK_ONLY, "").replace(request.AUTHORIZATION[role], "")

    def test_complete_literals_adds_what_is_missing(self):
        without = self.without_literals(self.developer())
        new = request.complete_literals(self.run_dir, without)
        self.assertIn(request.WORK_ONLY, new)
        self.assertTrue(new.endswith(request.AUTHORIZATION["Developer"] + "\n"))
        self.assertEqual(request.check(self.run_dir, new), [])
        self.assertEqual(request.complete_literals(self.run_dir, self.developer()), self.developer())
        planner = self.without_literals(self.developer(role="Planner"))
        self.assertEqual(request.complete_literals(self.run_dir, planner), planner)
        self.write_run_md(phase="build", authorization=False)
        work_only = request.complete_literals(self.run_dir, without)
        self.assertIn(request.WORK_ONLY, work_only)
        self.assertNotIn(request.AUTHORIZATION["Developer"], work_only)
        (self.run_dir / "project.md").unlink()
        self.assertEqual(request.complete_literals(self.run_dir, without), work_only)

    def test_complete_literals_for_qa_uses_the_qa_authorization(self):
        self.write_run_md(phase="qa")
        new = request.complete_literals(self.run_dir, self.without_literals(self.qa(), "QA"))
        self.assertIn(request.WORK_ONLY, new)
        self.assertIn(request.AUTHORIZATION["QA"], new)
        self.assertNotIn(request.AUTHORIZATION["Developer"], new)
        self.assertEqual(request.check(self.run_dir, new), [])

    def test_complete_literals_with_paraphrase_adds_the_literal(self):
        paraphrase = self.developer().replace(request.WORK_ONLY, "Work only in the worktree directory.")
        new = request.complete_literals(self.run_dir, paraphrase)
        self.assertIn(request.WORK_ONLY, new)
        self.assertEqual(request.check(self.run_dir, new), [])

    def test_cli_without_literals_passes_and_rewrites_the_file_and_the_copy(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        file.write_text(self.without_literals(self.developer(criteria="then answer FIRE-DONE <output>")))
        result = self.run_script(file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = file.read_text()
        for excerpt in (request.WORK_ONLY, request.AUTHORIZATION["Developer"],
                       f"FIRE-DONE {self.inputs_dir / 'round-01-build.md'}\n"):
            self.assertIn(excerpt, text)
        self.assertEqual((self.inputs_dir / "request-developer-r01.md").read_text(), text)
        self.assertEqual(self.run_script(file).returncode, 0)
        self.assertEqual(file.read_text(), text)
        notes = re.findall(r"^- \S+ request developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notes), 1)

    def test_cli_without_literals_refused_by_another_field_does_not_change(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        original = self.without_literals(self.developer(phase="qa"))
        file.write_text(original)
        result = self.run_script(file)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "phase: 'qa', run.md has phase 'build'\n")
        self.assertEqual(file.read_text(), original)

    def test_cli_rewritten_tells_what_was_added(self):
        """Hosts that send the text of the request need to know that the file changed."""
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        file.write_text(self.without_literals(self.developer(criteria="then answer FIRE-DONE <output>")))
        copied = self.inputs_dir / "request-developer-r01.md"
        result = self.run_script(file)
        self.assertEqual(result.stdout, "rewritten with <output> in criteria, Work only in paragraph, "
                                       f"Developer authorization: send the file text as it is now\nok\nsend: {copied}\n",
                         result.stderr)
        self.assertEqual(self.run_script(file).stdout, f"ok\nsend: {copied}\n")

    def test_authorization_of_another_role_is_refused(self):
        self.write_run_md(phase="qa")
        problem = "literal authorization of another role: Developer"
        self.assertIn(problem, request.check(self.run_dir, self.qa() + f"\n{request.AUTHORIZATION['Developer']}\n"))
        swapped = self.qa().replace(request.AUTHORIZATION["QA"], request.AUTHORIZATION["Developer"])
        self.assertIn(problem, request.check(self.run_dir, request.complete_literals(self.run_dir, swapped)))

    def run_script(self, file: Path):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), str(file)],
                              capture_output=True, text=True)

    def test_cli_approved_writes_the_note_once(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        file.write_text(self.developer())
        for _ in range(2):
            result = self.run_script(file)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f"ok\nsend: {self.inputs_dir / 'request-developer-r01.md'}\n")
        notes = re.findall(r"^- \S+ request developer-r01: request\.py 0$", (self.run_dir / "run.md").read_text(), re.M)
        self.assertEqual(len(notes), 1)

    def test_cli_qa_reask_uses_the_file_name(self):
        self.write_run_md(phase="qa")
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "qa-r01-reask.md"
        file.write_text(self.qa(output=self.run_dir / "round-01-qa-reask.md"))
        result = self.run_script(file)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex((self.run_dir / "run.md").read_text(), r"(?m)^- \S+ request qa-r01-reask: request\.py 0$")

    def test_cli_refused_writes_no_note(self):
        requests = self.run_dir / "requests"
        requests.mkdir()
        file = requests / "developer-r01.md"
        for text, code in ((self.developer(phase="qa"), 1), (self.developer(role="Explorer"), 2)):
            file.write_text(text)
            self.assertEqual(self.run_script(file).returncode, code)
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

UDID = "14dcf604-d5ef-5fea-ad08-9cd016b0e1b5"
PROFILE = ("- name: proj\n- execution_authorization: contract\n- platform: ios-simulator\n- bug_branch: fix\n"
          "- database_trigger: realm\n- test_paths: *Tests*\n"
          "- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'\n"
          "- gate: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}'\n"
          "\n## Stack\n3. A\n4. B\n")


def enable_ontology(run_dir: Path) -> None:
    project_name = run_dir / "project.md"
    project_name.write_text(project_name.read_text().replace("\n- ", "\n- ontology: yes\n- ", 1))


class AssembleTest(unittest.TestCase):
    """`request.py assemble`: the whole request comes from the template and the run files."""
    write_run_md = RequestTest.write_run_md

    def setUp(self):
        RequestTest.setUp(self)
        self.config = self.run_dir.parents[1] / "config"
        self.write_run()
        (self.run_dir / "project.md").write_text(PROFILE)
        (self.run_dir / "environment.md").write_text(
            f"# Environment\n- worktree: {self.worktree}\n- simulator: {UDID} fire-{RUN_ID} rt\n- teardown: pending\n")
        self.write_contract()

    def write_run(self, phase="build", round_nn="01", contract="contract-r1.md", host="claude-code",
                        notes="", extra=""):
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- run: {RUN_ID}\n- host: {host}\n- phase: {phase}\n- round: {round_nn}\n"
            f"- contract: {contract}\n- worktree: {self.worktree}\n- repository: {self.worktree}\n"
            f"- base: main @ {self.head}\n{extra}\n## Notes\n"
            f"- 2026-11-13T19:07:28Z roots: FIRE_OUT={self.run_dir.parents[1]} "
            f"FIRE_WORKTREE_ROOT={self.worktree.parent}\n{notes}")

    def write_contract(self, name="contract-r1.md", files="- Sources/A.swift", knowledge="-", ontology="-"):
        (self.run_dir / name).write_text(
            f"# Contract PROJ-1 r1\n## Intent\nDeadline.\n## Expectations\n- E1: shows the deadline\n"
            f"## Ontology\n{ontology}\n## Knowledge\n{knowledge}\n## Files\n{files}\n"
            f"## Decisions and gaps\n- design trigger: none\n")

    def assemble_request(self, role="Developer", *options, note=None, shell="/bin/zsh"):
        args = [sys.executable, str(SCRIPT), "assemble", str(self.run_dir), role, *options]
        if note is not None:
            args += ["--note", "-"]
        return subprocess.run(args, capture_output=True, text=True, input=note,
                              env={**os.environ, "SHELL": shell, "FIRE_CONFIG": str(self.config)})

    def real_use(self) -> str:
        platform = Path(request.__file__).parents[1] / "platforms" / "generic.md"
        return platform.read_text().split("## Real use\n", 1)[1].split("\n## ", 1)[0]

    def test_real_use_text_fits_the_planner_note(self):
        self.prepare_planner()
        result = self.assemble_request("Planner", note=self.real_use())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("by real use: <entry point>", self.request_doc("planner-r1.md"))

    def test_real_use_text_fits_the_qa_note(self):
        self.prepare_qa()
        result = self.assemble_request("QA", note=self.real_use())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("by real use: <entry point>", self.request_doc("qa-r01.md"))

    def test_zsh_notice_only_on_zsh(self):
        for shell, warns in (("/bin/zsh", True), ("/bin/bash", False), ("", False)):
            with self.subTest(shell):
                self.assertEqual(self.assemble_request(shell=shell).returncode, 0)
                self.assertEqual("The shell of your commands is zsh" in self.request_doc(), warns)

    def request_doc(self, name="developer-r01.md") -> str:
        return (self.run_dir / "requests" / name).read_text()

    def test_assemble_developer_fills_and_passes_the_check(self):
        result = self.assemble_request()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {self.inputs_dir / 'request-developer-r01.md'}", result.stdout)
        text = self.request_doc()
        for excerpt in (request.WORK_ONLY, request.AUTHORIZATION["Developer"], "- Sources/A.swift", "3. A", "4. B",
                       f"id={UDID}", f"name=fire-{RUN_ID}", "The shell of your commands is zsh",
                       "Do not send messages to other workers.", "Write the least code", "# Build round 01"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertIn("This is round 01 of at most 5;", text)
        self.assertRegex(text, r"Do not run the canonical gate \(`[^`]+`\), not even to diagnose: the "
                               r"Orchestrator runs it in the review")
        self.assertIn("do not cite the gate in `## Checks`", text)
        self.assertRegex(text, r"Before removing existing code[^\n]*git -C /[^\n]* log -S [^\n]*"
                               r"`- removed: [^\n]*keep the code\.")
        self.assertNotIn("diagnostic reason", text)
        self.assertNotRegex(text, r"\n- `make verify[^`]*`\n")
        self.assertNotIn("{{", text)
        self.assertNotIn(str(self.run_dir), text)
        self.assertIn("request developer-r01: request.py 0", (self.run_dir / "run.md").read_text())

    def test_assemble_contract_conditionals(self):
        self.assemble_request()
        text = self.request_doc()
        self.assertNotIn("A document declared in `Knowledge`", text)
        self.assertNotIn("A new or changed rule", text)
        enable_ontology(self.run_dir)
        self.write_contract(knowledge="- _docs/x.md", files="- Sources/A.swift\n- _docs/x.md",
                             ontology="- creates: X1")
        self.assertEqual(self.assemble_request().returncode, 0)
        text = self.request_doc()
        self.assertIn("A document declared in `Knowledge`", text)
        self.assertIn("A new or changed rule", text)

    def test_assemble_obstacles_in_round_02(self):
        self.write_run(round_nn="02")
        (self.run_dir / "round-01-build.md").write_text(
            f"# Build round 01\n- run: {RUN_ID}\n## Obstacles\n- make x → error; workaround: y; source: -\n")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("developer-r02.md")
        self.assertIn("Obstacles already recorded in this run", text)
        self.assertIn("- make x → error; workaround: y; source: -", text)

    def test_assemble_note_goes_in_with_title(self):
        self.assertEqual(self.assemble_request(note="Fix the time zone.\n").returncode, 0)
        self.assertIn("Orchestrator's notes for this request:\n\nFix the time zone.", self.request_doc())

    def test_assemble_note_with_run_dir_is_refused_and_the_file_stays(self):
        result = self.assemble_request(note=f"See {self.run_dir}/round-01-qa.md\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the request to the Developer cites the run_dir", result.stdout)
        self.assertTrue((self.run_dir / "requests" / "developer-r01.md").is_file())
        self.assertNotIn("request.py 0", (self.run_dir / "run.md").read_text())

    def test_assemble_contract_without_files_exits_1(self):
        self.write_contract(files="-")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 1)
        self.assertIn("contract without ## Files", result.stdout)

    def test_assemble_without_platform_placeholder(self):
        (self.run_dir / "project.md").write_text(
            "- name: proj\n- platform: jvm-gradle\n- test: ./gradlew test\n"
            "- gate: ./gradlew check\n\n## Stack\n3. A\n4. B\n")
        self.assertEqual(self.assemble_request().returncode, 0)
        self.assertIn("./gradlew test", self.request_doc())

    def test_assemble_uses_the_effective_test_note(self):
        self.write_run(notes="- 2026-11-13T19:08:00Z effective test: make t X=1\n")
        self.assertEqual(self.assemble_request().returncode, 0)
        self.assertIn("make t X=1", self.request_doc())

    def test_assemble_host_without_literals_exits_2(self):
        self.write_run(host="other")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 2)
        self.assertIn("host without literals: other", result.stderr)

    def external_adapter(self, host, text):
        (self.config / "adapters").mkdir(parents=True, exist_ok=True)
        (self.config / "adapters" / f"{host}.md").write_text(text)

    def test_assemble_appends_the_literals_of_an_external_adapter(self):
        self.write_run(host="other")
        self.external_adapter("other", "# Other\n\nStatus: supported\n\n## Request\nNot for the worker.\n\n"
                                       "## Request literals\n\nWait for the build.\n\nSecond literal.\n\n## Ask\nNo.\n")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.request_doc().rstrip().endswith("Wait for the build.\n\nSecond literal."), self.request_doc()[-300:])
        self.assertNotIn("Not for the worker", self.request_doc())

    def test_assemble_external_adapter_without_the_literals_section_exits_2(self):
        self.write_run(host="other")
        self.external_adapter("other", "# Other\n\nStatus: supported\n")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 2)
        self.assertIn("host without literals: other", result.stderr)

    def test_assemble_keeps_the_skills_literals_over_an_external_adapter(self):
        self.external_adapter("claude-code", "## Request literals\n\nReplaced.\n")
        self.assertEqual(self.assemble_request().returncode, 0)
        self.assertNotIn("Replaced.", self.request_doc())

    def prepare_qa(self, build_note=True):
        self.write_run(phase="qa", notes="- 2026-11-13T19:30:00Z build r01: rounds.py 0\n" if build_note else "")

    def gate_evidence(self, round_nn="01"):
        evidences = self.run_dir / "evidence"
        evidences.mkdir(exist_ok=True)
        (evidences / f"r{round_nn}-gate-orchestrator.txt").write_text(f"commit: {self.head}\n$ make verify\nerror: lint\n")
        (evidences / f"r{round_nn}-gate-xcresult-1.json").write_text("{}")

    def prepare_fix(self, code="2"):
        self.write_run(phase="review", extra=f"- last validated commit: {self.head}\n",
                             notes=f"- 2026-11-13T19:30:00Z gate r01: {code}\n" if code else "")
        self.gate_evidence()

    def test_assemble_quick_fix_carries_the_log_without_citing_the_run_dir(self):
        self.prepare_fix()
        result = self.assemble_request("Developer", "--variant", "gate")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {self.inputs_dir / 'request-developer-r01-gate-1.md'}", result.stdout)
        text = self.request_doc("developer-r01-gate-1.md")
        log = self.inputs_dir / "gate-r01-fix-1.log"
        self.assertIn("error: lint", log.read_text())
        for excerpt in (str(log), f"output: {self.inputs_dir / 'gate-r01-fix-1.md'}\n", "phase: review\n",
                       "do not run the whole gate", "Do not turn off a rule, test or check to pass",
                       "FIRE-BLOCKED", str(self.inputs_dir / "implementation.md"), f"id={UDID}", request.WORK_ONLY,
                       request.AUTHORIZATION["Developer"], "The shell of your commands is zsh"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        for outside in (str(self.run_dir), "{{", "# Build round", "Change only these paths", "of at most 5"):
            with self.subTest(outside=outside):
                self.assertNotIn(outside, text)

    def test_assemble_quick_fix_has_two_attempts_per_round(self):
        self.prepare_fix()
        self.inputs_dir.mkdir(parents=True, exist_ok=True)
        self.assertEqual(self.assemble_request("Developer", "--variant", "gate").returncode, 0)
        self.assertEqual(self.assemble_request("Developer", "--variant", "gate").returncode, 0)  # resume: the same attempt
        self.assertFalse((self.run_dir / "requests" / "developer-r01-gate-2.md").exists())
        (self.inputs_dir / "gate-r01-fix-1.md").write_text("- commit: x\n")
        self.assertEqual(self.assemble_request("Developer", "--variant", "gate").returncode, 0)
        self.assertIn("gate-r01-fix-2.md", self.request_doc("developer-r01-gate-2.md"))
        (self.inputs_dir / "gate-r01-fix-2.md").write_text("- commit: x\n")
        result = self.assemble_request("Developer", "--variant", "gate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("two quick fixes already made in r01", result.stdout)

    def test_assemble_quick_fix_requires_a_red_gate(self):
        for code in ("0", None):
            with self.subTest(code=code):
                self.prepare_fix(code)
                result = self.assemble_request("Developer", "--variant", "gate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("gate r01 without a recorded failure", result.stdout)

    def test_assemble_qa_carries_the_commit_and_forbids_the_gate(self):
        self.prepare_qa()
        result = self.assemble_request("QA")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'qa-r01.md').resolve()}", result.stdout)
        text = self.request_doc("qa-r01.md")
        for excerpt in (f"commit: {self.head}", "evidence/r01-",
                       "Do not run the canonical gate: the Orchestrator runs it in the review.",
                       "existing suites that exercise the changed files",
                       request.AUTHORIZATION["QA"], "# QA round 01", f"id={UDID}"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        for outside in ("{{", "gate-orchestrator", "log do gate"):
            self.assertNotIn(outside, text)

    def test_assemble_qa_with_class_in_appearance_carries_the_measurements_format(self):
        self.prepare_qa()
        self.assertNotIn("fire-measurements/1", (self.assemble_request("QA"), self.request_doc("qa-r01.md"))[1])
        contract = self.run_dir / "contract-r1.md"
        contract.write_text(contract.read_text().replace(
            "## Expectations", "## Context\n| mode | element | property | class | value | source |\n"
            "| - | - | - | - | - | - |\n| all | A | height | fixed | 50 | t |\n\n- variants: -\n## Expectations"))
        (self.run_dir / "requests" / "qa-r01.md").unlink()
        result = self.assemble_request("QA")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("qa-r01.md")
        for excerpt in ("fire-measurements/1", f'"commit": "{self.head}"', "evidence/r01-measurements-<variant>.json",
                       "gives `BLOCKED` on the expectation"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertNotIn("{{", text)

    def test_assemble_qa_without_build_note_exits_1(self):
        self.prepare_qa(build_note=False)
        result = self.assemble_request("QA")
        self.assertEqual(result.returncode, 1)
        self.assertIn("build r01 without a note: run step.py build", result.stdout)

    def test_assemble_reask_without_verdict_outside_the_criteria(self):
        self.prepare_qa()
        result = self.assemble_request("QA", "--variant", "reask", note="defect: the table does not cite the evidence file\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("qa-r01-reask.md")
        self.assertIn(f"output: {self.run_dir / 'round-01-qa-reask.md'}", text)
        self.assertIn("defect: the table does not cite the evidence file", text)
        outside = [line for line in text.splitlines() if not line.startswith("criteria:")]
        self.assertEqual([l for l in outside if re.search(r"PASS|FAIL|BLOCKED|verdict", l)], [])
        self.assertNotIn("# QA round", text)

    def test_assemble_reduced_developer_retry(self):
        result = self.assemble_request("Developer", "--variant", "retry", note="commit missing in the report\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("developer-r01-retry.md")
        self.assertIn(request.WORK_ONLY, text)
        self.assertIn("commit missing in the report", text)
        self.assertNotIn("Write the least code", text)
        self.assertNotIn("# Build round", text)

    def test_retry_with_the_rounds_build_line_in_the_note(self):
        result = self.assemble_request("Developer", "--variant", "retry", note="missing report: round-01-build.md\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_assemble_follow_up_without_note_exits_1(self):
        result = self.assemble_request("Developer", "--variant", "retry")
        self.assertEqual(result.returncode, 1)
        self.assertIn("a note is required on follow-up", result.stdout)


    def prepare_planner(self, kind="Bug", contract="contract-r1.md", extra=""):
        self.write_run(phase="contract", round_nn="00", contract=contract, extra=extra)
        (self.run_dir / "ticket.md").write_text(f"- source: github https://github.com/o/r/issues/1\n- collected: 2026-11-13T19:00:00Z\n- type: {kind}\n"
                                                "# PROJ-1 Deadline\n## Description\nx\n")

    def test_assemble_planner_literals_and_optionals_off(self):
        self.prepare_planner()
        result = self.assemble_request("Planner")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'planner-r1.md').resolve()}", result.stdout)
        text = self.request_doc("planner-r1.md")
        for excerpt in ("Record each requirement once",
                       "realm", "# Contract",
                       f"directory: {self.run_dir}", f"output: {self.run_dir / 'contract-r1.md'}", self.head,
                       "Expectations describes observable behavior", "Outside Expectations, do not cite the "
                                                                          "IDs"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertNotIn(request.WORK_ONLY, text)
        self.assertNotIn("{{", text)
        for off in ("ontology", "Ontology", "knowledge base", "search for lessons"):
            self.assertNotIn(off, text)


    def test_assemble_planner_revision_cites_the_previous_one(self):
        self.prepare_planner(contract="contract-r2.md")
        self.in_profile("- knowledge_command: search-lessons --limit 5")
        result = self.assemble_request("Planner", note="The human asked for a deadline in business days.\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("planner-r2.md")
        self.assertIn(str(self.run_dir / "contract-r1.md"), text)
        self.assertIn("Keep from the previous contract the `- known risk:` lines", text)
        self.assertNotIn("search-lessons", text)  # only r1 consults the collection
        result = self.assemble_request("Planner", note="Compare with contract-r3.md\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cited contract is not the one in force: contract-r3.md", result.stdout)

    def test_assemble_planner_cites_the_oldest_revision(self):
        self.prepare_planner(contract="contract-r3.md")
        result = self.assemble_request("Planner", note="Go back to the text of contract-r1.md\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.assemble_request("Planner", note="Compare with contract-r4.md\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cited contract is not the one in force: contract-r4.md", result.stdout)

    def test_write_atomic_replaces_with_os_replace(self):
        target = self.run_dir / "requests" / "x.md"
        target.parent.mkdir(exist_ok=True)
        target.write_text("old")
        with mock.patch("os.replace", wraps=os.replace) as changes_map:
            request.write_atomic(target, "new".encode())
        self.assertEqual(target.read_text(), "new")
        self.assertEqual(Path(changes_map.call_args[0][1]), target)
        self.assertEqual([p.name for p in target.parent.iterdir()], ["x.md"])

    def test_assemble_writes_the_request_with_write_atomic(self):
        import assemble
        with mock.patch.object(request, "write_atomic", wraps=request.write_atomic) as write_decision:
            file = assemble.assemble_request(self.run_dir, "Developer")
        self.assertIn(file, [Path(c[0][0]) for c in write_decision.call_args_list])

    def test_assemble_probe_literal_and_role(self):
        result = self.assemble_request("Probe")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'probe.md').resolve()}", result.stdout)
        text = self.request_doc("probe.md")
        self.assertTrue(text.startswith("role: Probe\n"))
        self.assertIn("Run, without changing or rewriting it, `sh ", text)
        self.assertRegex(text, rf"sh '[^']+/scripts/probe\.sh' '[^']+' '[^']+' '{re.escape(str(self.run_dir))}/probe\.md' ")
        self.assertIn("xcrun simctl list devices", text)
        self.assertIn(f"FIRE-DONE {self.run_dir}/probe.md", text)

    def test_assemble_probe_before_the_first_round(self):
        # Stage 3 recruits the probe with `round: 00`; the round only advances after it.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 00"))
        result = self.assemble_request("Probe")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("round: 00\n", self.request_doc("probe.md"))

    def test_round_limit_follows_the_limit_decisions(self):
        import assemble
        cab = "## Decisions\n"
        self.assertEqual(assemble.round_limit(cab), 5)
        um = cab + '- 2026-10-16T12:30:00Z limit contract-r1 [limit]: "raise to 10"\n'
        self.assertEqual(assemble.round_limit(um), 10)
        without_number = cab + '- 2026-10-16T12:30:00Z limit contract-r1 [limit] (pilot): "Raise"\n'
        self.assertEqual(assemble.round_limit(without_number), 10)
        light = "# Fire\n- light: yes\n\n"
        self.assertEqual(assemble.round_limit(light + cab), 2)
        self.assertEqual(assemble.round_limit(light + without_number), 7)
        self.assertEqual(assemble.round_limit(light.replace("yes", "no") + cab), 5)
        self.assertEqual(assemble.round_limit("# Fire\n\n## Notes\n- light: yes\n" + cab), 5)
        two = um + '- 2026-10-16T13:30:00Z limit contract-r1 [limit]: "limit of 12"\n'
        self.assertEqual(assemble.round_limit(two), 12)

    def test_assemble_developer_refuses_round_00(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("- round: 01", "- round: 00"))
        result = self.assemble_request("Developer")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unreadable current round in run.md: '00'", result.stderr)

    def test_check_planner_with_wrong_directory(self):
        self.prepare_planner()
        self.assertEqual(self.assemble_request("Planner").returncode, 0)
        file = self.run_dir / "requests" / "planner-r1.md"
        text = file.read_text().replace(f"directory: {self.run_dir}", f"directory: {self.worktree}")
        problems = request.check(self.run_dir, text, file)
        self.assertTrue(any(p.startswith("directory:") for p in problems), problems)


    def test_assemble_reduced_planner_retry(self):
        self.prepare_planner(contract="contract-r2.md")
        result = self.assemble_request("Planner", "--variant", "retry", note="the line - design trigger: is missing\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("planner-r2-retry.md")
        self.assertIn(f"output: {self.run_dir / 'contract-r2.md'}", text)
        self.assertIn("the line - design trigger: is missing", text)
        self.assertNotIn(request.WORK_ONLY, text)

    def test_assemble_wrong_variant_for_the_role_exits_2(self):
        self.prepare_qa()
        for role, variant in (("QA", "retry"), ("Developer", "reask"), ("Probe", "retry")):
            with self.subTest(role=role, variant=variant):
                result = self.assemble_request(role, "--variant", variant, note="x\n")
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"variant {variant} does not apply to {role}", result.stderr)

    def test_assemble_knowledge_query_with_backtick_and_dollar_title_is_single_quoted(self):
        self.prepare_planner()
        (self.run_dir / "ticket.md").write_text("- source: github https://github.com/o/r/issues/1\n- type: Bug\n# PROJ-1 Crash em `X` com $HOME\n")
        self.in_profile("- knowledge_command: search-lessons --limit 5", "- knowledge: docs/adr;docs/lições boas")
        self.assertEqual(self.assemble_request("Planner").returncode, 0)
        text = self.request_doc("planner-r1.md")
        self.assertIn("`search-lessons --limit 5 'PROJ-1 Crash em `X` com $HOME'`", text)
        self.assertIn("-- docs/adr 'docs/lições boas'`", text)

    def in_profile(self, *lines):
        project_name = self.run_dir / "project.md"
        project_name.write_text(project_name.read_text().replace("\n- ", "\n" + "\n".join(lines) + "\n- ", 1))

    def test_assemble_contract_revision_without_note_exits_1(self):
        self.prepare_planner(contract="contract-r2.md")
        result = self.assemble_request("Planner")
        self.assertEqual(result.returncode, 1)
        self.assertIn("a note is required on a contract revision", result.stdout)


    def test_fill_missing_block_and_field(self):
        import assemble
        self.assertEqual(assemble.fill("a{{#x}}b{{/x}}{{y}}", {"y": "1"}, set()), "a1")
        self.assertEqual(assemble.fill("a{{#x}}b{{/x}}", {}, {"x"}), "ab")
        self.assertEqual(assemble.fill("a{{#x}}b{{#y}}c{{/y}}{{/x}}", {}, {"x"}), "ab")
        with self.assertRaises(request.Usage):
            assemble.fill("{{z}}", {}, set())


AUTODRIVE = (SCRIPTS.parent / "modes" / "autodrive.md").read_text(encoding="utf-8")
REVISION = (SCRIPTS.parent / "modes" / "review.md").read_text(encoding="utf-8")
T0, T1, T2, T3 = ("2026-11-13T19:10:00Z", "2026-11-13T19:20:00Z", "2026-11-13T19:30:00Z", "2026-11-13T19:40:00Z")


class AssembleReadersTest(unittest.TestCase):
    """`request.py assemble` for Critic, Reviewer and Pilot (R3 of PROJ-202): the Orchestrator stops assembling them by hand."""
    write_run_md = RequestTest.write_run_md
    write_run = AssembleTest.write_run
    assemble_request = AssembleTest.assemble_request
    request_doc = AssembleTest.request_doc
    prepare_qa = AssembleTest.prepare_qa
    gate_evidence = AssembleTest.gate_evidence

    def setUp(self):
        AssembleTest.setUp(self)
        (self.run_dir / "ticket.md").write_text("- source: github https://github.com/o/r/issues/1\n# PROJ-1 Deadline\n")

    def write_contract(self, n=3, gaps=""):
        (self.run_dir / f"contract-r{n}.md").write_text(
            f"# Contract PROJ-1 r{n}\n## Intent\nDeadline.\n## Expectations\n- E1: shows the deadline\n## Files\n- A.swift\n"
            f"## Decisions and gaps\n- design trigger: none\n{gaps}- note: x\n")

    def prepare_pilot(self, phase="awaiting-contract", round_nn="00", contract="contract-r3.md", extra="",
                        notes="", decisions=""):
        self.write_run(phase=phase, round_nn=round_nn, contract=contract, extra="- autodrive: yes\n" + extra,
                             notes=f"- {T2} planner: re-asked (mechanical)\n- {T0} planner: re-asked "
                                   f"(mechanical)\n{notes}\n## Decisions\n- {T1} adjustment final: \"Revise the contract\"\n"
                                   f"{decisions}")
        (self.run_dir / "pilot.md").write_text(
            "# Pilot PROJ-1 x\n| ISO | stage | event | decision | detail | ref |\n|---|---|---|---|---|---|\n"
            f"| {T0} | contract | report | - | r1 | contract-r1.md |\n"
            f"| {T0} | review | report | APPROVE | - | review-01.md |\n"
            f"| {T2} | contract | report | - | r2 | contract-r2.md |\n"
            f"| {T2} | contract | report | READY | - | contract-r2-critique.md |\n"
            f"| {T3} | contract | report | - | r3 | contract-r3.md |\n"
            f"| {T3} | qa | gate | Raise to 10 | - | pilot-01.md |\n")
        for name in ("pilot-01.md", "pilot-02.md"):
            (self.run_dir / name).write_text("# Pilot\n")

    def test_assemble_pilot_contract_carries_gaps_counters_and_literals(self):
        self.prepare_pilot()
        self.write_contract(gaps="- resolved gap: D1, color of the check (reading: green; reason: human)\n"
                                     "- resolved gap: height cap (reading: 0.8; reason: base)\n"
                                     "- open gap: filter icon without a source\n")
        for name in ("contract-r3-critique.md", "contract-r3-critique-retry.md"):
            (self.run_dir / name).write_text("# Critique contract-r3\n")
        result = self.assemble_request("Pilot", "--gate", "contract")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"send: {(self.run_dir / 'requests' / 'pilot-03.md').resolve()}", result.stdout)
        text = self.request_doc("pilot-03.md")
        policy = AUTODRIVE.split("## Policy per gate\n\n", 1)[1].split("\n\n", 1)[0]
        line = re.search(r"^\| `contract` \|[^\n]*", AUTODRIVE, re.M).group(0)
        cap = re.search(r"^- At most 3 contract revisions[^\n]*", AUTODRIVE, re.M).group(0)
        answer = re.search("literally: \\\"(You answer in the human's place[^\\\"]*)\\\"", AUTODRIVE).group(1)
        for excerpt in ("role: Pilot\n", f"directory: {self.run_dir}\n", f"output: {self.run_dir / 'pilot-03.md'}\n",
                       "phase: awaiting-contract\n", str(self.run_dir / "run.md"), str(self.run_dir / "contract-r3.md"),
                       str(self.run_dir / "ticket.md"), str(self.run_dir / "contract-r3-critique-retry.md"),
                       "Approve; Adjust", "Fail", policy, line, cap, answer,
                       f"since the last `adjustment final` ({T1})", "contract revisions: 2 (contract-r2, contract-r3)",
                       "`planner` gates: 1", "with the file of each):\nnone", "3 in all",
                       "- 10: resolved gap: D1, color of the check\n", "- 11: resolved gap: height cap\n",
                       "- 12: open gap: filter icon without a source\n", "Template of `pilot-NN.md`", "## Findings\n"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        for outside in (str(self.run_dir / "contract-r3-critique.md"), "Close;", "At most 3 code reviews",
                     "reading: verde", "{{"):
            with self.subTest(outside=outside):
                self.assertNotIn(outside, text)
        self.assertIn("request pilot-03: request.py 0", (self.run_dir / "run.md").read_text())

    def test_assemble_pilot_review_has_fixed_catalog_and_code_caps(self):
        self.prepare_pilot(phase="awaiting-decision", round_nn="02",
                             extra="- next action: decide the findings of review-02\n")
        self.write_contract()
        (self.run_dir / "review-02.md").write_text("# Review 02\n")
        with (self.run_dir / "pilot.md").open("a") as journal:
            journal.write(f"| {T3} | review | report | REQUEST-CHANGES | - | review-02.md |\n")
        result = self.assemble_request("Pilot", "--gate", "review-02")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("pilot-03.md")
        for excerpt in ("Fix a selection (`answer:` with the ids, e.g. `fix F1 F2`); Approve without fixes; Fail",
                       str(self.run_dir / "review-02.md"), re.search(r"^\| `review-NN` \|[^\n]*", AUTODRIVE, re.M).group(0),
                       "- At most 3 code reviews", "- At most one fix round with only `minor`",
                       "code reviews: 1 (review-02)", "limit raises: 1"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        catalog = text.split("Catalog of options", 1)[1].split("\n", 1)[0]
        self.assertNotIn("Fix all the blocking", catalog)
        self.assertNotIn("Close", catalog)
        for outside in ("- At most 3 contract revisions", "in all"):
            with self.subTest(outside=outside):
                self.assertNotIn(outside, text)

    def test_assemble_pilot_decision_only_offers_errata_with_formal_pass(self):
        self.prepare_pilot(phase="awaiting-decision", round_nn="02")
        self.write_contract()
        (self.run_dir / "round-02-build.md").write_text("# Build\n## Limitations\n-\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n- verdict: PASS\n## Observations\n- refuted premise: R2 says nil background; measures alpha 0\n")
        result = self.assemble_request("Pilot", "--gate", "decision")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("pilot-03.md")
        for excerpt in ("Guide (detail in the free answer); Revise the contract; Fail",
                       "round-02-qa.md: refuted premise: R2 says nil background; measures alpha 0",
                       str(self.run_dir / "round-02-qa.md"), "- The skill's rule of two failed attempts"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertNotIn("Record erratum", text.split("Row of the gate", 1)[0])
        self.assertNotIn(str(self.run_dir / "round-02-build.md"), text)
        for notes, errata in ((f"- {T3} qa r02: rounds.py qa 0, formal PASS (E1-E20)\n", True),
                              (f"- {T2} qa r02: rounds.py qa 0, formal PASS\n- {T3} qa r02: rounds.py qa 1, FAIL\n", False),
                              (f"- {T3} qa r01: rounds.py qa 0, formal PASS\n", False)):
            with self.subTest(notes=notes):
                self.prepare_pilot(phase="awaiting-decision", round_nn="02", notes=notes)
                self.assertEqual(self.assemble_request("Pilot", "--gate", "decision").returncode, 0)
                (self.assertIn if errata else self.assertNotIn)(
                    "Revise the contract; Record erratum (only with a formal `PASS` and no red canonical gate); Fail", self.request_doc("pilot-03.md"))

    def test_assemble_pilot_limit_adds_five_and_carries_the_last_two_rounds(self):
        self.prepare_pilot(phase="awaiting-decision", round_nn="05",
                             extra="- next action: limit of 5 rounds reached\n")
        self.write_contract()
        for name in ("round-03-qa.md", "round-04-qa.md", "round-05-qa.md", "round-05-qa-reask.md"):
            (self.run_dir / name).write_text("# QA\n")
        result = self.assemble_request("Pilot", "--gate", "limit")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("pilot-03.md")
        self.assertIn("Raise to 10; Revise the contract; Fail", text)
        self.assertIn("- Rounds:", text)
        for name, inside in (("round-05-qa-reask.md", True), ("round-04-qa.md", True), ("round-05-qa.md", False),
                             ("round-03-qa.md", False)):
            with self.subTest(name=name):
                (self.assertIn if inside else self.assertNotIn)(str(self.run_dir / name), text)

    def test_assemble_pilot_requires_a_valid_gate(self):
        self.prepare_pilot()
        self.write_contract()
        for options, code, message_text in (((), 2, "--gate"), (("--gate", "final"), 2, "gate outside the Pilot"),
                                         (("--gate", "review-01"), 1, "review-01")):
            with self.subTest(options=options):
                result = self.assemble_request("Pilot", *options)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(message_text, result.stdout + result.stderr)
        self.prepare_qa()
        result = self.assemble_request("QA", "--gate", "contract")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--gate only applies to the Pilot", result.stderr)

    def test_assemble_pilot_retry_to_the_same_worker_uses_the_next_file(self):
        self.prepare_pilot()
        self.write_contract()
        result = self.assemble_request("Pilot", "--gate", "contract", "--variant", "retry", note="## Gaps covers 1 of 3\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("pilot-03.md")
        self.assertIn(f"output: {self.run_dir / 'pilot-03.md'}", text)
        self.assertIn("## Gaps covers 1 of 3", text)
        self.assertNotIn("Policy", text)

    def test_assemble_critic_carries_literal_base_and_skill_template(self):
        self.write_run(phase="critique", round_nn="00", contract="contract-r2.md")
        self.write_contract(n=2)
        (self.run_dir / "design").mkdir()
        result = self.assemble_request("Critic")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("critic-r2.md")
        for excerpt in ("role: Critic\n", "phase: critique\n", f"directory: {self.run_dir}\n",
                       f"output: {self.run_dir / 'contract-r2-critique.md'}\n", str(self.run_dir / "ticket.md"),
                       str(self.run_dir / "contract-r2.md"), str(self.run_dir / "design"),
                       f"git -C {self.worktree} show {self.head}:<path>` for any file, starting with `AGENTS.md`",
                       "You only read: you do not edit, commit, or run builds or tests.",
                       "# Critique contract-r2\n", f"- run: {RUN_ID}\n", "| Id | Type | Severity | Where | Source |",
                       "`verdict` is `READY` or `REVISE`", "The shell of your commands is zsh"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertNotIn("{{", text)
        result = self.assemble_request("Critic", "--variant", "retry", note="## Understanding is missing\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        retry = self.request_doc("critic-r2-retry.md")
        self.assertIn(f"output: {self.run_dir / 'contract-r2-critique-retry.md'}", retry)
        self.assertIn("## Understanding is missing", retry)

    def test_assemble_pilot_refuses_a_contract_with_a_sensitive_path(self):
        self.prepare_pilot()
        self.write_contract()
        project_name = self.run_dir / "project.md"
        project_name.write_text(project_name.read_text().replace("- test_paths:", "- sensitive_paths: A.swift\n- test_paths:"))
        result = self.assemble_request("Pilot", "--gate", "contract")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("the contract changes a sensitive path (A.swift): the contract gate belongs to the human", result.stdout)
        self.assertFalse((self.run_dir / "requests" / "pilot-03.md").exists())
        # only the contract gate changes owner
        self.prepare_pilot(phase="awaiting-decision", round_nn="02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- verdict: FAIL\n")
        result = self.assemble_request("Pilot", "--gate", "decision")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def prepare_reviewer(self, nn="01", scope="full", decisions="", authorization=True, notes=None):
        extra = (f"- last validated commit: {self.head}\n- next action: await Reviewer review-{nn} ({scope})\n"
                 "- autodrive: yes\n")
        self.write_run(phase="review", round_nn="02", contract="contract-r3.md", extra=extra,
                             notes=f"{f'- {T3} gate r02: 0' if notes is None else notes}\n\n## Decisions\n{decisions}")
        self.gate_evidence("02")
        self.write_contract()
        if not authorization:
            profile = self.run_dir / "project.md"
            profile.write_text(profile.read_text().replace("- execution_authorization: contract\n", ""))

    def test_assemble_reviewer_refuses_a_gate_log_from_another_commit(self):
        self.prepare_reviewer()
        log = self.run_dir / "evidence" / "r02-gate-orchestrator.txt"
        for text in (f"commit: {'a' * 40}\n$ make verify\n", None):
            with self.subTest(text=text):
                log.write_text(text) if text else log.unlink()
                result = self.assemble_request("Reviewer")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("gate log of r02 is not from the last validated commit: run step.py gate", result.stdout)

    def test_assemble_full_reviewer_carries_literal_lenses_and_template(self):
        self.prepare_reviewer()
        (self.run_dir / "design").mkdir()
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("reviewer-01.md")
        literals = re.findall(r'literally: \"([^\"]+)\"', REVISION.split("\n3. ", 1)[1].split("\n4. ", 1)[0])
        self.assertEqual(len(literals), 8)
        for excerpt in ("role: Reviewer\n", f"directory: {self.worktree}\n", f"commit: {self.head}\n",
                       f"output: {self.run_dir / 'review-01.md'}\n", f"{self.head}..{self.head}",
                       str(self.run_dir / "contract-r3.md"), str(self.run_dir / "ticket.md"), str(self.run_dir / "design"),
                       str(self.run_dir / "evidence" / "r02-gate-orchestrator.txt"), "r02-gate-xcresult-1.json",
                       "adherence to the contract", "does the new test run in the `gate`", *literals,
                       "- risk: <low|medium|high>", "# Review 01\n", f"- run: {RUN_ID}\n", "- review: 01\n", f"- commit: {self.head}\n",
                       "| Id | Severity | Location | Finding | Suggestion |"):
            with self.subTest(excerpt=excerpt[:60]):
                self.assertIn(excerpt, text)
        for outside in ("- scope:", "This is a fix review", "quick fix", "{{"):
            with self.subTest(outside=outside):
                self.assertNotIn(outside, text)
        self.prepare_reviewer(authorization=False)
        self.assertEqual(self.assemble_request("Reviewer").returncode, 0)
        self.assertNotIn(literals[-1], self.request_doc("reviewer-01.md"))

    def test_assemble_reviewer_points_to_the_quick_fix_qa_did_not_validate(self):
        self.prepare_reviewer(notes=f"- {T2} quick fix r01: {'c' * 40}..{'d' * 40}\n"
                                    f"- {T3} gate r02: 0\n- {T3} quick fix r02: {'a' * 40}..{self.head}")
        self.assertEqual(self.assemble_request("Reviewer").returncode, 0)
        text = self.request_doc("reviewer-01.md")
        self.assertIn(f"`{'a' * 40}..{self.head}`", text)
        self.assertIn("without a new QA validation", text)
        self.assertNotIn("c" * 40, text)

    def make_commit(self, files):
        """Writes (or deletes, with `None`) each file in the worktree, commits and returns the SHA."""
        for name, text in files.items():
            path = self.worktree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text)
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")):
            subprocess.run(["git", "-C", str(self.worktree), *args], check=True, capture_output=True)
        return subprocess.run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"], check=True, capture_output=True,
                              text=True).stdout.strip()

    def test_assemble_reviewer_lists_the_changed_existing_tests(self):
        base = self.make_commit({"AppTests/PrazoTests.swift": "a\n", "AppTests/Ação Tests.swift": "a\n",
                              "AppTests/VelhoTests.swift": "a\n", "AppTests/IntactoTests.swift": "a\n", "A.swift": "a\n"})
        meio = self.make_commit({"AppTests/PrazoTests.swift": "b\n", "AppTests/VelhoTests.swift": None,
                              "AppTests/NovoTests.swift": "a\n", "A.swift": "b\n"})
        self.head = self.make_commit({"AppTests/Ação Tests.swift": "b\n", "AppTests/NovoTests.swift": "b\n"})
        self.prepare_reviewer()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("reviewer-01.md")
        self.assertIn("already existed and changed in this range: `AppTests/Ação Tests.swift`, `AppTests/PrazoTests.swift`, "
                      "`AppTests/VelhoTests.swift` (deleted).", text)
        for outside in ("NovoTests", "IntactoTests", "`A.swift`", "{{"):
            with self.subTest(outside=outside):
                self.assertNotIn(outside, text)
        # In the fix review, the range starts at the commit of the previous review
        (self.run_dir / "review-01.md").write_text(
            f"# Review 01\n- commit: {meio}\n- verdict: REQUEST-CHANGES\n\n| Id | Severity | Location | Finding | Suggestion |\n"
            "|---|---|---|---|---|\n| F1 | minor | A.swift:1 | error | swap |\n")
        self.prepare_reviewer(nn="02", scope="fix review-01",
                              decisions=f"- {T1} adjustment review-01 (pilot): \"fix F1\"\n")
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("reviewer-02.md")
        self.assertIn("changed in this range: `AppTests/Ação Tests.swift`, `AppTests/NovoTests.swift`.", text)
        self.assertNotIn("PrazoTests", text)

    def test_assemble_reviewer_lists_the_tests_changed_after_the_red_commit(self):
        base, new = self.head, "AppTests/Ação Tests.swift"
        red1 = self.make_commit({new: "x == 2\n", "AppTests/FirmeTests.swift": "a\n"})
        middle = self.make_commit({"A.swift": "b\n", new: "true\n"})
        red2 = self.make_commit({"AppTests/OutroTests.swift": "a\n"})
        self.head = self.make_commit({"A.swift": "c\n", "AppTests/OutroTests.swift": "b\n"})
        self.prepare_reviewer()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        for nn, sha in (("01", red1), ("02", red2)):
            (self.run_dir / f"round-{nn}-build.md").write_text(
                f"# Build round {nn}\n## Red\n- make test → 2; commit: {sha}; testN\n## Checks\n")
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.request_doc("reviewer-01.md")
        self.assertIn(f"recorded them failing: `{new}` since `{red1}`, `AppTests/OutroTests.swift` since `{red2}`.", text)
        self.assertNotIn("FirmeTests", text)
        self.assertNotIn("already existed and changed", text)
        # In the fix review, only the red commits of its range
        (self.run_dir / "review-01.md").write_text(
            f"# Review 01\n- commit: {middle}\n- verdict: REQUEST-CHANGES\n\n| Id | Severity | Location | Finding | Suggestion |\n"
            "|---|---|---|---|---|\n| F1 | minor | A.swift:1 | error | swap |\n")
        self.prepare_reviewer(nn="02", scope="fix review-01",
                              decisions=f"- {T1} adjustment review-01 (pilot): \"fix F1\"\n")
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"recorded them failing: `AppTests/OutroTests.swift` since `{red2}`.",
                      self.request_doc("reviewer-02.md"))

    def test_assemble_reviewer_without_changed_existing_test_omits_the_notice(self):
        base = self.head
        self.head = self.make_commit({"AppTests/NovoTests.swift": "a\n", "A.swift": "b\n"})
        self.prepare_reviewer()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {base}"))
        self.assertEqual(self.assemble_request("Reviewer").returncode, 0)
        self.assertNotIn("already existed and changed", self.request_doc("reviewer-01.md"))
        self.assertNotIn("recorded them failing", self.request_doc("reviewer-01.md"))

    def test_assemble_reviewer_with_invalid_interval_exits_1(self):
        self.prepare_reviewer()
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace(f"- base: main @ {self.head}", f"- base: main @ {'a' * 40}"))
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"git diff failed for the range {'a' * 40}..{self.head}", result.stdout)

    def test_assemble_reviewer_without_green_gate_exits_1(self):
        for notes in ("", f"- {T3} gate r01: 0", f"- {T2} gate r02: 0\n- {T3} gate r02: 2"):
            with self.subTest(notes=notes):
                self.prepare_reviewer(notes=notes)
                result = self.assemble_request("Reviewer")
                self.assertEqual(result.returncode, 1)
                self.assertIn("gate r02 without code 0: run step.py gate", result.stdout)

    def test_assemble_pilot_decision_with_red_gate_carries_the_log_and_offers_no_errata(self):
        self.prepare_pilot(phase="awaiting-decision", round_nn="02",
                             notes=f"- {T2} qa r02: rounds.py formal PASS\n- {T3} gate r02: 2\n")
        self.write_contract()
        self.gate_evidence("02")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n- verdict: PASS\n")
        self.inputs_dir.mkdir(parents=True, exist_ok=True)
        (self.inputs_dir / "gate-r02-fix-1.md").write_text("- commit: -\n")
        self.assertEqual(self.assemble_request("Pilot", "--gate", "decision").returncode, 0)
        text = self.request_doc("pilot-03.md")
        self.assertIn(str(self.run_dir / "evidence" / "r02-gate-orchestrator.txt"), text)
        self.assertIn(str(self.inputs_dir / "gate-r02-fix-1.md"), text)
        self.assertNotIn("Record erratum", text.split("Row of the gate", 1)[0])

    def test_assemble_fix_reviewer_carries_only_the_selected_findings(self):
        table = ("| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n"
                  "| F1 | blocking | A.swift:1 | error one | swap one |\n| F2 | minor | A.swift:2 | error two | swap two |\n"
                  "| F3 | minor | A.swift:3 | error three | swap three |\n")
        previous, self.head = self.head, self.make_commit({"A.swift": "b\n"})
        (self.run_dir / "review-01.md").write_text(f"# Review 01\n- commit: {previous}\n- verdict: REQUEST-CHANGES\n\n{table}")
        fix = re.search(r'literally: \"(This is a fix review[^\"]+)\"', REVISION).group(1)
        for answer, kept, leaving in (("fix F1 F3", ("F1", "F3"), ("F2",)),
                                      ("Fix all the blocking", ("F1",), ("F2", "F3"))):
            with self.subTest(answer=answer):
                self.prepare_reviewer(nn="02", scope="fix review-01",
                                      decisions=f"- {T1} adjustment review-01 (pilot): \"{answer}\"\n")
                result = self.assemble_request("Reviewer")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                text = self.request_doc("reviewer-02.md")
                self.assertIn(f"{previous}..{self.head}", text)
                self.assertIn(fix.replace("review-MM", "review-01"), text)
                self.assertIn("- scope: fix review-01\n", text)
                for f in kept:
                    self.assertIn(f"| {f} |", text)
                for f in leaving:
                    self.assertNotIn(f"| {f} |", text)

    def test_assemble_reviewer_without_the_review_record_exits_1(self):
        self.prepare_reviewer()
        run = self.run_dir / "run.md"
        run.write_text(re.sub(r"- next action: [^\n]*\n", "", run.read_text()))
        result = self.assemble_request("Reviewer")
        self.assertEqual(result.returncode, 1)
        self.assertIn("await Reviewer review-NN", result.stdout)

    def test_check_refuses_wrong_output_and_commit_of_the_readers(self):
        self.prepare_reviewer()
        self.assertEqual(self.assemble_request("Reviewer").returncode, 0)
        file = self.run_dir / "requests" / "reviewer-01.md"
        text = file.read_text().replace(f"commit: {self.head}\n", f"commit: {'b' * 40}\n", 1)
        self.assertTrue(any(p.startswith("commit:") for p in request.check(self.run_dir, text, file)))
        self.write_run(phase="critique", round_nn="00", contract="contract-r2.md")
        self.write_contract(n=2)
        self.assertEqual(self.assemble_request("Critic").returncode, 0)
        file = self.run_dir / "requests" / "critic-r2.md"
        text = file.read_text().replace("contract-r2-critique.md", "contract-r1-critique.md")
        self.assertTrue(any(p.startswith("output:") for p in request.check(self.run_dir, text, file)))
        self.prepare_pilot()
        self.write_contract()
        self.assertEqual(self.assemble_request("Pilot", "--gate", "contract").returncode, 0)
        file = self.run_dir / "requests" / "pilot-03.md"
        text = file.read_text().replace("pilot-03.md", "pilot-02.md")
        self.assertTrue(any(p.startswith("output:") for p in request.check(self.run_dir, text, file)))


    def commit_on_base(self, files: dict[str, str]) -> str:
        """Writes the files at the base (the run's repository), commits and records the new SHA in `run.md`."""
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for name, text in files.items():
            (self.worktree / name).parent.mkdir(parents=True, exist_ok=True)
            (self.worktree / name).write_text(text)
        for args in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "ontology")):
            subprocess.run(["git", "-C", str(self.worktree), *args], check=True, capture_output=True, env=environment)
        self.head = subprocess.run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"], check=True, env=environment,
                                   capture_output=True, text=True).stdout.strip()
        return self.head

    def index_requests(self) -> dict[str, str]:
        AssembleTest.prepare_planner(self)
        self.assertEqual(self.assemble_request("Planner").returncode, 0)
        self.write_run(phase="critique", round_nn="00", contract="contract-r2.md")
        self.write_contract(n=2)
        result = self.assemble_request("Critic")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return {"Planner": self.request_doc("planner-r1.md"), "Critic": self.request_doc("critic-r2.md")}

    def test_request_cites_the_base_index(self):
        new = '{"indice": "_docs/ddd/state/ontology-index.jsonl", "testes": "AppTests", "dominio": "DomainInvariants"}\n'
        for label, files, index in (
                ("base with ontologia.json", {"ontologia.json": new}, "_docs/ddd/state/ontology-index.jsonl"),
                ("the product's own index", {"ontologia.json": '{"indice": "docs/ontologia/indice.jsonl", "testes": "AppTests", "dominio": "Regras"}\n'},
                 "docs/ontologia/indice.jsonl"),
                ("base with only the old marker", {"flows/_quality/ontology-tools.py": "# old engine\n"},
                 "_docs/ddd/state/ontology-index.jsonl")):
            with self.subTest(label):
                AssembleTest.setUp(self)
                enable_ontology(self.run_dir)
                self.commit_on_base(files)
                for role, text in self.index_requests().items():
                    self.assertIn(f"git -C {self.worktree} show {self.head}:{index}`", text, role)
                    self.assertNotIn("{{", text, role)
                    self.assertIsNone(re.search(r"ontology-index\.json\b", text), role)

    def test_request_cites_the_base_rules_folder(self):
        product_text = '{"indice": "i.jsonl", "testes": "DemoLegacyTests", "dominio": "DomainInvariants"}\n'
        for label, files, folder in (
                ("product folder", {"ontologia.json": product_text}, "DemoLegacyTests/DomainInvariants"),
                ("base without ontologia.json", {"README.md": "x\n"}, "DemoAppTests/DomainInvariants")):
            with self.subTest(label):
                AssembleTest.setUp(self)
                enable_ontology(self.run_dir)
                self.commit_on_base(files)
                for role, text in self.index_requests().items():
                    self.assertIn(f"grep -i <word> {self.head} -- {folder}`", text, role)

    def test_developer_request_cites_the_base_rules_folder(self):
        enable_ontology(self.run_dir)
        self.commit_on_base({"ontologia.json": '{"indice": "i.jsonl", "testes": "DemoLegacyTests", '
                                                 '"dominio": "DomainInvariants"}\n'})
        AssembleTest.write_run(self)
        AssembleTest.write_contract(self, ontology="- creates: x1")
        result = self.assemble_request()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("in `DemoLegacyTests/DomainInvariants/<BC>/`, followed by", self.request_doc())

    def test_rules_folder_without_tests_or_domain_fails_citing_the_field_and_the_sha(self):
        for field, text in (("testes", '{"indice": "i.jsonl", "dominio": "D"}\n'),
                             ("dominio", '{"indice": "i.jsonl", "testes": "T", "dominio": ""}\n')):
            with self.subTest(field):
                AssembleTest.setUp(self)
                sha = self.commit_on_base({"ontologia.json": text})
                with self.assertRaises(assemble.Missing) as error:
                    assemble.ontology_domain(str(self.worktree), sha)
                self.assertIn(f"`{field}`", str(error.exception))
                self.assertIn(sha, str(error.exception))

    def test_planner_request_covers_the_base_index_in_the_contract_check(self):
        for label, files, index in (
                ("the product's own index", {"ontologia.json": '{"indice": "docs/ontologia/indice.jsonl", "testes": "AppTests", "dominio": "Regras"}\n'},
                 "docs/ontologia/indice.jsonl"),
                ("base without ontologia.json", {}, "_docs/ddd/state/ontology-index.jsonl")):
            with self.subTest(label):
                AssembleTest.setUp(self)
                enable_ontology(self.run_dir)
                self.commit_on_base(files or {"README.md": "x\n"})
                AssembleTest.prepare_planner(self)
                self.assertEqual(self.assemble_request("Planner").returncode, 0)
                self.assertIn(f"`## Files` covers `{index}` (plus", self.request_doc("planner-r1.md"))

    def test_ontology_index_with_broken_ontologia_json_fails_citing_file_and_sha(self):
        for label, text in (("unreadable json", "{not json"), ("without indice", '{"nome": "x"}\n'),
                              ("empty indice", '{"indice": ""}\n'), ("indice that is not text", '{"indice": 3}\n'),
                              ("json that is not an object", "[]\n")):
            with self.subTest(label):
                AssembleTest.setUp(self)
                enable_ontology(self.run_dir)
                sha = self.commit_on_base({"ontologia.json": text})
                with self.assertRaises(assemble.Missing) as error:
                    assemble.ontology_index(str(self.worktree), sha)
                self.assertIn("ontologia.json", str(error.exception))
                self.assertIn(sha, str(error.exception))
                AssembleTest.prepare_planner(self)
                result = self.assemble_request("Planner")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(sha, result.stdout)
                self.assertFalse((self.run_dir / "requests" / "planner-r1.md").exists())

    def test_ontology_index_with_non_utf8_ontologia_json_fails_citing_file_and_sha(self):
        (self.worktree / "ontologia.json").write_bytes(b'{"indice": "\xff"}')
        sha = self.commit_on_base({})
        with self.assertRaises(assemble.Missing) as error:
            assemble.ontology_index(str(self.worktree), sha)
        self.assertIn("ontologia.json", str(error.exception))
        self.assertIn(sha, str(error.exception))

    def test_ontology_index_with_unreadable_base_fails_instead_of_using_the_default_path(self):
        enable_ontology(self.run_dir)
        self.commit_on_base({"ontologia.json": '{"indice": "docs/outro.jsonl"}\n'})
        absent = "0" * 40
        for label, repo, sha in (("SHA missing from the repository", str(self.worktree), absent),
                                  ("nonexistent repository", str(self.worktree / "does-not-exist"), self.head)):
            with self.subTest(label):
                with self.assertRaises(assemble.Missing) as error:
                    assemble.ontology_index(repo, sha)
                self.assertIn(sha, str(error.exception))
        AssembleTest.prepare_planner(self)
        run_md = self.run_dir / "run.md"
        run_md.write_text(run_md.read_text().replace(self.head, absent))
        result = self.assemble_request("Planner")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(absent, result.stdout)
        self.assertFalse((self.run_dir / "requests" / "planner-r1.md").exists())

    def test_ontology_index_does_not_look_at_the_checkout(self):
        base = self.commit_on_base({"README.md": "x\n"})
        (self.worktree / "ontologia.json").write_text('{"indice": "docs/outro.jsonl"}\n')
        self.assertEqual(assemble.ontology_index(str(self.worktree), base), "_docs/ddd/state/ontology-index.jsonl")

if __name__ == "__main__":
    unittest.main()
