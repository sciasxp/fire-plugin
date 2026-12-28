"""Current auditor: gate mark in the decisions (M23) and critique without a trigger (M14)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit as current_audit  # noqa: E402


class GateMarkTest(unittest.TestCase):
    """M23: `contract-rN` and `ticket <KEY>` in `## Decisions` carry `[<gate>]`; the other refs do not."""

    def findings(self, *lines):
        text = "".join(f'- 2026-10-15T12:05:00Z {l}: "ok"\n' for l in lines)
        return [f.id for f in current_audit._audit_mark(f"## Decisions\n{text}")]

    def test_unmarked_line_is_reported(self):
        self.assertEqual(self.findings("approval contract-r1", "adjustment ticket PROJ-1"), ["M23", "M23"])

    def test_marked_line_is_not_reported(self):
        self.assertEqual(self.findings("approval contract-r1 [contract]", "adjustment ticket PROJ-1 [planner]",
                                      "limit contract-r2 [limit]"), [])

    def test_unmarked_refs_are_not_reported(self):
        self.assertEqual(self.findings("approval review-01", "approval execution", "approval final"), [])


class CritiqueWithoutTriggerTest(unittest.TestCase):
    """M14: contract approved without a trigger. Normal Fire requires the `waived` note; with `autodrive: yes`, the critique
    (or `not run`) counts, and `waived` is still accepted for an old or resumed run."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "contract-r1.md").write_text("## Decisions and gaps\n- design trigger: none\n")

    def findings(self, autodrive, *notes, critique=False):
        if critique:
            (self.dir / "contract-r1-critique.md").write_text("# Critique contract-r1\n")
        field = "- autodrive: yes\n" if autodrive else ""
        text = (f"{field}## Decisions\n- 2026-10-15T12:05:00Z approval contract-r1 [contract]: \"ok\"\n"
                 "## Notes\n" + "".join(f"- 2026-10-15T12:00:00Z {note}\n" for note in notes))
        return [f.id for f in current_audit._audit_critique(self.dir, text, [], [0])]

    def test_normal_fire_still_requires_the_waived_note(self):
        self.assertEqual(self.findings(False), ["M14"])
        self.assertEqual(self.findings(False, "critique contract-r1: waived (no trigger)"), [])
        self.assertEqual(self.findings(False, "critique contract-r1: no trigger (autodrive)", critique=True), ["M14"])

    def test_autodrive_accepts_the_critique_without_trigger(self):
        self.assertEqual(self.findings(True, "critique contract-r1: no trigger (autodrive)", critique=True), [])

    def test_autodrive_requires_the_critique_or_a_valid_note(self):
        self.assertEqual(self.findings(True), ["M14"])
        self.assertEqual(self.findings(True, "critique contract-r1: no trigger (autodrive)"), ["M14"])
        self.assertEqual(self.findings(True, critique=True), ["M14"])

    def test_autodrive_does_not_report_old_run_or_without_isolated_context(self):
        self.assertEqual(self.findings(True, "critique contract-r1: waived (no trigger)"), [])
        self.assertEqual(self.findings(True, "critique contract-r1: not run: isolated_context"), [])


if __name__ == "__main__":
    unittest.main()
