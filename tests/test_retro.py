"""Retrospective of the run from the reports and the workers' transcripts (`scripts/retro.py`)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import retro  # noqa: E402
from harness import skill  # noqa: E402

SCRIPT = SCRIPTS / "retro.py"
RUN_ID = "20261016T120000Z"
REQUEST = f"role: {{role}}\nrun: {RUN_ID}\nphase: build\nround: 01\n\ntext"


def claude(path: Path, first: str, events: list[dict]) -> None:
    lines = [{"type": "system"}, {"type": "user", "message": {"role": "user", "content": first}}, *events]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(l) for l in lines) + "\n")


def usage(id_: str, command: str) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": id_, "name": "Bash", "input": {"command": command}}]}}


def outcome(id_: str, text: str, error: bool = True) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": id_, "is_error": error, "content": text}]}}


class RetroTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.run_dir = root / "out" / "PROJ-1" / RUN_ID
        self.run_dir.mkdir(parents=True)
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- ticket: PROJ-1\n- run: {RUN_ID}\n- phase: completed\n- round: 02\n"
            "- agents: Planner=dismissed=t1;Developer-r01=dismissed=t2;QA-r01=dismissed=t3\n\n## Notes\n")
        (self.run_dir / "contract-r1.md").write_text("x")
        (self.run_dir / "contract-r1-critique.md").write_text("x")
        (self.run_dir / "round-01-build.md").write_text(
            "# Build round 01\n- commit: abc\n## Plan\n## Obstacles\n"
            "- make test → 2; port 8080 busy; workaround: used 8081; source: platforms/ios-simulator.md\n"
            "## Limitations\n")
        (self.run_dir / "round-01-build-retry.md").write_text("# Build\n## Obstacles\n-\n")
        (self.run_dir / "round-01-qa.md").write_text(
            "# QA round 01\n- verdict: FAIL\n\n## Symptom\n- E3: testSalvaOffline: did not save\n## Observations\n")
        self.claude_dir = root / "claude"
        self.env = {**os.environ, "FIRE_RETRO_CLAUDE_DIR": str(self.claude_dir)}
        self.old = os.environ.copy()
        os.environ.update(FIRE_RETRO_CLAUDE_DIR=str(self.claude_dir))
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old)))

    def assemble_request(self) -> str:
        return retro.assemble_request(self.run_dir)

    def test_declared_obstacles_and_failures(self):
        output = self.assemble_request()
        self.assertIn("- round-01-build: make test → 2; port 8080 busy; workaround: used 8081; "
                      "source: platforms/ios-simulator.md", output)
        self.assertIn("- repeated request: round-01-build-retry.md", output)
        self.assertIn("- FAIL round-01-qa: E3: testSalvaOffline", output)
        self.assertIn("- contract revisions: 1", output)
        self.assertIn("- transcripts: 0 (agents in run.md: 3)", output)
        self.assertIn("- no transcript found: tool errors not checked", output)
        self.assertIn("- findings: 1", output)

    def test_claude_errors_grouped_by_message(self):
        for name, role in (("a.jsonl", "QA"), ("sub/subagents/b.jsonl", "Developer")):
            claude(self.claude_dir / "p" / name, REQUEST.format(role=role), [
                usage("1", "echo ===; ls"), outcome("1", "Exit code 1\n(eval):1: === not found"),
                usage("2", "grep -c x f"), outcome("2", "Exit code 1\n0"),
                usage("3", "make test"), outcome("3", "ok", error=False),
            ])
        output = self.assemble_request()
        self.assertIn("- ×2 (QA r01, Developer r01): (eval):1: === not found ← `Bash: echo ===; ls`", output)
        self.assertIn("- ×2 (QA r01, Developer r01): 0 ← `Bash: grep -c x f`", output)
        self.assertIn("- tool errors: 2", output)
        self.assertIn("- nonzero exits without an error: 2", output)
        self.assertIn("- tool calls: 6", output)
        self.assertIn("- findings: 2", output)

    def test_call_and_error_repeated_in_the_transcript_count_once(self):
        # the host writes the message again in an `api-request-blob` line, with the same ids
        call, error = usage("1", "ls x"), outcome("1", "Permission to use Bash denied")
        claude(self.claude_dir / "p/a.jsonl", REQUEST.format(role="QA"), [
            call, error, *({**event, "type": "api-request-blob"} for event in (call, error)),
            usage("2", "ls x"), outcome("2", "Permission to use Bash denied")])
        output = self.assemble_request()
        self.assertIn("- ×2 (QA r01): Permission to use Bash denied", output)
        self.assertIn("- tool errors: 2", output)
        self.assertIn("- tool calls: 2", output)

    def test_ignores_session_without_request_from_another_run_or_old(self):
        error = [usage("1", "x"), outcome("1", "zsh: command not found: x")]
        claude(self.claude_dir / "orq.jsonl", f"Fire for PROJ-1\nrun: {RUN_ID}", error)
        claude(self.claude_dir / "other.jsonl", REQUEST.format(role="QA").replace(RUN_ID, "20261016T130000Z"), error)
        old_file = self.claude_dir / "old.jsonl"
        claude(old_file, REQUEST.format(role="QA"), error)
        os.utime(old_file, (1000.0, 1000.0))
        self.assertIn("- transcripts: 0", self.assemble_request())

    def test_request_pasted_by_the_terminal(self):
        pasted = f"\n<pasted_content>\n<hc from=\"t3m\">role: QA\nrun: {RUN_ID}\nround: 01\n"
        claude(self.claude_dir / "h.jsonl", pasted, [usage("1", "x"), outcome("1", "zsh: command not found: x")])
        self.assertIn("- ×1 (QA r01): zsh: command not found: x ← `Bash: x`", self.assemble_request())

    def test_request_by_the_file_path(self):
        # 1st message that only points to the file: role and path of the request, without `run:`
        text = "role: {role}\nRead the file /x/PROJ-1/{run}/requests/{name} and follow the request written in it."
        claude(self.claude_dir / "a.jsonl", text.format(role="QA", run=RUN_ID, name="qa-r02.md"),
               [usage("1", "x"), outcome("1", "zsh: command not found: x")])
        claude(self.claude_dir / "b.jsonl", text.format(role="Reviewer", run="20250101T000000Z", name="revisor-r01.md"),
               [usage("1", "y"), outcome("1", "zsh: command not found: y")])
        output = self.assemble_request()
        self.assertIn("- ×1 (QA r02): zsh: command not found: x ← `Bash: x`", output)
        self.assertNotIn("command not found: y", output)

    def test_request_by_path_applies_to_reviewer_pilot_and_probe(self):
        # reviewer-NN, pilot-NN and probe.md do not follow the <role>-rNN of the others (request.py)
        text = "role: {role}\nRead the file /x/PROJ-1/" + RUN_ID + "/requests/{name} and follow the request written in it."
        for file, role, name in (("r.jsonl", "Reviewer", "reviewer-03.md"), ("p.jsonl", "Pilot", "pilot-02.md"),
                                     ("s.jsonl", "Probe", "probe.md")):
            claude(self.claude_dir / file, text.format(role=role, name=name),
                   [usage("1", "z"), outcome("1", "zsh: command not found: z")])
        self.assertIn("- ×3 (Pilot r02, Reviewer r03, Probe): zsh: command not found: z ← `Bash: z`", self.assemble_request())

    def test_developer_request_by_the_copy_in_inputs(self):
        # the Developer does not receive the run_dir: it reads the copy in <inputs>/request-<file> (request.py)
        text = f"role: Developer\nRead the file /wt/.fire-inputs-{RUN_ID}/request-developer-r04.md and follow it."
        claude(self.claude_dir / "g.jsonl", text, [usage("1", "w"), outcome("1", "zsh: command not found: w")])
        self.assertIn("- ×1 (Developer r04): zsh: command not found: w ← `Bash: w`", self.assemble_request())

    def test_error_of_separates_message_from_code(self):
        self.assertEqual(retro.error_of("Exit code 1\nfor e in errors:\n0"), ("0", False))
        self.assertEqual(retro.error_of("Exit code 1\nline\nfatal: not a git repository"),
                         ("fatal: not a git repository", True))
        self.assertEqual(retro.error_of("<tool_use_error>String to replace not found</tool_use_error>"),
                         ("String to replace not found", True))
        self.assertEqual(retro.error_of("x\njson.decoder.JSONDecodeError: Expecting value")[1], True)
        self.assertEqual(retro.error_of("static let textError = UIColor()")[1], False)

    def test_cli(self):
        ok = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir)], capture_output=True, text=True,
                            env=self.env)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(ok.stdout.startswith(f"# Retro PROJ-1 {RUN_ID}\n"))
        wrong_usage = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=self.env)
        self.assertEqual(wrong_usage.returncode, 2)
        unreadable = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir / "nothing")], capture_output=True,
                                  text=True, env=self.env)
        self.assertEqual(unreadable.returncode, 2)
        self.assertIn("unreadable run.md", unreadable.stderr)


class RetroProtocolTest(unittest.TestCase):
    """Points of `SKILL.md` that link the retro to the end of the run."""
    SKILL = skill.whole()

    def test_activation_and_terminal_trigger(self):
        self.assertIn('"Fire retro <RUN_ID>"', self.SKILL)
        self.assertRegex(self.SKILL, r"write `phase: completed` or `phase: closed`.{0,80}`modes/retro\.md`")
        self.assertTrue((SCRIPTS.parent / "modes" / "retro.md").exists())

    def test_optional_obstacles_in_both_templates(self):
        templates = [(SCRIPTS.parent / "requests" / f"{role}.md").read_text(encoding="utf-8") for role in ("developer", "qa")]
        for template in templates:  # the report template reaches the worker through the assembled request
            self.assertEqual(template.count("\n## Obstacles\n- <command or step> → <error>; workaround:"), 1)
        self.assertIn("never invalidates the report or opens a retry", self.SKILL)

    def test_request_warns_that_the_shell_is_zsh(self):
        # `request.py assemble` appends `requests/common.md` to the request of every role
        self.assertIn("never a bare `===`, which zsh reads as `=cmd`",
                      (SCRIPTS.parent / "requests" / "common.md").read_text(encoding="utf-8"))
        self.assertIn('TEMPLATES / "common.md"', (SCRIPTS / "assemble.py").read_text(encoding="utf-8"))

    def test_retro_gates_are_human(self):
        self.assertIn("| `retro` |", self.SKILL)
        self.assertIn("| `retro-apply` |", self.SKILL)
        self.assertIn("the retro gates (`retro`, `retro-apply`) stay with the human", self.SKILL)

    RETRO = (SCRIPTS.parent / "modes" / "retro.md").read_text(encoding="utf-8")

    def test_skill_installed_as_plugin_is_not_edited(self):
        step6_text = self.RETRO.split("\n6. Apply")[1]
        plugin = next(l for l in step6_text.splitlines() if "Skill installed as a plugin" in l)
        self.assertIn("do not edit, because the next update would erase the change", plugin)
        self.assertLess(step6_text.index(plugin), step6_text.index("Replace the `### Current` excerpt"))


if __name__ == "__main__":
    unittest.main()
