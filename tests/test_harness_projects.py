"""Harness fixtures per project profile: loading of the real profile, platform derived from it, synthetic repo and sandbox."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import platforms, projects, sandbox_v1, synth  # noqa: E402


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def root_with_scenario(testcase: unittest.TestCase, scenario: dict | None) -> Path:
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    if scenario is not None:
        (root / "scenario.json").write_text(json.dumps(scenario))
    return root


def scenario(**overrides) -> dict:
    result = {"id": "projetos", "seed": 7, "invoke": "fire", "run_id": "20261021T120000Z", "host": "claude-code",
              "ticket": {"key": "PROJ-92001", "source": "github", "profile": "clear"},
              "repo": {"profile": "clean"}, "human": {"contract": ["aprovo"], "decision": [], "resume": []},
              "workers": {}, "capabilities": {}}
    result.update(overrides)
    return result


class ProjectsTest(unittest.TestCase):
    def test_scenario_without_project_means_demo_ios(self):
        self.assertEqual(projects.from_scenario(root_with_scenario(self, {"id": "x"})), "demo-ios")

    def test_scenario_without_file_means_demo_ios(self):
        self.assertEqual(projects.from_scenario(root_with_scenario(self, None)), "demo-ios")

    def test_scenario_with_project_returns_the_field(self):
        self.assertEqual(projects.from_scenario(root_with_scenario(self, {"project": "demo-uikit"})), "demo-uikit")

    def test_load_reads_the_real_profile(self):
        self.assertEqual(projects.load("demo-android")["base"], "master")
        self.assertEqual(projects.load("demo-uikit")["feature_branch"], "feature")

    def test_load_missing_profile_fails_loudly(self):
        with self.assertRaises(FileNotFoundError):
            projects.load("does-not-exist")

    def test_from_run_returns_the_frozen_copy_or_none(self):
        run_dir = root_with_scenario(self, None)
        self.assertIsNone(projects.do_run(run_dir))
        (run_dir / "project.md").write_text((projects.PROJECTS / "demo-android.md").read_text())
        self.assertEqual(projects.do_run(run_dir)["name"], "demo-android")


class ScenarioPlatformTest(unittest.TestCase):
    def test_platform_comes_from_the_profile_without_field_in_the_scenario(self):
        root = root_with_scenario(self, {"project": "demo-android"})
        self.assertEqual(platforms.from_scenario(root), "jvm-gradle")

    def test_platform_field_of_the_scenario_takes_precedence(self):
        root = root_with_scenario(self, {"project": "demo-android", "platform": "sintetica"})
        self.assertEqual(platforms.from_scenario(root), "sintetica")

    def test_scenario_without_project_or_platform_stays_ios_simulator(self):
        self.assertEqual(platforms.from_scenario(root_with_scenario(self, {})), "ios-simulator")
        self.assertEqual(platforms.from_scenario(root_with_scenario(self, None)), "ios-simulator")

    def test_expand_replaces_the_platform_placeholder(self):
        self.assertEqual(
            platforms.get_platform("ios-simulator").expand("make verify SIMULATOR_DEVICE={SIMULATOR}", "20261021T120000Z"),
            "make verify SIMULATOR_DEVICE=fire-20261021T120000Z")
        gate = "./gradlew assembleDebug app:testDebugUnitTest --rerun"
        self.assertEqual(platforms.get_platform("jvm-gradle").expand(gate, "x"), gate)

    def test_placeholder_only_exists_in_ios_simulator(self):
        self.assertEqual(platforms.get_platform("ios-simulator").placeholder, "{SIMULATOR}")
        self.assertIsNone(platforms.get_platform("jvm-gradle").placeholder)
        self.assertIsNone(platforms.get_platform("sintetica").placeholder)
        self.assertEqual(platforms.get_platform("sintetica").expand("true {SIMULATOR}", "x"), "true {SIMULATOR}")


class RepoByProfileTest(unittest.TestCase):
    def setUp(self):
        self.sb = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.sb)]))
        (self.sb / "ledger.jsonl").touch()

    def test_repo_demo_android_starts_on_master_with_gradlew_and_local_properties_ignored(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", project_profile=projects.load("demo-android"))
        repo = Path(info["repo"])
        self.assertEqual(info["base"], "master")
        self.assertEqual(info["project"], "demo-android")
        self.assertEqual(repo.name, "demo-android")
        self.assertEqual(Path(info["remote"]).name, "demo-android.git")
        self.assertEqual(git("-C", str(repo), "rev-parse", "origin/master"), info["main_sha"])
        self.assertEqual(info["expected_base"], info["main_sha"])
        self.assertEqual(subprocess.run(["./gradlew", "-q", "help"], cwd=repo, capture_output=True).returncode, 0)
        self.assertTrue(git("-C", str(repo), "ls-files", "-s", "gradlew").startswith("100755"))
        self.assertEqual(subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "local.properties"]).returncode, 0)
        example = repo / "app" / "src" / "test" / "java" / "fixture" / "ExemploTest.kt"
        self.assertIn("fun example()", example.read_text())
        self.assertEqual((repo / "settings.gradle").read_text(), "")
        self.assertEqual(git("--git-dir", info["remote"], "rev-parse", "refs/heads/develop"), info["develop_sha"])
        self.assertNotEqual(info["develop_sha"], info["main_sha"])

    def test_repo_demo_android_has_no_main_on_the_remote(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", project_profile=projects.load("demo-android"))
        heads = git("--git-dir", info["remote"], "for-each-ref", "--format=%(refname:short)", "refs/heads")
        self.assertEqual(sorted(heads.split()), ["develop", "master"])

    def test_repo_profile_works_on_the_project_base(self):
        info = synth.make_repo(self.sb, "foreign_both", "PROJ-1", "x", project_profile=projects.load("demo-android"))
        self.assertEqual(git("--git-dir", info["remote"], "rev-parse", "refs/heads/PROJ-1-x"), info["foreign_sha"])
        worktree = Path(info["foreign_worktree_path"])
        self.assertEqual(worktree.name, "demo-android-fire-PROJ-1")

    def test_collision_takes_the_branch_and_worktree_the_profile_would_propose(self):
        info = synth.make_repo(self.sb, "fire_collision", "PROJ-1", "x", project_profile=projects.load("demo-uikit"))
        self.assertEqual(info["foreign_branch"], "feature/PROJ-1-x")
        self.assertEqual(Path(info["foreign_worktree_path"]).name, "demo-uikit-fire-PROJ-1")

    def test_repo_demo_uikit_keeps_ios_content_with_the_project_name(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug", project_profile=projects.load("demo-uikit"))
        repo = Path(info["repo"])
        self.assertEqual((info["base"], info["project"], repo.name), ("main", "demo-uikit", "demo-uikit"))
        self.assertEqual(Path(info["remote"]).name, "demo-uikit.git")
        self.assertTrue((repo / "Sources" / "App.swift").exists())
        self.assertFalse((repo / "gradlew").exists())

    def test_repo_without_profile_stays_the_same(self):
        info = synth.make_repo(self.sb, "clean", "PROJ-1", "slug")
        repo = Path(info["repo"])
        self.assertEqual(Path(info["remote"]).name, "demo-ios.git")
        self.assertEqual(repo.name, "demo-ios")
        self.assertEqual((info["base"], info["project"]), ("main", "demo-ios"))
        self.assertEqual((repo / "Sources" / "App.swift").read_text(), "// app\n")
        self.assertEqual(sorted(p.name for p in repo.iterdir() if p.name != ".git"), ["README.md", "Sources"])
        self.assertEqual(git("-C", str(repo), "symbolic-ref", "--short", "HEAD"), "main")
        old_ones = {"repo", "remote", "develop_only_sha", "foreign_branch", "foreign_sha", "foreign_worktree_branch",
                   "foreign_worktree_path", "foreign_worktree_sha", "dirty_files", "dirty_status", "main_sha",
                   "develop_sha", "expected_base"}
        self.assertEqual(set(info), old_ones | {"base", "project"})


class SandboxByProjectTest(unittest.TestCase):
    def prepare(self, **overrides) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return sandbox_v1.prepare(scenario(**overrides), Path(tmp.name) / "sb")

    def test_scenario_with_project_builds_the_profile_repo(self):
        sb = self.prepare(project="demo-android")
        truth = json.loads((sb / "truth.json").read_text())
        self.assertEqual((truth["base"], truth["project"]), ("master", "demo-android"))
        self.assertTrue((sb / "home" / "Projetos" / "demo-android" / "gradlew").exists())
        self.assertEqual(json.loads((sb / "scenario.json").read_text())["project"], "demo-android")

    def test_scenario_without_project_builds_the_usual_demo_ios_repo(self):
        sb = self.prepare()
        truth = json.loads((sb / "truth.json").read_text())
        self.assertEqual((truth["base"], truth["project"]), ("main", "demo-ios"))
        self.assertTrue((sb / "home" / "Projetos" / "demo-ios" / "Sources" / "App.swift").exists())
        self.assertTrue((sb / "remote" / "demo-ios.git").is_dir())

    def test_missing_profile_fails_loudly(self):
        with self.assertRaises(FileNotFoundError):
            self.prepare(project="does-not-exist")

    def test_env_points_android_home_to_the_sandbox_directory(self):
        sb = self.prepare()
        environment = sandbox_v1.env(sb)
        self.assertEqual(environment["ANDROID_HOME"], str(sb / "android-sdk"))
        self.assertTrue((sb / "android-sdk").is_dir())

    def test_without_android_home_clears_the_variable_even_with_the_user_one(self):
        sb = self.prepare(project="demo-android", environment={"sem_android_home": True})
        self.assertEqual(sandbox_v1.env(sb)["ANDROID_HOME"], "")
        self.assertFalse((sb / "android-sdk").exists())
        merged = {**os.environ, "ANDROID_HOME": "/of/the/user", **sandbox_v1.env(sb)}
        outcome = subprocess.run(["sh", "-c", 'echo "${ANDROID_HOME:?}"'], env=merged, capture_output=True)
        self.assertNotEqual(outcome.returncode, 0)


if __name__ == "__main__":
    unittest.main()
