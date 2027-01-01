"""Separation between I+C and Expectations: the Developer's inputs and the skill's rules."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.harness import skill  # noqa: E402

FIRE = ROOT / "skills/fire"
SCRIPT = FIRE / "scripts/inputs.py"
SKILL = skill.whole()
TEARDOWN = (FIRE / "modes/teardown.md").read_text()
REQUESTS = {path.stem: path.read_text() for path in (FIRE / "requests").glob("*.md")}
REQUEST_PY = (FIRE / "scripts/request.py").read_text()
ASSEMBLE_PY = (FIRE / "scripts/assemble.py").read_text()

CONTRACT = """# Contract PROJ-1 r1
## Intent
Filter items by unit.
## Context
The unit comes from `Unit.name`.
## Expectations
- E1: lists only items of the unit
- E2: an empty unit shows all
## Out of scope
- units screen
## Files
- Sources/Feature/
## Decisions and gaps
- design trigger: none
"""


class InputsScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "contract-r1.md").write_text(CONTRACT)
        (self.tmp / "ticket.md").write_text("- source: github https://github.com/o/r/issues/1\n# PROJ-1 title\n")

    def _run(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_writes_contract_without_expectations_title_and_ids(self):
        out = self.tmp / "inputs_dir"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(out / "implementation.md"))
        text = (out / "implementation.md").read_text()
        for absent in ("Expectations", "E1", "E2", "# Contract", "contract-r1"):
            self.assertNotIn(absent, text)
        for present in ("## Intent", "Filter items", "## Context", "## Out of scope", "## Files",
                        "- Sources/Feature/", "- design trigger: none"):
            self.assertIn(present, text)
        self.assertEqual(result.stderr, "")
        self.assertEqual((out / "ticket.md").read_text(), "- source: github https://github.com/o/r/issues/1\n# PROJ-1 title\n")
        self.assertFalse((out / "design").exists())

    def test_copies_ticket_design_so_relative_paths_hold(self):
        (self.tmp / "design").mkdir()
        (self.tmp / "design/screen.png").write_bytes(b"\x89PNG")
        out = self.tmp / "inputs_dir"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((out / "design/screen.png").read_bytes(), b"\x89PNG")

    def test_keeps_requirement_with_product_error_code(self):
        rule = "When the server returns E42, keep the local data."
        (self.tmp / "contract-r1.md").write_text(CONTRACT.replace("## Context\n", f"## Context\n{rule}\n"))
        out = self.tmp / "inputs_dir"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(rule, (out / "implementation.md").read_text())

    def test_ambiguous_reference_fails_without_deleting_requirement_or_overwriting_inputs(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                out = self.tmp / str(existing)
                if existing:
                    out.mkdir()
                    (out / "implementation.md").write_text("previous inputs")
                contract = CONTRACT.replace("## Context\n", "## Context\nE1 must preserve the local data.\n")
                (self.tmp / "contract-r1.md").write_text(contract)
                result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
                self.assertEqual(result.returncode, 1)
                self.assertIn("E1", result.stderr)
                self.assertIn("ambiguous reference", result.stderr)
                self.assertEqual((self.tmp / "contract-r1.md").read_text(), contract)
                if existing:
                    self.assertEqual((out / "implementation.md").read_text(), "previous inputs")
                    self.assertFalse((out / "ticket.md").exists())
                else:
                    self.assertFalse(out.exists())

    def test_check_checks_the_contract_without_writing(self):
        # Regression: the approved contract cited E<n> in Decisions and gaps and only got stuck after the worktree.
        contract = self.tmp / "contract-r1.md"
        contract.write_text(CONTRACT)
        result = self._run("--check", str(contract))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        contract.write_text(CONTRACT + "- resolved gap: edge of E2 (reading: empty; reason: ticket)\n")
        result = self._run("--check", str(contract))
        self.assertEqual(result.returncode, 1)
        self.assertIn("ambiguous reference outside Expectations: E2", result.stderr)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), sorted(["contract-r1.md", "ticket.md"]))
        self.assertEqual(self._run("--check").returncode, 2)

    def test_check_requires_a_destination_for_each_ticket_criterion(self):
        contract = self.tmp / "contract-r1.md"
        for line, code in (('- AC1 "filters: by name": E1, E2', 0), ('- AC1 "x": out of scope — no screen', 0),
                           ('- AC1 "x": open gap', 0), ('- AC1 "x"', 1), ('- AC1 "x": later', 1),
                           ('- AC1 "x": E1, E9', 1)):
            with self.subTest(line=line):
                contract.write_text(CONTRACT.replace("- E1:", f"{line}\n- E1:"))
                result = self._run("--check", str(contract))
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertIn("AC1", result.stderr)

    def test_missing_entry_fails_without_writing(self):
        out = self.tmp / "inputs_dir"
        result = self._run(str(self.tmp / "does-not-exist.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(out.exists())

    def test_decorated_ids_also_require_revision_when_ambiguous(self):
        for declaration in ("**E1**:", "**E1:**", "`E1`:"):
            with self.subTest(declaration=declaration):
                contract = CONTRACT.replace("- E1:", f"- {declaration}")
                contract = contract.replace("## Context\n", "## Context\nE1 must preserve data.\n")
                (self.tmp / "contract-r1.md").write_text(contract)
                out = self.tmp / "inputs_dir"
                result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
                self.assertEqual(result.returncode, 1)
                self.assertIn("ambiguous reference", result.stderr)
                self.assertFalse(out.exists())


class ProbeScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.worktree, self.inputs_dir, self.run_dir, self.bin = (self.tmp / n for n in ("wt", "ins", "run", "bin"))
        for path in (self.worktree, self.inputs_dir, self.run_dir, self.bin):
            path.mkdir()

    def _run(self, xcrun_exit: int, *command: str):
        xcrun = self.bin / "xcrun"
        xcrun.write_text(f"#!/bin/sh\nexit {xcrun_exit}\n")
        xcrun.chmod(0o755)
        return subprocess.run(["sh", str(FIRE / "scripts/probe.sh"), str(self.worktree), str(self.inputs_dir),
                               str(self.run_dir / "probe.md"), *command], capture_output=True, text=True,
                              env={"PATH": f"{self.bin}:/usr/bin:/bin"})

    def test_success_deletes_markers_and_writes_report(self):
        result = self._run(0, "xcrun", "simctl", "list", "devices")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in (*self.worktree.iterdir(), *self.inputs_dir.iterdir())), [])
        report = (self.run_dir / "probe.md").read_text()
        self.assertIn(f"- write to {self.inputs_dir}: ok", report)
        self.assertIn("- xcrun simctl list devices: ok", report)

    def test_probe_runs_the_command_inside_the_worktree(self):
        mark = self.worktree / "mark"
        mark.write_text(f"#!/bin/sh\npwd -P > {self.tmp}/pwd.txt\n")
        mark.chmod(0o755)
        result = self._run(0, "./mark")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.tmp / "pwd.txt").read_text().strip(), str(self.worktree.resolve()))
        self.assertIn("- ./mark: ok", (self.run_dir / "probe.md").read_text())

    def test_simctl_or_write_failure_exits_1(self):
        self.assertEqual(self._run(1, "xcrun", "simctl", "list", "devices").returncode, 1)
        self.assertIn("xcrun simctl list devices: failed", (self.run_dir / "probe.md").read_text())
        self.inputs_dir.rmdir()
        result = self._run(0, "xcrun", "simctl", "list", "devices")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"- write to {self.inputs_dir}: failed", result.stdout)

    def test_platform_command_appears_in_the_report(self):
        result = self._run(0, "xcrun", "--version")  # the fake xcrun exits with 0 for any argument
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- xcrun --version: ok", (self.run_dir / "probe.md").read_text())

    def test_runs_the_received_command_with_the_arguments(self):
        # `test` is not the fake xcrun: only the command received, with its arguments, produces these results
        present, nonexistent = self.tmp / "exists", self.tmp / "does-not-exist"
        present.mkdir()
        ok = self._run(1, "test", "-d", str(present))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn(f"- test -d {present}: ok", (self.run_dir / "probe.md").read_text())
        fail = self._run(0, "test", "-d", str(nonexistent))
        self.assertEqual(fail.returncode, 1)
        self.assertIn(f"- test -d {nonexistent}: failed", (self.run_dir / "probe.md").read_text())

    def test_old_three_argument_format_exits_2(self):
        result = self._run(0)  # without a command
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stderr)
        self.assertFalse((self.run_dir / "probe.md").exists())
        self.assertEqual(sorted(p.name for p in (*self.worktree.iterdir(), *self.inputs_dir.iterdir())), [])


class HarnessEnvironmentTest(unittest.TestCase):
    def test_whoami_and_user_follow_the_stub_user(self):
        from tests.harness import env_fake, sandbox_v1
        root = Path(tempfile.mkdtemp())
        env_fake.install(root)
        (root / "scenario.json").write_text("{}")
        env = {**sandbox_v1.env(root), "PATH": f"{root / 'bin'}:/usr/bin:/bin"}
        self.assertEqual((env["USER"], env["LOGNAME"]), ("fire-test", "fire-test"))
        out = subprocess.run(["whoami"], capture_output=True, text=True, env=env).stdout.strip()
        self.assertEqual(out, "fire-test")

    def test_none_trigger_with_period_or_justification_counts_as_none(self):
        from tests.harness import audit
        contract = Path(tempfile.mkdtemp()) / "contract-r1.md"
        for text, expected in (("- design trigger: none.\n", "none"),
                               ("- design trigger: none. The ticket only formats.\n- design trigger: none\n",
                                "none"),
                               ("- design trigger: realm, sync\n", "realm, sync"),
                               ("- design trigger: none\n- design trigger: realm\n", "")):
            with self.subTest(text=text):
                contract.write_text(text)
                self.assertEqual(audit._trigger(contract), expected)


class WaitScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.sub = self.home / ".claude/projects/p/s1/subagents"
        self.sub.mkdir(parents=True)
        self.name = "fire-20261124T000000Z-planner"
        self.transcript = self.sub / "agent-a1.jsonl"
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"description": self.name, "agentType": "general-purpose"}))
        self.output = str(self.tmp / "contract-r1.md")

    def _write(self, *events):
        self.transcript.write_text("".join(json.dumps(e) + "\n" for e in events))

    @staticmethod
    def _msg(role, text, stop=None):
        message = {"role": role, "content": [{"type": "text", "text": text}]}
        if stop:
            message["stop_reason"] = stop
        return {"type": role, "message": message}

    def _args(self, limit, name=None):
        return [sys.executable, str(FIRE / "scripts/wait.py"), "--name", name or self.name, self.output, limit]

    def _env(self, interval=None):
        """`interval` changes the pause between checks of `wait.py` (default 10 s); the tests that wait for the line
        to appear pass 0.2 so as not to pay the whole interval."""
        extra = {} if interval is None else {"FIRE_WAIT_INTERVAL": interval}
        return {**os.environ, "HOME": str(self.home), **extra}

    def _run(self, limit="0", name=None):
        return subprocess.run(self._args(limit, name), env=self._env(), capture_output=True, text=True)

    def test_non_numeric_deadline_exits_3(self):
        result = self._run(limit="abc")
        self.assertEqual(result.returncode, 3)
        self.assertTrue(result.stderr.startswith("invalid time limit: abc"), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_request_text_and_return_of_another_output_do_not_count(self):
        self._write(self._msg("user", f"answer FIRE-DONE {self.output}"),
                    self._msg("assistant", "FIRE-DONE /other/contract-r0.md"))
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    def test_worker_done_and_blocked_with_the_requested_output(self):
        self._write(self._msg("user", "request"), self._msg("assistant", f"Done.\n\n**FIRE-DONE {self.output}**"))
        result = self._run()
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (0, f"FIRE-DONE {self.output}"))
        self._write(self._msg("assistant", f"FIRE-BLOCKED {self.output} no access to the worktree"))
        self.assertEqual(self._run().returncode, 1)

    def test_path_with_the_same_prefix_does_not_end_the_wait(self):
        for marker in ("FIRE-DONE", "FIRE-BLOCKED"):
            for suffix in ("-retry", ".bak", "/other.md"):
                with self.subTest(marker=marker, suffix=suffix):
                    self._write(self._msg("assistant", f"{marker} {self.output}{suffix}"))
                    result = self._run()
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertEqual(result.stdout, "")

    def test_path_with_spaces_and_done_with_extra_text(self):
        self.output = str(self.tmp / "folder with spaces" / "report é.md")
        Path(self.output).parent.mkdir()
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}"))
        self.assertEqual(self._run().returncode, 0)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output} extra text"))
        self.assertEqual(self._run().returncode, 2)
        self._write(self._msg("assistant", f"FIRE-BLOCKED {self.output}\tno permission"))
        self.assertEqual(self._run().returncode, 1)

    def test_waits_for_the_line_to_appear(self):
        self._write(self._msg("user", "request"))
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("user", "request"), self._msg("assistant", f"FIRE-DONE {self.output}"))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertIn("FIRE-DONE", stdout)

    def test_default_interval_is_10_seconds(self):
        # Production does not set the variable: the default has to stay 10 s. The tests above speed up through the environment.
        spec = importlib.util.spec_from_file_location("default_wait", FIRE / "scripts/wait.py")
        waiting = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(waiting)
        self.assertEqual(waiting.DEFAULT_INTERVAL, 10)
        with mock.patch.dict(os.environ):
            os.environ.pop("FIRE_WAIT_INTERVAL", None)
            self.assertEqual(waiting.interval(), 10)
            for value, expected in (("0.2", 0.2), ("3", 3), ("0.05", 0.05), ("abc", 10), ("", 10), ("0", 10), ("-1", 10),
                                    ("nan", 10), ("inf", 10), ("1e-9", 10)):
                with self.subTest(value=value):
                    os.environ["FIRE_WAIT_INTERVAL"] = value
                    self.assertEqual(waiting.interval(), expected)

    def test_invalid_output_exits_3_without_waiting(self):
        for output in ("/round-01-build.md", "relative.md", str(self.tmp / "does-not-exist" / "x.md")):
            with self.subTest(output=output):
                self.output = output
                start = time.monotonic()
                result = self._run(limit="30")
                self.assertEqual(result.returncode, 3)
                self.assertLess(time.monotonic() - start, 5)
                self.assertIn(output, result.stderr)

    def test_meta_that_appears_later_is_found(self):
        (self.sub / "agent-a1.meta.json").unlink()
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}", stop="end_turn"))
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"description": self.name}))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stdout.splitlines(), [f"FIRE-DONE {self.output}", "worker: stopped", "agent: a1"])

    def test_worker_named_by_the_agent_teams_parameter_is_found(self):
        # `Agent` only has `name` with agent teams on; `description` is always there
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"name": self.name, "description": "Planner"}))
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}"))
        self.assertEqual(self._run().returncode, 0)

    def test_exhausted_wait_says_which_agent_to_follow_up(self):
        self._write(self._msg("user", "request"))
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("agent: a1", result.stderr)

    def test_same_name_in_two_sessions(self):
        other_one = self.home / ".claude/projects/p/s2/subagents"
        other_one.mkdir(parents=True)
        (other_one / "agent-b2.meta.json").write_text(json.dumps({"description": self.name}))
        (other_one / "agent-b2.jsonl").write_text(json.dumps(self._msg("assistant", f"FIRE-DONE {self.output}")) + "\n")
        (other_one / "agent-c3.meta.json").write_text("{corrupted")
        self._write(self._msg("user", "request"))
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_meta_of_another_session_does_not_hide_the_current_worker(self):
        old_one = self.home / ".claude/projects/p/s0/subagents"
        old_one.mkdir(parents=True)
        (old_one / "agent-z9.meta.json").write_text(json.dumps({"description": self.name}))
        (old_one / "agent-z9.jsonl").write_text(json.dumps(self._msg("assistant", "something else", stop="end_turn")) + "\n")
        (self.sub / "agent-a1.meta.json").unlink()
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}"))
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"description": self.name}))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stdout.splitlines(), [f"FIRE-DONE {self.output}", "worker: active", "agent: a1"])

    def test_name_without_meta_runs_out_with_2(self):
        result = self._run(name="fire-other-qa-r01")
        self.assertEqual(result.returncode, 2)
        self.assertIn("worker not found", result.stderr)

    def test_worker_state(self):
        done = self._msg("assistant", f"FIRE-DONE {self.output}", stop="end_turn")
        tool_result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}}
        for events, state in (((done,), "worker: stopped"), ((done, tool_result), "worker: active"),
                                ((self._msg("assistant", f"FIRE-DONE {self.output}"),), "worker: active")):
            with self.subTest(state=state):
                self._write(*events)
                self.assertEqual(self._run().stdout.splitlines()[1], state)

    def test_adapter_claude_code_uses_the_script(self):
        adapter = (FIRE / "adapters/claude-code.md").read_text()
        self.assertIn("run without changing or rewriting it `python3 <skill>/scripts/wait.py --name <name> "
                      "<output>`",
                      adapter)
        self.assertNotIn("until <condition>", adapter)


class SkillIsolationTest(unittest.TestCase):
    def test_inputs_failure_pauses_without_calling_the_developer(self):
        from tests.harness import golden

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contract-r1.md").write_text(CONTRACT)
            run = mock.Mock(directory=root, f={"worktree": str(root / "worktree"),
                                              "contract": "contract-r1.md", "run": "run1"})
            failure = subprocess.CompletedProcess([], 1, "", "ambiguous reference: E1")
            with mock.patch.object(golden, "_git", return_value="a" * 40), \
                    mock.patch.object(golden.subprocess, "run", return_value=failure), \
                    mock.patch.object(golden, "_summary", return_value={"status": "waiting"}), \
                    mock.patch.object(golden, "_worker") as worker:
                result = golden._rounds(root, run, {}, mock.Mock(), {}, {})
            self.assertEqual(result, {"status": "waiting"})
            self.assertEqual(run.save.call_args.kwargs["phase"], "awaiting-decision")
            self.assertIn("ambiguous reference", run.save.call_args.kwargs["next_action"])
            worker.assert_not_called()

    def test_probe_runs_the_skill_script(self):
        self.assertIn("- `<skill>` is the directory of this `SKILL.md`", SKILL)
        self.assertIn("Run, without changing or rewriting it, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' "
                      "'{{inputs_dir}}' '{{run_dir}}/probe.md' {{probe}}`", REQUESTS["probe"])

    def test_without_trigger_free_design_and_list_only_check(self):
        self.assertIn("without a trigger, `-` or a technical decision in free text is valid", REQUESTS["planner"])
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertIn("The check is only this list: without a trigger, the content of `## Design` is not checked", stage2)

    def test_developer_writes_and_reads_only_in_inputs(self):
        self.assertIn("`<inputs>` = `<FIRE_WORKTREE_ROOT>/.fire-inputs-<RUN_ID>`", SKILL)
        self.assertIn('ex.inputs_dir / f"round-{ex.nn}-build{suffix}.md"', ASSEMBLE_PY)  # the Developer's output in <inputs>
        stage4 = SKILL.split("### 4. Round: Developer")[1].split("### 5.")[0]
        self.assertIn("python3 <skill>/scripts/inputs.py <run_dir>/contract-rN.md <run_dir>/ticket.md <inputs>", stage4)
        self.assertIn("preserves product codes", stage4)
        self.assertIn("ambiguous reference", stage4)
        self.assertIn("never carries Expectations, `<run_dir>` or a contract path", stage4)
        self.assertIn("Do not look for or read the contract", REQUESTS["developer"])
        self.assertIn("nor the Fire skill: this request already carries everything", REQUESTS["developer"])
        self.assertIn("rounds.py build <run_dir>", stage4)
        self.assertIn("moves the report from `<inputs>` to `<run_dir>`", stage4)

    def test_teardown_removes_inputs(self):
        teardown = TEARDOWN
        self.assertIn('rm -r "<FIRE_WORKTREE_ROOT>/.fire-inputs-<RUN_ID>"', teardown)

    def test_contract_title_does_not_open_a_retry(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertIn("The title `# Contract <TICKET> rN` is informative", stage2)
        self.assertIn("does not open a retry and does not become a gap", stage2)

    def test_worker_edits_only_by_absolute_path(self):
        self.assertIn("Edit and create files only by absolute path inside `directory:`", REQUEST_PY)

    def test_file_missing_at_the_base_does_not_block_the_planner(self):
        self.assertIn("A file missing at the base or a search without results does not block the contract", REQUESTS["planner"])


if __name__ == "__main__":
    unittest.main()
