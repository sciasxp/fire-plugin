"""`herdr.py` against a fake `hc`: recruitment, trust dialog, request, wait and dismissal of a worker."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPT = TESTS.parent / "skills/fire/scripts/herdr.py"

# Fake `hc`: each subcommand takes the next answer of its queue (the last one repeats) and logs the call.
FAKE_HC = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    state_file = os.environ["FAKE_HC_STATE"]
    data = json.load(open(state_file))
    command = sys.argv[1]
    with open(state_file + ".log", "a") as log:
        log.write(json.dumps(sys.argv[1:]) + "\\n")
    queue = data.get(command) or [{"rc": 0, "out": "{}"}]
    answer = queue.pop(0) if len(queue) > 1 else queue[0]
    json.dump(data, open(state_file, "w"))
    sys.stdout.write(answer.get("out", ""))
    sys.exit(answer.get("rc", 0))
""")

TRUST = "Accessing workspace:\n {folder}\n Quick safety check\n {c1} No, exit\n {c2} Yes, I trust this folder\n"
EXTRA = "Adding a new directory:\n {folder}\n This session hasn't worked here before.\n ❯ Yes, add it\n   No\n"


def r(data, rc: int = 0) -> dict:
    return {"rc": rc, "out": data if isinstance(data, str) else json.dumps(data)}


class HerdrTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        (self.run_dir / "run.md").write_text("# Run\n\n## Notes\n", encoding="utf-8")
        self.cwd = self.tmp / "wt"
        self.cwd.mkdir()
        self.inputs = self.tmp / "inputs"
        self.inputs.mkdir()
        self.hc = self.tmp / "hc"
        self.hc.write_text(FAKE_HC)
        self.hc.chmod(0o755)
        self.state = self.tmp / "state.json"
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / "claude").write_text("#!/bin/sh\n")
        (bindir / "claude").chmod(0o755)
        inherited = {k: v for k, v in os.environ.items()
                     if k not in ("CLAUDE_CONFIG_DIR", "JAVA_HOME", "ANDROID_HOME", "DEVELOPER_DIR")}
        self.env = dict(inherited, FIRE_CONFIG=str(self.tmp / "config"), FIRE_HERDR_HC=str(self.hc), FAKE_HC_STATE=str(self.state),
                        HC_TERMINAL_ID="t1", FIRE_HERDR_INTERVAL="0.05",
                        PATH=f"{bindir}:{os.environ['PATH']}")

    def queues(self, **queues):
        self.state.write_text(json.dumps(queues))

    def calls(self) -> list[list[str]]:
        log = Path(str(self.state) + ".log")
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def herdr(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env=self.env, timeout=60)

    def get(self, state="live", status="idle", pid=4242, cwd=None, turn=0, parent="t1", reason=None, argv=None):
        return r({"address": "t9", "state": state, "status": {"state": status} if status else None, "turn": turn,
                  "parent": parent, "reason": reason, "foreground": {"pid": pid, "cwd": str(cwd or self.cwd)},
                  "argv": argv or ["/usr/bin/env", f"PATH={self.env['PATH']}", "claude"]})

    def register(self, pid=4242, add_dir=()):
        (self.run_dir / ".herdr").mkdir(exist_ok=True)
        (self.run_dir / ".herdr" / "t9.json").write_text(json.dumps(
            {"address": "t9", "name": "f1-dev-r01", "pid": pid, "cwd": str(self.cwd), "parent": "t1",
             "add_dir": list(add_dir)}))

    def request(self, directory=None, name="request.md") -> Path:
        path = self.run_dir / name
        path.write_text(f"role: Developer\nrun: X\nphase: build\nround: 01\ncontract: c\n"
                           f"directory: {directory or self.cwd}\noutput: {self.inputs}/round-01-build.md\n"
                           f"criteria: c\n\nTexto.\n", encoding="utf-8")
        return path

    # recruit

    def recruit(self, *extra: str):
        return self.herdr("recruit", str(self.run_dir), "--name", "f1-dev-r01", "--cwd", str(self.cwd),
                          "--model", "sonnet", "--effort", "high", *extra)

    def test_recruit_records_and_waits_for_the_boot(self):
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        done = self.recruit("--add-dir", str(self.inputs))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("ready: t9", done.stdout)
        run = self.calls()[0]
        # --json before `--`: after it everything goes to the argv of claude
        self.assertLess(run.index("--json"), run.index("--"))
        self.assertEqual(run[run.index("--") + 1:run.index("--") + 3], ["/usr/bin/env", f"PATH={self.env['PATH']}"])
        settings = json.loads(run[run.index("--settings") + 1])
        self.assertEqual(settings, {"enabledPlugins": {"context-mode@context-mode": False}, "autoCompactWindow": 400000})
        self.assertNotIn("--permission-mode", run)
        self.assertEqual(run[-2:], ["--add-dir", str(self.inputs)])
        record = json.loads((self.run_dir / ".herdr" / "t9.json").read_text())
        self.assertEqual((record["pid"], record["parent"], record["add_dir"]), (4242, "t1", [str(self.inputs)]))
        self.assertRegex((self.run_dir / "run.md").read_text(),
                         r"- \S+ recruitment t9: name=f1-dev-r01 pid=4242 cwd=\S+ parent=t1 settings=-\n")

    def session(self, text: str) -> Path:
        (self.run_dir / "project.md").write_text("# Project\n- profile: fire-project/1\n- name: demo\n")
        file = self.tmp / "config/sessions/demo.json"
        file.parent.mkdir(parents=True)
        file.write_text(text)
        return file

    def test_recruit_gives_the_worker_the_permissions_of_the_session_file(self):
        rules = {"allow": ["Bash(npm test *)"], "deny": ["Bash(git push)"]}
        file = self.session(json.dumps({"autoCompactWindow": 1, "permissions": rules, "enabledPlugins": {"x@y": True}}))
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        done = self.recruit()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        run = self.calls()[0]
        self.assertEqual(run[run.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(json.loads(run[run.index("--settings") + 1]), {
            "permissions": rules, "autoCompactWindow": 400000,
            "enabledPlugins": {"x@y": True, "context-mode@context-mode": False}})
        self.assertIn(f"settings={file}", (self.run_dir / "run.md").read_text())

    def test_recruit_leaves_out_the_folders_the_session_file_covers(self):
        self.session(json.dumps({"permissions": {"additionalDirectories": [str(self.inputs)]}}))
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        beside = f"{self.inputs}-other"
        self.assertEqual(self.recruit("--add-dir", f"{self.inputs}/a", "--add-dir", beside).returncode, 0)
        run = self.calls()[0]
        self.assertEqual([run[i + 1] for i, word in enumerate(run) if word == "--add-dir"], [beside])
        self.assertEqual(json.loads((self.run_dir / ".herdr" / "t9.json").read_text())["add_dir"], [beside])

    def test_recruit_keeps_the_developer_out_of_the_folder_of_the_runs(self):
        trees = str(self.tmp / "trees")
        for name, expected in (("f1-dev-r01", [trees]), ("f1-dev-r01-sub", [trees]), ("f1-qa-r01", [str(self.tmp / "run"), trees])):
            with self.subTest(name):
                if not (self.tmp / "config/sessions/demo.json").exists():
                    self.session(json.dumps({"permissions": {"additionalDirectories": [str(self.tmp / "run"), trees]}}))
                Path(str(self.state) + ".log").unlink(missing_ok=True)
                self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
                done = self.herdr("recruit", str(self.run_dir), "--name", name, "--cwd", str(self.cwd),
                                  "--model", "sonnet", "--effort", "high")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                run = self.calls()[0]
                settings = json.loads(run[run.index("--settings") + 1])
                self.assertEqual(settings["permissions"]["additionalDirectories"], expected)

    def test_recruit_lets_the_worker_read_the_repository(self):
        self.session(json.dumps({"permissions": {"allow": ["Bash(npm test *)"]}}))
        with (self.run_dir / "project.md").open("a") as file:
            file.write("- repository: /repos/demo\n")
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        self.assertEqual(self.recruit().returncode, 0)
        run = self.calls()[0]
        self.assertEqual(json.loads(run[run.index("--settings") + 1])["permissions"]["allow"],
                         ["Bash(npm test *)", "Read(//repos/demo/**)"])

    def test_recruit_does_not_start_a_worker_with_an_unreadable_session_file(self):
        for text in ("{", "[]"):
            with self.subTest(text):
                file = self.tmp / "config/sessions/demo.json"
                if file.exists():
                    file.write_text(text)
                else:
                    self.session(text)
                done = self.recruit()
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("next action: write the session settings again with /fire:setup", done.stdout)
        self.assertEqual(self.calls(), [])

    def test_recruit_passes_the_variables_of_the_orchestrator_that_are_set(self):
        self.env["JAVA_HOME"] = "/jdk 21"
        argv = ["/usr/bin/env", f"PATH={self.env['PATH']}", "JAVA_HOME=/jdk 21", "claude"]
        self.queues(run=[r({"address": "t9"})], get=[self.get(argv=argv)], wait=[r({"status": "idle"})])
        self.assertEqual(self.recruit().returncode, 0)
        run = self.calls()[0]
        self.assertEqual(run[run.index("--") + 1:run.index("--") + 4], argv[:3])
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        self.assertEqual(self.recruit().returncode, 2)  # the worker came up without JAVA_HOME

    def test_recruit_tries_again_once(self):
        self.queues(run=[r("spawn_failed", 1), r("spawn_failed", 1)])
        done = self.recruit()
        self.assertEqual(done.returncode, 2)
        self.assertIn("next action:", done.stdout)
        self.assertEqual(sum(c[0] == "run" for c in self.calls()), 2)
        self.queues(run=[r("spawn_failed", 1), r({"address": "t9"})], get=[self.get()], wait=[r({"status": "idle"})])
        self.assertEqual(self.recruit().returncode, 0)

    def test_recruit_pauses_with_a_diverging_worker(self):
        for get in (self.get(cwd=self.tmp), self.get(parent="t7"), self.get(pid=None),
                    self.get(argv=["/opt/claude"])):
            self.queues(run=[r({"address": "t9"})], get=[get], wait=[r({"status": "idle"})])
            done = self.recruit()
            self.assertEqual(done.returncode, 2, done.stdout)
            self.assertIn("next action: check the recruitment of t9 before the request", done.stdout)
            self.assertFalse((self.run_dir / ".herdr" / "t9.json").exists())
            self.assertFalse(any(c[0] == "wait" for c in self.calls()))

    def test_recruit_takes_the_dialog_of_an_allowed_folder_to_the_gate(self):
        for screen, folder, kind in ((TRUST.format(folder=self.cwd, c1="❯", c2=" "), self.cwd, "folder"),
                                  (EXTRA.format(folder=self.inputs), self.inputs, "extra directory")):
            self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "blocked"})], read=[r(screen)])
            done = self.recruit("--add-dir", str(self.inputs))
            self.assertEqual(done.returncode, 1, done.stdout)
            self.assertIn(f"folder: {folder}\nkind: {kind}\ngate: trust", done.stdout)
            self.assertFalse(any(c[0] == "keys" for c in self.calls()))

    def test_recruit_does_not_answer_the_dialog_of_another_folder(self):
        self.queues(run=[r({"address": "t9"})], get=[self.get()], wait=[r({"status": "blocked"})],
                   read=[r(EXTRA.format(folder=self.tmp / "another"))])
        done = self.recruit()
        self.assertEqual(done.returncode, 2)
        self.assertIn("next action: approve the extra directory dialog", done.stdout)
        self.assertFalse(any(c[0] == "keys" for c in self.calls()))

    # check and show

    def test_check_requires_the_minimum_version_and_a_live_server(self):
        for version, ls, code, text in (("hc 0.1.23", r({}), 0, "hc: 0.1.23"), ("hc 0.2.0", r({}), 0, "hc: 0.2.0"),
                                        ("hc 0.1.9", r({}), 2, "next action: update Herdr"),
                                        ("nothing", r({}), 2, "next action: install Herdr"),
                                        ("hc 0.1.23", r("no socket", 1), 2, "next action: open Herdr")):
            with self.subTest(version=version, code=code):
                self.queues(**{"--version": [r(version)], "ls": [ls]})
                done = self.herdr("check")
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                self.assertIn(text, done.stdout)

    def test_show_prints_state_and_screen(self):
        self.queues(get=[self.get(status="blocked", turn=2)], read=[r("Allow this command?\n   \n\n")])
        done = self.herdr("show", "t9")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("state: live:blocked\nturn: 2\nreason: -\n", done.stdout)
        self.assertTrue(done.stdout.endswith("--- screen ---\nAllow this command?\n"), done.stdout)
        self.queues(get=[r("not_found", 1)])
        self.assertEqual(self.herdr("show", "t9").returncode, 2)

    # trust

    def test_trust_only_confirms_with_the_cursor_on_yes(self):
        self.register()
        before = TRUST.format(folder=self.cwd, c1="❯", c2=" ")
        self.queues(read=[r(before), r(before)])
        done = self.herdr("trust", str(self.run_dir), "t9", "--folder", str(self.cwd))
        self.assertEqual(done.returncode, 2)
        self.assertIn("next action: check the dialog in t9", done.stdout)
        self.assertEqual([c[1:] for c in self.calls() if c[0] == "keys"], [["t9", "down"]])

    def test_trust_approves_and_waits_for_idle(self):
        self.register()
        self.queues(read=[r(TRUST.format(folder=self.cwd, c1="❯", c2=" ")),
                         r(TRUST.format(folder=self.cwd, c1=" ", c2="❯")), r("ready")],
                   wait=[r({"status": None}), r({"status": "idle"})])
        done = self.herdr("trust", str(self.run_dir), "t9", "--folder", str(self.cwd))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual([c[1:] for c in self.calls() if c[0] == "keys"], [["t9", "down"], ["t9", "enter"]])

    def test_trust_pauses_if_the_dialog_stays(self):
        self.register()
        after = TRUST.format(folder=self.cwd, c1=" ", c2="❯")
        self.queues(read=[r(TRUST.format(folder=self.cwd, c1="❯", c2=" ")), r(after)], wait=[r({"status": "blocked"})])
        done = self.herdr("trust", str(self.run_dir), "t9", "--folder", str(self.cwd))
        self.assertEqual(done.returncode, 2)
        self.assertIn("still on the screen", done.stdout)

    def test_trust_refuses_a_folder_not_on_the_screen(self):
        self.register()
        self.queues(read=[r(TRUST.format(folder=self.tmp / "another", c1="❯", c2=" "))])
        done = self.herdr("trust", str(self.run_dir), "t9", "--folder", str(self.cwd))
        self.assertEqual(done.returncode, 2)
        self.assertFalse(any(c[0] == "keys" for c in self.calls()))

    # send

    def send(self, request: Path | None = None):
        return self.herdr("send", str(self.run_dir), "t9", "--role", "Developer",
                          "--request", str(request or self.request()), "--timeout", "5")

    def test_send_confirms_the_start_by_status_or_next_turn(self):
        self.register()
        for receipt in ({"started": True, "wait": {"status": "working", "turn": 3}},
                       {"started": True, "wait": {"status": "done", "turn": 4}}):
            self.queues(get=[self.get(status="done", turn=3)], send=[r(receipt)])
            done = self.send()
            self.assertEqual(done.returncode, 0, done.stdout)
        send = [c for c in self.calls() if c[0] == "send"][0]
        self.assertEqual(send[2], f"role: Developer\nRead the file {self.run_dir / 'request.md'} and follow the "
                                  "request written in it.")
        self.assertNotIn("--force", send)
        self.assertNotIn("--if", send)

    def test_send_refuses_a_diverging_worker(self):
        self.register()
        for get, request in ((self.get(pid=1), None), (self.get(status="working"), None),
                            (self.get(), self.request(directory=self.tmp, name="another.md"))):
            self.queues(get=[get], send=[r({"started": True, "wait": {"status": "working"}})])
            done = self.send(request)
            self.assertEqual(done.returncode, 2, done.stdout)
            self.assertIn("do not send:", done.stdout)
        self.assertFalse(any(c[0] == "send" for c in self.calls()))

    def test_send_resends_once_only_when_still_starting(self):
        self.register()
        refusal = r({"kind": "unavailable", "message": "still starting"}, 1)
        self.queues(get=[self.get()], send=[refusal, r({"started": True, "wait": {"status": "working"}})],
                   wait=[r({"status": "idle"})])
        self.assertEqual(self.send().returncode, 0)
        self.assertEqual(sum(c[0] == "send" for c in self.calls()), 2)
        Path(str(self.state) + ".log").unlink()
        self.queues(get=[self.get()], send=[refusal], wait=[r({"status": "idle"})])
        done = self.send()
        self.assertEqual(done.returncode, 2)
        self.assertIn("next action: resume sending the request to t9", done.stdout)
        self.assertEqual(sum(c[0] == "send" for c in self.calls()), 2)

    def test_send_not_started_is_undetermined_without_a_resend(self):
        self.register()
        for receipt in ({"started": False, "wait": {"reason": "not_started"}},
                       {"started": True, "wait": {"status": "idle", "turn": 0}}):
            self.queues(get=[self.get()], send=[r(receipt)], read=[r("screen of the worker")])
            done = self.send()
            self.assertEqual(done.returncode, 4, done.stdout)
            self.assertIn("next action: check the delivery of the request to t9", done.stdout)
        self.assertEqual(sum(c[0] == "send" for c in self.calls()), 2)

    # wait_for

    def wait_for(self, output: Path, limit="5"):
        return self.herdr("wait", "t9", str(output), "--limit", limit)

    def test_wait_only_matches_the_marker_of_its_own_output(self):
        output = self.inputs / "round-01-build.md"
        another = self.inputs / "round-00-build.md"
        screen = (f"❯ role: Developer FIRE-DONE {output}\n⏺ FIRE-DONE {another}\n  Summary.\n"
                f"  FIRE-DONE {output}\n")
        self.queues(get=[self.get(status="done")], read=[r(screen)])
        done = self.wait_for(output)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(done.stdout.strip(), f"FIRE-DONE {output}")

    def test_wait_matches_the_marker_that_opens_the_answer_with_either_bullet(self):
        # measured: Claude Code draws `●` or `⏺`, and the border of a side panel may close the line
        output = self.inputs / "review-01.md"
        for bullet in "⏺●":
            for text, code in ((f"FIRE-DONE {output}", 0), (f"FIRE-BLOCKED {output} no simulator", 1)):
                with self.subTest(bullet=bullet, text=text):
                    self.queues(get=[self.get(status="done")], read=[r(f"{bullet} {text}      │\n\n  Verdict.\n")])
                    done = self.wait_for(output, "0.5")
                    self.assertEqual((done.returncode, done.stdout.strip().strip("⏺● ")), (code, text))

    def test_wait_blocked_returns_1_with_the_reason(self):
        output = self.inputs / "round-01-build.md"
        self.queues(get=[self.get(status="idle")], read=[r(f"⏺ FIRE-BLOCKED {output} no simulator\n")])
        done = self.wait_for(output)
        self.assertEqual(done.returncode, 1)
        self.assertIn("no simulator", done.stdout)

    def test_wait_working_only_reads_the_screen_with_the_output_written(self):
        output = self.inputs / "round-01-build.md"
        self.queues(get=[self.get(status="working")], wait=[r({"status": "working"})],
                   read=[r(f"⏺ FIRE-DONE {output}\n")])
        self.assertEqual(self.wait_for(output, "0.5").returncode, 2)
        self.assertFalse(any(c[0] == "read" for c in self.calls()))
        output.write_text("report")
        self.assertEqual(self.wait_for(output).returncode, 0)

    def test_wait_codes_of_timeout_error_and_state(self):
        output = self.inputs / "round-01-build.md"
        self.queues(get=[self.get(status="done")], read=[r("without a marker")])
        done = self.wait_for(output, "0.3")
        self.assertEqual((done.returncode, done.stdout.strip()), (2, "timeout live:done"))
        self.queues(get=[r("not_found", 1)])
        self.assertEqual(self.wait_for(output).returncode, 3)
        for get in (self.get(state="finished", status=None), self.get(status="blocked")):
            self.queues(get=[get])
            self.assertEqual(self.wait_for(output).returncode, 4)

    # dismiss

    def dead_pid(self) -> int:
        process = subprocess.Popen(["true"])
        process.wait()
        return process.pid

    def test_dismiss_proves_absence_removes_and_notes(self):
        pid = self.dead_pid()
        self.register(pid=pid)
        self.queues(get=[self.get(pid=pid), self.get(state="finished", status=None, pid=pid, reason="killed")],
                   kill=[r({"state": "finished"})], rm=[r({"removed": "t9"})])
        done = self.herdr("dismiss", str(self.run_dir), "t9")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual([c[0] for c in self.calls()], ["get", "kill", "get", "rm"])
        self.assertRegex((self.run_dir / "run.md").read_text(), re.escape(
            f"dismissal t9: hc get state=finished reason=killed; ps -p {pid} rc=1 stdout='' stderr=''; hc rm ok") + "\n")

    def test_dismiss_does_not_remove_without_proof(self):
        self.register(pid=os.getpid())
        self.queues(get=[self.get(state="finished", status=None, reason="exited")])
        done = self.herdr("dismiss", str(self.run_dir), "t9")
        self.assertEqual(done.returncode, 2)
        self.assertIn("next action: confirm the absence of t9", done.stdout)
        self.register(pid=self.dead_pid())
        self.queues(get=[self.get(state="finished", status=None, reason=None)])
        self.assertEqual(self.herdr("dismiss", str(self.run_dir), "t9").returncode, 2)
        self.assertFalse(any(c[0] in ("rm", "kill") for c in self.calls()))
        self.assertNotIn("dismissal t9", (self.run_dir / "run.md").read_text())

    def test_dismiss_refuses_a_terminal_the_run_did_not_create(self):
        self.queues(get=[self.get()])
        done = self.herdr("dismiss", str(self.run_dir), "t9")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(self.calls(), [])

    # usage

    def test_wrong_usage_exits_5(self):
        self.assertEqual(self.herdr("wait", "t9").returncode, 5)
        self.assertEqual(self.herdr("recruit", str(self.run_dir), "--name", "Bad Name", "--cwd", ".",
                                    "--model", "m", "--effort", "e").returncode, 5)


if __name__ == "__main__":
    unittest.main()
