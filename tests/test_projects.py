"""Example profiles in `fixtures/projects/`, the same ones the harness uses."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from fnmatch import fnmatchcase
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1] / "skills/fire"
sys.path.insert(0, str(ROOT_DIR / "scripts"))
import project  # noqa: E402

PROJECTS = Path(__file__).resolve().parent / "fixtures/projects"

# Values of demo-ios from before the profile, copied on purpose: deriving them from the file would prove nothing.
DEMO_IOS = {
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
    "test": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'",
    "gate": "make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' DDD_BASE_REF={BASE_SHA}",
    "test_pattern": "func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "external-submit --branch {BRANCH} --run {RUN_DIR}",
    "ontology": "yes",
    "teardown": 'make -C "{WORKTREE}" sim-gate-delete',
}
DEMO_IOS_STACK = (
    "3. Swift and Foundation, respecting the project's deployment target (check before using a newer API).\n"
    "4. The platform: SwiftUI or UIKit modifier, Codable, database constraint, native system behavior."
)

DEMO_UIKIT = {
    "profile": "fire-project/1",
    "name": "demo-uikit",
    "repository": "~/Projetos/demo-uikit",
    "worktree_prefix": "demo-uikit-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feature",
    "base": "main",
    "forbidden_bases": "develop",
    "platform": "ios-simulator",
    "xcodeproj": "DemoLegacy.xcodeproj",
    "test": "make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'",
    "gate": "make verify-ddd test SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR},OS=26.5'",
    "test_pattern": "func test[A-Za-z0-9_]*",
    "test_paths": "*Tests*",
    "database_trigger": "realm",
    "handoff": "-",
    "teardown": "-",
    "execution_authorization": "contract",
}
DEMO_UIKIT_STACK = (
    "3. Swift and Foundation, respecting the project's deployment target (check before using a newer API).\n"
    "4. The platform: UIKit with Storyboard, Codable, database constraint, native system behavior."
)


DEMO_ANDROID = {
    "profile": "fire-project/1",
    "name": "demo-android",
    "repository": "~/Projetos/demo-android",
    "worktree_prefix": "demo-android-fire",
    "key": "PROJ-[0-9]+",
    "bug_branch": "fix",
    "feature_branch": "feat",
    "base": "master",
    "forbidden_bases": "develop",
    "platform": "jvm-gradle",
    "xcodeproj": "-",
    "test": "./gradlew <module>:testDebugUnitTest --tests <filter> --rerun -PtestMetaspace=1g -PtestForks=3",
    "gate": "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3",
    "test_pattern": "^[[:space:]]*@Test",
    "test_paths": "*/src/test/*",
    "database_trigger": "room",
    "handoff": "-",
    "teardown": "-",
    "setup": 'printf \'sdk.dir=%s\\n\' "${ANDROID_HOME:?}" > "{WORKTREE}/local.properties"',
    "execution_authorization": "contract",
}
DEMO_ANDROID_STACK = (
    "3. Kotlin 1.9 with jvmTarget 17, respecting minSdk 26 (check before using a newer API).\n"
    "4. The platform: Android with Compose and XML/dataBinding, Room (legacy ORMLite), JUnit4 tests with mockk, "
    "Truth and Robolectric; commits in the format `<type>(<scope>): <message in Portuguese, imperative, lowercase> "
    "(PROJ-N)` from `.claude/rules/commits.md`."
)


def _profiles() -> list[Path]:
    return sorted(p for p in PROJECTS.glob("*.md") if p.name != "README.md")


class ShippedProfilesTests(unittest.TestCase):
    def test_every_profile_validates(self):
        profiles = _profiles()
        self.assertTrue(profiles, "without an example profile")
        for path in profiles:
            with self.subTest(profile=path.stem):
                self.assertEqual(project.validate(project.load_profile(path), path.stem), [])

    def test_sensitive_paths_cover_login_database_and_ci_without_catching_test_or_screen(self):
        java = "app/src/main/java/com/example/demo"
        cases = {
            "demo-ios": (("ci_scripts/post_clone.sh", "DemoApp/Auth/LoginService.swift",
                          "DemoApp/Persistence/Migrations/V2.swift"),
                         ("DemoAppTests/Auth/LoginServiceTests.swift", "DemoApp/Views/LoginView.swift")),
            "demo-uikit": (("ci_scripts/post_clone.sh", "DemoLegacy/AppDelegate.swift",
                            "DemoLegacy/Session/Session.swift"),
                           ("DemoLegacyTests/Session/SessionTests.swift",)),
            "demo-android": ((".github/workflows/ci.yml", f"{java}/database/migrations/Migration_1.kt",
                              f"{java}/security/Keys.kt"),
                             ("app/src/test/java/com/example/demo/database/migrations/Migration_1Test.kt",
                              f"{java}/fragments/HomeFragment.kt")),
        }
        for name, (inside, outside) in cases.items():
            globs = project.load(PROJECTS / f"{name}.md")["sensitive_paths"].split(";")
            for path, expected in [(c, True) for c in inside] + [(c, False) for c in outside]:
                with self.subTest(project_name=name, path=path):
                    self.assertEqual(any(fnmatchcase(path, g) for g in globs), expected)

    def test_demo_ios_keeps_the_previous_values(self):
        data = project.load(PROJECTS / "demo-ios.md")
        stack = data.pop("stack")
        self.assertNotIn(data.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(data, DEMO_IOS)
        self.assertEqual(stack, DEMO_IOS_STACK)

    def test_demo_ios_simulator_goes_through_the_documented_makefile_destination(self):
        """The Makefile treats SIMULATOR_DEVICE as a device model: Fire's simulator goes in through SIM_DESTINATION."""
        data = project.load(PROJECTS / "demo-ios.md")
        for field, selector in (("test", "id"), ("gate", "name")):
            destination = f"SIM_DESTINATION='platform=iOS Simulator,{selector}={{SIMULATOR}}'"
            self.assertIn(destination, data[field])
            self.assertNotIn("SIMULATOR_DEVICE", data[field])

    def test_demo_ios_test_pattern_counts_xctest_and_swift_testing(self):
        """Stage 4 with the profile: `func test…` (XCTest) and `@Test` (Swift Testing), without a helper or comment."""
        data = project.load(PROJECTS / "demo-ios.md")
        files = {
            "DemoAppTests/ATests.swift": "final class ATests: XCTestCase {\n    func testSoma() {}\n"
                                                "    func help() {}\n}\n",
            "DemoAppTests/BTests.swift": "struct BTests {\n    @Test(\"título\") func soma() {}\n\n"
                                                "    @Test\n    func alone() {}\n\n"
                                                "    @Test(\n        \"parameterized\",\n        arguments: [1, 2]\n"
                                                "    )\n    func parameterized(_ x: Int) {}\n"
                                                "    @TestHelper func help() {}\n}\n",
            "DemoApp/Outside.swift": "@Test func outside() {}\n",
        }
        with tempfile.TemporaryDirectory() as root:
            listing = self._git_grep(root, files, data)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        findings = [line.strip() for line in listing.stdout.splitlines()]
        self.assertEqual(sorted(findings), sorted(["func testSoma", "@Test(", "@Test", "@Test("]), listing.stdout)

    @staticmethod
    def _git_grep(root, files, data):
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for path, text in files.items():
            (Path(root) / path).parent.mkdir(parents=True, exist_ok=True)
            (Path(root) / path).write_text(text)
        subprocess.run(["git", "-C", root, "init", "-q"], check=True, env=environment)
        subprocess.run(["git", "-C", root, "add", "."], check=True, env=environment)
        return subprocess.run(["git", "-C", root, "grep", "-h", "-o", "-E", data["test_pattern"], "--",
                               data["test_paths"]], capture_output=True, text=True, env=environment)

    def test_demo_uikit_follows_the_spec(self):
        data = project.load(PROJECTS / "demo-uikit.md")
        stack = data.pop("stack")
        self.assertNotIn(data.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(data, DEMO_UIKIT)
        self.assertEqual(stack, DEMO_UIKIT_STACK)

    def test_fire_simulator_goes_through_the_command_line(self):
        data = project.load(PROJECTS / "demo-uikit.md")
        for field in ("test", "gate"):
            self.assertIn(" SIM_DESTINATION='platform=iOS Simulator,", data[field])
            self.assertIn("{SIMULATOR}", data[field])
        self.assertIn(",OS=26.5'", data["gate"])

    def test_demo_android_valid(self):
        path = PROJECTS / "demo-android.md"
        self.assertEqual(project.validate(project.load(path), "demo-android"), [])

    def test_demo_android_fields(self):
        data = project.load(PROJECTS / "demo-android.md")
        self.assertEqual(data["base"], "master")
        self.assertEqual(data["forbidden_bases"], "develop")
        self.assertEqual(data["platform"], "jvm-gradle")
        self.assertEqual(data["handoff"], "-")
        self.assertEqual(data["execution_authorization"], "contract")
        self.assertEqual(data["gate"], "./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3")
        self.assertTrue(data["test"].endswith(" --rerun -PtestMetaspace=1g -PtestForks=3"), data["test"])
        self.assertIn("{WORKTREE}", data["setup"])
        stack = data.pop("stack")
        self.assertNotIn(data.pop("sensitive_paths"), ("", "-"))
        self.assertEqual(data, DEMO_ANDROID)
        self.assertEqual(stack, DEMO_ANDROID_STACK)

    def test_demo_android_selected_by_name(self):
        # with `name`, the cwd is not consulted: the test does not depend on ~/Projetos/demo-android existing
        with tempfile.TemporaryDirectory() as cwd:
            chosen = project.select(PROJECTS, cwd=Path(cwd), name="demo-android")
        self.assertEqual(chosen, PROJECTS / "demo-android.md")

    def test_demo_android_test_pattern_counts_one_per_test(self):
        """The stage 4 command with the profile: one item per `@Test`, Kotlin and Java, without a helper or comment."""
        data = project.load(PROJECTS / "demo-android.md")
        files = {
            "app/src/test/java/a/ATest.kt": "class ATest {\n    @Test\n    fun `adds two`() {}\n\n"
                                            "    @Test\n    @Config(qualifiers = \"land\")\n    fun rotated() {}\n\n"
                                            "    private fun help(x: Int) = x\n    // @Test\n    /* @Test */\n}\n",
            "app/src/test/java/a/BTest.java": "class BTest {\n    @Test(expected = E.class)\n"
                                              "    public void testFalha() {}\n}\n",
            "app/src/main/java/a/A.kt": "@Test\nfun outside() {}\n",
        }
        environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        with tempfile.TemporaryDirectory() as root:
            for path, text in files.items():
                (Path(root) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(root) / path).write_text(text)
            subprocess.run(["git", "-C", root, "init", "-q"], check=True, env=environment)
            subprocess.run(["git", "-C", root, "add", "."], check=True, env=environment)
            listing = subprocess.run(["git", "-C", root, "grep", "-h", "-o", "-E", data["test_pattern"], "--",
                                    data["test_paths"]], capture_output=True, text=True, env=environment)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual([line.strip() for line in listing.stdout.splitlines()], ["@Test"] * 3, listing.stdout)


if __name__ == "__main__":
    unittest.main()
