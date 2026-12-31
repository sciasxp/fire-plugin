"""Per-stage wrapper of Fire (`scripts/step.py`): `open`, `worktree` and `build`."""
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
from tests.harness import env_fake
from tests.test_rounds import BREAK_TEST, BuildBase, NOT_CHECKED, RUN_ID as RUN_ID_BUILD, write_break

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/fire/scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import artifacts  # noqa: E402
import step  # noqa: E402
import project  # noqa: E402
import rounds  # noqa: E402
from harness import audit, fire_format as ff, projects  # noqa: E402
FIRE = ROOT / "skills/fire"
STEP = ROOT / "skills/fire/scripts/step.py"
PROFILE = ROOT / "tests/fixtures/projects/demo-uikit.md"
UUID = "A1B2C3D4-E5F6-47A8-9012-3456789ABCDE"
RUN_ID = "20261124T120000Z"
PLUGIN = f"plugin: {json.loads((ROOT / '.claude-plugin/plugin.json').read_text())['version']}"


class OpenTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.env = env_fake.install(self.tmp / "fake", username="qa-user")
        self.repo = self.tmp / "alvo"
        self.other = self.tmp / "other"
        for folder in (self.repo, self.other):
            folder.mkdir()
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
        self.profiles = self.tmp / "profiles"
        self.profiles.mkdir()
        text = re.sub(r"^- repository:.*$", f"- repository: {self.repo}", PROFILE.read_text(), flags=re.M)
        (self.profiles / "demo-uikit.md").write_text(text)

    def open_run(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(STEP), "open", *args], env=env or self.env,
                              capture_output=True, text=True)

    def test_open_prints_identity_profile_and_roots(self):
        result = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        machine = f"macos:{UUID}" if sys.platform == "darwin" else f"linux:{step.MACHINE_ID.read_text().strip()}"
        self.assertEqual(result.stdout.splitlines()[:3], [
            f"identity: {machine}:qa-user",
            f"profile: {self.profiles / 'demo-uikit.md'}",
            f"roots: FIRE_OUT={Path(self.env['HOME']).resolve() / '.fire-out'} "
            f"FIRE_WORKTREE_ROOT={Path(self.env['HOME']).resolve() / '.fire-worktrees'}"])

    def test_plugin_without_manifest_prints_hyphen(self):
        with mock.patch.object(step, "MANIFEST", self.tmp / "missing.json"):
            self.assertEqual(step.plugin(), "plugin: -")

    def test_open_prints_the_sheet(self):
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", "https://example/r.git"], check=True)
        env = {**self.env, "FIRE_OUT": "~/output", "FIRE_WORKTREE_ROOT": ""}
        result = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        home = Path(self.env["HOME"]).resolve()
        sheet, _, body = result.stdout.partition("--- profile ---\n")
        self.assertEqual(sheet.splitlines()[2:], [
            f"roots: FIRE_OUT={home / 'output'} FIRE_WORKTREE_ROOT={home / '.fire-worktrees'}",
            PLUGIN,
            f"repository: {self.repo}",
            "trust: waived (profile outside the repository)",
            "verified: -",
            "origin: https://example/r.git",
            *(line for line in sheet.splitlines() if line.startswith("adapter: "))])
        (self.tmp / "copy.md").write_text(body)
        self.assertEqual(project.load(self.tmp / "copy.md"), project.load_profile(self.profiles / "demo-uikit.md"))

    def test_open_shows_the_baseline_of_the_setup(self):
        env = {**self.env, "FIRE_CONFIG": str(self.tmp / "config")}
        data = project.load_profile(self.profiles / "demo-uikit.md")
        with mock.patch.dict("os.environ", env):
            project.record_verified(data, "a" * 40, "2026-12-28T00:00:00Z")
        result = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles), env=env)
        self.assertIn(f"verified: {'a' * 40} 2026-12-28T00:00:00Z", result.stdout.splitlines())

    def test_open_without_origin(self):
        result = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("origin: -", result.stdout.splitlines())


    def test_open_with_claude_pid_prints_permission(self):
        ps = self.tmp / "ps"
        ps.write_text("#!/bin/sh\necho 'claude --permission-mode acceptEdits'\n")
        ps.chmod(0o755)
        output = io.StringIO()
        with mock.patch.object(step, "PS", str(ps)), mock.patch.object(step, "identity", lambda: "macos:x:y"), \
                mock.patch.dict("os.environ", {"CLAUDE_PID": "123"}), contextlib.redirect_stdout(output):
            self.assertEqual(step._cli_open(self.repo, None, self.profiles), 0)
        self.assertIn("permission: ok (acceptEdits from arguments)", output.getvalue().splitlines())
        self.assertLess(output.getvalue().index("permission:"), output.getvalue().index("--- profile ---"))

    def test_open_shows_repository_profile_commands_until_approval(self):
        file = self.repo / ".fire" / "project.md"
        file.parent.mkdir()
        file.write_text("# Project x\n- profile: fire-project/1\n- name: x\n- base: main\n- test: t <a>\n"
                           "- gate: make all\n- test_pattern: t\n- test_paths: t/*\n")
        env = {**self.env, "FIRE_CONFIG": str(self.tmp / "config")}
        lines = self.open_run("--cwd", str(self.repo), env=env).stdout.splitlines()
        pending = next(l for l in lines if l.startswith("trust: pending "))
        self.assertEqual([l for l in lines if l.startswith("command: ")],
                         ["command: test: t <a>", "command: gate: make all"])
        subprocess.run([sys.executable, str(STEP.parent / "project.py"), "approve", str(file), "--hash",
                        pending.split()[-1]], env=env, check=True, capture_output=True)
        self.assertIn("trust: approved", self.open_run("--cwd", str(self.repo), env=env).stdout.splitlines())

    def test_identity_on_linux_comes_from_the_machine_id(self):
        file = self.tmp / "machine-id"
        file.write_text("0123456789abcdef0123456789abcdef\n")
        with mock.patch.object(step, "_output", lambda *c: "ana\n"):
            self.assertEqual(step.identity("linux", file), "linux:0123456789abcdef0123456789abcdef:ana")
            for bad in ("uninitialized\n", ""):
                file.write_text(bad)
                with self.assertRaises(step.Unavailable):
                    step.identity("linux", file)
            for system, path in (("linux", self.tmp / "without"), ("win32", file)):
                with self.assertRaises(step.Unavailable):
                    step.identity(system, path)

    def external_adapter(self, host: str, header: str) -> Path:
        file = Path(self.env["HOME"]) / ".config/fire/adapters" / f"{host}.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"# {host}\n\n{header}\n## Discover\nStatus: supported\n")
        return file.resolve()

    def adapter_lines(self, **variables: str) -> list[str]:
        result = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles), env={**self.env, **variables})
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = result.stdout.partition("--- profile ---\n")[0]
        return [line for line in sheet.splitlines() if line.startswith("adapter:") and str(project.ADAPTERS) not in line]

    def test_open_lists_the_skills_adapters_and_detects_herdr_by_its_two_variables(self):
        for variables, detected in (({}, "-"), ({"HC_TERMINAL_ID": "t1"}, "-"),
                                    ({"HC_TERMINAL_ID": "t1", "HC_TERMINAL_SOCKET": "s"}, "detected")):
            with self.subTest(variables):
                env = {**self.env, "HC_TERMINAL_ID": "", "HC_TERMINAL_SOCKET": "", **variables}
                lines = self.open_run("--cwd", str(self.repo), "--profiles", str(self.profiles), env=env).stdout.splitlines()
                self.assertIn(f"adapter: claude-code | supported | - | {project.ADAPTERS / 'claude-code.md'}", lines)
                self.assertTrue(any(re.fullmatch(rf"adapter: herdr \| (un)?supported \| {detected} \| \S+/herdr\.md", line)
                                    for line in lines), lines)

    def test_open_lists_the_external_adapters_with_status_and_signal(self):
        self.assertEqual(self.adapter_lines(), [])
        file = self.external_adapter("other-host", "Status: supported\nSignal: OTHER_SOCKET;OTHER_ID\n")
        self.assertEqual(self.adapter_lines(), [f"adapter: other-host | supported | - | {file}"])
        self.assertEqual(self.adapter_lines(OTHER_SOCKET="s", OTHER_ID=""),
                         [f"adapter: other-host | supported | - | {file}"])
        self.assertEqual(self.adapter_lines(OTHER_SOCKET="s", OTHER_ID="t1"),
                         [f"adapter: other-host | supported | detected | {file}"])

    def test_open_external_adapter_is_only_supported_by_its_header(self):
        file = self.external_adapter("other-host", "Signal: explicit only\n")
        self.assertEqual(self.adapter_lines(), [f"adapter: other-host | unsupported | - | {file}"])
        self.external_adapter("other-host", "Status: in qualification\nSignal: OTHER_ID\n")
        self.assertEqual(self.adapter_lines(OTHER_ID="1"), [f"adapter: other-host | unsupported | detected | {file}"])

    def test_open_ignores_an_external_adapter_with_the_name_of_the_skills_or_out_of_format(self):
        for host in ("claude-code", "README", "Other_Host"):
            self.external_adapter(host, "Status: supported\nSignal: OTHER_ID\n")
        self.assertEqual(self.adapter_lines(OTHER_ID="1"), [])

    def test_open_with_name(self):
        result = self.open_run("--cwd", str(self.tmp), "--name", "demo-uikit", "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1], f"profile: {self.profiles / 'demo-uikit.md'}")

    def test_undefined_profile_exits_2_with_candidates(self):
        result = self.open_run("--cwd", str(self.other), "--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.startswith("reason: no profile for the repository"), result.stdout)
        self.assertIn("candidates: demo-uikit", result.stdout)
        self.assertIn(f"candidate: demo-uikit | {self.repo}", result.stdout.splitlines())
        self.assertNotIn("identity:", result.stdout)

    def test_unreadable_candidate_prints_hyphens(self):
        output = io.StringIO()
        undefined = project.UndefinedSelection("more than one profile", ["demo-uikit", "vanished"])
        with mock.patch.object(step, "identity", lambda: "macos:x:y"), \
                mock.patch.object(step.project, "select", side_effect=undefined), contextlib.redirect_stdout(output):
            self.assertEqual(step._cli_open(self.repo, None, self.profiles), 2)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[1], "candidates: demo-uikit;vanished")
        self.assertEqual(lines[2:], [f"candidate: demo-uikit | {self.repo}", "candidate: vanished | -"])

    def test_unavailable_identity_exits_2_before_the_profile(self):
        broken = self.tmp / "broken"
        broken.mkdir()
        for command in ("ioreg", "id"):  # Linux does not use `ioreg`
            (broken / command).write_text("#!/bin/sh\nexit 1\n")
            (broken / command).chmod(0o755)
        env = {**self.env, "PATH": f"{broken}:{self.env['PATH']}"}
        result = self.open_run("--cwd", str(self.other), "--profiles", str(self.profiles), env=env)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.splitlines()[0].startswith("reason: identity unavailable"), result.stdout)
        self.assertNotIn("candidates:", result.stdout)

    def test_wrong_usage_exits_2_without_reason(self):
        result = self.open_run("--profiles", str(self.profiles))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("reason:", result.stdout)  # the SKILL separates the cases of exit 2 by the line reason:
        self.assertIn("--cwd", result.stderr)


class PermissionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.settings = self.tmp / "settings.json"

    def ps(self, output: str, code: int = 0) -> str:
        path = self.tmp / "ps"
        path.write_text(f"#!/bin/sh\nprintf '%s\\n' {output!r} >&{2 if code else 1}\nexit {code}\n")
        path.chmod(0o755)
        return str(path)

    def show(self, args: str, code: int = 0, settings: dict | None = None, pid: str | None = "123") -> str | None:
        if settings is not None:
            self.settings.write_text(__import__("json").dumps(settings))
        environment = {} if pid is None else {"CLAUDE_PID": pid}
        return step.permission(environment, ps=self.ps(args, code), settings=self.settings)

    def test_verdicts(self):
        cases = (
            ("claude --permission-mode acceptEdits", None, "permission: ok (acceptEdits from arguments)"),
            ("/usr/local/bin/claude --permission-mode bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode auto", None, "permission: conflicting (--permission-mode auto)"),
            ("claude --permission-mode=bypassPermissions", None,
             "permission: conflicting (--permission-mode bypassPermissions)"),
            ("claude --permission-mode=acceptEdits", None, "permission: ok (acceptEdits from arguments)"),
            ("claude --dangerously-skip-permissions", None, "permission: conflicting (--dangerously-skip-permissions)"),
            ("claude", {"permissions": {"defaultMode": "auto"}}, "permission: conflicting (settings.json defaultMode=auto)"),
            ("claude", {"permissions": {"defaultMode": "acceptEdits"}}, "permission: ok (acceptEdits from settings.json)"),
            ("claude", None, "permission: ok (default when unset)"),
            ("node x.js", None, "permission: not checked (process is not claude)"),
        )
        for args, settings, expected in cases:
            with self.subTest(args=args, settings=settings):
                if self.settings.exists():
                    self.settings.unlink()
                self.assertEqual(self.show(args, settings=settings), expected)

    def test_denied_ps_does_not_check(self):
        self.assertEqual(self.show("ps: operation not permitted", code=1),
                         "permission: not checked (ps: operation not permitted)")

    def test_without_claude_pid(self):
        self.assertIsNone(self.show("claude", pid=None))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class WorktreeTest(unittest.TestCase):
    SETUP_OK = 'printf ok > "{WORKTREE}/.setup"'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.origin = self.tmp / "origin.git"
        self.root = self.tmp / "root"
        self.run_dir = self.tmp / "run"
        for folder in (self.repo, self.root, self.run_dir):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "initial")
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.wt = self.root / "proj-PROJ-1"
        self.inputs_dir = self.root / f".fire-inputs-{RUN_ID}"
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- protocol: 1\n- host: claude-code\n- environment: macos:U:u\n- ticket: PROJ-1\n"
            f"- run: {RUN_ID}\n- repository: {self.repo}\n- remote: origin\n- base: main @ {self.base}\n"
            "- branch: -\n- worktree: -\n- proposed branch: feat/PROJ-1-x\n"
            f"- proposed worktree: {self.wt}\n- contract: contract-r1.md\n- phase: worktree\n- round: 00\n"
            "- agents: -\n- last validated commit: -\n- next action: -\n\n"
            f"## Notes\n- 2026-11-24T12:00:00Z roots: FIRE_WORKTREE_ROOT={self.root}\n\n## Decisions\n")
        (self.run_dir / "environment.md").write_text(
            f"# Environment\n- ticket: PROJ-1\n- run: {RUN_ID}\n- environment: macos:U:u\n"
            f"- repository: {self.repo}\n- branch: -\n- worktree: -\n- teardown: pending\n")
        self.setup_text("-")

    def setup_text(self, command: str) -> None:
        (self.run_dir / "project.md").write_text(f"# Project\n- setup: {command}\n")

    def replace_field(self, file: str, field: str, value: str) -> None:
        path = self.run_dir / file
        path.write_text(re.sub(rf"(?m)^- {field}: .*$", lambda _: f"- {field}: {value}", path.read_text()))

    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def environment_md(self) -> str:
        return (self.run_dir / "environment.md").read_text()

    def call(self) -> tuple[int, list[str], str]:
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = step.main(["worktree", str(self.run_dir)])
        return code, output.getvalue().splitlines(), error.getvalue()

    def test_run_md_not_utf8_exits_2_with_reason(self):
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        code, _, error = self.call()
        self.assertEqual(code, 2)
        self.assertIn("reason:", error)

    def record_existing_worktree(self, *, without_proposed: bool) -> None:
        git(self.repo, "branch", "feat/PROJ-1-x", self.base)
        git(self.repo, "worktree", "add", str(self.wt), "feat/PROJ-1-x")
        for file in ("run.md", "environment.md"):
            self.replace_field(file, "branch", "feat/PROJ-1-x")
            self.replace_field(file, "worktree", str(self.wt))
        if without_proposed:
            text = re.sub(r"(?m)^- proposed (branch|worktree): .*\n", "", self.run_md())
            (self.run_dir / "run.md").write_text(text)

    def test_creates_the_worktree_at_the_base_sha_and_writes_manifest_and_inputs(self):
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertEqual(lines, ["branch: feat/PROJ-1-x", f"worktree: {self.wt}", f"inputs: {self.inputs_dir}",
                                  "setup: -"])
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), self.base)
        self.assertIn(f"- worktree: {self.wt}", self.run_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.run_md().split("\n## ", 1)[0])
        self.assertIn(f"- worktree: {self.wt}", self.environment_md())
        self.assertIn("- branch: feat/PROJ-1-x", self.environment_md())
        self.assertTrue(self.inputs_dir.is_dir())

    def test_local_remote_and_path_collision_exits_1_without_creating(self):
        def location():
            git(self.repo, "branch", "feat/PROJ-1-x")

        def origin_ref():
            git(self.repo, "push", "-q", "origin", "main:refs/heads/feat/PROJ-1-x")

        def path():
            self.wt.mkdir()

        cases = {"local": (location, "collision: branch feat/PROJ-1-x (local)"),
                 "origin": (origin_ref, "collision: branch feat/PROJ-1-x (origin)"),
                 "path": (path, f"collision: worktree {self.wt}")}
        for name, (prepares, expected_one) in cases.items():
            with self.subTest(case=name):
                prepares()
                code, lines, error = self.call()
                self.assertEqual(code, 1, error)
                self.assertEqual(lines, [expected_one])
                self.assertIn("- worktree: -", self.run_md())  # run.md intact
                self.assertNotIn("- worktree: /", self.run_md())
                self.assertFalse(self.inputs_dir.exists())
                # undoes the case for the next one
                if name == "local":
                    git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
                elif name == "origin":
                    git(self.repo, "push", "-q", "origin", ":refs/heads/feat/PROJ-1-x")
                else:
                    self.wt.rmdir()

    def test_unreachable_remote_does_not_query_origin(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "does-not-exist.git"))
        self.replace_field("run.md", "remote", "origin (unreachable)")
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertTrue(self.wt.is_dir())

    def test_failing_ls_remote_with_origin_exits_2(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "does-not-exist.git"))
        code, lines, error = self.call()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertFalse(self.wt.exists())

    def test_setup_writes_note_and_replaces_worktree(self):
        self.setup_text(self.SETUP_OK)
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertTrue((self.wt / ".setup").is_file())
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_failing_setup_exits_1_with_the_first_error_line(self):
        self.setup_text("echo broke >&2; exit 3")
        code, lines, error = self.call()
        self.assertEqual(code, 1, error)
        self.assertIn("setup: 3", lines)
        self.assertIn("error: broke", lines)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 3$")

    def test_resume_does_not_recreate_and_only_redoes_a_nonzero_setup(self):
        self.setup_text("exit 3")
        self.assertEqual(self.call()[0], 1)
        self.setup_text("true")
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain").count("worktree "), 2)
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertEqual(len(re.findall(r"(?m)^- \S+ setup: ", self.run_md())), 2)

    def test_resume_with_diverging_manifest_exits_1(self):
        self.assertEqual(self.call()[0], 0)
        self.replace_field("environment.md", "branch", "feat/PROJ-1-other")
        code, lines, error = self.call()
        self.assertEqual(code, 1, error)
        self.assertTrue(any(l.startswith("diverging manifest: branch") for l in lines), lines)

    def test_missing_environment_md_exits_2(self):
        (self.run_dir / "environment.md").unlink()
        code, lines, error = self.call()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertFalse(self.wt.exists())

    def test_environment_md_without_branch_exits_2_before_creating_the_worktree(self):
        path = self.run_dir / "environment.md"
        path.write_text(re.sub(r"(?m)^- branch: .*\n", "", path.read_text()))
        code, lines, error = self.call()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertIn("environment.md", error)
        self.assertFalse(self.wt.exists())
        self.assertEqual(git(self.repo, "branch", "--list", "feat/PROJ-1-x"), "")
        self.assertIn("- worktree: -", self.run_md())

    def test_setup_with_non_utf8_output_does_not_crash_the_step(self):
        self.setup_text(r"printf '\377\376 end\n'; exit 0")
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertRegex(self.run_md(), r"(?m)^- \S+ setup: 0$")

    def test_mixed_state_exits_2_with_reason(self):
        for name, (branch, worktree) in {"branch": ("feat/PROJ-1-x", "-"), "worktree": ("-", str(self.wt))}.items():
            with self.subTest(filled=name):
                self.replace_field("run.md", "branch", branch)
                self.replace_field("run.md", "worktree", worktree)
                code, lines, error = self.call()
                self.assertEqual(code, 2)
                self.assertTrue(error.startswith("reason: "), error)
                self.assertIn("mixed state", error)
                self.assertFalse(self.wt.exists())  # nothing created

    def test_proposed_worktree_already_on_the_proposed_branch_exits_2_without_adopting(self):
        git(self.repo, "worktree", "add", "-b", "feat/PROJ-1-x", str(self.wt), self.base)
        code, lines, error = self.call()
        self.assertEqual(code, 2)
        self.assertTrue(error.startswith("reason: "), error)
        self.assertIn("record branch and worktree", error)
        self.assertIn("- worktree: -", self.run_md())
        self.assertIn("- worktree: -", self.environment_md())  # nothing adopted

    def test_resume_without_proposed_fields_creates_inputs_and_runs_the_setup(self):
        self.record_existing_worktree(without_proposed=True)
        self.setup_text(self.SETUP_OK)
        self.assertFalse(self.inputs_dir.exists())
        code, lines, error = self.call()
        self.assertEqual(code, 0, error)
        self.assertIn("setup: 0", lines)
        self.assertTrue(self.inputs_dir.is_dir())

    def test_audit_accepts_what_worktree_writes(self):
        def findings() -> list[str]:
            text = self.run_md()
            return [a.id for a in audit._audit_run(
                text, ff.fields(text, ff.RUN_FIELDS), ff.fields(self.environment_md(), ff.ENVIRONMENT_BASE),
                projects.do_run(self.run_dir))]

        self.setup_text(self.SETUP_OK)
        self.assertEqual(self.call()[0], 0)
        self.replace_field("run.md", "phase", "build")
        self.assertEqual(findings(), [])
        with self.subTest(setup_text="failure"):
            self.tearDown_worktree()
            self.setup_text("exit 3")
            self.assertEqual(self.call()[0], 1)
            self.replace_field("run.md", "phase", "build")
            self.assertEqual(findings(), ["M20"])

    def tearDown_worktree(self):
        """Returns the run_dir to the state of a worktree not created yet."""
        git(self.repo, "worktree", "remove", "--force", str(self.wt))
        git(self.repo, "branch", "-q", "-D", "feat/PROJ-1-x")
        for file in ("run.md", "environment.md"):
            self.replace_field(file, "branch", "-")
            self.replace_field(file, "worktree", "-")
        self.replace_field("run.md", "phase", "worktree")
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- \S+ setup: .*\n", "", self.run_md()))


class StepBase(BuildBase):
    GATE = "printf 'Executed 3 tests\\n'"
    EVIDENCE = "evidence/r01-gate-orchestrator.txt"

    def setUp(self):
        super().setUp()
        self.project_name(self.GATE)
        self.error = ""

    def project_name(self, gate: str, platform: str | None = None) -> None:
        file = self.run_dir / "project.md"
        lines = [line for line in file.read_text().splitlines()
                  if not line.startswith(("- gate:", "- platform:"))]
        extra = [f"- platform: {platform}"] if platform else []
        file.write_text("\n".join([*lines, *extra, f"- gate: {gate}"]) + "\n")

    def stage(self, sub: str, *extra: str) -> tuple[int, list[str]]:
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = step.main([sub, str(self.run_dir), *extra])
        self.error = error.getvalue()
        return code, output.getvalue().splitlines()

    def without_rounds_main(self):
        return mock.patch.object(rounds, "main", side_effect=AssertionError("round.main again"))

    @property
    def run_md(self) -> str:
        return (self.run_dir / "run.md").read_text()

    def notes(self, prefix: str) -> int:
        return len(re.findall(rf"(?m)^- \S+ {re.escape(prefix)}: ", self.run_md))

    @property
    def evidence(self) -> Path:
        return self.run_dir / self.EVIDENCE

    def accept(self) -> str:
        """Delivery accepted by `build`; returns the commit (the `HEAD`)."""
        head = self.delivery()
        self.assertEqual(self.stage("build")[0], 0, self.error)
        return head

    def field(self, name: str) -> str:
        return re.search(rf"(?m)^- {name}: (.*)$", self.run_md)[1]

    def in_review(self, gate: str | None = None, platform: str | None = None) -> str:
        """Delivery accepted, validated by QA and in `phase: review`; returns the validated commit (the `HEAD`)."""
        head = self.accept()
        if gate:
            self.project_name(gate, platform)
        file = self.run_dir / "run.md"
        file.write_text(re.sub(r"(?m)^- phase: .*$", f"- phase: review\n- last validated commit: {head}",
                                  self.run_md))
        return head


class BuildStepTest(StepBase):
    def test_accepted_build_does_not_run_the_gate(self):
        self.delivery()
        code, lines = self.stage("build")
        self.assertEqual((code, lines), (0, ["ok", NOT_CHECKED]), self.error)
        self.assertRegex(self.run_md, r"(?m)^- \S+ build r01: rounds\.py 0$")
        self.assertNotIn("gate r01:", self.run_md)
        self.assertFalse(self.evidence.exists())

    def test_run_md_not_utf8_exits_2_with_reason(self):
        self.delivery()
        with (self.run_dir / "run.md").open("ab") as run:
            run.write(b"\n- note: caf\xe9\n")
        code, _ = self.stage("build")
        self.assertEqual(code, 2)
        self.assertIn("reason:", self.error)

    def test_refused_rounds_build_does_not_run_the_gate(self):
        self.delivery(commit="0" * 40)
        code, _ = self.stage("build")
        self.assertEqual(code, 1)
        self.assertFalse(self.evidence.exists())
        self.assertNotIn("build r01:", self.run_md)
        self.assertNotIn("gate r01:", self.run_md)

    def test_repeated_on_the_same_head_does_not_run_rounds_build(self):
        self.accept()
        with self.without_rounds_main():
            code, lines = self.stage("build")
        self.assertEqual((code, lines), (0, ["build r01: rounds.py 0 (already recorded)"]))
        self.assertEqual(self.notes("build r01"), 1)

    def test_head_other_than_the_accepted_commit_exits_2(self):
        self.accept()
        self.make_commit({"Sources/A.swift": "let a = 3\n"})
        with self.without_rounds_main():
            code, lines = self.stage("build")
        self.assertEqual(code, 2)  # never 1, which stage 4 takes to the retry
        self.assertTrue(self.error.startswith("reason: HEAD "), self.error)
        self.assertIn("differs from the commit", self.error)
        self.assertEqual(lines, ["build r01: rounds.py 0 (already recorded)"])

    def test_reask_repeats_the_accepted_retry_report(self):
        head = self.delivery(commit="0" * 40)
        self.assertEqual(self.stage("build")[0], 1)  # rounds.py build refuses: without a note
        self.report(head, name="round-01-build-retry.md")
        code, lines = self.stage("build", "--report", "round-01-build-retry.md")
        self.assertEqual(code, 0, self.error)
        self.assertEqual(lines[0], "ok")
        with self.without_rounds_main():
            code, lines = self.stage("build", "--report", "round-01-build-retry.md")
            self.assertEqual(code, 0, self.error)
            code, _ = self.stage("build")  # reads the refused round-01-build.md: commit different from HEAD
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: HEAD "), self.error)

    def test_report_is_passed_to_rounds_build_and_the_code_returns_without_note(self):
        for extra, expected in (((), ["build", str(self.run_dir)]),
                                (("--report", "round-01-build-retry.md"),
                                 ["build", str(self.run_dir), "--report", "round-01-build-retry.md"])):
            with self.subTest(extra=extra), mock.patch.object(rounds, "main", return_value=2) as principal:
                code, _ = self.stage("build", *extra)
                self.assertEqual(code, 2)
                principal.assert_called_once_with(expected)
                self.assertEqual(self.notes("build r01"), 0)

    def test_report_with_another_name_exits_2(self):
        self.accept()
        with self.without_rounds_main():
            code, _ = self.stage("build", "--report", "other.md")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: "), self.error)
        self.assertIn("round-01-build.md", self.error)

    def test_resume_without_the_accepted_report_exits_2(self):
        self.accept()
        (self.run_dir / "round-01-build.md").unlink()
        with self.without_rounds_main():
            code, _ = self.stage("build")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: "), self.error)
        self.assertIn("round-01-build.md", self.error)

    def test_invalid_project_exits_2_with_reason(self):
        self.delivery()
        (self.run_dir / "project.md").write_text("this is not a field\n")
        code, lines = self.stage("build")
        self.assertEqual((code, lines), (2, []))
        self.assertTrue(self.error.startswith("reason: invalid project.md"), self.error)


class GateStepTest(StepBase):
    def test_gate_writes_note_and_evidence(self):
        head = self.in_review()
        code, lines = self.stage("gate")
        self.assertEqual((code, lines), (0, ["gate r01: 0", f"evidence: {self.evidence}"]), self.error)
        log = self.evidence.read_text().splitlines()
        self.assertEqual(log[:3], [f"commit: {head}", "$ printf 'Executed 3 tests\\n'", "Executed 3 tests"])
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")
        self.assertEqual(rounds.gate_problems(rounds.Run(self.run_dir, "gate"), head), [])

    def assert_refused(self, reason: str, *extra: str) -> None:
        notes = self.notes("gate r01")
        code, lines = self.stage("gate", *extra)
        self.assertEqual((code, lines), (2, []))
        self.assertTrue(self.error.startswith(f"reason: {reason}"), self.error)
        self.assertEqual(self.notes("gate r01"), notes)  # the command did not run

    def test_gate_outside_the_review_exits_2(self):
        self.in_review()
        (self.run_dir / "run.md").write_text(self.run_md.replace("- phase: review", "- phase: qa"))
        self.assert_refused("the gate only runs in phase: review")
        self.assertFalse(self.evidence.exists())

    def test_gate_requires_head_equal_to_the_last_validated_commit(self):
        self.in_review()
        self.make_commit({"Sources/A.swift": "let a = 3\n"})
        self.assert_refused("HEAD ")

    def test_gate_without_last_validated_commit_exits_2(self):
        self.in_review()
        (self.run_dir / "run.md").write_text(re.sub(r"(?m)^- last validated commit: .*\n", "", self.run_md))
        self.assert_refused("run.md without last validated commit")

    def test_gate_with_dirty_worktree_exits_2_before_running(self):
        self.in_review()
        (self.wt / "dirt").write_text("x")
        self.assert_refused("dirty worktree before the gate: ")

    def test_gate_repeated_on_the_same_head_does_not_rerun(self):
        self.in_review()
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        code, lines = self.stage("gate")
        self.assertEqual((code, lines), (0, ["gate r01: 0 (already recorded)", f"evidence: {self.evidence}"]))
        self.assertEqual(self.notes("gate r01"), 1)

    def test_gate_rerun_runs_again_on_the_same_head(self):
        mark = self.run_dir / "unstable"
        self.in_review(f"test -e {mark} || {{ touch {mark}; exit 4; }}")
        self.assertIn("gate r01: 4", self.stage("gate")[1])
        self.assertIn("gate r01: 4 (already recorded)", self.stage("gate")[1])
        self.assertIn("gate r01: 0", self.stage("gate", "--rerun")[1])
        self.assertEqual(re.findall(r"(?m)^- \S+ gate r01: (\d)$", self.run_md), ["4", "0"])

    def test_gate_without_queue_slot_exits_2_without_note_or_evidence(self):
        self.in_review()
        with self.in_profile("command_wrapper", self.full_queue()):
            self.assert_refused("gate did not run: no slot in the wrapper")
        self.assertEqual([p.name for p in self.evidence.parent.iterdir() if "gate" in p.name], [])
        self.assertIn("gate r01: 0", self.stage("gate")[1])

    def test_gate_that_exits_75_by_itself_is_recorded(self):
        self.in_review("exit 75")
        self.assertIn("gate r01: 75", self.stage("gate")[1])

    def fix_one(self) -> str:
        return self.make_commit({"Sources/A.swift": "let a = 3\n"})

    def test_green_fix_updates_the_validated_commit(self):
        validated = self.in_review("grep -q 'a = 3' Sources/A.swift")
        self.assertIn("gate r01: 1", self.stage("gate")[1])
        new = self.fix_one()
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertEqual(lines[0], "gate r01: 0")
        self.assertEqual(lines[-1], f"quick fix r01: {validated}..{new}")
        self.assertRegex(self.run_md, rf"(?m)^- \S+ quick fix r01: {validated}\.\.{new}$")
        self.assertEqual(self.field("last validated commit"), new)

    def test_red_fix_does_not_update_the_validated_commit(self):
        validated = self.in_review("exit 4")
        self.fix_one()
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 4", lines)
        self.assertNotIn("quick fix r01:", self.run_md)
        self.assertEqual(self.field("last validated commit"), validated)

    def test_fix_requires_a_new_commit_descending_from_the_validated_one(self):
        self.in_review()
        self.assert_refused("fix without a new commit", "--fix")
        self.git(self.wt, "commit", "-q", "--amend", "-m", "rewritten")
        self.assert_refused("HEAD ", "--fix")

    def test_resumed_fix_completes_the_field_without_running_the_gate(self):
        self.in_review()
        new = self.fix_one()
        with mock.patch.object(step, "write_fields", side_effect=OSError("crash")):
            self.assertEqual(self.stage("gate", "--fix")[0], 2)
        code, lines = self.stage("gate", "--fix")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 0 (already recorded)", lines)
        self.assertEqual((self.notes("gate r01"), self.notes("quick fix r01")), (1, 1))
        self.assertEqual(self.field("last validated commit"), new)

    def test_red_gate_quick_fix_review_and_submission_cycle(self):
        """The real scripts, from the red gate to the handoff, without an extra round or QA."""
        import assemble
        validated = self.in_review("grep -q 'a = 3' Sources/A.swift")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.assertIn("gate r01: 1", self.stage("gate")[1])
        with self.assertRaisesRegex(assemble.Missing, "without code 0"):
            assemble.assemble_request(self.run_dir, "Reviewer")
        self.assertEqual(assemble.assemble_request(self.run_dir, "Developer", "gate").name, "developer-r01-gate-1.md")
        new = self.fix_one()
        (self.inputs_dir / "gate-r01-fix-1.md").write_text(f"- commit: {new}\n- cause: lint\n")
        self.assertEqual(self.stage("gate", "--fix")[0], 0, self.error)
        revisor = assemble.assemble_request(self.run_dir, "Reviewer").read_text()
        self.assertIn(f"commit: {new}\n", revisor)
        self.assertIn(f"`{validated}..{new}`", revisor)
        cause = self.run_dir / "gate-r01-fix-1.md"  # survives the teardown of `<inputs>`
        self.assertIn("cause: lint", cause.read_text())
        self.assertIn(f"`{cause}`", revisor)
        self.assertEqual(self.run_script("submit")[0], 1)
        (self.run_dir / "review-01.md").write_text(f"# Review 01\n- commit: {new}\n- verdict: APPROVE\n")
        self.assertEqual(self.run_script("submit")[1], [f"no QA report with the PASS of the worktree HEAD {new}"])
        self.qa_pass(validated)
        self.assertEqual(self.run_script("submit"), (0, ["ok"]))
        self.assertEqual((self.field("round"), self.notes("build r01")), ("01", 1))

    def qa_pass(self, commit: str, counterproof: str = "- -\n"):
        (self.run_dir / "evidence").mkdir(exist_ok=True)
        (self.run_dir / "evidence/r01-e.txt").write_text("ok\n")
        (self.run_dir / "round-01-qa.md").write_text(
            f"# QA\n- run: {RUN_ID_BUILD}\n- round: 01\n- contract: contract-r1.md\n- commit: {commit}\n- verdict: PASS\n\n"
            "| E1 | PASS | evidence/r01-e.txt |\n| E2 | PASS | evidence/r01-e.txt |\n"
            f"## Commands\n- make test → 0; 3 tests\n## Counterproof\n{counterproof}")

    def test_green_gate_runs_the_breaks_once_and_the_reviewer_gets_them(self):
        import assemble
        head = self.in_review()
        self.qa_pass(head, write_break(self.run_dir))
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        with mock.patch.object(rounds, "run_breaks", return_value=[]):
            self.assertEqual(self.stage("gate")[0], 0, self.error)
        with self.assertRaisesRegex(assemble.Missing, "counterproof of r01 not run"):
            assemble.assemble_request(self.run_dir, "Reviewer")
        with mock.patch.object(rounds, "run_test", return_value=(0, "")) as ran:
            first, again = self.stage("gate")[1], self.stage("gate")[1]
            self.assertEqual(ran.call_args_list, [mock.call(mock.ANY, BREAK_TEST)])
            self.assertTrue(first[-1].startswith("counterproof: break-1: survived; testTres; see "), first)
            self.assertEqual(first, again)
            self.stage("gate", "--rerun")
            self.assertEqual(ran.call_count, 2)
        text = assemble.assemble_request(self.run_dir, "Reviewer").read_text()
        self.assertIn("- break-1: survived; testTres; see ", text)
        self.assertIn("raise a `blocking` finding that starts with `break-<n>:`", text)

    def test_red_gate_does_not_run_the_breaks(self):
        self.qa_pass(self.in_review("exit 4"), write_break(self.run_dir))
        with mock.patch.object(rounds, "run_breaks", side_effect=AssertionError("ran")):
            self.assertEqual(self.stage("gate")[0], 0, self.error)

    def test_two_red_fixes_do_not_reach_the_reviewer_or_the_submission(self):
        import assemble
        validated = self.in_review("false")
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: review\n- host: claude-code\n"
                                           "- next action: await Reviewer review-01 (full)\n"))
        self.stage("gate")
        for k in (1, 2):
            self.assertEqual(assemble.assemble_request(self.run_dir, "Developer", "gate").name, f"developer-r01-gate-{k}.md")
            commit = self.make_commit({"Sources/A.swift": f"let a = {k + 2}\n"})
            (self.inputs_dir / f"gate-r01-fix-{k}.md").write_text(f"- commit: {commit}\n- cause: tentativa {k}\n")
            self.assertEqual(self.stage("gate", "--fix")[1][0], "gate r01: 1", self.error)
            self.assertIn(f"tentativa {k}", (self.run_dir / f"gate-r01-fix-{k}.md").read_text())
        with self.assertRaisesRegex(assemble.Missing, "two quick fixes already made"):
            assemble.assemble_request(self.run_dir, "Developer", "gate")
        with self.assertRaisesRegex(assemble.Missing, "without code 0"):
            assemble.assemble_request(self.run_dir, "Reviewer")
        self.assertEqual(self.run_script("submit")[0], 1)
        self.assertEqual((self.field("last validated commit"), self.notes("quick fix r01")), (validated, 0))

    def test_pass_without_review_completes_without_allowing_submission(self):
        self.in_review()
        run = self.run_dir / "run.md"
        run.write_text(self.run_md.replace("- phase: review\n", "- phase: completed\n"))
        code, lines = self.run_script("submit")
        self.assertEqual(code, 1)
        self.assertIn("no review-NN.md: submission requires a review", lines)
        self.assertEqual((self.notes("gate r01"), self.evidence.exists()), (0, False))

    def test_effective_gate_note_beats_the_profile(self):
        self.in_review()
        with (self.run_dir / "run.md").open("a") as run:
            run.write("- 2026-11-24T12:00:00Z effective gate: printf x\n")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(self.evidence.read_text().splitlines()[1:3], ["$ printf x", "x"])

    def test_platform_placeholder_becomes_fire_run_id(self):
        head = self.in_review("echo name={SIMULATOR}", platform="ios-simulator")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(self.evidence.read_text().splitlines()[1], f"$ echo name=fire-{RUN_ID_BUILD}")
        self.assertEqual(rounds.gate_problems(rounds.Run(self.run_dir, "gate"), head), [])

    def test_evidence_from_another_sha_reruns_the_gate(self):
        head = self.in_review()
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        log_lines = self.evidence.read_text().splitlines(keepends=True)
        self.evidence.write_text("".join([f"commit: {'0' * 40}\n", *log_lines[1:]]))
        self.assertEqual(self.stage("gate")[1][0], "gate r01: 0")
        self.assertEqual(self.evidence.read_text().splitlines()[0], f"commit: {head}")
        self.assertEqual(self.notes("gate r01"), 2)

    def test_previous_evidence_stays_intact_while_the_gate_runs(self):
        head = self.in_review(f"head -n 1 {self.evidence} 2>/dev/null || true")
        self.assertEqual(self.stage("gate")[0], 0, self.error)
        new = self.fix_one()
        self.assertEqual(self.stage("gate", "--fix")[0], 0, self.error)
        log = self.evidence.read_text().splitlines()
        self.assertEqual((log[0], log[2]), (f"commit: {new}", f"commit: {head}"))
        self.assertEqual(list(self.evidence.parent.glob("*.tmp")), [])

    def test_every_platform_with_placeholder_defines_its_value(self):
        for file in sorted((FIRE / "platforms").glob("*.md")):
            if file.name == "README.md":
                continue
            mark = project.load(file).get("placeholder", "-")
            if mark != "-":
                with self.subTest(file.name):
                    self.assertIn(f"`{mark}` is `fire-<RUN_ID>`", file.read_text(encoding="utf-8"))

    def test_gate_note_is_written_before_replacing_the_evidence(self):
        seen_item = []
        real = step.record.add_note

        def add_note(run_dir, text, **kw):
            if text.startswith("gate r"):
                seen_item.append(self.evidence.exists())
            return real(run_dir, text, **kw)

        self.in_review()
        with mock.patch.object(step.record, "add_note", side_effect=add_note):
            self.assertEqual(self.stage("gate")[0], 0, self.error)
        self.assertEqual(seen_item, [False])
        self.assertTrue(self.evidence.is_file())

    def test_gate_with_nonzero_code_exits_0_and_records(self):
        self.in_review("sh -c 'echo failed; exit 4'")
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertIn("gate r01: 4", lines)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 4$")
        self.assertIn("failed", self.evidence.read_text())

    def test_gate_that_dirties_the_worktree_exits_2_with_the_note_written(self):
        self.in_review("touch dirt")
        code, lines = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: worktree changed by the gate: status: "), self.error)
        self.assertIn("dirt", self.error)
        self.assertNotIn("gate r01: 0", lines)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def with_derived_data(self) -> Path:
        root = Path(tempfile.mkdtemp())
        workspace = f"{self.wt}/x.xcodeproj"
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.wt}\n- deriveddata: WorkspacePath={workspace}\n- teardown: pending\n")
        test_target = _derived(root, "owner", workspace) / "Logs" / "Test"
        xcrun = _fake_xcrun(root, 'printf \'{"result":"Passed"}\'')
        for target, value in (("DERIVED_DATA", root), ("XCRUN", xcrun)):
            patch = mock.patch.object(artifacts, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        return test_target

    def test_copies_the_gate_xcresult(self):
        test_target = self.with_derived_data()
        self.in_review(f"mkdir {test_target}/new.xcresult")
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        copied = self.run_dir / "evidence" / "r01-gate-xcresult-1.json"
        self.assertIn(f"artifacts: {copied.absolute()}", lines)
        self.assertEqual(copied.read_text(), '{"result":"Passed"}')
        self.assertLess(lines.index(f"artifacts: {copied.absolute()}"), lines.index("gate r01: 0"))

    def test_gate_that_dirties_still_copies_the_artifacts(self):
        test_target = self.with_derived_data()
        self.in_review(f"mkdir {test_target}/new.xcresult && touch dirt")
        self.assertEqual(self.stage("gate")[0], 2)
        self.assertTrue((self.run_dir / "evidence" / "r01-gate-xcresult-1.json").is_file())

    def test_failing_xcrun_does_not_change_the_exit(self):
        test_target = self.with_derived_data()
        self.in_review(f"mkdir {test_target}/new.xcresult")
        with mock.patch.object(artifacts, "XCRUN", _fake_xcrun(Path(tempfile.mkdtemp()), "exit 1")):
            code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertTrue(any(l.startswith("artifacts: failed: ") for l in lines), lines)

    def test_gate_deletes_the_artifact_of_a_previous_gate(self):
        self.with_derived_data()
        old = self.run_dir / "evidence" / "r01-gate-xcresult-9.json"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_text("old")
        self.in_review()
        code, lines = self.stage("gate")
        self.assertEqual(code, 0, self.error)
        self.assertFalse(old.exists())
        self.assertIn("artifacts: none", lines)

    def test_gate_that_moves_head_exits_2_with_the_note_written(self):
        head = self.in_review("git -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m gate")
        code, _ = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith(f"reason: worktree changed by the gate: {head}→"), self.error)
        self.assertRegex(self.run_md, r"(?m)^- \S+ gate r01: 0$")

    def test_second_call_with_dirty_worktree_exits_2(self):
        self.in_review("touch dirt")
        self.assertEqual(self.stage("gate")[0], 2)
        self.error = ""
        code, lines = self.stage("gate")
        self.assertEqual(code, 2)
        self.assertTrue(self.error.startswith("reason: dirty worktree before the gate: "), self.error)
        self.assertIn("dirt", self.error)
        self.assertNotIn("gate r01: 0 (already recorded)", lines)


def _fake_xcrun(folder: Path, body: str) -> str:
    script = folder / "xcrun"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    return str(script)


def _derived(root: Path, name: str, workspace: str, *, binary: bool = True) -> Path:
    import plistlib
    folder = root / name
    (folder / "Logs" / "Test").mkdir(parents=True)
    with (folder / "info.plist").open("wb") as output:
        plistlib.dump({"WorkspacePath": workspace}, output, fmt=plistlib.FMT_BINARY if binary else plistlib.FMT_XML)
    return folder


class ArtifactsTest(unittest.TestCase):
    START = 1_000_000.0

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir, self.root = self.tmp / "run", self.tmp / "DerivedData"
        self.evidence = self.run_dir / "evidence"
        self.evidence.mkdir(parents=True)
        self.workspace = str(self.tmp / "wt" / "x.xcodeproj")
        (self.run_dir / "environment.md").write_text(
            f"- worktree: {self.tmp / 'wt'}\n- deriveddata: WorkspacePath={self.workspace}\n- teardown: pending\n")
        self.xcrun = _fake_xcrun(self.tmp, 'printf \'{"result":"Passed","path":"%s"}\' "$6"')
        self.patches = [mock.patch.object(artifacts, "DERIVED_DATA", self.root),
                        mock.patch.object(artifacts, "XCRUN", self.xcrun)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def xcresult(self, folder: Path, name: str, mtime: float) -> Path:
        path = folder / "Logs" / "Test" / name
        path.mkdir()
        os.utime(path, (mtime, mtime))
        return path

    def copy_artifacts(self):
        return artifacts.copy_artifacts(self.run_dir, self.evidence, "01", self.START)

    def test_copies_only_the_new_xcresult_of_the_worktree(self):
        owner = _derived(self.root, "owner", self.workspace)
        self.xcresult(owner, "a.xcresult", self.START - 10)
        new = self.xcresult(owner, "b.xcresult", self.START + 10)
        other = _derived(self.root, "other", self.workspace.replace("/wt/", "/wt-2/"))
        self.xcresult(other, "c.xcresult", self.START + 20)
        destination = self.evidence / "r01-gate-xcresult-1.json"
        self.assertEqual(self.copy_artifacts(), f"artifacts: {destination}")
        self.assertEqual(destination.read_text(), f'{{"result":"Passed","path":"{new}"}}')
        self.assertEqual(sorted(p.name for p in self.evidence.iterdir()), ["r01-gate-xcresult-1.json"])

    def test_several_xcresults_in_date_order(self):
        owner = _derived(self.root, "owner", self.workspace)
        second = self.xcresult(owner, "a.xcresult", self.START + 20)
        first = self.xcresult(owner, "b.xcresult", self.START + 10)
        self.copy_artifacts()
        self.assertIn(str(first), (self.evidence / "r01-gate-xcresult-1.json").read_text())
        self.assertIn(str(second), (self.evidence / "r01-gate-xcresult-2.json").read_text())

    def test_without_derived_data_prints_none(self):
        self.assertEqual(self.copy_artifacts(), "artifacts: none")

    def test_without_new_xcresult_prints_none(self):
        self.xcresult(_derived(self.root, "owner", self.workspace), "a.xcresult", self.START - 1)
        self.assertEqual(self.copy_artifacts(), "artifacts: none")

    def test_xcresult_stamped_just_before_the_start_is_copied(self):
        """The file system clock may run a few ms behind `time.time()` (kernel tick, on Linux)."""
        self.xcresult(_derived(self.root, "owner", self.workspace), "a.xcresult", self.START - 0.01)
        self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_unreadable_info_plist_is_ignored(self):
        (self.root / "junk").mkdir(parents=True)
        (self.root / "junk" / "info.plist").write_bytes(b"\x00nao e plist")
        owner = _derived(self.root, "owner", self.workspace, binary=False)
        self.xcresult(owner, "b.xcresult", self.START + 1)
        self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_truncated_or_non_dict_plist_is_ignored(self):
        import plistlib
        (self.root / "truncated").mkdir(parents=True)
        (self.root / "truncated" / "info.plist").write_bytes(b'<?xml version="1.0"?>\n<plist><dict><key>Work')
        (self.root / "list").mkdir()
        with (self.root / "list" / "info.plist").open("wb") as output:
            plistlib.dump(["x"], output)
        self.xcresult(_derived(self.root, "owner", self.workspace, binary=False), "b.xcresult", self.START + 1)
        self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_xcrun_with_non_utf8_output_warns(self):
        self.xcresult(_derived(self.root, "owner", self.workspace), "b.xcresult", self.START + 1)
        with mock.patch.object(artifacts, "XCRUN", _fake_xcrun(self.tmp, "printf '\\377\\376'")):
            self.assertTrue(self.copy_artifacts().startswith("artifacts: failed: "))
        self.assertEqual(list(self.evidence.iterdir()), [])

    def test_failing_xcrun_warns_without_leaving_json(self):
        self.xcresult(_derived(self.root, "owner", self.workspace), "b.xcresult", self.START + 1)
        for xcrun in (_fake_xcrun(self.tmp, "echo broke >&2; exit 1"), str(self.tmp / "does-not-exist")):
            with self.subTest(xcrun=xcrun), mock.patch.object(artifacts, "XCRUN", xcrun):
                self.assertTrue(self.copy_artifacts().startswith("artifacts: failed: "))
                self.assertEqual(list(self.evidence.iterdir()), [])

    def test_failure_in_a_single_line(self):
        self.xcresult(_derived(self.root, "owner", self.workspace), "b.xcresult", self.START + 1)
        with mock.patch.object(artifacts, "XCRUN", _fake_xcrun(self.tmp, "printf 'Error: x\\nUsage: y\\n' >&2; exit 64")):
            line = self.copy_artifacts()
        self.assertTrue(line.startswith("artifacts: failed: "), line)
        self.assertNotIn("\n", line)
        self.assertIn("Usage: y", line)

    def test_deriveddata_with_backticks_or_trailing_slash(self):
        self.xcresult(_derived(self.root, "owner", self.workspace), "b.xcresult", self.START + 1)
        for value in (f"`WorkspacePath={self.workspace}/`", f"WorkspacePath={self.workspace}/"):
            with self.subTest(value=value):
                (self.run_dir / "environment.md").write_text(f"- deriveddata: {value}\n- teardown: pending\n")
                self.assertEqual(self.copy_artifacts(), f"artifacts: {self.evidence / 'r01-gate-xcresult-1.json'}")

    def test_missing_deriveddata_in_the_environment_returns_none(self):
        (self.run_dir / "environment.md").write_text(f"- worktree: {self.tmp / 'wt'}\n- teardown: pending\n")
        self.assertIsNone(self.copy_artifacts())
        (self.run_dir / "environment.md").unlink()
        self.assertIsNone(self.copy_artifacts())

    def test_clean_keeps_the_log(self):
        for name in ("r01-gate-orchestrator.txt", "r01-gate-orchestrator.txt.tmp", "r01-gate-xcresult-1.json",
                     "r02-gate-xcresult-1.json"):
            (self.evidence / name).write_text("x")
        artifacts.clean(self.evidence, "01")
        self.assertEqual(sorted(p.name for p in self.evidence.iterdir()),
                         ["r01-gate-orchestrator.txt", "r01-gate-orchestrator.txt.tmp", "r02-gate-xcresult-1.json"])


class WriteFieldsTest(unittest.TestCase):
    def test_write_fields_uses_the_record_lock_and_its_own_temporary(self):
        import fcntl
        run_dir = Path(tempfile.mkdtemp())
        run = run_dir / "run.md"
        run.write_text("- phase: a\n- next action: b\n\n## Notes\n- x\n")
        (run_dir / "run.md.tmp").write_text("DO NOT TOUCH")
        locks = []
        real = fcntl.flock
        def peek(file, mode):
            locks.append(Path(file.name).name)
            return real(file, mode)
        with mock.patch("fcntl.flock", side_effect=peek):
            step.write_fields(run, {"phase": "c"})
        self.assertIn(".record.lock", locks)
        self.assertIn("- phase: c\n", run.read_text())
        self.assertEqual((run_dir / "run.md.tmp").read_text(), "DO NOT TOUCH")


if __name__ == "__main__":
    unittest.main()
