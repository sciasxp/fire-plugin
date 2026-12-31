"""Platforms the skill ships in `platforms/` and the validator of the format."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parents[1] / "skills/fire"
sys.path.insert(0, str(ROOT_DIR / "scripts"))
sys.path.insert(0, str(ROOT_DIR.parents[1]))
import project  # noqa: E402
from tests.harness import fire_format as ff  # noqa: E402
from tests.harness import platforms  # noqa: E402

PLATFORMS = project.PLATFORMS
IOS = PLATFORMS / "ios-simulator.md"


def _valid_platform(**overwritten: str | None) -> dict[str, str]:
    """Platform `nova` with the six fields and the four sections; `key=None` removes the key."""
    data = {
        "platform": "fire-platform/1",
        "id": "nova",
        "tools": "xcodebuild;xcrun",
        "probe": "xcrun simctl list devices",
        "placeholder": "{SIMULATOR}",
        "profile_fields": "xcodeproj",
        "## Preflight": "Confirm the tools.",
        "## Resources": "Reserve what the run uses.",
        "## Teardown": "Remove only what the run created.",
        "## Hosts": "- `claude-code`: host adjustment.",
    }
    data.update(overwritten)
    return {key: value for key, value in data.items() if value is not None}


class PlatformsTest(unittest.TestCase):
    def assertErrorCites(self, errors: list[str], excerpt: str):
        self.assertTrue(any(excerpt in error for error in errors), f"no error cites {excerpt!r}: {errors}")

    def test_versioned_platforms_are_valid(self):
        files = [p for p in PLATFORMS.glob("*.md") if p.name != "README.md"]
        self.assertIn("ios-simulator", [p.stem for p in files])
        for file in files:
            self.assertEqual(project.validate_platform(project.load(file), file.stem), [])

    def test_ios_simulator_has_the_extracted_text(self):
        data = project.load(IOS)
        self.assertEqual(data["tools"], "xcodebuild;xcrun")
        self.assertEqual(data["probe"], "xcrun simctl list devices")
        self.assertEqual(data["placeholder"], "{SIMULATOR}")
        self.assertEqual(data["profile_fields"], "xcodeproj")
        for excerpt in ("`iPhone 17`", "`FIRE_SIM_DEVICE`", "most recent compatible iOS runtime"):
            self.assertIn(excerpt, data["## Preflight"])
        for excerpt in ("WorkspacePath=<worktree>/<xcodeproj>",
                       'xcrun simctl create "fire-<RUN_ID>" <type> <runtime-id>',
                       "`{SIMULATOR}` is `fire-<RUN_ID>`", "- simulator: -"):
            self.assertIn(excerpt, data["## Resources"])
        for excerpt in ("~/Library/Developer/Xcode/DerivedData/", "xcrun simctl list devices --json",
                       "If the worktree stays, preserve DerivedData too."):
            self.assertIn(excerpt, data["## Teardown"])

    def test_visual_validation_is_a_known_optional_section(self):
        for content in (None, "Prove the screen through a test harness."):
            with self.subTest(content=content):
                data = _valid_platform(**{"## Visual validation": content})
                self.assertEqual(project.validate_platform(data, "nova"), [])
        errors = project.validate_platform(_valid_platform(**{"## Validation": "x"}), "nova")
        self.assertErrorCites(errors, "## Validation: unknown field or section")

    def test_new_tests_is_a_known_optional_section(self):
        for content in (None, "Include the gate's plan in Files."):
            with self.subTest(content=content):
                data = _valid_platform(**{"## New tests": content})
                self.assertEqual(project.validate_platform(data, "nova"), [])

    def test_real_use_is_a_known_optional_section(self):
        for content in (None, "Start the product as the user does."):
            with self.subTest(content=content):
                data = _valid_platform(**{"## Real use": content})
                self.assertEqual(project.validate_platform(data, "nova"), [])

    def test_generic_declares_real_use(self):
        data = project.load(PLATFORMS / "generic.md")
        for excerpt in ("`by real use: <entry point>`", "run through `test`", "ends every process it started",
                        "never reaches a production service", "<run_dir>/evidence/rNN-", "`BLOCKED`"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, data["## Real use"])
        self.assertEqual(project.validate_platform(data, "generic"), [])

    def test_ios_simulator_declares_new_tests(self):
        data = project.load(PLATFORMS / "ios-simulator.md")
        self.assertIn("DemoAppFastTests.xctestplan", data["## New tests"])
        self.assertEqual(project.validate_platform(data, "ios-simulator"), [])

    def test_ios_simulator_declares_visual_validation(self):
        data = project.load(PLATFORMS / "ios-simulator.md")
        self.assertIn("evidence harness", data["## Visual validation"].replace("Harness", "harness"))
        self.assertEqual(project.validate_platform(data, "ios-simulator"), [])

    def test_jvm_gradle_declares_visual_validation(self):
        visual = project.load(PLATFORMS / "jvm-gradle.md")["## Visual validation"]
        for excerpt in ("evidence harness", "@GraphicsMode(GraphicsMode.Mode.NATIVE)", "values-<language>",
                       "Never a fixed list", "setFontScale", "hasVisualOverflow", "getEllipsisCount",
                       "<run_dir>/evidence/rNN-", "git status --porcelain"):
            self.assertIn(excerpt, visual)

    def test_jvm_gradle_declares_new_tests(self):
        new_items = project.load(PLATFORMS / "jvm-gradle.md")["## New tests"]
        for excerpt in ("TEST-<FQN>.xml", 'skipped="0"', "evidence/"):
            self.assertIn(excerpt, new_items)

    def test_jvm_gradle_valid(self):
        file = PLATFORMS / "jvm-gradle.md"
        data = project.load(file)
        self.assertEqual(project.validate_platform(data, "jvm-gradle"), [])
        self.assertEqual(data["tools"], "java")
        self.assertEqual(data["probe"], "./gradlew -q help")
        self.assertEqual(data["placeholder"], "-")
        self.assertEqual(data["profile_fields"], "-")

    def test_jvm_gradle_preflight_requires_exit_zero_and_records_the_jvm(self):
        preflight = project.load(PLATFORMS / "jvm-gradle.md")["## Preflight"]
        self.assertIn(
            "Run `java -version` and confirm exit 0 (on macOS, `/usr/bin/java` exists even without a JDK) and "
            "record in `## Notes` the line `- <ISO> jvm: <first line of java -version>; JAVA_HOME=<value or "
            "empty>`.", preflight)
        self.assertIn("Compatibility with the wrapper's Gradle is verified after the setup (see Resources).", preflight)

    def test_jvm_gradle_resources_uses_the_gradle_cause_in_the_next_action(self):
        resources = project.load(PLATFORMS / "jvm-gradle.md")["## Resources"]
        self.assertIn("run `./gradlew -q help` in the worktree", resources)
        self.assertIn(
            "with the first line after `* What went wrong:` (or, without it, the last error line) in `next "
            "action`", resources)
        self.assertNotIn("with the last error line in `next action`", resources)

    def test_jvm_gradle_hosts_asks_to_confirm_the_wrapper_in_the_qualification(self):
        hosts = project.load(PLATFORMS / "jvm-gradle.md")["## Hosts"]
        self.assertIn(
            "- `claude-code`, `herdr`: the probe repeats the wrapper in the worker's environment. Confirm that the "
            "Developer runs `./gradlew` without a permission prompt and with a compatible JDK.", hosts)

    def test_jvm_gradle_probe_uses_the_wrapper(self):
        self.assertEqual(project.load(PLATFORMS / "jvm-gradle.md")["probe"], "./gradlew -q help")

    def test_jvm_gradle_reserves_an_emulator_without_creating(self):
        template = platforms.get_platform("jvm-gradle")
        self.assertEqual(template.resource_fields, ("emulator",))
        self.assertEqual(template.fields(Path("/x")), {"emulator": "-"})
        self.assertEqual(template.create("run", {}, {}), [])
        self.assertEqual(template.teardown(Path("/x"), "run", {}, True), [])
        self.assertEqual(template.audit_run(Path("/x"), Path("/x/run"), {}, {}), [])

    def test_jvm_gradle_emulator_per_run(self):
        data = project.load(PLATFORMS / "jvm-gradle.md")
        resources, teardown, visual = data["## Resources"], data["## Teardown"], data["## Visual validation"]
        self.assertIn("- `- emulator: -`, until creation.", resources)
        self.assertIn("only when some `- E<n>:` line of the approved contract says `on the emulator`", resources)
        self.assertIn("AVDMANAGER_OPTS=\"-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest\" "
                      "avdmanager create avd -n \"fire-<RUN_ID>\"", resources)
        self.assertIn("Write `- emulator: fire-<RUN_ID> <package>` to the manifest", resources)
        self.assertIn("avdmanager delete avd -n \"fire-<RUN_ID>\"", teardown)
        self.assertIn("A divergent name or a removal failure preserves the AVD", teardown)
        self.assertIn("`adb -s <serial> emu avd name` answers `fire-<RUN_ID>`", visual)
        self.assertIn("With `emulator: -` in the manifest, an `on the emulator` expectation is `BLOCKED` in QA.", visual)
        self.assertNotIn("does not reserve an emulator yet", visual)

    def test_jvm_gradle_never_stops_daemons(self):
        text = (PLATFORMS / "jvm-gradle.md").read_text()
        self.assertIn("Never run `./gradlew --stop`", text)
        self.assertIn("or delete `~/.gradle`", text)
        self.assertEqual(text.count("--stop"), 1)

    def test_jvm_gradle_preflight_names_the_missing_tool(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "java"}):
            with self.assertRaisesRegex(ValueError, "^java unavailable$"):
                platforms.get_platform("jvm-gradle").preflight()

    def test_valid_passes(self):
        self.assertEqual(project.validate_platform(_valid_platform(), "nova"), [])

    def test_wrong_schema_fails(self):
        errors = project.validate_platform(_valid_platform(platform="fire-platform/2"), "nova")
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("platform:"), errors)

    def test_id_other_than_the_file_fails(self):
        errors = project.validate_platform(_valid_platform(id="other"), "nova")
        self.assertErrorCites(errors, "id:")

    def test_malformed_id_fails(self):
        errors = project.validate_platform(_valid_platform(id="Nova"), "Nova")
        self.assertErrorCites(errors, "id:")

    def test_probe_with_metacharacter_fails(self):
        for probe in ("xcrun simctl list devices; rm -rf ~", "xcrun | cat", "xcrun $(id)"):
            with self.subTest(probe=probe):
                errors = project.validate_platform(_valid_platform(probe=probe), "nova")
                self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_probe_that_leaves_the_worktree_fails(self):
        for probe in ("./..", "./../gradlew -q help", "./x/../../gradlew"):
            with self.subTest(probe=probe):
                errors = project.validate_platform(_valid_platform(probe=probe), "nova")
                self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_probe_outside_the_tools_fails(self):
        errors = project.validate_platform(_valid_platform(probe="bash -c x"), "nova")
        self.assertTrue(any(e.startswith("probe:") for e in errors), errors)

    def test_empty_tools_fails(self):
        errors = project.validate_platform(_valid_platform(tools=""), "nova")
        self.assertTrue(any(e.startswith("tools:") for e in errors), errors)

    def test_badly_separated_tools_fail(self):
        for tools in ("xcodebuild; xcrun", "xcodebuild;;xcrun", "xcodebuild;", "XcodeBuild"):
            with self.subTest(tools=tools):
                errors = project.validate_platform(_valid_platform(tools=tools), "nova")
                self.assertTrue(any(e.startswith("tools:") for e in errors), errors)

    def test_missing_field_fails(self):
        for field in ("platform", "id", "tools", "probe"):
            with self.subTest(field=field):
                errors = project.validate_platform(_valid_platform(**{field: None}), "nova")
                self.assertIn(f"{field}: missing field", errors)

    def test_missing_new_field_fails(self):
        for field in ("placeholder", "profile_fields"):
            with self.subTest(field=field):
                self.assertIn(field, project.PLATFORM_FIELDS)
                errors = project.validate_platform(_valid_platform(**{field: None}), "nova")
                self.assertEqual(errors, [f"{field}: missing field"])

    def test_valid_placeholder_passes(self):
        for value in ("-", "{SIMULATOR}", "{ALVO_X}"):
            with self.subTest(placeholder=value):
                self.assertEqual(project.validate_platform(_valid_platform(placeholder=value), "nova"), [])

    def test_invalid_placeholder_fails(self):
        for value in ("SIMULADOR", "{WORKTREE}", "{simulator}", "{A} {B}", ""):
            with self.subTest(placeholder=value):
                errors = project.validate_platform(_valid_platform(placeholder=value), "nova")
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("placeholder:"), errors)

    def test_valid_profile_fields_pass(self):
        self.assertEqual(project.PLATFORM_PROFILE_FIELDS, ("xcodeproj",))
        for value in ("-", "xcodeproj"):
            with self.subTest(profile_fields=value):
                self.assertEqual(project.validate_platform(_valid_platform(profile_fields=value), "nova"), [])

    def test_unknown_profile_fields_fail(self):
        for value in ("test", "xcodeproj;test", "xcodeproj; xcodeproj", "-;xcodeproj", ""):
            with self.subTest(profile_fields=value):
                errors = project.validate_platform(_valid_platform(profile_fields=value), "nova")
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("profile_fields:"), errors)

    def test_missing_required_section_fails(self):
        for section in ("## Preflight", "## Resources", "## Teardown"):
            with self.subTest(section=section):
                errors = project.validate_platform(_valid_platform(**{section: None}), "nova")
                self.assertIn(f"{section}: missing or empty section", errors)

    def test_empty_required_section_fails(self):
        errors = project.validate_platform(_valid_platform(**{"## Teardown": ""}), "nova")
        self.assertIn("## Teardown: missing or empty section", errors)

    def test_hosts_is_optional(self):
        self.assertEqual(project.validate_platform(_valid_platform(**{"## Hosts": None}), "nova"), [])

    def test_unknown_key_fails(self):
        errors = project.validate_platform(_valid_platform(stack="3. x"), "nova")
        self.assertIn("stack: unknown field or section", errors)
        errors = project.validate_platform(_valid_platform(**{"## Other": "x"}), "nova")
        self.assertIn("## Other: unknown field or section", errors)

    def test_from_scenario_without_field_is_ios_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(platforms.from_scenario(root), "ios-simulator")
            (root / "scenario.json").write_text(json.dumps({"id": "legacy"}))
            self.assertEqual(platforms.from_scenario(root), "ios-simulator")
            (root / "scenario.json").write_text(json.dumps({"id": "nova", "platform": "sintetica"}))
            self.assertEqual(platforms.from_scenario(root), "sintetica")

    def test_get_unknown_platform_raises(self):
        with self.assertRaises(platforms.UnknownPlatform):
            platforms.get_platform("nonexistent")

    def test_resource_and_removal_fields_per_platform(self):
        self.assertEqual(platforms.get_platform("ios-simulator").resource_fields, ("deriveddata", "simulator"))
        for id_, fields in (("jvm-gradle", ("emulator",)), ("sintetica", ())):
            with self.subTest(platform=id_):
                template = platforms.get_platform(id_)
                self.assertEqual(template.resource_fields, fields)
                self.assertIsNone(template.remove_resource({"simulator": "udid fire-x runtime"}))

    def test_base_manifest_plus_resources_covers_ios(self):
        self.assertEqual(ff.ENVIRONMENT_BASE,
                         ("ticket", "run", "environment", "repository", "branch", "worktree", "teardown"))
        self.assertEqual(set(ff.ENVIRONMENT_BASE + platforms.get_platform("ios-simulator").resource_fields),
                         set(ff.ENVIRONMENT_FIELDS))

    def test_get_uses_the_profile_xcodeproj_only_when_it_exists(self):
        fields = lambda profile: platforms.get_platform("ios-simulator", profile).fields(Path("/wt"))["deriveddata"]
        self.assertEqual(fields(None), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({"xcodeproj": "-"}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({}), "WorkspacePath=/wt/DemoApp.xcodeproj")
        self.assertEqual(fields({"xcodeproj": "DemoLegacy.xcodeproj"}),
                         "WorkspacePath=/wt/DemoLegacy.xcodeproj")
        self.assertIsInstance(platforms.get_platform("jvm-gradle", {"xcodeproj": "X.xcodeproj"}), platforms.JvmGradle)

    def test_read_json_returns_the_fallback_without_file_or_with_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(ff.read_json(root / "missing.json", {"a": 1}), {"a": 1})
            self.assertIsNone(ff.read_json(root / "missing.json"))
            (root / "bad.json").write_text("{")
            self.assertEqual(ff.read_json(root / "bad.json", []), [])
            (root / "ok.json").write_text('{"b": 2}')
            self.assertEqual(ff.read_json(root / "ok.json", {}), {"b": 2})

    def test_probe_of_each_template_is_in_the_tools(self):
        for id_, template in platforms.RECORD.items():
            with self.subTest(platform=id_):
                self.assertTrue(template.probe[0] in template.tools or template.probe[0].startswith("./"))

    def test_synthetic_preflight_names_the_probe_tool(self):
        with mock.patch.dict(os.environ, {"FIRE_FAKE_MISSING_TOOLS": "true"}):
            with self.assertRaisesRegex(ValueError, "^true unavailable$"):
                platforms.get_platform("sintetica").preflight()

    def test_harness_template_matches_the_platform_file(self):
        for file in (p for p in PLATFORMS.glob("*.md") if p.name != "README.md"):
            data = project.load(file)
            template = platforms.get_platform(file.stem)  # every versioned platform has a model in the harness
            self.assertEqual(template.probe, tuple(data["probe"].split()))
            self.assertEqual(template.tools, tuple(data["tools"].split(";")))
            self.assertEqual(template.placeholder, None if data["placeholder"] == "-" else data["placeholder"])


if __name__ == "__main__":
    unittest.main()
