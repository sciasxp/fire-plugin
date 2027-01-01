"""Summary of the `final` gate from the run's artifacts (`scripts/final.py`)."""
from __future__ import annotations

import subprocess
import sys
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import final  # noqa: E402

SCRIPT = SCRIPTS / "final.py"
REVISION = """# Review {n}
- run: X
- review: {n}
- commit: abc
- verdict: {verdict}

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|
{lines}

## Observations
- x
"""


class FinalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        (self.run_dir / "run.md").write_text(
            "# Fire PROJ-1\n- contract: contract-r2.md\n- branch: feat/PROJ-1-x\n- worktree: /w\n"
            "- last validated commit: deadbeef\n\n## Notes\n")
        for name in ("contract-r1.md", "contract-r2.md", "round-01-build.md", "round-02-build.md"):
            (self.run_dir / name).write_text("x")

    def test_non_utf8_file_exits_2(self):
        (self.run_dir / "run.md").write_bytes(b"# Fire PROJ-1\n- contract: contract-r2.md \xe9\n\n## Notes\n")
        error = io.StringIO()
        with contextlib.redirect_stderr(error), contextlib.redirect_stdout(io.StringIO()):
            code = final.main([str(self.run_dir)])
        self.assertEqual(code, 2)
        self.assertIn("unreadable artifact", error.getvalue())

    def review(self, n: str, lines: str, verdict: str = "APPROVE", name: str | None = None):
        (self.run_dir / (name or f"review-{n}.md")).write_text(REVISION.format(n=n, verdict=verdict, lines=lines))

    def test_shows_the_latest_merge_risk_and_the_red_waived_on_a_bug(self):
        self.review("01", "")
        text = (self.run_dir / "review-01.md").read_text()
        (self.run_dir / "review-01.md").write_text(text.replace("- commit: abc\n", "- commit: abc\n- risk: medium — sync\n"))
        (self.run_dir / "round-02-build.md").write_text("# Build\n## Red\n- red: waived — needs a device\n")
        (self.run_dir / "ticket.md").write_text("- source: text\n- type: Bug\n# X title\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("- merge risk (review-01): medium — sync", output)
        self.assertIn("- failure not proven: round-02-build.md: needs a device", output)
        (self.run_dir / "ticket.md").write_text("- source: text\n- type: -\n# X title\n")
        self.assertNotIn("failure not proven", final.assemble_request(self.run_dir))

    def pilot(self, name: str, gate: str, lines: str):
        (self.run_dir / name).write_text(
            f"# Pilot\n- run: X\n- gate: {gate}\n- option: Fix a selection\n\n## Findings\n"
            f"| Id | Severity | Action | Reason |\n|---|---|---|---|\n{lines}\n")

    def journal(self, lines: str):
        (self.run_dir / "pilot.md").write_text(lines)

    def test_summarizes_contracts_rounds_and_last_commit(self):
        output = final.assemble_request(self.run_dir)
        self.assertIn("contract revisions: 2 (contract-r1.md, contract-r2.md); in force contract-r2.md", output)
        self.assertIn("rounds: 2", output)
        self.assertIn("last validated commit: deadbeef", output)
        self.assertIn("branch: feat/PROJ-1-x", output)

    def test_pilot_actions_and_deferred_minor_without_pilot(self):
        self.review("01", "| F1 | minor | a.swift:1 | x | y |")
        self.pilot("pilot-02.md", "review-01", "| F1 | minor | fix | reason |")
        self.review("02", "| F1 | minor | b.swift:2 | x | y |")
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: F1 of review-01 (minor): fix (reason)", output)
        self.assertIn("deferred `minor`: F1 of review-02 (minor): no Pilot (cap)", output)
        self.assertIn("open `minor`: none", output)

    def test_open_docs_only_goes_to_deferred_and_history_to_open(self):
        self.review("01", "| F1 | minor | a | x | y |\n| F2 | minor | b | x | y |")
        self.pilot("pilot-01.md", "review-01",
                    "| F1 | minor | deferred | docs-only |\n| F2 | minor | deferred | rewrites-history |")
        self.journal("| 2026-11-23T18:59:14Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("deferred `minor`: F1 of review-01 (minor): deferred (docs-only)", output)
        self.assertIn("open history items: F2 of review-01 (minor): deferred (rewrites-history)", output)
        self.assertIn("recommended: Submit for review", output)

    def test_open_contract_cap_survives_final_adjustment_without_new_contract(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-23T17:53:50Z approval contract-r2 [contract] (pilot): "Approve"\n'
                       '- 2026-11-23T19:00:35Z adjustment final: "Fix the tests"\n')
        self.pilot("pilot-05.md", "contract",
                    "| **A1** | `minor` | deferred | cap |\n| A2 | minor | reject | outside |")
        self.pilot("pilot-06.md", "contract", "| A3 | minor | deferred | cap |")
        self.journal("| 2026-11-23T17:53:50Z | contract | gate | Approve | cap | pilot-05.md |\n"
                    "| 2026-11-23T20:15:01Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("open `minor`: A1 of contract-r2 (minor): deferred (cap)", output)
        self.assertNotIn("A2 of", output)
        self.assertNotIn("A3 of", output)
        self.assertIn("recommended: Fix", output)

    def test_open_cap_with_explanation_in_the_pilot_format(self):
        # PROJ-202/20261128T123450Z, pilot-14.md (approves contract-r11 at the cap): the reason comes as
        # `cap: <explanation>`; the 4th opening of the
        # `final` gate came out with "`minor` pending: none" and "recommended: Submit for review".
        c1 = ("cap: Pendências search with a blank list after scrolling to the end on iOS 27.2 glass (E13, R8); "
              "list, search and LazyVStack do not change in the diff, goes to the final gate as a deferred minor")
        c2 = ("cap: Dynamic Type wording in `## Out of scope` against the Accessibility invariant of AGENTS.md; "
              "wording only, goes to the final gate as a deferred minor")
        run = self.run_dir / "run.md"
        run.write_text(run.read_text().replace("contract-r2.md", "contract-r11.md") + '\n## Decisions\n'
                       '- 2026-11-29T00:13:10Z approval contract-r11 [contract] (pilot): "Approve"\n')
        (self.run_dir / "contract-r11.md").write_text("x")
        self.pilot("pilot-14.md", "contract", f"| C1 | minor | deferred | {c1} |\n| C2 | minor | deferred | {c2} |")
        self.journal("| 2026-11-29T00:13:10Z | contract | gate | Approve | cap | pilot-14.md |\n"
                    "| 2026-11-29T03:24:00Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn(f"open `minor`: C1 of contract-r11 (minor): deferred ({c1}); "
                      f"C2 of contract-r11 (minor): deferred ({c2})", output)
        self.assertIn("recommended: Fix", output)

    def test_open_cap_accepts_explanation_in_parentheses_and_only_the_whole_prefix(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-23T17:53:50Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.pilot("pilot-05.md", "contract", "| A1 | minor | deferred | cap (3rd revision) |\n"
                                                "| A2 | minor | deferred | low caps |")
        self.journal("| 2026-11-23T17:53:50Z | contract | gate | Approve | cap | pilot-05.md |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("open `minor`: A1 of contract-r2 (minor): deferred (cap (3rd revision))\n", output)

    def test_open_contract_docs_only_goes_to_deferred_and_not_to_open(self):
        # R4 (PROJ-202): the ontology `minor` of the `contract` gate is `deferred` with the reason `docs-only`
        # and, as in `review-NN`, goes to the `final` gate as a deferred `minor`, without losing the Submit for review recommendation.
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-29T10:00:00Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.pilot("pilot-03.md", "contract", "| C1 | minor | deferred | docs-only: rule without a line in ## Ontology |")
        self.journal("| 2026-11-29T10:00:00Z | contract | gate | Approve | 1 documentary minor | pilot-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("deferred `minor`: C1 of contract-r2 (minor): deferred (docs-only: rule without a line in ## Ontology)",
                      output)
        self.assertIn("open `minor`: none", output)
        self.assertIn("recommended: Submit for review", output)

    def test_contract_approved_at_the_cap_separates_open_cap_from_deferred_docs_only(self):
        run = self.run_dir / "run.md"
        run.write_text(run.read_text() + '\n## Decisions\n'
                       '- 2026-11-29T10:00:00Z approval contract-r2 [contract] (pilot): "Approve"\n')
        self.pilot("pilot-03.md", "contract",
                    "| C1 | minor | deferred | cap: height mechanism not stated |\n"
                    "| C2 | minor | deferred | docs-only: rule without a line in ## Ontology |\n"
                    "| C3 | minor | reject | outside |")
        self.journal("| 2026-11-29T10:00:00Z | contract | gate | Approve | cap | pilot-03.md |\n"
                    "| 2026-11-29T11:00:00Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("open `minor`: C1 of contract-r2 (minor): deferred (cap: height mechanism not stated)\n",
                      output)
        self.assertIn("deferred `minor`: C2 of contract-r2 (minor): deferred (docs-only: rule without a line in ## Ontology)\n",
                      output)
        self.assertNotIn("C3 of", output)
        self.assertIn("recommended: Fix", output)

    def test_open_docs_only_and_history_with_explanation(self):
        self.review("01", "| F1 | minor | a | x | y |\n| F2 | minor | b | x | y |")
        self.pilot("pilot-01.md", "review-01",
                    "| F1 | minor | deferred | docs-only: name of the test |\n"
                    "| F2 | minor | deferred | rewrites-history (body of the documentary commit) |")
        self.journal("| 2026-11-23T18:59:14Z | final | stage-start | - | ready | - |\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("deferred `minor`: F1 of review-01 (minor): deferred (docs-only: name of the test)\n", output)
        self.assertIn("open history items: F2 of review-01 (minor): deferred (rewrites-history (body of the "
                      "documentary commit))", output)
        self.assertIn("recommended: Submit for review", output)

    def test_contract_revisions_in_numeric_order(self):
        for name in ("contract-r10.md", "contract-r11.md"):
            (self.run_dir / name).write_text("x")
        self.assertIn("contract revisions: 4 (contract-r1.md, contract-r2.md, contract-r10.md, contract-r11.md)",
                      final.assemble_request(self.run_dir))

    def test_review_without_pilot_is_only_deferred_when_the_journal_records_it(self):
        self.review("03", "| F1 | minor | a.swift:1 | x | y |")
        for decision, group_name, recommended in (
            ("-", "open", "Fix"),
            ("minor deferred", "deferred", "Submit for review"),
        ):
            with self.subTest(decision=decision):
                self.journal(f"| 2026-11-23T18:59:14Z | final | stage-start | {decision} | ready | - |\n")
                output = final.assemble_request(self.run_dir)
                self.assertIn(f"{group_name} `minor`: F1 of review-03 (minor): no Pilot (cap)", output)
                self.assertIn(f"recommended: {recommended}", output)

    def test_failure_recommendation_depends_on_the_open_gate_reason(self):
        fail = "| 2026-11-23T17:25:47Z | final | failure | - | cap with blocking | contract-r2-critique.md |\n"
        self.journal(fail)
        self.assertIn("result: failure (cap with blocking)", final.assemble_request(self.run_dir))
        self.assertIn("recommended: none", final.assemble_request(self.run_dir))
        answer = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.run_dir), "--recommended-on-failure", "Revise the contract"],
            check=True, capture_output=True, text=True,
        )
        self.assertIn("recommended: Revise the contract", answer.stdout)
        self.journal(fail + "| 2026-11-23T17:28:17Z | final | end | Revise the contract | answer | - |\n")
        self.assertIn("recommended: none", final.assemble_request(self.run_dir, "Revise the contract"))

    def test_finding_absent_in_the_next_review_becomes_fixed(self):
        # PROJ-306/20261119T134013Z: documentary pending item and cap fixed by `adjustment final`.
        self.review("01", "| F1 | minor | t.swift:659 | x | y |\n| F2 | minor | r.swift:9 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | minor | deferred | docs-only |\n| F2 | minor | reject | outside |")
        self.review("02", "| F1 | minor | v.swift:3 | x | y |")
        self.review("03", "| F1 | minor | v.swift:3 | x | y |")
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: F1 of review-01 (minor): deferred (docs-only); absent in review-02", output)
        self.assertIn("rejected findings: F2 of review-01 (minor): reject (outside)", output)
        # A finding the next review repeats (same Id and Location) appears once, by its most recent appearance.
        self.assertIn("deferred `minor`: F1 of review-03 (minor): no Pilot (cap)", output)
        self.assertNotIn("F1 of review-02", output)

    def test_fix_review_only_proves_the_fixed_finding(self):
        # The fix review judges only the selected findings: the absence of one not selected proves nothing.
        self.review("01", "| F1 | minor | a.swift:1 | x | y |\n| F2 | minor | b.swift:2 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | minor | fix | m |\n| F2 | minor | deferred | docs-only |")
        self.review("02", "")
        scope = (self.run_dir / "review-02.md").read_text().replace("- commit: abc\n", "- commit: abc\n- scope: fix review-01\n")
        (self.run_dir / "review-02.md").write_text(scope)
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: F1 of review-01 (minor): fix (m); absent in review-02", output)
        self.assertIn("deferred `minor`: F2 of review-01 (minor): deferred (docs-only)", output)
        self.assertNotIn("F2 of review-01 (minor): deferred (docs-only); absent", output)

    def scope(self, number, base):
        file = self.run_dir / f"review-{number}.md"
        file.write_text(file.read_text().replace("- commit: abc\n", f"- commit: abc\n- scope: fix review-{base}\n"))

    def test_full_review_after_a_fix_review_proves_the_unselected_finding(self):
        # review-01, fix review-02, full review-03 that does not repeat F2: F2 was fixed (PROJ-306 regression).
        self.review("01", "| F1 | minor | a.swift:1 | x | y |\n| F2 | minor | b.swift:2 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | minor | fix | m |\n| F2 | minor | deferred | docs-only |")
        self.review("02", "")
        self.scope("02", "01")
        self.review("03", "")
        output = final.assemble_request(self.run_dir)
        self.assertIn("F1 of review-01 (minor): fix (m); absent in review-02", output)
        self.assertIn("F2 of review-01 (minor): deferred (docs-only); absent in review-03", output)
        self.assertIn("deferred `minor`: none", output)

    def test_fix_finding_repeated_in_the_fix_review_does_not_count_as_fixed(self):
        self.review("01", "| F1 | minor | a.swift:1 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | minor | fix | m |")
        self.review("02", "| F1 | minor | a.swift:1 | x | y |")
        self.scope("02", "01")
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: none", output)
        self.assertNotIn("F1 of review-01", output)
        self.assertIn("deferred `minor`: F1 of review-02 (minor): no Pilot (cap)", output)

    def test_chained_fixes_prove_the_finding_by_its_last_appearance(self):
        # fix review-02 repeats F1; new fix; review-03, a fix review of 02, does not repeat it: F1 was fixed.
        self.review("01", "| F1 | blocking | a.swift:1 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | blocking | fix | m |")
        self.review("02", "| F1 | blocking | a.swift:1 | x | y |")
        self.scope("02", "01")
        self.pilot("pilot-02.md", "review-02", "| F1 | blocking | fix | m |")
        self.review("03", "")
        self.scope("03", "02")
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: F1 of review-02 (blocking): fix (m); absent in review-03", output)
        self.assertNotIn("F1 of review-01", output)
        self.assertIn("open `minor`: none", output)

    def test_fix_repeated_by_the_full_review_does_not_count_as_fixed(self):
        self.review("01", "| F1 | minor | a.swift:1 | x | y |")
        self.pilot("pilot-01.md", "review-01", "| F1 | minor | fix | m |")
        self.review("02", "| F1 | minor | a.swift:1 | x | y |")
        output = final.assemble_request(self.run_dir)
        self.assertIn("fixed findings: none", output)

    def test_review_retry_beats_the_base_name(self):
        self.review("01", "| F9 | minor | a | x | y |", verdict="INVALID")
        self.review("01", "| F1 | minor | a | x | y |", name="review-01-retry.md")
        output = final.assemble_request(self.run_dir)
        self.assertIn("review-01: APPROVE; 1 finding(s)", output)
        self.assertNotIn("F9", output)

    def test_qa_observations_of_the_last_round(self):
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observations\n- old\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n\n## Observations\n- test outside the plan\n- second\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("QA observations (round-02-qa.md):", output)
        self.assertIn("  - test outside the plan", output)
        self.assertNotIn("old", output)

    def test_refuted_premises_of_every_round_in_the_summary(self):
        (self.run_dir / "round-01-build.md").write_text(
            "# Build\n## Limitations\n- refuted premise: R6 flag prevents glass — sheet floats on 27.2\n")
        (self.run_dir / "round-01-qa.md").write_text("# QA\n\n## Observations\n- refuted premise: R6 — r01-e11.txt\n")
        (self.run_dir / "round-02-qa.md").write_text(
            "# QA\n\n## Observations\n- refuted premise: <only when there is one; excerpt> — <measurement>\n")
        output = final.assemble_request(self.run_dir)
        self.assertIn("- refuted premises:\n  - round-01-build.md: refuted premise: R6 flag prevents glass", output)
        self.assertIn("  - round-01-qa.md: refuted premise: R6 — r01-e11.txt", output)
        self.assertNotIn("only when there is one", output)

    def test_premises_prints_only_the_lines_and_none_without_them(self):
        outcome = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premises"],
                                   capture_output=True, text=True)
        self.assertEqual((outcome.returncode, outcome.stdout), (0, "none\n"))
        (self.run_dir / "round-02-qa-reask.md").write_text("# QA\n## Observations\n- refuted premise: X — Y\n")
        (self.run_dir / "round-02-qa.md").write_text("# QA\n## Observations\n- refuted premise: old — Z\n")
        outcome = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir), "--premises"],
                                   capture_output=True, text=True)
        self.assertEqual(outcome.stdout, "round-02-qa-reask.md: refuted premise: X — Y\n")

    def test_missing_run_md_exits_2(self):
        with tempfile.TemporaryDirectory() as empty:
            outcome = subprocess.run([sys.executable, str(SCRIPT), empty], capture_output=True, text=True)
        self.assertEqual(outcome.returncode, 2)
        self.assertIn("unreadable run.md", outcome.stderr)


if __name__ == "__main__":
    unittest.main()
