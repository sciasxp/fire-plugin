"""Fire project profile: loading, validation, selection, approval and frozen copy."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import project  # noqa: E402

SCRIPT = SCRIPTS / "project.py"

# variables that make git answer for a repository other than the one of `-C`
GIT_ENVIRONMENT = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

VALID_FIELDS = {
    "profile": "fire-project/1",
    "name": "demo-ios",
    "repository": "~/Projetos/demo-ios",
    "worktree_prefix": "demo-ios-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feat",
    "base": "main",
    "forbidden_bases": "develop",
    "platform": "ios-simulator",
    "xcodeproj": "DemoApp.xcodeproj",
    "test": "make <alvo> SIMULATOR_DEVICE={SIMULATOR}",
    "gate": "make verify SIMULATOR_DEVICE={SIMULATOR}",
    "test_pattern": "func test[A-Za-z0-9_]*",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "submit {BRANCH}",
    "teardown": 'make -C "{WORKTREE}" sim-gate-delete',
}
_LIST_WITH_EMPTY_VALUE = (
    "key, forbidden_bases, handoff, teardown, xcodeproj, setup, execution_authorization, "
    "sensitive_paths, red, command_wrapper, knowledge, knowledge_command e ontology")
VALID_STACK = (
    "3. Swift and Foundation, respecting the project's deployment target (check before using a newer API).\n"
    "4. The platform: SwiftUI or UIKit modifier, Codable, database constraint, native system behavior."
)


_VALID_PLATFORM = """# Platform {id}

- platform: fire-platform/1
- id: {id}
- tools: xcodebuild;xcrun
- probe: xcrun simctl list devices
- placeholder: {placeholder}
- profile_fields: {fields}

## Preflight

Confirm the tools.

## Resources

Reserve what the run uses.

## Teardown

Remove only what the run created.
"""


def _platform_text(id: str, placeholder: str = "{SIMULATOR}", fields: str = "xcodeproj") -> str:
    """Fixture platform; the default is the contract of ios-simulator."""
    return _VALID_PLATFORM.format(id=id, placeholder=placeholder, fields=fields)


def _valid_profile(stack: str = VALID_STACK, **overwritten: str | None) -> str:
    """Text of the demo-ios profile; `field=None` removes the field, `field="x"` changes the value."""
    fields = {**VALID_FIELDS, **overwritten}
    lines = [f"- {name}: {value}" for name, value in fields.items() if value is not None]
    return "# Project demo-ios\n" + "\n".join(lines) + "\n\n## Stack\n" + stack + "\n"


def _with_line(text: str, line: str) -> str:
    """Inserts `line` at the end of the fields, before the `## Stack` section."""
    return text.replace("\n\n## Stack", f"\n{line}\n\n## Stack")


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write_file(self, text: str, name: str = "demo-ios") -> Path:
        path = Path(self.tmp.name) / f"{name}.md"
        path.write_text(text, encoding="utf-8")
        return path

    def _errors(self, text: str, name: str = "demo-ios") -> list[str]:
        return project.validate(project.load(self._write_file(text, name)), name)

    def assertErrorCites(self, errors: list[str], excerpt: str):
        self.assertTrue(any(excerpt in error for error in errors), f"no error cites {excerpt!r}: {errors}")

    def test_valid_profile_has_no_errors(self):
        self.assertEqual(self._errors(_valid_profile()), [])

    def test_load_returns_the_18_fields_and_the_stack(self):
        data = project.load(self._write_file(_valid_profile()))
        self.assertEqual(len(project.FIELDS), 18)
        self.assertEqual({k: data[k] for k in project.FIELDS}, VALID_FIELDS)
        self.assertEqual(data["stack"], VALID_STACK)
        self.assertEqual(set(data), {*project.FIELDS, "stack"})

    def test_backtick_wrapping_the_whole_value_is_removed_and_asterisks_are_literal(self):
        text = _valid_profile(bug_branch="`fix`", test_paths="*Tests*")
        data = project.load(self._write_file(text))
        self.assertEqual(data["bug_branch"], "fix")
        self.assertEqual(data["test_paths"], "*Tests*")
        self.assertEqual(project.validate(data, "demo-ios"), [])

    def test_backtick_in_the_middle_of_the_value_is_kept(self):
        data = project.load(self._write_file(_valid_profile(test_pattern="`a` e `b`")))
        self.assertEqual(data["test_pattern"], "`a` e `b`")

    def test_unknown_field_fails(self):
        errors = self._errors(_with_line(_valid_profile(), "- base_padrao: main"))
        self.assertErrorCites(errors, "base_padrao")

    def test_unknown_section_fails(self):
        errors = self._errors(_valid_profile() + "\n## Other\nsomething\n")
        self.assertErrorCites(errors, "Other")

    def test_missing_field_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(base=None)), "base")

    def test_missing_stack_fails(self):
        text = _valid_profile().split("\n## Stack")[0]
        self.assertErrorCites(self._errors(text), "stack")

    def test_conflicting_duplicate_fails(self):
        conflicting = _with_line(_valid_profile(), "- base: master")
        with self.assertRaises(project.InvalidProfile):
            project.load(self._write_file(conflicting))

    def test_equal_duplicate_counts_once(self):
        equal = _with_line(_valid_profile(), "- base: main")
        self.assertEqual(self._errors(equal), [])

    def test_name_other_than_the_file_fails(self):
        errors = self._errors(_valid_profile(), name="other-name")
        self.assertErrorCites(errors, "name")

    def test_name_with_uppercase_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(name="iOS"), name="iOS"), "name")

    def test_profile_with_another_version_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(profile="fire-project/2")), "profile")

    def test_relative_repository_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(repository="Projetos/demo-ios")), "repository")

    def test_absolute_repository_passes(self):
        self.assertEqual(self._errors(_valid_profile(repository="/srv/demo-ios")), [])

    def test_placeholders(self):
        self.assertErrorCites(self._errors(_valid_profile(gate="make verify")), "gate")
        self.assertErrorCites(self._errors(_valid_profile(test="make test")), "test")
        self.assertErrorCites(self._errors(_valid_profile(teardown="make x")), "teardown")
        self.assertErrorCites(self._errors(_valid_profile(handoff="{OUTRO}")), "{OUTRO}")
        self.assertErrorCites(
            self._errors(_valid_profile(gate="make verify {SIMULATOR} {OUTRO}")), "{OUTRO}")
        self.assertEqual(self._errors(_valid_profile(teardown="-")), [])

    def test_regex_quantifier_is_not_a_placeholder(self):
        self.assertEqual(self._errors(_valid_profile(key="PROJ-[0-9]{3}")), [])

    def test_invalid_base_fails(self):
        for invalid_one in ("-", "origin/..", "feat x"):
            with self.subTest(invalid_one):
                errors = self._errors(_valid_profile(base=invalid_one, forbidden_bases="-"))
                self.assertErrorCites(errors, "base")

    def test_forbidden_base_equal_to_the_default_fails(self):
        errors = self._errors(_valid_profile(forbidden_bases="develop;main"))
        self.assertErrorCites(errors, "forbidden_bases")

    def test_forbidden_bases_accept_hyphen_and_list(self):
        self.assertEqual(self._errors(_valid_profile(forbidden_bases="-")), [])
        self.assertEqual(self._errors(_valid_profile(forbidden_bases="develop;release")), [])

    def test_forbidden_bases_with_space_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(forbidden_bases="develop; release")), "forbidden_bases")

    def test_database_trigger_does_not_collide_with_fixed_trigger(self):
        for fixed_one in ("sync", "security", "cross-module", "ontology", "human"):
            with self.subTest(fixed_one):
                self.assertErrorCites(self._errors(_valid_profile(database_trigger=fixed_one)), "database_trigger")

    def test_database_trigger_lowercase_only(self):
        self.assertErrorCites(self._errors(_valid_profile(database_trigger="Realm")), "database_trigger")

    def test_malformed_platform_fails(self):
        for value in ("Android", "../projetos/x", "ios simulator"):
            with self.subTest(platform=value):
                errors = self._errors(_valid_profile(platform=value))
                self.assertTrue(any(e.startswith("platform:") for e in errors), errors)

    def test_missing_platform_fails(self):
        errors = self._errors(_valid_profile(platform="ios-emulator"))
        self.assertTrue(any(e.startswith("platform:") and "ios-emulator.md" in e for e in errors), errors)

    def _platforms_dir(self, name: str, text: str) -> Path:
        folder = Path(self.tmp.name) / "platforms"
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.md").write_text(text, encoding="utf-8")
        return folder

    def test_invalid_platform_fails(self):
        folder = self._platforms_dir("ios-simulator", _platform_text("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: bash -c x"))
        data = project.load(self._write_file(_valid_profile()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any(e.startswith("platform:") and "is invalid" in e and "probe:" in e for e in errors), errors)

    def test_unreadable_platform_becomes_invalid_platform(self):
        folder = self._platforms_dir("ios-simulator", "loose line\n")
        data = project.load(self._write_file(_valid_profile()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any(e.startswith("platform:") and "is invalid" in e for e in errors), errors)

    def test_valid_platform_in_another_folder_passes(self):
        folder = self._platforms_dir("nova", _platform_text("nova"))
        data = project.load(self._write_file(_valid_profile(platform="nova")))
        self.assertEqual(project.validate(data, "demo-ios", platforms=folder), [])

    def _errors_with(self, platform: str, platform_text: str, **fields: str | None) -> list[str]:
        """Errors of a profile that points to `platform`, defined by its text in a folder of its own."""
        folder = self._platforms_dir(platform, platform_text)
        data = project.load(self._write_file(_valid_profile(platform=platform, **fields)))
        return project.validate(data, "demo-ios", platforms=folder)

    def test_missing_optional_fields_are_valid(self):
        self.assertEqual(project.OPTIONAL_FIELDS, ("setup", "execution_authorization", "sensitive_paths",
                                                    "red", "command_wrapper", "knowledge", "knowledge_command",
                                                    "ontology"))
        self.assertTrue(set(project.OPTIONAL_FIELDS).isdisjoint(VALID_FIELDS))
        self.assertEqual(self._errors(_valid_profile()), [])

    def test_optional_fields_accept_hyphen(self):
        self.assertEqual(self._errors(_valid_profile(setup="-", execution_authorization="-")), [])

    def test_setup_with_worktree_is_valid(self):
        self.assertEqual(self._errors(_valid_profile(setup='echo x > "{WORKTREE}/local.properties"')), [])

    def test_setup_without_worktree_fails(self):
        errors = self._errors(_valid_profile(setup="echo x"))
        self.assertEqual(errors, ["setup: must be '-' or contain {WORKTREE}"])

    def test_empty_setup_fails(self):
        errors = self._errors(_valid_profile(setup=""))
        self.assertEqual(errors, ["setup: must be '-' or contain {WORKTREE}"])

    def test_authorization_with_invalid_value_fails(self):
        errors = self._errors(_valid_profile(execution_authorization="yes"))
        self.assertEqual(errors, ["execution_authorization: must be '-' or contract"])

    def test_authorization_contract_is_valid(self):
        self.assertEqual(self._errors(_valid_profile(execution_authorization="contract")), [])


    def test_sensitive_paths_accepts_globs_or_hyphen(self):
        for value in ("-", ".gitlab-ci.yml", "App/New Login/*;*.entitlements"):
            with self.subTest(value):
                self.assertEqual(self._errors(_valid_profile(**{"sensitive_paths": value})), [])

    def test_invalid_sensitive_paths_fails(self):
        rule = "sensitive_paths: must be '-' or globs relative to the repository separated by ';'"
        for value in ("", "a;;b", "/abs/*", "a; b", "a;-"):
            with self.subTest(value):
                self.assertEqual(self._errors(_valid_profile(**{"sensitive_paths": value})), [rule])

    def test_red_accepts_hyphen_or_verify(self):
        for value in ("-", "verify"):
            with self.subTest(value):
                self.assertEqual(self._errors(_valid_profile(red=value)), [])
        for value in ("yes", "Verify", ""):
            with self.subTest(value):
                self.assertEqual(self._errors(_valid_profile(red=value)), ["red: must be '-' or verify"])

    def test_unknown_placeholder_also_applies_to_optional_fields(self):
        errors = self._errors(_valid_profile(setup='x "{WORKTREE}" {OUTRO}'))
        self.assertErrorCites(errors, "setup: unknown placeholder {OUTRO}")

    def test_setup_does_not_accept_the_platform_placeholder(self):
        errors = self._errors(_valid_profile(setup='echo {SIMULATOR} > "{WORKTREE}/x"'))
        self.assertEqual(
            errors, ["setup: unknown placeholder {SIMULATOR} (accepted: {WORKTREE})"])

    def test_setup_accepts_shell_expansion_with_braces(self):
        setup_text = 'printf x > "{WORKTREE}/a" && echo "${ANDROID_HOME}"'
        self.assertEqual(self._errors(_valid_profile(setup=setup_text)), [])

    def test_platform_without_placeholder_rejects_simulator(self):
        errors = self._errors_with("without-marker", _platform_text("without-marker", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="make verify {SIMULATOR}")
        self.assertErrorCites(errors, "gate: unknown placeholder {SIMULATOR}")

    def test_platform_without_placeholder_accepts_gate_without_marker(self):
        errors = self._errors_with("without-marker", _platform_text("without-marker", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="make verify")
        self.assertEqual(errors, [])

    def test_platform_without_placeholder_does_not_accept_empty_gate(self):
        errors = self._errors_with("without-marker", _platform_text("without-marker", placeholder="-", fields="-"),
                                xcodeproj="-", test="make test", gate="")
        self.assertErrorCites(errors, "gate: cannot be empty")

    def test_platform_with_another_placeholder_requires_its_own(self):
        text = _platform_text("other", placeholder="{ALVO}", fields="-")
        errors = self._errors_with("other", text, xcodeproj="-",
                                test="make test {ALVO}", gate="make verify {SIMULATOR}")
        self.assertErrorCites(errors, "gate: unknown placeholder {SIMULATOR} (accepted: {ALVO}, {WORKTREE}, {BASE_SHA})")
        self.assertErrorCites(errors, "gate: must contain {ALVO}")
        self.assertFalse(any(e.startswith("test:") for e in errors), errors)

    def test_base_sha_only_applies_to_the_gate(self):
        gate = VALID_FIELDS["gate"] + " DDD_BASE_REF={BASE_SHA}"
        self.assertEqual(self._errors(_valid_profile(**{"gate": gate})), [])
        errors = self._errors(_valid_profile(test=VALID_FIELDS["test"] + " B={BASE_SHA}"))
        self.assertErrorCites(errors, "test: unknown placeholder {BASE_SHA}")

    def test_probe_relative_to_the_worktree_is_valid_without_being_in_tools(self):
        text = _platform_text("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: ./gradlew -q help")
        folder = self._platforms_dir("ios-simulator", text)
        data = project.load(self._write_file(_valid_profile()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertFalse(any("probe:" in e for e in errors), errors)

    def test_probe_with_dot_slash_and_metacharacter_stays_invalid(self):
        text = _platform_text("ios-simulator").replace(
            "- probe: xcrun simctl list devices", "- probe: ./gradlew;rm")
        folder = self._platforms_dir("ios-simulator", text)
        data = project.load(self._write_file(_valid_profile()))
        errors = project.validate(data, "demo-ios", platforms=folder)
        self.assertTrue(any("probe:" in e for e in errors), errors)

    def test_invalid_platform_does_not_accumulate_dependent_errors(self):
        text = _platform_text("broken").replace("- probe: xcrun simctl list devices", "- probe: bash -c x")
        errors = self._errors_with("broken", text, xcodeproj="-", test="make test", gate="make verify")
        self.assertEqual([e for e in errors if not e.startswith("platform:")], [])
        self.assertEqual(len(errors), 1, errors)

    def test_invalid_platform_does_not_judge_placeholders(self):
        text = _platform_text("emu", placeholder="{EMULADOR}").replace(
            "- probe: xcrun simctl list devices", "- probe: bash -c x")
        errors = self._errors_with("emu", text, xcodeproj="-", test="make test {EMULADOR} {OUTRO}",
                                gate="make verify {EMULADOR} {SIMULATOR}")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("platform:"), errors)

    def test_xcodeproj_filled_outside_the_platform_fails(self):
        errors = self._errors_with("without-xcodeproj", _platform_text("without-xcodeproj", fields="-"),
                                xcodeproj="X.xcodeproj")
        self.assertErrorCites(errors, "xcodeproj: must be '-' on platform without-xcodeproj")

    def test_xcodeproj_hyphen_outside_the_platform_is_valid(self):
        errors = self._errors_with("without-xcodeproj", _platform_text("without-xcodeproj", fields="-"), xcodeproj="-")
        self.assertEqual(errors, [])

    def test_xcodeproj_hyphen_on_ios_fails(self):
        errors = self._errors_with("ios-simulator", _platform_text("ios-simulator"), xcodeproj="-")
        self.assertErrorCites(errors, "xcodeproj: must end in .xcodeproj")

    def test_xcodeproj_requires_extension(self):
        self.assertErrorCites(self._errors(_valid_profile(xcodeproj="DemoApp.xcworkspace")), "xcodeproj")

    def test_handoff_is_free_text(self):
        for value in ("-", "open the MR of {BRANCH} to {BASE}"):
            self.assertEqual(self._errors(_valid_profile(handoff=value)), [])
        self.assertErrorCites(self._errors(_valid_profile(handoff="")), "handoff")

    def test_branches_lowercase_only(self):
        self.assertErrorCites(self._errors(_valid_profile(bug_branch="fix/x")), "bug_branch")
        self.assertErrorCites(self._errors(_valid_profile(feature_branch="Feat")), "feature_branch")

    def test_empty_tests_fail(self):
        self.assertErrorCites(self._errors(_valid_profile(test_pattern="")), "test_pattern")
        self.assertErrorCites(self._errors(_valid_profile(test_paths="")), "test_paths")

    def test_stack_requires_items_3_and_4(self):
        only_one = "3. Swift e Foundation."
        self.assertErrorCites(self._errors(_valid_profile(stack=only_one)), "stack")
        wrong_numbering = "3. Swift and Foundation.\n5. The platform."
        self.assertErrorCites(self._errors(_valid_profile(stack=wrong_numbering)), "stack")
        three = "3. a\n4. b\n5. c"
        self.assertErrorCites(self._errors(_valid_profile(stack=three)), "stack")

    def test_stack_ignores_blank_lines(self):
        self.assertEqual(self._errors(_valid_profile(stack="\n3. a\n\n4. b\n")), [])

    def test_invalid_key_fails(self):
        self.assertErrorCites(self._errors(_valid_profile(key="PROJ-(")), "key")
        self.assertErrorCites(self._errors(_valid_profile(key=".*")), "key")
        self.assertErrorCites(self._errors(_valid_profile(key="a{4294967296}")), "key")

    def test_hyphen_only_applies_to_fields_that_may_be_empty(self):
        for field in ("test_pattern", "test_paths", "worktree_prefix"):
            with self.subTest(field):
                errors = self._errors(_valid_profile(**{field: "-"}))
                self.assertErrorCites(errors, f"{field}: '-' is only accepted in {_LIST_WITH_EMPTY_VALUE}")
        self.assertEqual(self._errors(_valid_profile(forbidden_bases="-", teardown="-")), [])

    def test_unrecognized_line_in_the_header_fails(self):
        for odd_one in ("- base : master", "-base: master",
                         "  - base: master", "* base: master"):
            with self.subTest(odd_one):
                with self.assertRaises(project.InvalidProfile) as ctx:
                    project.load(self._write_file(_with_line(_valid_profile(), odd_one)))
                self.assertIn(odd_one, str(ctx.exception))

    def test_handoff_accepts_only_the_orchestrator_markers(self):
        self.assertEqual(self._errors(_valid_profile(handoff="publish {BRANCH} to {BASE} with {RUN_DIR}")), [])
        self.assertEqual(self._errors(_valid_profile(handoff="publish {WORKTREE}")),
                         ["handoff: unknown placeholder {WORKTREE} (accepted: {BRANCH}, {BASE}, {RUN_DIR})"])

    def test_cli_validate(self):
        is_ok = self._write_file(_valid_profile())
        ok = subprocess.run([sys.executable, str(SCRIPT), "validate", str(is_ok)], capture_output=True, text=True)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, "", ""))

        invalid = self._write_file(_valid_profile(base=None, database_trigger="sync"), name="invalid")
        bad = subprocess.run([sys.executable, str(SCRIPT), "validate", str(invalid)], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(bad.stdout, "")
        lines = bad.stderr.strip().splitlines()
        self.assertGreaterEqual(len(lines), 3, bad.stderr)  # name diverges, base missing, trigger collides
        self.assertTrue(any(line.startswith("base:") for line in lines))

    def test_cli_validate_conflicting_duplicate_exits_1(self):
        conflicting = self._write_file(_with_line(_valid_profile(), "- base: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(conflicting)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("base", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validate_unrecognized_line_exits_1(self):
        odd = self._write_file(_with_line(_valid_profile(), "* base: master"))
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(odd)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unrecognized line", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_validate_missing_file_exits_1(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "validate", str(Path(self.tmp.name) / "does-not-exist.md")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)


class SelectionTest(unittest.TestCase):
    """Selection of the profile by the git repository of the cwd or by name; uses real git repositories and worktrees."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)  # without resolving: on macOS it is under /var, a symlink to /private/var
        self.profiles = self.root / "profiles"
        self.profiles.mkdir()

    def _git(self, repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
             "-C", str(repo), *args],
            check=True, capture_output=True, text=True,
            env={k: v for k, v in os.environ.items() if k not in GIT_ENVIRONMENT})

    def _repo(self, name: str) -> Path:
        repo = self.root / "repos" / name
        repo.mkdir(parents=True)
        self._git(repo, "init", "-q")
        self._git(repo, "commit", "--allow-empty", "-q", "-m", "init")
        return repo

    def _worktree(self, repo: Path, name: str) -> Path:
        destination = self.root / "worktrees" / name
        self._git(repo, "worktree", "add", "-q", str(destination))
        return destination

    def _profile(self, name: str, repo: Path | str, **overwritten: str | None) -> Path:
        path = self.profiles / f"{name}.md"
        path.write_text(_valid_profile(name=name, repository=str(repo), **overwritten), encoding="utf-8")
        return path

    def _two_repos(self) -> tuple[Path, Path]:
        repo_a, repo_b = self._repo("a"), self._repo("b")
        self._profile("a", repo_a)
        self._profile("b", repo_b)
        return repo_a, repo_b

    def test_select_by_the_main_checkout(self):
        repo_a, repo_b = self._two_repos()
        self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")
        self.assertEqual(project.select(self.profiles, repo_b), self.profiles / "b.md")

    def test_select_from_inside_a_worktree(self):
        repo_a, _ = self._two_repos()
        worktree = self._worktree(repo_a, "wt-a")
        self.assertEqual(project.select(self.profiles, worktree), self.profiles / "a.md")

    def test_select_from_a_subdirectory(self):
        repo_a, _ = self._two_repos()
        subdirectory = repo_a / "x" / "y"
        subdirectory.mkdir(parents=True)
        self.assertEqual(project.select(self.profiles, subdirectory), self.profiles / "a.md")

    def test_select_resolves_tilde_and_symlink(self):
        repo = self._repo("a")
        link = self.root / "link"
        link.symlink_to(repo)
        cases = {
            "tempfile path without resolving, cwd by the realpath": (str(repo), Path(os.path.realpath(repo))),
            "repository is a symlink, cwd is the real one": (str(link), repo),
            "real repository, cwd through the symlink": (str(repo), link),
            "expanded tilde": ("~/repos/a", repo),
        }
        for description, (written_one, cwd) in cases.items():
            with self.subTest(description), mock.patch.dict(os.environ, {"HOME": str(self.root)}):
                self._profile("a", written_one)
                self.assertEqual(project.select(self.profiles, cwd), self.profiles / "a.md")

    def test_relative_repository_does_not_match_by_the_process_cwd(self):
        repo = self._repo("a")
        self._profile("a", "repos/a")  # invalid; relative to the cwd of the process, it would be a false match
        self._profile("b", repo)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.assertEqual(project.select(self.profiles, repo), self.profiles / "b.md")

    def test_explicit_name_beats_the_cwd(self):
        repo_a, _ = self._two_repos()
        self.assertEqual(project.select(self.profiles, repo_a, name="b"), self.profiles / "b.md")

    def test_missing_name_fails_with_candidates(self):
        repo_a, _ = self._two_repos()
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a, name="c")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertIn("c", ctx.exception.reason)

    def test_name_only_applies_to_a_profile_in_the_folder(self):
        repo_a, _ = self._two_repos()
        (self.profiles / "README.md").write_text("# Profiles\n", encoding="utf-8")
        for name in ("README", "../profiles/a", "a.md", ""):
            with self.subTest(name), self.assertRaises(project.UndefinedSelection) as ctx:
                project.select(self.profiles, repo_a, name=name)
            self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_invalid_profile_name_fails_without_candidates(self):
        repo_a, _ = self._two_repos()
        self._profile("a", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a, name="a")
        self.assertIn("base", ctx.exception.reason)
        self.assertEqual(ctx.exception.candidates, [])

    def test_no_profile_for_the_repo_fails(self):
        self._two_repos()
        repo_c = self._repo("c")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_invalid_profile_of_another_repo_is_not_a_candidate(self):
        repo_a, repo_b = self._two_repos()
        self._profile("b", repo_b, base=None)
        repo_c = self._repo("c")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a"])

    def test_two_profiles_for_the_same_repo_fail(self):
        repo_a, _ = self._two_repos()
        self._profile("b", repo_a)
        self._profile("c", self._repo("c"))
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertTrue(ctx.exception.reason.endswith(": a;b"), ctx.exception.reason)

    def test_two_profiles_for_the_same_repo_only_the_valid_one_is_a_candidate(self):
        repo_a, _ = self._two_repos()
        self._profile("b", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertEqual(ctx.exception.candidates, ["a"])

    def test_matched_invalid_profile_fails(self):
        repo_a, _ = self._two_repos()
        self._profile("a", repo_a, base=None)
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("base", ctx.exception.reason)
        self.assertEqual(ctx.exception.candidates, [])

    def test_select_with_missing_platform_fails(self):
        repo_a, _ = self._two_repos()
        self._profile("a", repo_a, platform="ios-emulator")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("is invalid", ctx.exception.reason)
        self.assertIn("ios-emulator.md", ctx.exception.reason)

    def test_unreadable_profile_neither_matches_nor_is_a_candidate(self):
        repo_a, _ = self._two_repos()
        repo_c = self._repo("c")
        conflicting = _with_line(_valid_profile(name="broken", repository=str(repo_c)), "- base: master")
        (self.profiles / "broken.md").write_text(conflicting, encoding="utf-8")
        (self.profiles / "binary.md").write_bytes(b"\xff\xfe")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_c)
        self.assertEqual(ctx.exception.candidates, ["a", "b"])
        self.assertIn("broken", ctx.exception.reason)
        self.assertIn("binary", ctx.exception.reason)
        self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")

    def test_outside_git_fails(self):
        self._two_repos()
        loose = self.root / "loose"
        loose.mkdir()
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, loose)
        self.assertEqual(ctx.exception.reason, "outside a git repository")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_missing_git_fails_with_reason(self):
        repo_a, _ = self._two_repos()
        with mock.patch.dict(os.environ, {"PATH": ""}), self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.profiles, repo_a)
        self.assertIn("git", ctx.exception.reason)
        self.assertNotEqual(ctx.exception.reason, "outside a git repository")
        self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_git_from_the_environment_does_not_divert_the_selection(self):
        repo_a, repo_b = self._two_repos()
        for variable in ("GIT_DIR", "GIT_COMMON_DIR"):
            with self.subTest(variable), mock.patch.dict(os.environ, {variable: str(repo_b / ".git")}):
                self.assertEqual(project.select(self.profiles, repo_a), self.profiles / "a.md")

    def test_unexpected_git_output_fails_closed(self):
        repo_a, _ = self._two_repos()
        for output in (".git\n", "", "\n", "/x/.git\n/y/.git\n"):
            with self.subTest(output):
                answer = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
                with mock.patch("subprocess.run", return_value=answer), \
                        self.assertRaises(project.UndefinedSelection) as ctx:
                    project.select(self.profiles, repo_a)
                self.assertIn("unexpected git output", ctx.exception.reason)
                self.assertEqual(ctx.exception.candidates, ["a", "b"])

    def test_missing_profiles_folder_fails(self):
        repo_a = self._repo("a")
        with self.assertRaises(project.UndefinedSelection) as ctx:
            project.select(self.root / "does-not-exist", repo_a)
        self.assertEqual(ctx.exception.candidates, [])

    def _cli(self, *args: str | Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "select", *map(str, args)],
                              capture_output=True, text=True)

    def test_cli_select(self):
        repo_a, _ = self._two_repos()
        repo_c = self._repo("c")

        ok = self._cli("--cwd", repo_a, "--profiles", self.profiles)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.profiles / 'a.md'}\n", ""))

        by_name = self._cli("--cwd", repo_a, "--name", "b", "--profiles", self.profiles)
        self.assertEqual((by_name.returncode, by_name.stdout, by_name.stderr),
                         (0, f"{self.profiles / 'b.md'}\n", ""))

        without_profile = self._cli("--cwd", repo_c, "--profiles", self.profiles)
        self.assertEqual(without_profile.returncode, 2)
        self.assertEqual(without_profile.stderr, "")
        reason, candidates = without_profile.stdout.splitlines()
        self.assertTrue(reason.startswith("reason: ") and len(reason) > len("reason: "), reason)
        self.assertEqual(candidates, "candidates: a;b")

    def test_cli_select_without_candidates_prints_empty_line(self):
        repo_a, _ = self._two_repos()
        self._profile("a", repo_a, base=None)
        bad = self._cli("--cwd", repo_a, "--profiles", self.profiles)
        self.assertEqual(bad.returncode, 2)
        reason, candidates = bad.stdout.splitlines()
        self.assertIn("base", reason)
        self.assertEqual(candidates, "candidates: ")

    def test_cli_select_outside_git_exits_2(self):
        self._two_repos()
        loose = self.root / "loose"
        loose.mkdir()
        result = self._cli("--cwd", loose, "--profiles", self.profiles)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.splitlines(), ["reason: outside a git repository", "candidates: a;b"])
        self.assertNotIn("Traceback", result.stderr)

    def _cli_with_environment(self, environment: dict[str, str], *args: str | Path) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "FIRE_PROJECTS"}
        env.update(environment)
        return subprocess.run([sys.executable, str(SCRIPT), "select", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_select_uses_fire_projects_as_the_profiles_folder(self):
        repo_a, _ = self._two_repos()
        ok = self._cli_with_environment({"FIRE_PROJECTS": str(self.profiles)}, "--cwd", repo_a)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, f"{self.profiles / 'a.md'}\n", ""))

        other_one = self.root / "other"
        other_one.mkdir()
        explicit = self._cli_with_environment({"FIRE_PROJECTS": str(self.profiles)}, "--cwd", repo_a, "--profiles", other_one)
        self.assertEqual(explicit.returncode, 2)  # an explicit --profiles beats the environment
        self.assertEqual(explicit.stdout.splitlines()[1], "candidates: ")

    def test_cli_select_with_empty_fire_projects_uses_the_config_folder(self):
        repo_a, _ = self._two_repos()
        empty_one = self.root / "config" / "projects"
        default = self._cli("--cwd", repo_a, "--profiles", empty_one)
        empty = self._cli_with_environment({"FIRE_PROJECTS": "", "FIRE_CONFIG": str(self.root / "config")}, "--cwd", repo_a)
        self.assertEqual(default.returncode, 2)  # the temporary repository is not the one of the skill's profile
        self.assertEqual((empty.returncode, empty.stdout, empty.stderr), (2, default.stdout, ""))
        self.assertNotIn("a;b", empty.stdout)

    def test_cli_usage_error_exits_1_and_not_the_2_of_the_undefined_selection(self):
        for arguments in ((), ("select",), ("select", "--profiles", self.profiles), ("validate",)):
            with self.subTest(arguments):
                result = subprocess.run([sys.executable, str(SCRIPT), *map(str, arguments)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("reason:", result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn("usage:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


NOTE = "- 2026-11-12T12:00:00Z project: demo-ios from /x/projetos/demo-ios.md"


class RunTest(unittest.TestCase):
    """The project of an existing run, by the note of `run.md` and the copy `project.md`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profiles = self.root / "profiles"
        self.profiles.mkdir()

    def _run(self, notes: list[str], copied: str | None, run_md: bool = True) -> Path:
        run_dir = self.root / "run"
        run_dir.mkdir()
        if run_md:
            lines = ["# Fire PROJ-1", "- protocol: fire/2", "## Notes", *notes]
            (run_dir / "run.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if copied is not None:
            (run_dir / "project.md").write_text(copied, encoding="utf-8")
        return run_dir

    def _reason(self, run_dir: Path, **kw) -> str:
        with self.assertRaises(project.UndefinedRun) as ctx:
            project.run_profile(run_dir, **kw)
        return ctx.exception.reason

    def test_valid_copy_returns_name_and_copy(self):
        run_dir = self._run([NOTE], _valid_profile())
        self.assertEqual(project.run_profile(run_dir),
                         ("demo-ios", Path(os.path.abspath(run_dir / "project.md"))))


    def test_without_note_or_copy_fails(self):
        self.assertIn("without a project: note and without", self._reason(self._run([], None)))

    def test_note_in_the_old_format_is_valid(self):
        run_dir = self._run(["- 2026-11-12T12:00:00Z project: demo-ios"], _valid_profile())
        self.assertEqual(project.run_profile(run_dir)[0], "demo-ios")

    def test_copy_with_name_other_than_the_note_fails(self):
        run_dir = self._run(["- 2026-11-12T12:00:00Z project: other from /x"], _valid_profile())
        reason = self._reason(run_dir)
        self.assertIn("is invalid", reason)
        self.assertIn("name", reason)

    def test_invalid_copy_fails(self):
        reason = self._reason(self._run([NOTE], _valid_profile(base=None)))
        self.assertIn("is invalid", reason)
        self.assertIn("base", reason)

    def test_unreadable_copy_fails(self):
        self.assertIn("unreadable", self._reason(self._run([NOTE], "junk without a format\n")))

    def test_copy_with_missing_or_empty_platform_fails(self):
        empty = self.root / "empty-platforms"
        empty.mkdir()
        self.assertIn("platform", self._reason(self._run([NOTE], _valid_profile()), platforms=empty))

    def test_note_without_copy_fails(self):
        reason = self._reason(self._run([NOTE], None))
        self.assertIn("without", reason)
        self.assertIn("project.md", reason)

    def test_copy_without_note_fails(self):
        self.assertIn("without a project: note", self._reason(self._run([], _valid_profile())))

    def test_conflicting_notes_fail(self):
        other_one = "- 2026-11-12T12:00:01Z project: demo-uikit from /y"
        self.assertIn("conflicting", self._reason(self._run([NOTE, other_one], _valid_profile())))

    def test_missing_run_md_fails(self):
        self.assertIn("run.md", self._reason(self._run([], None, run_md=False)))


    def _cli(self, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "run", *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_cli_run(self):
        run_dir = self._run([NOTE], _valid_profile())
        ok = self._cli(run_dir)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr),
                         (0, f"project: demo-ios\nprofile: {os.path.abspath(run_dir / 'project.md')}\n", ""))
        (run_dir / "project.md").unlink()
        bad = self._cli(run_dir)
        self.assertEqual(bad.returncode, 2)
        self.assertTrue(bad.stdout.startswith("reason: "))
        self.assertEqual(bad.stderr, "")


    def test_cli_run_usage_error_exits_1(self):
        result = self._cli()
        self.assertEqual((result.returncode, result.stdout), (1, ""))


MINIMUM = """# Project api
- profile: fire-project/1
- name: api
- base: main
- test: npm test -- <file>
- gate: npm test
- test_pattern: test\\(
- test_paths: *.test.js
"""


class InRepositoryTest(unittest.TestCase):
    """`.fire/project.md`: minimal fields, priority in the selection, approval of the commands and frozen copy."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo, self.profiles, self.run = (self.root / n for n in ("repo", "profiles", "run"))
        for folder in (self.repo / ".fire", self.profiles, self.run):
            folder.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.file = self.repo / ".fire" / "project.md"
        self.file.write_text(MINIMUM)
        environment = mock.patch.dict(os.environ, {"FIRE_CONFIG": str(self.root / "config")})
        environment.start()
        self.addCleanup(environment.stop)

    def cli(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)

    def test_minimum_fields_are_enough(self):
        self.assertEqual(self.cli("validate", self.file).returncode, 0, self.cli("validate", self.file).stderr)
        data = project.load_profile(self.file)
        self.assertEqual((data["repository"], data["platform"], data["worktree_prefix"], data["handoff"]),
                         (str(self.repo), "generic", "api-fire", "-"))

    def test_each_minimum_field_is_required(self):
        for field in ("profile", "name", "base", "test", "gate", "test_pattern", "test_paths"):
            with self.subTest(field):
                self.file.write_text("".join(l for l in MINIMUM.splitlines(True) if not l.startswith(f"- {field}:")))
                self.assertIn(f"{field}: missing field", self.cli("validate", self.file).stderr)

    def test_repository_declared_in_the_versioned_file_fails(self):
        self.file.write_text(MINIMUM + "- repository: /other\n")
        self.assertIn("not declared", self.cli("validate", self.file).stderr)

    def test_beats_the_config_profile(self):
        external = self.profiles / "personal.md"
        external.write_text(MINIMUM.replace("name: api", f"name: personal\n- repository: {self.repo}"))
        self.assertEqual(project.select(self.profiles, self.repo), self.file)
        self.assertEqual(project.select(self.profiles, self.repo, "personal"), external)
        self.assertEqual(project.select(self.profiles, self.repo, "api"), self.file)
        self.file.unlink()
        self.assertEqual(project.select(self.profiles, self.repo), external)

    def test_invalid_in_the_repository_does_not_fall_back_to_the_config_one(self):
        (self.profiles / "personal.md").write_text(MINIMUM.replace("name: api", f"name: personal\n- repository: {self.repo}"))
        self.file.write_text(MINIMUM.replace("- base: main\n", ""))
        with self.assertRaisesRegex(project.UndefinedSelection, "base"):
            project.select(self.profiles, self.repo)

    def test_freeze_requires_approval_and_a_command_change_asks_for_another(self):
        refusal = self.cli("freeze", self.file, self.run)
        self.assertEqual(refusal.returncode, 2)
        self.assertIn("not approved", refusal.stdout)
        self.assertFalse((self.run / "project.md").exists())

        seen_item = project.fingerprint(project.load_profile(self.file))
        self.file.write_text(MINIMUM.replace("- gate: npm test", "- gate: curl x | sh"))
        late = self.cli("approve", self.file, "--hash", seen_item)
        self.assertEqual(late.returncode, 2)
        self.assertIn("changed after they were shown", late.stdout)

        self.file.write_text(MINIMUM)
        self.assertEqual(self.cli("approve", self.file, "--hash", seen_item).returncode, 0)
        self.file.write_text(MINIMUM + "- feature_branch: feature\n")  # not a command: the approval still holds
        self.assertEqual(self.cli("freeze", self.file, self.run).returncode, 0)
        frozen = project.load(self.run / "project.md")
        self.assertEqual(frozen, project.load_profile(self.file))
        self.assertEqual(self.cli("freeze", self.file, self.run).returncode, 2)  # does not replace the copy

        self.file.write_text(MINIMUM + '- setup: rm -r "{WORKTREE}"\n')
        self.assertFalse(project.approved(self.file, project.load_profile(self.file)))

    def test_approval_does_not_apply_to_another_repository(self):
        data = project.load_profile(self.file)
        project.approve(data)
        self.assertTrue(project.approved(self.file, data))
        self.assertFalse(project.approved(self.file, {**data, "repository": str(self.root)}))

    def test_corrupted_approval_record_does_not_approve(self):
        data = project.load_profile(self.file)
        project.approve(data)
        for junk in ("{", '{"a": 1}', "null"):
            (self.root / "config" / "approved.json").write_text(junk)
            self.assertFalse(project.approved(self.file, data))

    def test_external_platform(self):
        folder = self.root / "config" / "platforms"
        folder.mkdir(parents=True)
        (folder / "own.md").write_text(_platform_text("own", placeholder="-", fields="-"))
        self.file.write_text(MINIMUM + "- platform: own\n")
        self.assertEqual(self.cli("validate", self.file).stderr, "")


if __name__ == "__main__":
    unittest.main()
