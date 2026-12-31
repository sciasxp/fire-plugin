"""Record of decisions and journal with real time and recovery by key (`scripts/record.py`)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills/fire/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(TESTS))
import final  # noqa: E402
import record  # noqa: E402
from harness import fire_format as ff  # noqa: E402

SCRIPT = SCRIPTS / "record.py"
RUN = (
    "# Fire PROJ-1\n- ticket: PROJ-1\n- run: 20261123T170633Z\n- phase: awaiting-contract\n"
    "- next action: gate contract\n\n## Notes\n- old note\n\n## Decisions\n"
    '- 2026-01-01T00:00:00Z approval execution: "sim"\n'
)
PILOT_GATE = ["--decision", "approval", "contract-r1", "Approve.", "--gate", "contract",
               "--journal", "contract", "gate", "Approve", "contract ready", "pilot-01.md"]
FINAL_ANSWER = ["--decision", "adjustment", "final", "Fix the title.",
                  "--journal", "final", "end", "Fix", "the human's answer", "-"]
FINAL_OPENING = ["--journal", "final", "stage-start", "-", "gate final", "-"]


class SimulatedCrash(OSError):
    pass


class RecordTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(RUN, encoding="utf-8")
        (self.run_dir / "pilot-01.md").write_text("# Pilot\n- gate: contract\n", encoding="utf-8")

    def write_decision(self, key: str, args: list[str]) -> dict:
        options = record.argparse.ArgumentParser()
        options.add_argument("--decision", nargs=3)
        options.add_argument("--gate")
        options.add_argument("--journal", nargs=5)
        read_text = options.parse_args(args)
        lines = record.template(self.run_dir, read_text.decision, read_text.gate, read_text.journal)
        return record.register(self.run_dir, key, lines)

    def ler(self, name: str) -> str:
        return (self.run_dir / name).read_text(encoding="utf-8")

    def decisions(self) -> list[ff.Decision]:
        return ff.decisions(final.section(self.ler("run.md"), "Decisions"))

    def journal(self) -> list[ff.PilotRow]:
        titled, malformed = ff.pilot_malformed(self.ler("pilot.md"))
        self.assertTrue(titled)
        self.assertEqual(malformed, [])
        return ff.pilot_rows(self.ler("pilot.md"))

    def crash_on_journal(self, partial: bool):
        """Writes the decision and crashes on the journal append, with half of the line written or none."""
        original = record.append

        def append(run_dir, attachment):
            if attachment["file"] != "pilot.md":
                return original(run_dir, attachment)
            if partial:
                with (run_dir / "pilot.md").open("ab") as file:
                    file.write(attachment["text"].encode()[: len(attachment["text"]) // 2])
            raise SimulatedCrash("simulated crash")

        return mock.patch.object(record, "append", append)

    def test_iso_comes_from_the_clock_and_keeps_old_bytes(self):
        antes_run = (self.run_dir / "run.md").read_bytes()
        start = record.now()
        outcome = self.write_decision("pilot-01.md", PILOT_GATE)
        end = record.now()

        self.assertEqual(outcome["outcome"], "written")
        self.assertTrue(start <= outcome["iso"] <= end, (start, outcome["iso"], end))
        run_after = (self.run_dir / "run.md").read_bytes()
        self.assertTrue(run_after.startswith(antes_run))
        decision = self.decisions()[-1]
        self.assertEqual((decision.at, decision.kind, decision.ref, decision.gate, decision.author, decision.reply),
                         (outcome["iso"], "approval", "contract-r1", "contract", "pilot", "Approve."))
        line = self.journal()[-1]
        self.assertEqual(line, ff.PilotRow(outcome["iso"], "contract", "gate", "Approve",
                                             "contract ready", "pilot-01.md"))
        self.assertEqual(list(final.table_rows(self.ler("pilot.md"), 6))[-1][0], outcome["iso"])

        journal_before = (self.run_dir / "pilot.md").read_bytes()
        self.write_decision("build-r01", ["--journal", "build", "stage-start", "-", "round 01", "-"])
        self.assertTrue((self.run_dir / "pilot.md").read_bytes().startswith(journal_before))

    def test_journal_crash_recovers_with_the_original_iso(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                self.setUp()
                with self.crash_on_journal(partial), self.assertRaises(SimulatedCrash):
                    self.write_decision("pilot-01.md", PILOT_GATE)
                iso = json.loads(self.ler(".record.json"))["pending"]["iso"]
                self.assertEqual([d.at for d in self.decisions() if d.author], [iso])

                # The Orchestrator changes the header between the calls: the prefix counts from `## Decisions` on.
                run = self.ler("run.md").replace("- phase: awaiting-contract", "- phase: paused\n- extra: yes")
                (self.run_dir / "run.md").write_text(run, encoding="utf-8")

                self.assertEqual(record.register(self.run_dir), {"outcome": "recovered", "key": "pilot-01.md"})
                repeated = self.write_decision("pilot-01.md", PILOT_GATE)
                self.assertEqual(repeated, {"outcome": "already written", "key": "pilot-01.md", "iso": iso})
                self.assertEqual(record.register(self.run_dir), {"outcome": "nothing pending"})

                self.assertEqual([d.at for d in self.decisions() if d.author], [iso])
                self.assertEqual([(l.iso, l.event) for l in self.journal()], [(iso, "gate")])

    def test_key_reused_with_other_content_is_refused(self):
        self.write_decision("pilot-01.md", PILOT_GATE)
        altered = PILOT_GATE.copy()
        altered[3] = "Another answer."
        before = (self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "already used with other content"):
            self.write_decision("pilot-01.md", altered)
        self.assertEqual(((self.run_dir / "run.md").read_bytes(), (self.run_dir / "pilot.md").read_bytes()), before)

    def test_distinct_occurrences_with_equal_text(self):
        args = ["--journal", "qa", "stage-start", "-", "round 01", "-"]
        first = self.write_decision("qa-r01-a", args)
        second = self.write_decision("qa-r01-b", args)
        self.assertLess(first["iso"], second["iso"])
        self.assertEqual([l.iso for l in self.journal()], [first["iso"], second["iso"]])

    def test_resumed_final_gate_opens_one_round(self):
        self.write_decision("final-1-opening", FINAL_OPENING)
        with self.crash_on_journal(partial=True), self.assertRaises(SimulatedCrash):
            self.write_decision("final-1-answer", FINAL_ANSWER)

        # Resume: completes the record, repeats the keys of the gate and opens the round by the pending effect.
        record.register(self.run_dir)
        self.assertEqual(self.write_decision("final-1-opening", FINAL_OPENING)["outcome"], "already written")
        self.assertEqual(self.write_decision("final-1-answer", FINAL_ANSWER)["outcome"], "already written")
        opening = ["--journal", "build", "stage-start", "-", "round 03", "-"]
        self.write_decision("build-r03", opening)
        self.assertEqual(self.write_decision("build-r03", opening)["outcome"], "already written")

        events = [(l.stage, l.event) for l in self.journal()]
        self.assertEqual(events, [("final", "stage-start"), ("final", "end"), ("build", "stage-start")])
        finals = [d for d in self.decisions() if d.ref == "final"]
        self.assertEqual([(d.kind, d.author, d.reply) for d in finals], [("adjustment", "", "Fix the title.")])
        self.assertEqual(finals[0].at, self.journal()[1].iso)

    def test_legacy_recovery_without_pending_changes_no_files(self):
        run = RUN + '- 2026-01-01T00:01:00Z approval contract-r1 [contract] (pilot): "Approve."\n'
        (self.run_dir / "run.md").write_text(run, encoding="utf-8")
        self.assertEqual(record.register(self.run_dir), {"outcome": "nothing pending"})
        self.assertEqual(self.ler("run.md"), run)
        self.assertFalse((self.run_dir / "pilot.md").exists())

    def test_template_refuses_incomplete_pairs(self):
        cases = {
            "Pilot gate without a decision": ["--journal", "contract", "gate", "Approve", "x", "pilot-01.md"],
            "final decision without a journal line": ["--decision", "adjustment", "final", "x"],
            "end without a decision": ["--journal", "final", "end", "Fix", "x", "-"],
            "field with a line break": ["--journal", "qa", "failure", "-", "a\nb", "-"],
        }
        for name, args in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.write_decision("k", args)

    def test_cli_writes_and_resumes(self):
        command = [sys.executable, str(SCRIPT)]
        written_one = subprocess.run([*command, "write", str(self.run_dir), "final-1-opening", *FINAL_OPENING],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(written_one.stdout)["outcome"], "written")
        resumed = subprocess.run([*command, "resume", str(self.run_dir)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(resumed.stdout), {"outcome": "nothing pending"})
        error = subprocess.run([*command, "write", str(self.run_dir), "k", "--journal", "final", "end", "x", "y", "-"],
                              capture_output=True, text=True)
        self.assertEqual(error.returncode, 2)
        self.assertIn("record:", error.stderr)

    def test_cli_add_note(self):
        command = [sys.executable, str(SCRIPT), "note", str(self.run_dir), "refinement: no suggestion", "--once"]
        first = subprocess.run(command, capture_output=True, text=True)
        second_one = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual((first.returncode, second_one.returncode), (0, 0), first.stderr + second_one.stderr)
        self.assertRegex(first.stdout.strip(), r"^- \S+Z refinement: no suggestion$")
        self.assertEqual(second_one.stdout.strip(), "already recorded")
        notes = (self.run_dir / "run.md").read_text(encoding="utf-8").split("## Notes", 1)[1]
        self.assertEqual(notes.count("refinement: no suggestion"), 1)
        absent = subprocess.run([sys.executable, str(SCRIPT), "note", str(self.run_dir / "does-not-exist"), "x"],
                                 capture_output=True, text=True)
        self.assertEqual(absent.returncode, 2)
        self.assertIn("record:", absent.stderr)

    def test_state_changes_only_the_header(self):
        (self.run_dir / "run.md").write_text(RUN.replace("- old note", "- phase: quoted in a note"), encoding="utf-8")
        before = self.ler("run.md")
        result = subprocess.run([sys.executable, str(SCRIPT), "state", str(self.run_dir), "phase=build",
                                 r"next action=await a=b \1 | c"], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout),
                         (0, "- phase: build\n- next action: await a=b \\1 | c\n"), result.stderr)
        self.assertEqual(self.ler("run.md"), before.replace("- phase: awaiting-contract", "- phase: build").replace(
            "- next action: gate contract", r"- next action: await a=b \1 | c"))

    def test_state_refuses_without_writing(self):
        for changes in (["phase=building"], ["phase=build", "rouund=02"], ["run=20270101T000000Z"], ["phase"],
                        ["next action=a\nb"], ["next action="]):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    record.set_state(self.run_dir, changes)
                self.assertEqual(self.ler("run.md"), RUN)

    def test_state_knows_every_phase_the_skill_writes(self):
        skill = SCRIPTS.parent
        texts = [file.read_text(encoding="utf-8") for file in (skill / "SKILL.md", *(skill / "stages").glob("*.md"),
                                                              *(skill / "modes").glob("*.md"))]
        used = {phase for text in texts for phase in record.re.findall(r"`phase: ([a-z-]+[a-z])`", text)}
        self.assertTrue(used)
        self.assertLessEqual(used, set(record.PHASES))

    def test_fire_adjustment_request_writes_the_adjustment_mark(self):
        self.assertIn("adjustment", record.GATES)
        self.write_decision("adjustment-01", ["--decision", "adjustment", "contract-r1", "Button vanishes.", "--gate", "adjustment"])
        self.assertIn(' adjustment contract-r1 [adjustment]: "Button vanishes."', self.ler("run.md"))
        self.assertEqual(self.decisions()[-1].gate, "adjustment")

    def test_normalize_only_reorders_the_gate_in_the_middle(self):
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve."]
        canonical = ["--decision", "approval", "contract-r1", "Approve.", "--gate", "contract"]
        self.assertEqual(record.normalize(meio), canonical)
        journal = ["--journal", "a", "b", "c", "d", "e"]
        self.assertEqual(record.normalize(meio + journal), canonical + journal)

    def test_normalize_leaves_the_other_forms_as_they_are(self):
        for argv in (PILOT_GATE,
                     ["--decision", "approval", "contract-r1", "--gate", "contract"],
                     ["--decision", "approval", "contract-r1", "--gate", "contract",
                      "--journal", "contract", "gate", "A", "b", "c"],
                     [], ["--gate", "contract"]):
            with self.subTest(argv):
                self.assertEqual(record.normalize(argv), argv)

    def test_cli_accepts_gate_in_the_middle_and_writes_the_canonical_order(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        other = Path(temporary.name)
        (other / "run.md").write_text(RUN, encoding="utf-8")
        (other / "pilot-01.md").write_text("# Pilot\n- gate: contract\n", encoding="utf-8")
        meio = ["--decision", "approval", "contract-r1", "--gate", "contract", "Approve.",
                "--journal", "contract", "gate", "Approve", "contract ready", "pilot-01.md"]
        for run_dir, args in ((self.run_dir, meio), (other, PILOT_GATE)):
            result = subprocess.run([sys.executable, str(SCRIPT), "write", str(run_dir), "k", *args],
                                   capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        fields = lambda run_dir: [(d.kind, d.ref, d.gate, d.reply) for d in ff.decisions(
            final.section((run_dir / "run.md").read_text(encoding="utf-8"), "Decisions"))]
        self.assertEqual(fields(self.run_dir), fields(other))
        self.assertIn(("approval", "contract-r1", "contract", "Approve."), fields(self.run_dir))

    def test_cli_decision_with_two_values_stays_a_usage_error(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "write", str(self.run_dir), "k",
                                "--decision", "approval", "contract-r1", "--gate", "contract"],
                               capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotEqual(result.stderr, "")


class AddNoteTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.run_md = self.run_dir / "run.md"

    def write_file(self, text):
        self.run_md.write_text(text, encoding="utf-8")

    def test_note_goes_at_the_end_of_notes_before_decisions(self):
        self.write_file(
            "# Fire PROJ-1\n\n## Notes\n- 2026-11-24T10:00:00Z roots: x\n\n## Decisions\n"
            '- 2026-11-24T10:01:00Z approval contract-r1 [contract]: "ok"\n'
        )
        line = record.add_note(self.run_dir, "gate r01: 0")
        self.assertRegex(line, r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z gate r01: 0$")
        text = self.run_md.read_text(encoding="utf-8")
        notes = text.split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual(notes.splitlines()[:2], ["- 2026-11-24T10:00:00Z roots: x", line])
        self.assertTrue(notes.endswith("\n\n"))
        record.decisions_start(self.run_md.read_bytes())

    def test_missing_notes_creates_the_section_before_decisions(self):
        self.write_file("# Fire PROJ-1\n\n## Decisions\n- 2026-11-24T10:01:00Z approval x: \"ok\"\n")
        line = record.add_note(self.run_dir, "setup: 0")
        text = self.run_md.read_text(encoding="utf-8")
        self.assertIn(f"## Notes\n{line}\n\n## Decisions", text)
        record.decisions_start(self.run_md.read_bytes())

    def test_missing_notes_and_decisions_appends_at_the_end(self):
        self.write_file("# Fire PROJ-1\n- ticket: PROJ-1\n")
        line = record.add_note(self.run_dir, "setup: 0")
        self.assertEqual(self.run_md.read_text(encoding="utf-8"),
                         f"# Fire PROJ-1\n- ticket: PROJ-1\n\n## Notes\n{line}\n")

    def test_once_does_not_duplicate(self):
        self.write_file("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        self.assertIsNotNone(record.add_note(self.run_dir, "build r01: rounds.py 0", once=True))
        self.assertIsNone(record.add_note(self.run_dir, "build r01: rounds.py 0", once=True))
        self.assertEqual(self.run_md.read_text(encoding="utf-8").count("build r01: rounds.py 0"), 1)

    def test_without_once_appends_again(self):
        self.write_file("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        first = record.add_note(self.run_dir, "gate r01: 1")
        second_one = record.add_note(self.run_dir, "gate r01: 0")
        notes = self.run_md.read_text(encoding="utf-8").split("## Notes\n")[1].split("## Decisions")[0]
        self.assertEqual([l for l in notes.splitlines() if l], [first, second_one])

    def test_text_with_line_break_is_refused(self):
        self.write_file("# Fire PROJ-1\n\n## Notes\n\n## Decisions\n")
        with self.assertRaises(ValueError):
            record.add_note(self.run_dir, "gate r01: 0\n- false")


if __name__ == "__main__":
    unittest.main()
