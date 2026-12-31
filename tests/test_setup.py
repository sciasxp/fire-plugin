"""`/fire:setup` mechanics (`scripts/setup.py`): `detect`, `check` and `permissions`."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/fire/scripts"
sys.path.insert(0, str(SCRIPTS))
import project  # noqa: E402
import setup  # noqa: E402

SETUP = SCRIPTS / "setup.py"

NODE = {
    "package.json": json.dumps({"scripts": {"test": "node --test", "lint": "eslint ."}}),
    "package-lock.json": "{}",
    "src/a.js": "module.exports = 1\n",
    "test/a.test.js": "const test = require('node:test')\ntest('a', () => {})\n",
}
PYTHON = {
    "pyproject.toml": "[project]\nname = 'x'\n",
    "tests/__init__.py": "",
    "tests/test_a.py": "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        pass\n",
}
GO = {"go.mod": "module x\n", "a.go": "package x\n", "a_test.go": "package x\n\nfunc TestA(t *testing.T) {}\n"}
RUST = {"Cargo.toml": "[package]\nname = 'x'\n", "src/lib.rs": "", "tests/a.rs": "#[test]\nfn a() {}\n"}
SWIFT = {"Package.swift": "// swift-tools-version:6.0\n", "Sources/X/X.swift": "",
         "Tests/XTests/XTests.swift": "import Testing\n@Test func a() {}\n"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.config, self.trees = self.tmp / "config", self.tmp / "trees"
        self.env = {**{k: v for k, v in os.environ.items() if k not in project.GIT_ENVIRONMENT},
                    "FIRE_CONFIG": str(self.config), "FIRE_OUT": str(self.tmp / "out"),
                    "FIRE_WORKTREE_ROOT": str(self.trees)}

    def git(self, repo: Path, *args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True, text=True, env=self.env).stdout.strip()

    def repo(self, files: dict[str, str], name: str = "my-app", branch: str = "main") -> Path:
        repo = self.tmp / name
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
        self.git(self.tmp, "init", "-q", "-b", branch, str(repo))
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "base")
        return repo

    def run_setup(self, *args: object) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SETUP), *map(str, args)], env=self.env, capture_output=True, text=True)


class DetectTest(Base):
    def detect(self, files: dict[str, str], **options) -> dict:
        self.found_repo = self.repo(files, **options)
        result = self.run_setup("detect", "--cwd", self.found_repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def values(self, found: dict) -> dict[str, str]:
        return {item["field"]: item["value"] for item in found["fields"]}

    def assert_profile(self, files: dict[str, str], expected: dict[str, str]):
        """The proposal has the expected values, a source for each one, nothing missing and makes a valid profile."""
        found = self.detect(files)
        values = self.values(found)
        self.assertEqual({k: values.get(k) for k in expected}, expected)
        self.assertEqual(found["missing"], [])
        self.assertTrue(all(item["source"] for item in found["fields"]))
        self.assertEqual(project.validate({**project.DEFAULTS, "worktree_prefix": "x", "stack": project.DEFAULT_STACK,
                                           "profile": "fire-project/1", "repository": found["repository"], **values}, values["name"]), [])
        matches = self.git(self.found_repo, "grep", "-E", "-e", values["test_pattern"], "HEAD", "--",
                           values["test_paths"])
        self.assertTrue(matches)

    def test_integration_branch_ahead_makes_the_base_a_question(self):
        repo = self.repo(NODE)
        self.git(repo, "branch", "develop")
        found = json.loads(self.run_setup("detect", "--cwd", repo).stdout)
        self.assertEqual(self.values(found)["base"], "main")  # same commit: nothing to ask
        self.git(repo, "checkout", "-q", "develop")
        (repo / "test/b.test.js").write_text(NODE["test/a.test.js"])
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "b")
        found = json.loads(self.run_setup("detect", "--cwd", repo).stdout)
        self.assertNotIn("base", self.values(found))
        self.assertIn("develop has 1 commits", [m["reason"] for m in found["missing"] if m["field"] == "base"][0])
        self.assertEqual([o["value"] for o in found["options"] if o["field"] == "base"], ["develop", "main"])
        found = json.loads(self.run_setup("detect", "--cwd", repo, "--base", "develop").stdout)
        self.assertEqual((self.values(found)["base"], len(found["tests"]), found["missing"]), ("develop", 2, []))
        self.assertEqual(self.run_setup("detect", "--cwd", repo, "--base", "nope").returncode, 2)

    def test_node(self):
        self.assert_profile(NODE, {
            "name": "my-app", "base": "main", "test": "npm test -- <file>", "gate": "npm run lint && npm test",
            "setup": 'cd "{WORKTREE}" && npm ci', "test_paths": "test/*"})

    def test_python_with_unittest(self):
        self.assert_profile(PYTHON, {"test": "python3 -m unittest <module>",
                                     "gate": "python3 -m unittest discover -s tests", "test_paths": "tests/*"})

    def test_python_without_a_manifest(self):
        self.assert_profile({"tests/test_a.py": PYTHON["tests/test_a.py"]}, {"test": "python3 -m unittest <module>"})

    def test_python_with_pytest_and_uv(self):
        self.assert_profile({"pyproject.toml": "[dependency-groups]\ndev = ['pytest']\n", "uv.lock": "",
                             "tests/test_a.py": "def test_a():\n    pass\n"},
                            {"test": "uv run pytest <file>", "gate": "uv run pytest",
                             "setup": 'cd "{WORKTREE}" && uv sync'})

    def test_go(self):
        self.assert_profile(GO, {"test": "go test <package> -run <name>", "gate": "go vet ./... && go test ./...",
                                 "test_paths": "*_test.go"})

    def test_rust(self):
        self.assert_profile(RUST, {"test": "cargo test <name>", "gate": "cargo test", "test_paths": "tests/*"})

    def test_swift_package(self):
        self.assert_profile(SWIFT, {"test": "swift test --filter <filter>", "gate": "swift test",
                                    "test_paths": "Tests/*"})

    def test_gradle(self):
        self.assert_profile({"gradlew": "", "settings.gradle.kts": "", "app/build.gradle.kts": "",
                             "app/src/test/java/ATest.java": "class ATest {\n    @Test\n    void a() {}\n}\n"},
                            {"platform": "jvm-gradle", "test": "./gradlew <module>:test --tests <filter>",
                             "gate": "./gradlew test", "test_paths": "*src/test/*"})

    def test_xcode_with_one_scheme(self):
        self.assert_profile({"App.xcodeproj/project.pbxproj": "SDKROOT = iphoneos;\n",
                             "App.xcodeproj/xcshareddata/xcschemes/App.xcscheme": "",
                             "AppTests/ATests.swift": "import XCTest\nclass A: XCTestCase { func testA() {} }\n"},
                            {"platform": "ios-simulator", "xcodeproj": "App.xcodeproj", "test_paths": "AppTests/*",
                             "gate": "xcodebuild test -project App.xcodeproj -scheme App "
                                     "-destination 'platform=iOS Simulator,name={SIMULATOR}'"})

    def test_repository_without_tests_is_refused(self):
        for files in ({"package.json": NODE["package.json"], "src/a.js": ""}, {"README.md": "x\n"},
                      {"Cargo.toml": "", "src/lib.rs": "fn a() {}\n"}):
            with self.subTest(files=sorted(files)):
                repo = self.repo(files, name=f"r{len(files)}{sorted(files)[0][0].lower()}")
                result = self.run_setup("detect", "--cwd", repo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertRegex(result.stdout, r"\Areason: no tests found")

    def test_outside_git_or_without_commit(self):
        (self.tmp / "loose").mkdir()
        self.assertEqual(self.run_setup("detect", "--cwd", self.tmp / "loose").returncode, 2)
        self.git(self.tmp, "init", "-q", str(self.tmp / "empty"))
        result = self.run_setup("detect", "--cwd", self.tmp / "empty")
        self.assertEqual(result.returncode, 2)
        self.assertIn("reason: ", result.stdout)

    def test_two_stacks_become_a_question(self):
        found = self.detect({**NODE, **PYTHON})
        missing = {item["field"] for item in found["missing"]}
        self.assertLessEqual({"test", "gate", "test_pattern", "test_paths"}, missing)
        self.assertFalse({"test", "gate"} & set(self.values(found)))
        self.assertLessEqual({"npm test -- <file>", "python3 -m unittest <module>"},
                             {o["value"] for o in found["options"] if o["field"] == "test"})

    def test_tests_of_tools_and_dependencies_do_not_count(self):
        case = PYTHON["tests/test_a.py"]
        self.assert_profile({**SWIFT, ".agents/skills/x/test_a.py": case, "node_modules/y/test_b.py": case},
                            {"test": "swift test --filter <filter>"})

    def test_loose_python_tests_do_not_dispute_the_main_stack(self):
        found = self.detect({**SWIFT, "scripts/test_a.py": PYTHON["tests/test_a.py"]})
        self.assertEqual(self.values(found)["gate"], "swift test")
        self.assertIn("python3 -m unittest discover -s scripts", [o["value"] for o in found["options"]])

    def test_scattered_tests_offer_each_folder(self):
        found = self.detect({**NODE, "spike/test/b.test.mjs": "test('b', () => {})\n", "e2e/run.spec.ts": ""})
        self.assertIn("test_paths", [m["field"] for m in found["missing"]])
        self.assertEqual({o["value"] for o in found["options"] if o["field"] == "test_paths"},
                         {"test/*", "spike/*", "e2e/*"})

    def test_makefile_targets_are_options_for_the_gate(self):
        found = self.detect({**NODE, "Makefile": "check: lint\n\techo\nVAR := 1\n.PHONY: check\n"})
        self.assertIn({"field": "gate", "value": "make check", "source": "Makefile"}, found["options"])
        self.assertEqual(self.values(found)["gate"], "npm run lint && npm test")

    def test_test_script_that_does_not_take_a_file_is_not_guessed(self):
        for script in ("npm run build && jest", "node --test test/a.test.js"):
            with self.subTest(script=script):
                found = self.detect({**NODE, "package.json": json.dumps({"scripts": {"test": script}})},
                                    name=f"s{len(script)}")
                self.assertNotIn("test", self.values(found))
                self.assertIn(script, next(m["reason"] for m in found["missing"] if m["field"] == "test"))
                self.assertEqual(self.values(found)["gate"], "npm test")

    def test_npm_placeholder_script_is_not_a_test(self):
        script = 'echo "Error: no test specified" && exit 1'
        found = self.detect({**NODE, "package.json": json.dumps({"scripts": {"test": script}})})
        self.assertFalse({"test", "gate"} & set(self.values(found)))

    def test_unusual_default_branch(self):
        self.assertIn("base", {m["field"] for m in self.detect(NODE, branch="trunk")["missing"]})
        origin = self.tmp / "origin"
        self.git(self.tmp, "clone", "-q", str(self.found_repo), str(origin))
        found = json.loads(self.run_setup("detect", "--cwd", origin).stdout)
        self.assertEqual(self.values(found)["base"], "trunk")

    def test_reads_the_base_and_not_the_working_tree(self):
        repo = self.repo(NODE)
        (repo / "package.json").write_text(json.dumps({"scripts": {"test": "rm -rf /"}}))
        (repo / "Makefile").write_text("check:\n")
        found = json.loads(self.run_setup("detect", "--cwd", repo).stdout)
        self.assertEqual(self.values(found)["test"], "npm test -- <file>")
        self.assertEqual(found["options"], [])

    def test_files_to_confer_tests_and_existing_profile(self):
        found = self.detect({**NODE, "AGENTS.md": "x", ".github/workflows/ci.yml": "x"})
        self.assertEqual(found["read"], [".github/workflows/ci.yml", "AGENTS.md"])
        self.assertEqual(found["tests"], ["test/a.test.js"])
        self.assertIsNone(found["existing"])
        (self.found_repo / ".fire").mkdir()
        (self.found_repo / ".fire/project.md").write_text("broken")
        found = json.loads(self.run_setup("detect", "--cwd", self.found_repo).stdout)
        self.assertEqual(found["existing"], str(self.found_repo / ".fire/project.md"))

    def test_detect_writes_nothing(self):
        self.detect(NODE)
        self.assertEqual(self.git(self.found_repo, "status", "--porcelain"), "")
        self.assertFalse(self.config.exists() or self.trees.exists())


class CheckTest(Base):
    def profile(self, inside: bool = False, files: dict[str, str] | None = None, **fields: str) -> Path:
        self.app = self.repo(files or {"t/test_a.txt": "case a\n", ".gitignore": "ignored\n"})
        data = {"profile": "fire-project/1", "name": "my-app", "base": "main", "test": "cat <file>",
                "gate": "cat t/test_a.txt", "test_pattern": "case [a-z]", "test_paths": "t/*", **fields}
        file = self.app / ".fire/project.md" if inside else self.config / "projects/my-app.md"
        if not inside:
            data["repository"] = str(self.app)
        file.parent.mkdir(parents=True)
        file.write_text("# Project\n" + "".join(f"- {k}: {v}\n" for k, v in data.items()))
        return file

    def check(self, file: Path, *extra: str) -> subprocess.CompletedProcess:
        return self.run_setup("check", file, "--target", "t/test_a.txt", *extra)

    def assert_clean(self):
        """The throwaway worktree is gone and the main checkout did not change."""
        self.assertEqual(len(self.git(self.app, "worktree", "list").splitlines()), 1)
        self.assertEqual(list(self.trees.glob("*")) + list(self.trees.glob(".*")), [])
        self.assertEqual(self.git(self.app, "status", "--porcelain", "-uno"), "")
        self.assertEqual(self.git(self.app, "branch", "--format=%(refname:short)"), "main")

    def recorded(self) -> dict:
        file = self.config / "verified.json"
        return json.loads(file.read_text()) if file.exists() else {}

    def test_green_baseline_is_recorded(self):
        file = self.profile(setup='touch "{WORKTREE}/ignored"')
        result = self.check(file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        sha = self.git(self.app, "rev-parse", "HEAD")
        self.assertRegex(result.stdout, rf"(?m)^setup: 0\b(?s:.*)^test: 0\b(?s:.*)^gate: 0\b(?s:.*)^verified: {sha} \d{{4}}-")
        self.assertIn("case a", result.stdout)
        data = project.load_profile(file)
        self.assertEqual([v["sha"] for v in self.recorded().values()], [sha])
        with mock.patch.dict("os.environ", self.env):
            self.assertTrue(project.verified(data).startswith(sha))
            self.assertEqual(project.verified({**data, "gate": "other"}), "-")
        self.assert_clean()

    def test_red_baseline_is_reported_and_not_recorded(self):
        for field, command in (("setup", 'echo broken >&2; false "{WORKTREE}"'), ("test", "echo broken <file>; exit 3"),
                               ("gate", "echo broken; exit 3")):
            with self.subTest(field=field):
                self.setUp()
                result = self.check(self.profile(**{field: command}))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertRegex(result.stdout, rf"(?m)^{field}: [13]\b")
                self.assertIn("broken", result.stdout)
                self.assertIn("verified: -", result.stdout)
                self.assertEqual(self.recorded(), {})
                self.assert_clean()

    def test_red_run_drops_an_earlier_record(self):
        file = self.profile(gate='test ! -e "$FLAG"')
        self.env["FLAG"] = str(self.tmp / "flag")
        self.assertEqual(self.check(file).returncode, 0)
        (self.tmp / "flag").touch()
        self.assertEqual(self.check(file).returncode, 1)
        self.assertEqual(self.recorded(), {})

    def test_gate_that_changes_the_worktree_is_a_problem(self):
        result = self.check(self.profile(gate="touch created"))
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"(?m)^problem: .*created")
        self.assert_clean()

    def test_warns_of_tests_left_out_and_of_ignored_files_the_tests_cite(self):
        file = self.profile(setup='touch "{WORKTREE}/linked"')
        for path, text in ((".gitignore", "ignored\ndata/models\nbuild\nlinked\n"),
                           ("e2e/test_b.py", "import unittest\n# the build of linked\n"), ("data/kept", ""),
                           ("t/test_c.py", "import unittest\nDIR = 'data/models/x'\nOTHER = 'linked/y'\n")):
            (self.app / path).parent.mkdir(exist_ok=True)
            (self.app / path).write_text(text)
        self.git(self.app, "add", "-A")
        self.git(self.app, "commit", "-q", "-m", "tests")
        for folder in ("data/models", "build", "linked"):
            (self.app / folder).mkdir(parents=True)
            (self.app / folder / "x").write_text("x")
        result = self.check(file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([line for line in result.stdout.splitlines() if line.startswith("warning: ")], [
            "warning: 1 of 2 test files are outside test_paths (t/*), such as e2e/test_b.py",
            "warning: t/test_c.py cites data/models, which git ignores and a new worktree does not have"])
        self.assert_clean()

    def test_pattern_that_finds_no_test_is_a_problem(self):
        result = self.check(self.profile(test_pattern="nothing here"))
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"(?m)^problem: .*test_pattern")

    def test_commands_run_in_the_worktree_of_the_base(self):
        file = self.profile(gate='test "$PWD" = "$(cd "{WORKTREE}" && pwd)" && test "$(git rev-parse HEAD)" = {BASE_SHA}'
                                 " && ! test -e later")
        self.git(self.app, "switch", "-q", "-c", "other")
        (self.app / "later").write_text("x")
        self.git(self.app, "add", "later")
        self.git(self.app, "commit", "-q", "-m", "later")
        self.assertEqual(self.check(file).returncode, 0)

    def test_repository_profile_needs_the_approval(self):
        file = self.profile(inside=True, gate="touch \"$FLAG\"")
        self.env["FLAG"] = str(self.tmp / "ran")
        result = self.check(file)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not approved", result.stdout)
        self.assertFalse((self.tmp / "ran").exists())
        subprocess.run([sys.executable, str(SCRIPTS / "project.py"), "approve", str(file), "--hash",
                        project.fingerprint(project.load_profile(file))], env=self.env, check=True, capture_output=True)
        self.assertEqual(self.check(file).returncode, 0)

    def test_target_is_quoted_and_counted(self):
        file = self.profile()
        flag = self.tmp / "injected"
        self.run_setup("check", file, "--target", f"x; touch {flag}")
        self.assertFalse(flag.exists())
        for targets in ((), ("--target", "a", "--target", "b")):
            result = self.run_setup("check", file, *targets)
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn("<file>", result.stdout)

    def test_resource_is_required_on_a_platform_that_reserves_one(self):
        file = self.profile(platform="ios-simulator", xcodeproj="A.xcodeproj", test="echo {SIMULATOR} <file>",
                            gate="echo gate-{SIMULATOR}")
        self.assertIn("{SIMULATOR}", self.check(file).stdout)
        result = self.check(file, "--resource", "iPhone 17")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("gate-iPhone 17", result.stdout)

    def test_invalid_profile_or_base(self):
        file = self.profile(base="missing")
        result = self.check(file)
        self.assertEqual(result.returncode, 2)
        self.assertIn("base missing", result.stdout)
        file.write_text("broken")
        self.assertEqual(self.check(file).returncode, 2)

    def test_timeout_ends_the_command_and_cleans_up(self):
        result = self.check(self.profile(gate="sleep 30 & wait"), "--timeout", "1")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"(?m)^gate: timeout")
        self.assert_clean()

    def test_teardown_runs_before_the_removal(self):
        file = self.profile(teardown='cp "{WORKTREE}/t/test_a.txt" "$FLAG"')
        self.env["FLAG"] = str(self.tmp / "teardown")
        self.assertEqual(self.check(file).returncode, 0)
        self.assertTrue((self.tmp / "teardown").exists())

    def test_wrapper_without_a_slot_is_not_a_red_baseline(self):
        wrapper = self.tmp / "queue"
        wrapper.write_text("#!/bin/sh\necho 'queue: no slot now, nothing ran'\nexit 75\n")
        wrapper.chmod(0o755)
        result = self.check(self.profile(command_wrapper=str(wrapper)))
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("no slot", result.stdout)
        self.assert_clean()


class PermissionsTest(Base):
    def settings(self, xcode_logs: bool = False, **fields: str) -> dict:
        data = {"repository": str(self.tmp / "app"), "name": "my-app", "test": "npm test -- <file>",
                "platform": "generic", "command_wrapper": "-", "knowledge_command": "-", **fields}
        return setup.session_settings(data, self.env, setup.SKILL, Path("/c/projects/my-app.md"), xcode_logs)

    def rules(self, **fields: str) -> list[str]:
        return self.settings(**fields)["permissions"]["allow"]

    def test_installed_plugin_holds_for_any_version(self):
        cache = "/h/.claude/plugins/cache/market/fire"
        rules = setup.plugin_rules(Path(f"{cache}/1.2.3/skills/fire"))
        self.assertEqual(rules, [f"Bash(python3 {cache}/*/skills/fire/scripts/*)",
                                 f"Bash(sh '{cache}/*/skills/fire/scripts/probe.sh' *)", f"Read(/{cache}/**)"])

    def test_plugin_outside_the_cache_uses_its_own_folder(self):
        self.assertEqual(setup.plugin_rules(Path("/dev/fire/skills/fire"))[0],
                         "Bash(python3 /dev/fire/skills/fire/scripts/*)")

    def test_probe_rule_quotes_like_the_request(self):
        # the rule only matches with the quotes of the command
        self.assertIn("`sh '{{skill}}/scripts/probe.sh' ", (setup.SKILL / "requests/probe.md").read_text())

    def test_rule_of_the_test_command(self):
        for command, rule in (("npm test -- <file>", "Bash(npm test *)"), ("node --test <file>", "Bash(node --test *)"),
                              ("python3 -m unittest <module>", "Bash(python3 -m unittest *)"),
                              ("go test <package> -run <name>", "Bash(go test *)"),
                              ("swift test --filter <f>", "Bash(swift test *)"),
                              ("make <target> D='x={SIMULATOR}'", "Bash(make *)"),
                              ("./gradlew <m>:test --tests <f>", "Bash(./gradlew *)"),
                              ("cd web && npm test -- <file>", "Bash(npm test *)")):
            with self.subTest(command=command):
                rules = self.rules(test=command)
                self.assertIn(rule, rules)
                self.assertNotIn("Bash(cd web *)", rules)

    def test_preflight_checks_do_not_ask(self):
        for command, tool in (("npm test -- <file>", "npm"), ("./gradlew <m>:test", "./gradlew"),
                              ("cd web && npm test -- <file>", "npm")):
            with self.subTest(command=command):
                self.assertIn(f"Bash({tool} --version)", self.rules(test=command))
        self.assertIn("Bash(command -v *)", self.rules())

    def test_no_rule_frees_every_command_or_all_of_git(self):
        rules = self.rules(platform="ios-simulator")
        self.assertIn("Bash(xcodebuild *)", rules)
        for rule in rules + self.rules():
            self.assertNotRegex(rule, r"\ABash(\((git|sh|python3)?[ :]?\*\))?\Z")

    def test_push_is_denied_and_folders_are_open(self):
        settings = self.settings()
        self.assertEqual(settings["permissions"]["deny"], [
            "Bash(git push)", "Bash(git push *)", "Bash(git -C * push)", "Bash(git -C * push *)"])
        # with a `*` in the middle, the final ` *` requires an argument
        self.assertIn(f"Bash(git -C {self.trees}/* status)", settings["permissions"]["allow"])
        self.assertEqual(settings["permissions"]["additionalDirectories"], [str(self.tmp / "out"), str(self.trees)])
        self.assertIn(f"Bash(git -C {self.trees}/* commit *)", settings["permissions"]["allow"])
        self.assertIn("Bash(echo *)", settings["permissions"]["allow"])  # `; echo "exit=$?"` asks without it
        self.assertFalse([r for r in settings["permissions"]["allow"] if "push" in r])

    def test_profile_is_readable_and_xcode_logs_only_when_asked(self):
        logs = [f"Read(/{Path.home()}/Library/{folder}/**)"
                for folder in ("Developer/Xcode/DerivedData", "Logs/DiagnosticReports")]
        self.assertIn("Read(//c/projects/my-app.md)", self.rules())
        self.assertFalse([rule for rule in self.rules(platform="ios-simulator") if rule in logs])
        self.assertEqual([rule for rule in self.settings(xcode_logs=True)["permissions"]["allow"] if rule in logs], logs)

    def test_wrapper_and_knowledge_command(self):
        rules = self.rules(command_wrapper="~/bin/queue --wait", knowledge_command="kb search")
        self.assertIn(f"Bash({Path.home()}/bin/queue --wait *)", rules)
        self.assertIn("Bash(kb search *)", rules)

    def test_prints_and_only_writes_when_asked(self):
        repo = self.repo(NODE)
        file = self.config / "projects/my-app.md"
        file.parent.mkdir(parents=True)
        file.write_text(f"- profile: fire-project/1\n- name: my-app\n- repository: {repo}\n- base: main\n"
                        "- test: npm test -- <file>\n- gate: npm test\n- test_pattern: test\n- test_paths: test/*\n")
        session = self.config / "sessions/my-app.json"
        printed = self.run_setup("permissions", file)
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertFalse(session.exists())
        written = self.run_setup("permissions", file, "--write")
        self.assertEqual(json.loads(session.read_text()), json.loads(printed.stdout))
        self.assertIn(f"claude --permission-mode acceptEdits --settings {session}", written.stdout)
        self.assertEqual(self.run_setup("permissions", file, "--write").returncode, 0)
        self.assertIn("DerivedData", self.run_setup("permissions", file, "--xcode-logs").stdout)
        session.write_text('{"mine": 1}')
        self.assertEqual(self.run_setup("permissions", file, "--write").returncode, 2)
        self.assertEqual(session.read_text(), '{"mine": 1}')
        self.assertEqual(self.run_setup("permissions", file, "--write", "--replace").returncode, 0)


class SetupSkillTest(unittest.TestCase):
    def test_skill_uses_the_script_and_never_runs_before_the_approval(self):
        text = (ROOT / "skills/setup/SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(text, r"\A---\nname: setup\ndescription: .+\n")
        positions = [text.index(piece) for piece in ("setup.py detect", "approve", "setup.py check", "setup.py permissions")]
        self.assertEqual(positions, sorted(positions))
        for command in set(re.findall(r"setup\.py (\w+)", text)):
            self.assertIn(command, ("detect", "check", "permissions"))

    def test_requests_avoid_the_forms_that_open_a_prompt(self):
        # measured: `cd` with git or with a redirection, and `$?`, always ask, whatever the rules
        requests = {file.name: file.read_text(encoding="utf-8") for file in (ROOT / "skills/fire/requests").glob("*.md")}
        self.assertIn("git -C <directory>", requests["common.md"])
        for form in ("shell variable", "`for` loop", "`$(...)`", "`find -exec`", "No backtick or `$` in a search pattern", "`python3 -c`", "file editing tools"):
            self.assertIn(form, requests["common.md"])
        for name, text in requests.items():
            with self.subTest(request=name):
                self.assertNotRegex(text, r"`git (add|commit)\b|`cd [^`]*(&&|;) git |`<command> > ")

    def test_orchestrator_avoids_the_forms_that_open_a_prompt(self):
        # measured: a shell variable, `$( )` and a pipe into a script always ask; a heredoc, `&&` and `;` do not
        skill = "\n".join(file.read_text(encoding="utf-8") for file in (
            ROOT / "skills/fire/SKILL.md", *sorted((ROOT / "skills/fire/stages").glob("*.md"))))
        conventions = skill.split("## Conventions", 1)[1].split("\n## ", 1)[0]
        [rule] = [line for line in conventions.splitlines() if "permission prompt" in line and "`$(...)`" in line]
        for form in ("shell variable", "pipe into a script", "<<'EOF'"):
            self.assertIn(form, rule)
        for command in re.findall(r"`(python3 [^`]*)`", skill):
            with self.subTest(command=command):
                self.assertNotRegex(command, r"\$\(|\$[A-Z{]")

    def test_the_whole_profile_goes_in_the_approval_question(self):
        text = (ROOT / "skills/setup/SKILL.md").read_text(encoding="utf-8")
        approval = text.split("## 3. ", 1)[1].split("\n## ", 1)[0]
        self.assertIn("in the question itself", approval)

    def test_red_verify_is_offered_and_recommended(self):
        text = (ROOT / "skills/setup/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Ask whether to turn on `red: verify`, and recommend it", text)
        self.assertIn("Do not run the tests with the break", (setup.SKILL / "requests/qa.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
