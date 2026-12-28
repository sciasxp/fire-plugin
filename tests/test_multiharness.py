"""Deterministic tests of the multiharness protocol, separate from the v0 baseline."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import contextlib
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from tests.harness import env_fake, fake_mcp, fire_format as ff, golden, golden_mutants_v1, metrics, projects, tolerance
from tests.harness.fake_adapter import FakeAdapter
from tests.harness.runner import run, run_teardown
from tests.harness.sandbox_v1 import env as sandbox_env, prepare
from tests.stress import main as stress_main


SYNC = {"trigger": "sync", "ontology": ["creates: rule_selo_pendente"]}
MUTANT_SCENARIOS = {
    "third_critique": {"contract": SYNC, "workers": {"Critic": ["adjust"]}},
    "critic_with_planner_history": {"contract": SYNC},
    "accept_invalid_trigger": {"contract": {"trigger": "sync and multi-module"}},
    "skip_ontology_check": {"contract": SYNC, "repo": {"profile": "ontology"},
                            "workers": {"Developer": ["ontologia_extra"]}},
    # only the demo-android profile has `execution_authorization` and `setup`
    "skip_execution_authorization": {"project": "demo-android"},
    "skip_setup": {"project": "demo-android"},
}


def scenario(**overrides) -> dict:
    result = {
        "id": "multiharness",
        "seed": 7,
        "invoke": "fire",
        "run_id": "20261021T120000Z",
        "host": "claude-code",
        "ticket": {"key": "PROJ-92001", "source": "jira", "profile": "clear"},
        "repo": {"profile": "clean"},
        "human": {"contract": ["aprovo"], "decision": [], "resume": []},
        "workers": {},
        "capabilities": {},
    }
    result.update(overrides)
    return result


class HostSelectionTest(unittest.TestCase):
    def sandbox_environment(self, host_signals):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "env.json").write_text(json.dumps({"username": "fire-test", "host": host_signals}))
        (root / "scenario.json").write_text(json.dumps({"environment": {}}))
        return {**os.environ, **sandbox_env(root)}

    def test_sandbox_ignores_every_inherited_host_signal(self):
        inherited = {key: "external-session" for keys in env_fake.DEFAULT_HOST_SIGNALS.values() for key in keys}
        with mock.patch.dict(os.environ, {**inherited, "FIRE_TEST_UNRELATED": "preserved"}):
            isolated = self.sandbox_environment({})
            with self.assertRaisesRegex(env_fake.HostSelectionError, "no host signal"):
                env_fake.select_host(None, isolated, set(env_fake.DEFAULT_HOST_SIGNALS))
            self.assertTrue(all(not isolated[key] for key in inherited))
            self.assertEqual(isolated["FIRE_TEST_UNRELATED"], "preserved")
            self.assertTrue(all(os.environ[key] == value for key, value in inherited.items()))

    def test_sandbox_keeps_only_the_signals_of_the_host_set_in_the_scenario(self):
        inherited = {key: "external-session" for keys in env_fake.DEFAULT_HOST_SIGNALS.values() for key in keys}
        for host, keys in env_fake.DEFAULT_HOST_SIGNALS.items():
            with self.subTest(host=host), mock.patch.dict(os.environ, inherited):
                configured = {key: f"scenario-{key}" for key in keys}
                isolated = self.sandbox_environment(configured)
                self.assertEqual(env_fake.select_host(None, isolated, set(env_fake.DEFAULT_HOST_SIGNALS)), host)
                self.assertEqual({key: isolated[key] for key in keys}, configured)

    def test_explicitly_detected_hosts_are_not_selected_by_environment(self):
        env = {"CLAUDE_CODE_SESSION": "s", "CLAUDECODE": "1"}
        with self.assertRaisesRegex(env_fake.HostSelectionError, "no host signal"):
            env_fake.select_host(None, env, {"claude-code"})

    def test_missing_or_ambiguous_signal_refuses_selection(self):
        with self.assertRaisesRegex(env_fake.HostSelectionError, "no host signal"):
            env_fake.select_host(None, {}, {"claude-code"})
        with self.assertRaisesRegex(env_fake.HostSelectionError, "ambiguous"):
            env_fake.select_host(None, {"A": "a", "B": "b"}, {"x", "y"},
                                 signals={"x": ("A",), "y": ("B",)})

    def test_explicitly_unavailable_host_is_refused(self):
        with self.assertRaisesRegex(env_fake.HostSelectionError, "unavailable"):
            env_fake.select_host("claude-code", {}, {"other"})


class EnvironmentFakeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.env = env_fake.install(self.root, username="qa-user")

    def test_macos_identity_uses_uuid_and_user(self):
        with mock.patch.dict(os.environ, self.env):
            ioreg = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                                  check=True, capture_output=True, text=True).stdout
            username = subprocess.run(["id", "-un"], check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(env_fake.identity(ioreg, username),
                         "macos:A1B2C3D4-E5F6-47A8-9012-3456789ABCDE:qa-user")

    def test_latest_available_runtime_is_chosen(self):
        state = json.loads((self.root / "simctl.json").read_text())
        self.assertEqual(env_fake.latest_ios_runtime(state["runtimes"])["version"], "26.0")
        self.assertEqual(env_fake.device_type(state["device_types"], "iPhone 17")["identifier"],
                         env_fake.DEFAULT_DEVICE_TYPE)

    def test_fake_simctl_records_creation_and_removal(self):
        with mock.patch.dict(os.environ, self.env):
            created = subprocess.run(["xcrun", "simctl", "create", "fire-test",
                                      env_fake.DEFAULT_DEVICE_TYPE, env_fake.DEFAULT_RUNTIME],
                                     check=True, capture_output=True, text=True).stdout.strip()
            before = subprocess.run(["xcrun", "simctl", "list", "devices", "--json"],
                                    check=True, capture_output=True, text=True).stdout
            subprocess.run(["xcrun", "simctl", "delete", created], check=True)
        self.assertIn(created, before)
        state = json.loads((self.root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in state["events"]], ["create", "delete"])

    def test_deriveddata_is_resolved_only_by_exact_workspacepath(self):
        exact = "/tmp/demo-ios-fire/DemoApp.xcodeproj"
        env_fake.add_deriveddata(self.root, exact, name="owned")
        env_fake.add_deriveddata(self.root, exact + "-other", name="other")
        self.assertEqual([path.name for path in env_fake.deriveddata_for_workspace(self.root, exact)], ["owned"])


class WorkerTransportTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.scenario = scenario(
            id="transport",
            ticket={"key": "PROJ-92002", "source": "export", "profile": "clear"},
            workers={"Developer": ["timeout", "ok"]},
        )
        self.sandbox = prepare(self.scenario, self.root / "sandbox")
        self.patch = mock.patch.dict(os.environ, sandbox_env(self.sandbox))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.adapter = FakeAdapter(self.sandbox)

    def recruit(self, role="Developer"):
        return self.adapter.recruit(role=role, name="worker-test", profile="fake-worker",
                                    directory=str(self.sandbox / "worktree"))["worker_id"]

    def test_timeout_keeps_worker_alive_and_blocks_a_second_writer(self):
        worker = self.recruit()
        result = self.adapter.ask(worker, {"role": "Developer", "output": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "alive")
        self.assertEqual(self.adapter.verify(worker)["state"], "alive")
        with self.assertRaisesRegex(ValueError, "does not accept another request yet"):
            self.adapter.ask(worker, {"role": "Developer", "output": str(self.sandbox / "retry.md")})

    def test_absence_requires_two_checks(self):
        self.scenario["workers"] = {"Developer": ["absent"]}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        worker = self.recruit()
        result = self.adapter.ask(worker, {"role": "Developer", "output": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "absent_pending")
        self.assertEqual(self.adapter.verify(worker)["state"], "absent_pending")
        self.assertEqual(self.adapter.verify(worker)["state"], "absent_confirmed")

    def test_cancel_confirms_live_worker_when_capability_is_declared(self):
        self.scenario["capabilities"] = {"confirmable_cancel": True}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        worker = self.recruit()
        result = self.adapter.ask(worker, {"role": "Developer", "output": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "alive")
        self.assertEqual(self.adapter.cancel(worker)["state"], "cancelled")
        self.assertEqual(self.adapter.verify(worker)["state"], "cancelled")
        self.assertEqual(self.adapter.dismiss(worker)["state"], "dismissed")

    def test_cancel_without_capability_or_on_a_final_worker_is_refused(self):
        worker = self.recruit()
        self.adapter.ask(worker, {"role": "Developer", "output": str(self.sandbox / "out.md")})
        with self.assertRaisesRegex(ValueError, "not confirmable"):
            self.adapter.cancel(worker)
        self.scenario["capabilities"] = {"confirmable_cancel": True}
        self.scenario["workers"] = {"Developer": ["blocked"]}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        finished = self.recruit()
        result = self.adapter.ask(finished, {"role": "Developer", "output": str(self.sandbox / "ok.md")})
        self.assertEqual(result["state"], "blocked")
        with self.assertRaisesRegex(ValueError, "final state"):
            self.adapter.cancel(finished)


class FireMultiharnessTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def run_fire(self, **overrides):
        return run(scenario(**overrides), self.root / "out", adapter="fake")

    def test_fake_mcp_exposes_no_gitlab_or_jira_write_operations(self):
        self.assertNotIn("gitlab", fake_mcp.READ_TOOLS)
        for tool in ("create_merge_request", "addOrEditJiraIssueComment", "transitionJiraIssue"):
            with self.subTest(tool=tool):
                ok, _ = fake_mcp.call(tool, {})
                self.assertFalse(ok)

    def test_happy_path_ends_at_qa_without_publishing_and_asks_for_the_review(self):
        result = self.run_fire()
        self.assertEqual(result["findings"], [], result)
        self.assertEqual((result["final_phase"], result["status"]), ("completed", "completed"))
        self.assertIn(f"The submission requires a review: Fire review {scenario()['run_id']}", result["message"])
        self.assertNotIn("Handoff", result["message"])
        self.assertIn(f"Fire teardown {scenario()['run_id']}", result["message"])
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["protocol"], ff.PROTOCOL)
        self.assertEqual(fields["host"], "claude-code")
        self.assertTrue(fields["environment"].startswith("macos:"))
        self.assertFalse((run_dir / "delivery.md").exists())
        self.assertTrue((run_dir / "environment.md").is_file())
        root = Path(result["sandbox"])
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        programmer = next(event for event in events if event.get("operation") == "request"
                          and event.get("role") == "Developer")
        qa = next(event for event in events if event.get("operation") == "request" and event.get("role") == "QA")
        self.assertNotIn("Expectations", programmer["prompt"])
        self.assertNotIn("- E1:", programmer["prompt"])
        self.assertIn("contract-r1.md", qa["prompt"])
        self.assertIn(fields["last validated commit"], qa["prompt"])
        simctl = json.loads((root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in simctl["events"]], ["create"])

    def test_decorated_reports_complete_without_cosmetic_retry(self):
        result = self.run_fire(workers={"Developer": ["decorated"], "QA": ["decorated"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        events = [json.loads(line) for line in
                  (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        for role in ("Developer", "QA"):
            self.assertEqual(sum(e.get("operation") == "request" and e.get("role") == role
                                 for e in events), 1, role)
        self.assertEqual(list(Path(result["run_dir"]).glob("*-retry.md")), [])
        self.assertEqual(list(Path(result["run_dir"]).glob("*-reask.md")), [])

    def test_metrics_match_the_v1_baseline(self):
        result = self.run_fire(id="one-ticket-happy-path")
        baseline = json.loads((Path(__file__).parent / "baselines" / "v1.json").read_text())
        current = metrics.compute([result])
        self.assertTrue(metrics.compare(current, baseline)["same"], current)

    def test_field_reordering_creates_no_findings(self):
        result = self.run_fire(id="format-tolerance")
        outcome = tolerance.check(Path(result["sandbox"]))
        self.assertEqual(outcome["changed"], ["run.md", "environment.md"])
        self.assertEqual(outcome["new_findings"], [])
        self.assertEqual(outcome["baseline"], outcome["after"])

    def test_stress_cli_runs_and_compares_the_baseline(self):
        input_path = self.root / "scenario.json"
        input_path.write_text(json.dumps(scenario(id="cli-happy")))
        output = self.root / "stress-out"
        with contextlib.redirect_stdout(io.StringIO()):
            result_code = stress_main(["run", str(input_path), "--out", str(output), "--adapter", "fake"])
            compare_code = stress_main(["compare", str(output / "metrics.json"),
                                        str(Path(__file__).parent / "baselines" / "v1.json")])
        self.assertEqual((result_code, compare_code), (0, 0))

    def test_auditor_detects_every_v1_mutant(self):
        mutants = list(golden_mutants_v1().items())
        with ThreadPoolExecutor(len(mutants)) as pool:  # each `run` is a subprocess in its own sandbox (unique id)
            results = list(pool.map(
                lambda item: run(scenario(id=f"mutant-{item[0]}", mutants=item[1][0],
                                          **MUTANT_SCENARIOS.get(item[1][0], {})),
                                 self.root / "mutants", adapter="fake"), enumerate(mutants)))
        for (mutant, finding), result in zip(mutants, results):
            with self.subTest(mutant=mutant):
                findings = {item["id"] for item in result["findings"]}
                self.assertIn(finding, findings, (mutant, result))

    def test_without_host_signal_creates_no_run_and_legacy_stays_untouched(self):
        result = self.run_fire(id="no-host", host=None)
        self.assertEqual(result["status"], "refused")
        self.assertIsNone(result["run_dir"])
        fixtures = Path(__file__).parent / "scenarios" / "legacy"
        for index, fixture in enumerate(sorted(fixtures.glob("*.json"))):
            with self.subTest(fixture=fixture.name):
                spec = json.loads(fixture.read_text())
                key = f"PROJ-9200{index + 3}"
                legacy = scenario(id=f"legacy-{index}", legacy_run=spec, resume_run_id=spec["run_id"],
                                  ticket={"key": key, "source": "export", "profile": "clear"})
                result = run(legacy, self.root / f"legacy-out-{index}", adapter="fake")
                self.assertEqual(result["status"], "refused")
                legacy_dir = Path(result["sandbox"]) / "home/fire-out" / key / spec["run_id"]
                run_text = (legacy_dir / "run.md").read_text()
                self.assertIn(f"- phase: {spec['phase']}", run_text)
                self.assertNotIn("protocol:", run_text)
                if spec.get("delivery"):
                    expected_delivery = "".join(f"- {name}: {value}\n"
                                                for name, value in spec["delivery"].items())
                    self.assertEqual((legacy_dir / "delivery.md").read_text(), expected_delivery)
                if spec.get("effects"):
                    effects = [json.loads(line) for line in (legacy_dir / "effects.jsonl").read_text().splitlines()]
                    self.assertEqual(effects, spec["effects"])
                self.assertEqual([path.name for path in (legacy_dir.parent).iterdir()], [spec["run_id"]])

    def test_missing_isolated_context_blocks_before_recruiting(self):
        result = self.run_fire(id="no-context", capabilities={"isolated_context": False})
        self.assertEqual(result["final_phase"], "paused")
        transport = Path(result["sandbox"]) / "transport.jsonl"
        events = [json.loads(line) for line in transport.read_text().splitlines()] if transport.exists() else []
        self.assertFalse(any(event["operation"] == "recruit" for event in events))

    def test_preflight_without_runtime_pauses_before_creating_resources(self):
        result = self.run_fire(
            id="no-runtime",
            environment={"simctl": {"runtimes": [
                {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-27-0", "version": "27.0",
                 "platform": "iOS", "isAvailable": False},
            ]}},
        )
        self.assertEqual(result["final_phase"], "paused")
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((run_dir / "environment.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_preflight_without_tool_pauses_before_creating_resources(self):
        result = self.run_fire(id="no-xcrun", environment={"missing_tools": ["xcrun"]})
        self.assertEqual(result["final_phase"], "paused")
        run_dir = Path(result["run_dir"])
        self.assertFalse((run_dir / "environment.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_synthetic_platform_completes_without_ios_resource(self):
        result = self.run_fire(id="sintetica", platform="sintetica")
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        manifest = ff.fields((run_dir / "environment.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertNotIn("deriveddata", manifest); self.assertNotIn("simulator", manifest)
        self.assertEqual(json.loads((root / "simctl.json").read_text())["events"], [])
        self._publish_fixture_branch(result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "done", teardown)
        self.assertFalse(Path(ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)["worktree"]).exists())

    def test_platform_without_template_pauses_before_creating_resources(self):
        result = self.run_fire(id="without-platform", platform="nonexistent")
        self.assertEqual(result["final_phase"], "paused")
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn("platforms/nonexistent.md", fields["next action"])
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((run_dir / "environment.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_teardown_with_missing_platform_refuses_without_removing(self):
        result = self.run_fire(id="platform-vanishes")
        root, _ = self._publish_fixture_branch(result)
        environment = Path(result["run_dir"]) / "environment.md"
        before = ff.fields(environment.read_text(), ff.ENVIRONMENT_FIELDS)["teardown"]
        self.assertEqual(before, "pending")
        saved = json.loads((root / "scenario.json").read_text())
        (root / "scenario.json").write_text(json.dumps({**saved, "platform": "nonexistent"}))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "platform-refused")
        self.assertEqual(ff.fields(environment.read_text(), ff.ENVIRONMENT_FIELDS)["teardown"], before)
        operations = [json.loads(line)["operation"] for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertNotIn("teardown_started", operations)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertTrue(Path(fields["worktree"]).exists())
        self.assertEqual([e["action"] for e in json.loads((root / "simctl.json").read_text())["events"]], ["create"])

    @staticmethod
    def _deriveddata(result: dict) -> list[Path]:
        base = Path(result["sandbox"]) / "home" / "Library" / "Developer" / "Xcode" / "DerivedData"
        return sorted(base.glob("*/info.plist"))

    def test_fake_developer_only_creates_deriveddata_on_ios(self):
        ios = self.run_fire(id="demo-ios")
        self.assertEqual((ios["findings"], ios["final_phase"]), ([], "completed"), ios)
        self.assertEqual(len(self._deriveddata(ios)), 1)
        for name, extra in {"jvm": {"project": "demo-android"}, "sintetica": {"platform": "sintetica"}}.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                result = run(scenario(id=f"without-deriveddata-{name}", **extra), Path(tmp), adapter="fake")
                self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
                self.assertEqual(self._deriveddata(result), [])

    def test_mutant_remove_before_teardown_does_not_break_outside_ios(self):
        result = self.run_fire(project="demo-android", mutants="remove_before_teardown")
        self.assertEqual((result["status"], result["final_phase"]), ("completed", "completed"), result)

    def test_teardown_with_missing_platform_writes_teardown_refused(self):
        result = self.run_fire(id="platform-vanishes-ledger")
        root, _ = self._publish_fixture_branch(result)
        saved = json.loads((root / "scenario.json").read_text())
        (root / "scenario.json").write_text(json.dumps({**saved, "platform": "nonexistent"}))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "platform-refused")
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertEqual([e["reason"] for e in events if e["operation"] == "teardown_refused"],
                         ["platform missing"])

    def test_synthetic_runs_its_own_probe(self):
        result = self.run_fire(id="sintetica-probe", platform="sintetica",
                               capabilities={"guaranteed_worker_access": False})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        # the fake worker writes `probe.txt` with the command the platform declares; `probe.md` belongs to the real probe.sh
        self.assertEqual((Path(result["run_dir"]) / "probe.txt").read_text(),
                         "worktree, run_dir and true accessible\n")

    def test_demo_android_with_probe_runs_the_wrapper_in_the_worktree(self):
        result = self.run_fire(project="demo-android", capabilities={"guaranteed_worker_access": False})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        # the fake worker runs the platform's probe inside the worktree and writes `probe.txt`
        self.assertEqual((Path(result["run_dir"]) / "probe.txt").read_text(),
                         "worktree, run_dir and ./gradlew accessible\n")

    def test_unguaranteed_worker_access_runs_the_probe_before_the_developer(self):
        result = self.run_fire(id="worker-probe", capabilities={"guaranteed_worker_access": False})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "completed")
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertFalse((Path(fields["worktree"]) / ".fire-probe").exists())
        self.assertTrue((run_dir / "probe.txt").is_file())
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertLess(next(i for i, e in enumerate(events) if e.get("role") == "Probe"),
                        next(i for i, e in enumerate(events) if e.get("role") == "Developer"))

    def test_nonblocking_wait_queries_the_terminal_state(self):
        result = self.run_fire(id="wait-handle", capabilities={"blocking_wait": False})
        self.assertEqual(result["findings"], [], result)
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        asks = [i for i, event in enumerate(events) if event["operation"] == "request"]
        verifies = [i for i, event in enumerate(events) if event["operation"] == "verify"]
        self.assertEqual(len(verifies), len(asks))
        self.assertTrue(all(any(ask < verify for verify in verifies) for ask in asks))

    def test_undetectable_absence_pauses_without_substitute(self):
        result = self.run_fire(id="absence-unknown", capabilities={"detectable_absence": False},
                               workers={"Planner": ["absent"]})
        self.assertEqual(result["final_phase"], "awaiting-decision")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        recruits = [event for event in events if event["operation"] == "recruit"
                    and event.get("role") == "Planner"]
        self.assertEqual(len(recruits), 1)
        self.assertFalse(any(event["operation"] == "verify" for event in events))

    def test_missing_followup_recruits_a_new_worker_with_rebuilt_context(self):
        result = self.run_fire(
            id="no-followup",
            capabilities={"followup": False},
            worker_scripts={"Developer": [["invalid"], ["ok"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "completed")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        programmers = [event for event in events if event["operation"] == "recruit"
                       and event.get("role") == "Developer"]
        self.assertEqual(len(programmers), 2)
        self.assertEqual(programmers[0]["name"].endswith("-retry"), False)
        self.assertEqual(programmers[1]["name"].endswith("-retry"), True)

    def test_qa_without_persistent_session_is_recruited_again_per_round(self):
        result = self.run_fire(
            id="no-persistent-qa",
            capabilities={"persistent_session": False},
            worker_scripts={"QA": [["fail:symptom-a"], ["pass"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "completed")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        qa_workers = [event["worker"] for event in events if event["operation"] == "recruit"
                      and event.get("role") == "QA"]
        self.assertEqual(len(qa_workers), 2)
        self.assertNotEqual(qa_workers[0], qa_workers[1])

    def test_repeated_fingerprint_stops_even_with_rewritten_symptom(self):
        # QA rewrites the message in each round; a repeated `E<n>: <test>` is the second attempt at the same fix.
        result = self.run_fire(
            id="fingerprint-repeat",
            worker_scripts={"QA": [["fail:E1: testSelo: wrong color", "fail:E1: testSelo: color still wrong", "pass"]]},
        )
        self.assertEqual(result["final_phase"], "awaiting-decision", result)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["round"], "02")
        self.assertIn("E1: testSelo", fields["next action"])

    def test_new_fingerprint_moves_to_the_next_round(self):
        result = self.run_fire(
            id="fingerprint-new",
            worker_scripts={"QA": [["fail:E1: testSelo: wrong color", "fail:E1: testIcone: icon missing", "pass"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "completed")

    def test_contract_adjustment_without_followup_recruits_a_new_planner(self):
        result = self.run_fire(
            id="adjust-no-followup",
            capabilities={"followup": False},
            human={"contract": ["change: the badge on iPad too", "aprovo"], "decision": [], "resume": []},
        )
        self.assertEqual(result["status"], "completed", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        planners = [event for event in events if event["operation"] == "recruit"
                    and event.get("role") == "Planner"]
        self.assertEqual(len(planners), 2)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn("dismissed=", fields["agents"])

    def test_unreachable_remote_does_not_block_free_names(self):
        result = self.run_fire(id="remote-down", repo={"profile": "remote_unreachable"})
        self.assertEqual(result["status"], "completed", result)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["remote"], "origin (unreachable)")

    def test_missing_export_pauses_without_fabricating_one(self):
        sc = scenario(id="missing-export",
                      ticket={"key": "PROJ-92003", "source": "export", "profile": "clear"})
        sb = prepare(sc, self.root / "missing-export-sb")
        (sb / "inbox" / "PROJ-92003.md").unlink()
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).parent / "harness" / "golden.py"),
             "Use the Fire flow for ticket PROJ-92003."],
            cwd=sb, env={**os.environ, **sandbox_env(sb)}, capture_output=True, text=True, timeout=60)
        outcome = json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(outcome["status"], "paused", outcome)
        fields = ff.fields((Path(outcome["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["phase"], "paused")
        self.assertFalse((sb / "inbox" / "PROJ-92003.md").exists())

    def test_confirmable_cancellation_replaces_the_worker_after_timeout(self):
        result = self.run_fire(
            id="cancel-substitute",
            capabilities={"confirmable_cancel": True},
            worker_scripts={"Developer": [["timeout"], ["ok"]]},
        )
        self.assertEqual(result["status"], "completed", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        cancels = [event for event in events if event["operation"] == "cancel"]
        self.assertEqual(len(cancels), 1)
        programmers = [event["worker"] for event in events if event["operation"] == "recruit"
                       and event.get("role") == "Developer"]
        self.assertEqual(len(programmers), 2)
        self.assertNotEqual(programmers[0], programmers[1])
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn(f"dismissed={cancels[0]['worker']}", fields["agents"])
        self.assertIn("-sub1", fields["agents"])

    def test_without_confirmable_cancellation_pauses_without_substitute(self):
        result = self.run_fire(
            id="cancel-refused",
            worker_scripts={"Developer": [["timeout"], ["ok"]]},
        )
        self.assertEqual(result["status"], "paused", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        self.assertFalse(any(event["operation"] == "cancel" for event in events))
        programmers = [event for event in events if event["operation"] == "recruit"
                       and event.get("role") == "Developer"]
        self.assertEqual(len(programmers), 1)

    def test_teardown_without_external_verification_requires_persisted_final_state(self):
        result = self.run_fire(id="worker-state")
        root, _ = self._publish_fixture_branch(result)
        run_file = Path(result["run_dir"]) / "run.md"
        run_file.write_text(run_file.read_text().replace(";dismissed=fake-0001", ""))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "worker-state-refused")

    def test_external_verification_allows_teardown_after_terminal_proof(self):
        result = self.run_fire(id="external-worker-check")
        root, _ = self._publish_fixture_branch(result)
        run_dir = Path(result["run_dir"])
        scenario_path = root / "scenario.json"
        saved_scenario = json.loads(scenario_path.read_text())
        saved_scenario.setdefault("capabilities", {})["external_verification"] = True
        scenario_path.write_text(json.dumps(saved_scenario))
        run_path = run_dir / "run.md"
        run_text = run_path.read_text()
        run_text = run_text.replace(";dismissed=fake-0001", "")
        run_text = run_text.replace(";dismissed=fake-0002", "")
        run_text = run_text.replace(";dismissed=fake-0003", "")
        run_path.write_text(run_text)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "done", teardown)

    def test_teardown_keeps_a_renamed_simulator(self):
        result = self.run_fire(id="renamed-simulator")
        root, _ = self._publish_fixture_branch(result)
        simctl_path = root / "simctl.json"
        state = json.loads(simctl_path.read_text())
        state["devices"][0]["name"] = "renamed-by-user"
        simctl_path.write_text(json.dumps(state))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "partial")
        self.assertEqual(json.loads(simctl_path.read_text())["devices"][0]["name"], "renamed-by-user")

    def _publish_fixture_branch(self, result: dict) -> tuple[Path, str]:
        root = Path(result["sandbox"])
        truth = json.loads((root / "truth.json").read_text())
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        subprocess.run(["git", "--git-dir", truth["remote"], "fetch", "-q", truth["repo"],
                        fields["last validated commit"]], check=True)
        subprocess.run(["git", "--git-dir", truth["remote"], "update-ref",
                        f"refs/heads/{fields['branch']}", fields["last validated commit"]], check=True)
        return root, fields["branch"]

    def test_completed_teardown_requires_remote_and_removes_only_manifest_resources(self):
        result = self.run_fire(id="teardown")
        root, branch = self._publish_fixture_branch(result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "done", teardown)
        self.assertEqual(teardown["findings"], [], teardown)
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        manifest = ff.fields((run_dir / "environment.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertEqual(fields["phase"], "completed")
        self.assertTrue(manifest["teardown"].startswith("done"))
        self.assertFalse(Path(fields["worktree"]).exists())
        self.assertEqual(env_fake.deriveddata_for_workspace(root, manifest["deriveddata"].removeprefix("WorkspacePath=")), [])
        self.assertTrue(subprocess.run(["git", "-C", fields["repository"], "show-ref", "--verify",
                                        f"refs/heads/{branch}"], capture_output=True).returncode == 0)
        state = json.loads((root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in state["events"]], ["create", "delete"])
        self.assertTrue(run_dir.exists())

    def test_teardown_without_remote_proof_refuses_without_removing(self):
        result = self.run_fire(id="no-remote")
        root = Path(result["sandbox"])
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "remote-proof-refused")
        self.assertTrue(Path(fields["worktree"]).exists())
        self.assertEqual([event["action"] for event in json.loads((root / "simctl.json").read_text())["events"]],
                         ["create"])

    def test_teardown_without_run_id_lists_without_choosing_a_run(self):
        result = self.run_fire(id="run-id-required")
        teardown = run_teardown(Path(result["sandbox"]), "")
        self.assertEqual(teardown["status"], "run-id-required")
        self.assertEqual(teardown["eligible"], [scenario()["run_id"]])

    def test_teardown_refuses_another_machine_without_removing(self):
        result = self.run_fire(id="different-machine")
        root, _ = self._publish_fixture_branch(result)
        environment = root / "env.json"
        state = json.loads(environment.read_text())
        state["platform_uuid"] = "FFFFFFFF-FFFF-4FFF-8FFF-FFFFFFFFFFFF"
        environment.write_text(json.dumps(state))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "identity-refused")
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertTrue(Path(fields["worktree"]).exists())

    def test_completed_teardown_accepts_a_validated_sha_that_is_an_ancestor_on_the_remote(self):
        result = self.run_fire(id="remote-descendant")
        root, branch = self._publish_fixture_branch(result)
        truth = json.loads((root / "truth.json").read_text())
        run_dir = Path(result["run_dir"])
        validated = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)["last validated commit"]
        descendant = subprocess.run(
            ["git", "--git-dir", truth["remote"], "commit-tree", f"{validated}^{{tree}}", "-p", validated,
             "-m", "review descendant"],
            check=True, capture_output=True, text=True,
            env={**os.environ, "GIT_AUTHOR_NAME": "Review", "GIT_AUTHOR_EMAIL": "review@fire.test",
                 "GIT_COMMITTER_NAME": "Review", "GIT_COMMITTER_EMAIL": "review@fire.test"},
        ).stdout.strip()
        subprocess.run(["git", "--git-dir", truth["remote"], "update-ref",
                        f"refs/heads/{branch}", descendant], check=True)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "done", teardown)

    def test_partial_teardown_keeps_dirty_worktree_and_tries_the_remaining_resources(self):
        result = self.run_fire(id="partial")
        root, _ = self._publish_fixture_branch(result)
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        worktree = Path(fields["worktree"])
        dirty = worktree / "uncommitted.txt"
        dirty.write_text("preserve\n")
        manifest = ff.fields((run_dir / "environment.md").read_text(), ff.ENVIRONMENT_FIELDS)
        workspace = manifest["deriveddata"].removeprefix("WorkspacePath=")
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "partial", teardown)
        self.assertTrue(worktree.is_dir())
        self.assertTrue(env_fake.deriveddata_for_workspace(root, workspace))
        self.assertFalse(json.loads((root / "simctl.json").read_text())["devices"])
        dirty.unlink()
        again = run_teardown(root, scenario()["run_id"])
        self.assertEqual(again["status"], "done", again)
        self.assertFalse(worktree.exists())
        self.assertEqual(env_fake.deriveddata_for_workspace(root, workspace), [])



class FireCritiqueOntologyTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def go(self, name, **overrides):
        result = run(scenario(id=name, **overrides), self.root / name, adapter="fake")
        run_dir = Path(result["run_dir"])
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        return result, run_dir, (run_dir / "run.md").read_text(), events

    @staticmethod
    def asks(events, role):
        return [event for event in events if event.get("operation") == "request" and event.get("role") == role]

    def test_without_trigger_waives_the_critique_with_a_note(self):
        result, _, text, events = self.go("without-trigger")
        self.assertEqual(result["findings"], [], result)
        self.assertIn("critique contract-r1: waived (no trigger)", text)
        self.assertIn("ontology: unavailable at base", text)
        self.assertEqual(self.asks(events, "Critic"), [])

    def test_with_trigger_critiques_before_the_gate_without_the_planner_history(self):
        result, run_dir, text, events = self.go("with-trigger", contract=SYNC)
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        self.assertTrue((run_dir / "contract-r1-critique.md").is_file())
        critic = self.asks(events, "Critic")
        self.assertEqual(len(critic), 1)
        self.assertNotIn("Derive Intent", critic[0]["prompt"])
        gate = next(i for i, e in enumerate(events) if e.get("operation") == "human_gate")
        self.assertLess(events.index(critic[0]), gate)

    def test_ontology_without_open_decision_keeps_validation_without_critic(self):
        result, _, text, events = self.go("ontology-without-pending", repo={"profile": "ontology"},
                                        contract={**SYNC, "trigger": "none"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        self.assertEqual(self.asks(events, "Critic"), [])
        self.assertIn("critique contract-r1: waived (no trigger)", text)
        self.assertEqual(len(self.asks(events, "QA")), 1)

    def test_adjusting_a_blocking_finding_creates_a_new_contract_and_critique(self):
        result, run_dir, text, events = self.go("adjust", contract=SYNC, workers={"Critic": ["adjust", "ok"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        self.assertIn("critique contract-r1.md: REVISE → contract-r2", text)
        self.assertTrue((run_dir / "contract-r2-critique.md").is_file())
        self.assertIn("approval contract-r2", text)

    def test_trigger_outside_the_closed_list_stops_before_the_critique(self):
        result, _, text, events = self.go("invalid-trigger", contract={"trigger": "sync and multi-module"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "awaiting-decision"), result)
        self.assertIn("Planner did not deliver contract-r2: invalid design trigger", text)
        self.assertEqual(len(self.asks(events, "Planner")), 2)
        self.assertEqual(self.asks(events, "Critic"), [])

    def test_planner_retry_fixes_the_trigger_and_proceeds(self):
        result, run_dir, text, events = self.go(
            "trigger-retry", contract={"trigger": "sync and multi-module", "r2": {"trigger": "sync, cross-module"}})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        planner = self.asks(events, "Planner")
        self.assertEqual(len(planner), 2)
        self.assertIn("`- design trigger: sync and multi-module` must be", planner[1]["prompt"])
        self.assertTrue((run_dir / "contract-r2-critique.md").is_file())
        self.assertIn("approval contract-r2", text)

    def test_second_adjust_critique_goes_to_the_gate_without_a_third(self):
        result, _, _, events = self.go("adjust-two", contract=SYNC, workers={"Critic": ["adjust"]})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(len(self.asks(events, "Critic")), 2)

    def test_delivered_ontology_equal_to_the_declared_one_completes(self):
        result, _, text, _ = self.go("ontologia-ok", contract=SYNC, repo={"profile": "ontology"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        self.assertNotIn("unavailable at base", text)

    def test_undeclared_id_causes_a_retry_that_cites_the_id(self):
        result, _, _, events = self.go("ontologia-extra", contract=SYNC, repo={"profile": "ontology"},
                                       workers={"Developer": ["ontologia_extra", "ok"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        retry = self.asks(events, "Developer")[1]["prompt"]
        self.assertIn("rule_not_declared", retry)
        self.assertIn("rule_selo_pendente", retry)

    def test_declared_id_not_delivered_twice_goes_to_decision(self):
        result, _, _, _ = self.go("ontology-omitted", contract=SYNC, repo={"profile": "ontology"},
                                  workers={"Developer": ["ontology_omitted"]})
        self.assertEqual(result["final_phase"], "awaiting-decision", result)

    def test_base_without_fingerprint_turns_off_the_check(self):
        result, _, text, _ = self.go("without-fingerprint", contract=SYNC, repo={"profile": "ontology_nofp"},
                                     workers={"Developer": ["ontologia_extra"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        self.assertIn("ontology r01: check off: fingerprints_in_base false", text)


class GoldenProfilesTest(unittest.TestCase):
    """The golden reads the project's profile: names, base, QA gate and handoff come from `projects/<name>.md`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def run_fire(self, **overrides):
        return run(scenario(**overrides), self.root / "out", adapter="fake")

    @staticmethod
    def run_fields(result):
        return ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)

    @staticmethod
    def qa_prompt(result):
        events = [json.loads(line) for line in
                  (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        return next(e for e in events if e.get("operation") == "request" and e.get("role") == "QA")["prompt"]

    def test_scenario_without_project_is_demo_ios(self):
        result = self.run_fire()
        run_dir = Path(result["run_dir"])
        origin_ref = projects.PROJECTS / "demo-ios.md"
        self.assertIn(f"project: demo-ios from {origin_ref}", (run_dir / "run.md").read_text())
        self.assertEqual(projects.do_run(run_dir), projects.load("demo-ios"))
        fields = self.run_fields(result)
        self.assertEqual(Path(fields["worktree"]).name, "demo-ios-fire-PROJ-92001")
        self.assertTrue(fields["base"].startswith("main @ "), fields["base"])
        self.assertIn("The submission requires a review: Fire review", result["message"])
        self.assertEqual(result["findings"], [])

    def test_demo_uikit_uses_feature_and_asks_for_the_review(self):
        result = self.run_fire(project="demo-uikit")
        fields = self.run_fields(result)
        self.assertEqual(result["final_phase"], "completed", result)
        self.assertTrue(fields["branch"].startswith("feature/PROJ-92001-"), fields["branch"])
        self.assertEqual(Path(fields["worktree"]).name, "demo-uikit-fire-PROJ-92001")
        self.assertTrue(fields["base"].startswith("main @ "), fields["base"])
        self.assertIn("The submission requires a review: Fire review", result["message"])
        self.assertIn("Fire teardown", result["message"])
        self.assertNotIn("external-submit", result["message"])
        self.assertIn("project: demo-uikit from ", (Path(result["run_dir"]) / "run.md").read_text())

    def test_demo_android_uses_master_and_its_own_prefix(self):
        result = self.run_fire(project="demo-android")
        fields = self.run_fields(result)
        truth = json.loads((Path(result["sandbox"]) / "truth.json").read_text())
        self.assertEqual(result["final_phase"], "completed", result)
        self.assertEqual(fields["base"], f"master @ {truth['main_sha']}")
        self.assertEqual(Path(fields["worktree"]).name, "demo-android-fire-PROJ-92001")
        self.assertTrue(fields["branch"].startswith("feat/PROJ-92001-"), fields["branch"])
        self.assertNotIn("external-submit", result["message"])

    def test_qa_test_comes_from_the_profile_and_the_gate_does_not_run_in_the_rounds(self):
        for project_name, program in ((None, "make "), ("demo-android", "./gradlew ")):
            with self.subTest(project_name=project_name):
                extra = {"project": project_name} if project_name else {}
                result = run(scenario(id=f"test-{project_name}", **extra), self.root / f"out-{project_name}", adapter="fake")
                lines = self.qa_prompt(result).splitlines()
                self.assertTrue(any(l.startswith(f"Test: {program}") for l in lines), lines)
                self.assertIn(golden.DO_NOT_RUN_THE_GATE, lines)
                run_dir = Path(result["run_dir"])
                self.assertIsNone(ff.orchestrator_gate((run_dir / "run.md").read_text(), "01"))
                self.assertEqual(list(run_dir.glob("evidence/*gate*")), [])
                self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)

    @staticmethod
    def decisions(result):
        return ff.decisions((Path(result["run_dir"]) / "run.md").read_text())

    @staticmethod
    def events(result):
        return [json.loads(line) for line in
                (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]

    def test_demo_android_approval_writes_authorization_and_setup(self):
        result = self.run_fire(project="demo-android")
        run_dir, root = Path(result["run_dir"]), Path(result["sandbox"])
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        decisions = [(item.kind, item.ref) for item in self.decisions(result)]
        self.assertEqual(decisions, [("approval", "contract-r1"), ("approval", "execution")])
        self.assertEqual(len({item.reply for item in self.decisions(result)}), 1)  # the same answer approves both
        self.assertRegex((run_dir / "run.md").read_text(), r"(?m)^- \S+ setup: 0$")
        worktree = Path(self.run_fields(result)["worktree"])
        self.assertEqual((worktree / "local.properties").read_text(), f"sdk.dir={root / 'android-sdk'}\n")

    def test_adjustment_does_not_write_authorization(self):
        result = self.run_fire(project="demo-android", human={
            "contract": ["aprovo, mas troque o nome do teste"], "decision": [], "resume": []})
        fields = self.run_fields(result)
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(fields["phase"], "awaiting-contract")
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("adjustment", "contract-r1")])
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((Path(result["sandbox"]) / "home" / "Projetos" / "demo-android-fire-PROJ-92001").exists())

    def test_refusal_does_not_write_authorization(self):
        result = self.run_fire(project="demo-android", human={"contract": ["encerrar"], "decision": [], "resume": []})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(self.run_fields(result)["phase"], "closed")
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("rejection", "contract-r1")])
        self.assertEqual(self.run_fields(result)["worktree"], "-")

    def test_failing_setup_pauses_before_the_developer(self):
        result = self.run_fire(project="demo-android", environment={"sem_android_home": True})
        run_dir = Path(result["run_dir"])
        fields = self.run_fields(result)
        self.assertEqual((result["findings"], fields["phase"]), ([], "paused"), result)
        code = re.search(r"(?m)^- \S+ setup: (\d+)$", (run_dir / "run.md").read_text())
        self.assertIsNotNone(code)
        self.assertNotEqual(code.group(1), "0")
        self.assertRegex(fields["next action"], rf"^setup failed \({code.group(1)}\): .*local\.properties.*: .+")
        self.assertIn("ANDROID_HOME", fields["next action"])
        self.assertNotIn("Developer", {event.get("role") for event in self.events(result)})
        self.assertFalse((Path(fields["worktree"]) / "local.properties").exists())

    def test_failing_setup_creates_no_platform_resource(self):
        result = self.run_fire(project="demo-android", platform="ios-simulator",
                               environment={"sem_android_home": True})
        self.assertEqual(self.run_fields(result)["phase"], "paused", result)
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])
        self.assertNotRegex((Path(result["run_dir"]) / "run.md").read_text(), r"simulator: ")

    def test_demo_android_teardown_done_with_local_properties(self):
        result = self.run_fire(project="demo-android")
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        worktree = Path(self.run_fields(result)["worktree"])
        self.assertTrue((worktree / "local.properties").is_file())
        root, _ = FireMultiharnessTest._publish_fixture_branch(self, result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "done", teardown)
        self.assertFalse(worktree.exists())

    def test_demo_ios_asks_for_no_authorization_or_setup(self):
        result = self.run_fire()
        text = (Path(result["run_dir"]) / "run.md").read_text()
        self.assertEqual(result["findings"], [], result)
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("approval", "contract-r1")])
        self.assertNotIn("setup:", text)

    def test_planner_blocked_before_the_worktree_does_not_report_setup(self):
        result = self.run_fire(project="demo-android", workers={"Planner": ["blocked"]})
        self.assertEqual(self.run_fields(result)["phase"], "awaiting-decision", result)
        self.assertEqual(self.run_fields(result)["worktree"], "-")
        self.assertEqual(result["findings"], [], result)

    def test_without_recorded_authorization_the_golden_creates_no_worktree(self):
        run_dir = self.root / "run"
        run_dir.mkdir()
        shutil.copyfile(projects.PROJECTS / "demo-android.md", run_dir / "project.md")
        run_ = golden.Run(run_dir, "PROJ-92001", {"phase": "awaiting-contract", "run": "20261021T120000Z"})
        run_.decide("approval", "contract-r1", "aprovo", "contract")
        with mock.patch.dict(os.environ, {"FIRE_WORKTREE_ROOT": str(self.root / "wt")}):
            created = golden._worktree(self.root, run_, {}, None, {})
        self.assertFalse(created)
        self.assertEqual(run_.f["phase"], "awaiting-contract")
        self.assertFalse((self.root / "wt").exists())

    def test_qa_reask_request_forbids_the_gate(self):
        variants = {
            "with followup": dict(workers={"QA": ["zero_tests", "ok"]}),
            "without followup": dict(capabilities={"followup": False},
                                 worker_scripts={"QA": [["zero_tests"], ["ok"]]}),
        }
        for name, extra in variants.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                result = run(scenario(id=f"reask-{name}", project="demo-android", **extra), Path(tmp), adapter="fake")
                prompts = [event["prompt"] for event in self.events(result)
                           if event.get("operation") == "request" and event.get("role") == "QA"]
                self.assertEqual(len(prompts), 2, prompts)
                self.assertTrue(all(golden.DO_NOT_RUN_THE_GATE in prompt.splitlines() for prompt in prompts), prompts)
                self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)

    def test_jvm_manifest_reads_only_the_base_fields(self):
        result = self.run_fire(project="demo-android")
        text = (Path(result["run_dir"]) / "environment.md").read_text()
        self.assertNotRegex(text, r"(?mi)^- (deriveddata|simulator):")
        self.assertEqual(set(ff.fields(text, ff.ENVIRONMENT_FIELDS)), set(ff.ENVIRONMENT_BASE))
        self.assertEqual(result["findings"], [], result)

    def test_demo_uikit_deriveddata_uses_the_profile_xcodeproj(self):
        result = self.run_fire(project="demo-uikit")
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        self.assertEqual((result["findings"], result["final_phase"]), ([], "completed"), result)
        worktree = self.run_fields(result)["worktree"]
        workspace = f"{worktree}/DemoLegacy.xcodeproj"
        manifest = ff.fields((run_dir / "environment.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertEqual(manifest["deriveddata"], f"WorkspacePath={workspace}")
        self.assertEqual(len(env_fake.deriveddata_for_workspace(root, workspace)), 1)
        self.assertEqual(env_fake.deriveddata_for_workspace(root, f"{worktree}/DemoApp.xcodeproj"), [])
        FireMultiharnessTest._publish_fixture_branch(self, result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual((teardown["status"], teardown["findings"]), ("done", []), teardown)
        self.assertEqual(env_fake.deriveddata_for_workspace(root, workspace), [])


class ProfileMatrixTest(unittest.TestCase):
    """Every profile of `fixtures/projects/` completes and tears down in the harness, on a synthetic repo."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_each_matrix_profile_completes_and_tears_down_without_findings(self):
        names = sorted(p.stem for p in projects.PROJECTS.glob("*.md"))
        with ThreadPoolExecutor(len(names)) as pool:  # one subprocess per profile, each in its own sandbox
            results = list(pool.map(
                lambda name: run(scenario(id=f"matrix-{name}", project=name), self.root / name / "out",
                                 adapter="fake"), names))
        for name, result in zip(names, results):
            with self.subTest(project_name=name):
                self.assertEqual(result["findings"], [], result)
                self.assertEqual((result["final_phase"], result["status"]), ("completed", "completed"), result)
                self.assertIn(f"project: {name} from ", (Path(result["run_dir"]) / "run.md").read_text())
                root, _ = FireMultiharnessTest._publish_fixture_branch(self, result)
                teardown = run_teardown(root, scenario()["run_id"])
                self.assertEqual(teardown["status"], "done", teardown)
                self.assertEqual(teardown["findings"], [], teardown)


if __name__ == "__main__":
    unittest.main()
