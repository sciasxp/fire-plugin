"""Executable guards for process rules of Fire.

These tests keep verifiable the contracts of the skill and of the adapters that the
harness cannot infer from the run artifacts.
"""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit  # noqa: E402
from harness import fire_format as ff  # noqa: E402
from harness import env_fake  # noqa: E402
from harness import skill  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
CORE = (ROOT / "skills/fire/SKILL.md").read_text()
SKILL = skill.whole()
MODES = {path.stem: path.read_text() for path in (ROOT / "skills/fire/modes").glob("*.md")}
REQUEST_PY = (ROOT / "skills/fire/scripts/request.py").read_text()
ASSEMBLE_PY = (ROOT / "skills/fire/scripts/assemble.py").read_text()
REQUESTS = {path.relative_to(ROOT / "skills/fire/requests").with_suffix("").as_posix(): path.read_text()
           for path in (ROOT / "skills/fire/requests").rglob("*.md")}
QUALIFICATION = MODES["qualification"]
TEARDOWN = MODES["teardown"]
ONTOLOGY = MODES["ontology"]
ALTERNATE_BASE = MODES["alternate-base"]
ADAPTERS = ROOT / "skills/fire/adapters"
SCRIPTS = ROOT / "skills/fire/scripts"
ADAPTERS_README = (ADAPTERS / "README.md").read_text()
ADAPTER_FILES = {path.stem: path.read_text() for path in ADAPTERS.glob("*.md") if path.name != "README.md"}
CAPABILITIES = (
    "persistent_session", "followup", "blocking_wait", "detectable_absence",
    "confirmable_cancel", "isolated_context", "external_verification",
    "guaranteed_worker_access", "notify",
)


class FireProcessContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(
            re.search(pattern, text, re.S),
            message or f"pattern missing: {pattern}",
        )

    def test_roots_read_by_a_command_that_shows_both(self):
        # The macOS printenv reads only the first name: `printenv A B` loses B without an error.
        for name, text in {"SKILL.md": SKILL, **MODES, **ADAPTER_FILES}.items():
            self.assertNotRegex(text, r"printenv [A-Z_]+ [A-Z_]+", name)
        self.assertIn("the `roots:` line of `step.py open`", SKILL)  # target 12: without reading through the shell

    def test_ambiguous_live_runs_require_run_id(self):
        self.assertPattern(
            SKILL,
            r"more than one live run.{0,300}RUN_ID.{0,300}(requir|paus|select)",
        )

    def test_behavior_change_in_decision_reopens_the_contract(self):
        self.assertIn(
            "Guidance that changes behavior or scope opens `contract-r(N+1)`",
            SKILL,
        )

    def test_run_records_version_host_and_environment(self):
        for field in ("- protocol: fire/2", "- host: claude-code",
                      "- environment: <identity from step.py open>"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)

    def test_flow_does_not_publish_or_create_delivery(self):
        self.assertNotIn("delivery.md", SKILL)
        self.assertNotIn("### 7. Publish", SKILL)
        self.assertNotIn("aguardando-publicacao", SKILL)
        self.assertIn("Do not push, open an MR, comment on the issue or ticket", SKILL)
        self.assertIn("Do not publish, open an MR", QUALIFICATION)

    def test_qualification_requires_explicit_request_and_dedicated_ticket(self):
        self.assertIn("Fire qualify <Host> for <ticket>", SKILL)
        self.assertIn("dedicated ticket", SKILL)
        self.assertIn("mode: qualification", SKILL)
        self.assertIn("workers following the selected adapter's semantics", QUALIFICATION)
        self.assertIn("an access probe in the worktree and in `run_dir`", QUALIFICATION)
        self.assertIn("Do not change existing runs when resuming them", SKILL)
        self.assertIn("The adapter status does not change until QA and teardown", QUALIFICATION)

    def test_qualification_requires_a_selected_unsupported_host(self):
        self.assertIn("For normal Fire, require `supported`", SKILL)
        self.assertIn("accept only the selected host not yet `supported`", SKILL)
        self.assertIn("A `supported` host does not use the exception", SKILL)
        self.assertIn("The qualification does not authorize support for other hosts", QUALIFICATION)

    def test_teardown_without_push_is_exclusive_to_qualification_with_qa(self):
        self.assertIn("The only exception is `mode: qualification` in `environment.md` and in `run.md`", TEARDOWN)
        self.assertIn("formal QA `PASS` of the same `last validated commit`", TEARDOWN)
        self.assertIn("revalidate the QA report and the evidence per expectation", TEARDOWN)
        self.assertIn("confirm that this commit is the clean `HEAD` of the worktree", TEARDOWN)
        self.assertIn("The exception does not apply to normal Fire", TEARDOWN)

    def test_handoff_delivers_branch_and_teardown_without_calling_review(self):
        self.assertIn("Do not trigger the review automatically", SKILL)
        self.assertIn("With `handoff` other than `-`, show its text with `{BRANCH}`, `{BASE}` and `{RUN_DIR}` "
                      "replaced by this run's values, without running anything from it", SKILL)
        self.assertIn("With `-`, say that publishing and the MR of the local branch are manual", SKILL)
        self.assertIn("In both cases, point to `Fire teardown <RUN_ID>` as the next step after the submission", SKILL)
        self.assertIn("The stage 6 handoff cites the `base-branch` as the MR target", ALTERNATE_BASE)
        self.assertIn("Fire teardown <RUN_ID>", SKILL)

    def test_teardown_proves_submission_identity_and_worker_state(self):
        self.assertIn("git merge-base --is-ancestor", TEARDOWN)
        # The human published by cherry-pick on another branch: the patch-id proves ownership.
        self.assertIn("With the note `publication: <published branch> <P>..<S>` in `run.md`", TEARDOWN)
        self.assertIn("`git diff <base SHA> <V> | git patch-id --stable` equals that of `git diff <P> <S> | git "
                      "patch-id --stable`", TEARDOWN)
        self.assertIn("A different or empty patch-id refuses the teardown", TEARDOWN)
        # The merge deleted the branch on origin: the proof comes from the base.
        self.assertPattern(TEARDOWN, r"branch no longer on `origin`[^\n]*rounds\.py merged <run_dir>")
        self.assertIn("dismissed=<name>", SKILL)
        self.assertIn("compare the `identity:` line with the manifest", TEARDOWN)
        self.assertIn("dismissed=<name>", TEARDOWN)
        self.assertIn("teardown: partial", TEARDOWN)
        self.assertIn("without `--force`", TEARDOWN)

    def test_base_comes_from_the_profile(self):
        self.assertIn("origin/<base>", SKILL)
        self.assertPattern(SKILL, r"fetch.*origin/<base>.*<base>.*local")

    def test_slug_is_deterministic_and_ascii(self):
        self.assertPattern(SKILL, r"NFKD")
        self.assertPattern(SKILL, r"ASCII")
        self.assertPattern(SKILL, r"[a-z0-9].{0,80}40")
        self.assertIn("fallback `ticket`", SKILL)

    def test_core_points_to_the_chosen_adapter(self):
        self.assertIn("transport operations and the run's capabilities", SKILL)
        self.assertIn("`adapters/<host>.md`", SKILL)
        self.assertIn("Exactly one signal selects its host.", SKILL)
        self.assertIn("For normal Fire, require `supported`", SKILL)
        self.assertIn("a detected host that is not `supported` does not pause", SKILL)

    def test_contract_lists_the_nine_capabilities(self):
        for capability in CAPABILITIES:
            with self.subTest(capability=capability):
                self.assertIn(f"`{capability}`", ADAPTERS_README)

    def test_every_adapter_has_fixed_form_and_the_nine_capabilities(self):
        self.assertEqual(set(ADAPTER_FILES), {"claude-code", "herdr"})
        self.assertEqual(set(ff.HOSTS), set(ADAPTER_FILES))  # the auditor does not flag M03 on an installed host
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                for heading in ("Detection:", "Preconfiguration:", "## Discover", "## Recruit",
                                "## Request", "## Verify", "## Dismiss"):
                    self.assertIn(heading, text)
                rows = re.findall(r"^\| `([^`]+)` \| (yes|no) \|", text, re.M)
                self.assertEqual([name for name, _ in rows], list(CAPABILITIES))

    def test_every_adapter_has_literals_and_the_status_of_the_matrix(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                status = re.search(r"(?m)^Status: (.+)$", text.split("\n## ", 1)[0])[1]
                self.assertIn(f"| `{host}` | {status} |", ADAPTERS_README)
                self.assertTrue((ROOT / "skills/fire/requests/hosts" / f"{host}.md").is_file())

    def test_adapters_come_from_the_open_sheet(self):
        self.assertIn("`adapter: <host> | <status> | <detected or -> | <path>`", SKILL)
        self.assertIn("one not `supported` is only for the explicit qualification request", SKILL)
        for line in ("`Status: supported`", "`Signal: <VAR>;<VAR>`", "`## Request literals`"):
            self.assertIn(line, ADAPTERS_README)

    def test_matrix_records_evidence_for_each_supported_host(self):
        for line in ADAPTERS_README.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) >= 4 and cells[2] == "supported":
                self.assertIn("Qualified", cells[3], line)
        self.assertIn("| `claude-code` | supported |", ADAPTERS_README)

    def test_harness_signals_match_the_adapter_detection(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                detection = text.split("Detection:")[1].split("\n")[0]
                signal = re.search(r"(?m)^Signal: (.+)$", text.split("\n## ", 1)[0])
                if "explicit only" in detection:
                    self.assertNotIn(host, env_fake.DEFAULT_HOST_SIGNALS)
                    self.assertIsNone(signal)
                else:
                    self.assertEqual(tuple(signal[1].split(";")), env_fake.DEFAULT_HOST_SIGNALS[host])
                    for key in env_fake.DEFAULT_HOST_SIGNALS[host]:
                        self.assertIn(f"`{key}`", detection)

class FireModesContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_section_of_the_skill_cited_by_name_exists(self):
        cited = [(path.name, name) for path in sorted((ROOT / "skills/fire").rglob("*.md"))
                 for name in re.findall(r'"([^"\n]+)" (?:of the skill|in `SKILL\.md`)', path.read_text(encoding="utf-8"))]
        self.assertTrue(cited)
        self.assertEqual([c for c in cited if c[1] not in SKILL], [])

    def test_each_stage_is_in_the_file_the_table_names(self):
        table = CORE.split("## Stages", 1)[1].split("\n## ", 1)[0]
        listed = re.findall(r"^\| (.+?) \| .+ \| `stages/([a-z]+)\.md` \|$", table, re.M)
        self.assertEqual([name for _, name in listed], list(skill.STAGES))
        self.assertEqual({path.stem for path in (ROOT / "skills/fire/stages").iterdir()}, set(skill.STAGES))
        for titles, name in listed:
            with self.subTest(stage=name):
                text = (ROOT / f"skills/fire/stages/{name}.md").read_text()
                self.assertEqual(re.findall(r"^# Stage (.+)$", text, re.M), titles.split("; "))
        self.assertNotRegex(CORE, r"(?m)^#+ (Stage )?\d\. ")

    def test_stage_is_read_before_its_first_step_and_after_a_summary(self):
        rules = CORE.split("## Stages", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("before the first step of its stage, also when a mode changes the stage",
                        "Never carry out a stage from memory", "when the conversation was summarized",
                        "A change of behavior or scope requires a new revision"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, rules)

    def test_skill_activates_the_modes_by_explicit_request(self):
        self.assertIn("Fire review <RUN_ID>", SKILL)
        self.assertIn("The submission requires a review: run `python3 <skill>/scripts/rounds.py submit <run_dir>`", SKILL)
        self.assertIn("Fire fix <TICKET>", SKILL)
        self.assertIn("`modes/review.md`", SKILL)
        self.assertIn("`modes/correction.md`", SKILL)
        self.assertIn("Fire retro <RUN_ID>", SKILL)
        self.assertIn("`modes/retro.md`", SKILL)
        self.assertIn("Fire qualify <Host> for <ticket>", SKILL)
        self.assertIn("`<skill>/modes/qualification.md`", SKILL)
        self.assertIn("`<skill>/modes/alternate-base.md`", SKILL)
        self.assertIn("`<skill>/modes/teardown.md`", SKILL)
        self.assertIn("Visual ticket (prototype or appearance criterion): collect the design through "
                      "`modes/visual-ticket.md`.", SKILL)
        self.assertIn("Fire adjust <RUN_ID>", SKILL)
        self.assertIn("`modes/adjust.md`", SKILL)
        self.assertEqual(set(MODES), {"review", "correction", "autodrive", "retro",
                                      "qualification", "alternate-base", "teardown",
                                      "visual-ticket", "adjust", "ontology", "light"})

    def test_light_only_by_request_and_keeps_the_qa(self):
        text = MODES["light"]
        self.assertIn('Explicit request "Fire light for <task>"', SKILL)
        self.assertIn("5 rounds (2 with `light: yes`)", SKILL)
        for excerpt in ("Never propose or choose light on your own", "do not recruit the Planner",
                        "The isolated Developer and QA, the approval of the contract", "rounds.py light <run_dir>",
                        "`- <ISO> critique contract-rN: waived (no trigger)`, also in auto drive",
                        "record.py state <run_dir> light=no", "never goes back to light"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, text)
        self.assertEqual(ff.fields("- light: yes\n", ff.RUN_OPTIONAL_FIELDS).get("light"), "yes")

    def test_review_phase_in_the_vocabulary(self):
        self.assertPattern(SKILL, r"`phase` only uses:[^\n]*`review`")
        self.assertIn("review", ff.PHASES)
        self.assertEqual(ff.decisions('- 2026-10-24T12:00:00Z adjustment review-01: "fix F1"\n')[0].ref,
                         "review-01")

    def test_reviewer_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` is exactly[^\n]*`Reviewer`")
        text = MODES["review"]
        self.assertIn("you do not edit, commit, or run builds or tests", text)
        self.assertIn("worktree is still clean", text)

    def test_review_only_in_normal_completed_and_before_the_submission(self):
        text = MODES["review"]
        self.assertIn("`phase: completed`", text)
        self.assertIn("`mode: qualification` refuses", text)
        self.assertIn("`teardown: pending`", text)
        self.assertIn("before the handoff of the skill's stage 6", text)

    def test_review_report_has_a_fixed_form(self):
        text = MODES["review"]
        for field in ("- run:", "- review:", "- commit:", "- verdict: APPROVE"):
            with self.subTest(field=field):
                self.assertIn(field, text)
        self.assertIn("APPROVE` or `REQUEST-CHANGES", text)
        self.assertIn("`blocking` or `minor`", text)
        self.assertIn("| Id | Severity | Location | Finding | Suggestion |", text)

    def test_single_gate_and_fix_through_the_normal_round(self):
        text = MODES["review"]
        self.assertIn("adjustment review-NN", text)
        self.assertIn("approval review-NN", text)
        self.assertIn("stage 4 of the skill", text)
        self.assertIn("counts toward the skill's round limit", text)
        self.assertIn("`contract-r(N+1)`", text)
        self.assertIn("The next review only runs with a new `Fire review <RUN_ID>`", text)
        self.assertNotIn("whole range since the base", text)

    def test_fix_review_judges_only_the_fix_diff(self):
        text = MODES["review"]
        section = text.split("\n## Fix review\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`MM` is the last accepted `review`", section)
        self.assertPattern(section, r"is a fix review when the last decision in `## Decisions` for `review-MM` is "
                                    r"`adjustment review-MM`, there is at least one round opened after it, and "
                                    r"there is no `contract-r\(N\+1\)` or other decision that opens a round "
                                    r"\(`adjustment final`, guidance at the `decision` gate\) after it")
        self.assertPattern(section, r'come from the answer recorded in the `adjustment review-MM` line, expanded '
                                    r'by `review-MM.md` \(for example \"Fix all blocking\"\)')
        self.assertPattern(section, r"A QA `FAIL` inside the fix does not make it full: a fix that needed more "
                                    r"than one round because of a `FAIL` is still a fix review, because the range "
                                    r"below covers all its rounds")
        self.assertPattern(section, r"In any other case the review is full: first review, without `adjustment "
                                    r"review-MM` or without a round after it, "
                                    r"`contract-r\(N\+1\)`[^\n]*`adjustment final` or guidance at the `decision` "
                                    r"gate")
        self.assertNotIn("round opened for another reason", section)
        self.assertIn("`Fire review <RUN_ID> full` asks for the full one", section)
        self.assertIn("`<commit of review-MM.md>..<last validated commit>`", section)
        self.assertIn("only those selected in `adjustment review-MM`", section)
        self.assertPattern(section, r'literally: \"This is a fix review: you judge only two things, whether each '
                                    r'listed finding was resolved and whether the fix diff introduced a new '
                                    r'problem\. You may read the rest of the code for context, but you do not '
                                    r'raise a finding in code outside the diff, except what the fix broke\. You '
                                    r'do not reopen a finding of review-MM that was not selected\. A listed '
                                    r'finding that was not resolved comes back with the same Id and the same '
                                    r'Location as in review-MM\. The proportion lens applies only to the diff\.\"')
        self.assertIn("`- scope: fix review-MM`", section)
        self.assertIn("The other literal phrases of the request hold as in the full review", section)

    def test_fix_review_applies_in_autodrive_and_normal_fire(self):
        text = MODES["review"]
        auto = text.split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"`review-\(NN\+1\)`\) starts on its own, without a new `Fire review`, fix or "
                                 r"full by the rule")
        self.assertNotIn("over the whole range since the base", auto)
        self.assertPattern(text, r"The next review only runs with a new `Fire review <RUN_ID>`; it is a fix "
                                 r"review or a full one")
        stages = text.split("## Stages", 1)[1].split("## Answers to the gate", 1)[0]
        self.assertIn("Decide whether it is a fix review or a full one", stages)
        self.assertPattern(stages, r"`scope` is present and `fix review-MM`, with the `MM` of the `next action` "
                                   r"record, if it is a fix review, and absent if it is full")
        self.assertPattern(stages, r"write `phase: review` and `next action: await Reviewer review-NN \(fix "
                                   r"review-MM\)` or `await Reviewer review-NN \(full\)`\. This record is the "
                                   r"decision: stage 4, the re-ask and the resume read it, they do not recompute "
                                   r"it; a record without the parenthesis \(old run\) counts as full")
        self.assertIn("reuses a valid `review-NN.md` (according to the `next action` record)", text)
        self.assertIn("Fire review <RUN_ID> full", SKILL)

    def test_review_template_carries_optional_scope_after_the_commit(self):
        template = MODES["review"].split("## Template", 1)[1].split("## Limits", 1)[0]
        self.assertIn("- commit: <full reviewed sha>\n- scope: fix review-MM\n- verdict: APPROVE", template)
        self.assertPattern(template, r"`scope` only in a fix review[^\n]*the full review does not carry the field")

    def test_review_limits_say_what_the_fix_review_stops_seeing(self):
        limits = MODES["review"].split("## Limits", 1)[1]
        self.assertPattern(limits, r"The fix review does not see what the fix diff does not touch[^\n]*only shows "
                                   r"up if the fix broke it visibly; the full QA and the gate are the safety net")

    def test_correction_starts_from_a_delivered_and_dismantled_origin(self):
        text = MODES["correction"]
        self.assertIn("- mode: correction", text)
        self.assertIn("- origin: <origin RUN_ID>", text)
        self.assertIn("`teardown: done`", text)
        self.assertIn("`git merge-base --is-ancestor`", text)
        self.assertIn("more than one eligible origin", text)
        self.assertIn("no live run of the ticket", text)

    def test_correction_adopts_only_the_origin_branch_without_divergence(self):
        self.assertIn("The only existing branch Fire adopts", SKILL)
        text = MODES["correction"]
        self.assertIn("same SHA as `origin/<branch>`", text)
        self.assertIn("without `-b`", text)
        self.assertIn("never create a new branch", text)
        self.assertIn("origin's `base`", text)

    def test_correction_advances_local_branch_behind_the_remote(self):
        # After the delivery, someone else may publish on the branch (the merge of the base done in testing,
        # for example). A local one behind the remote moves forward; only a divergence pauses.
        text = MODES["correction"]
        self.assertIn("an ancestor of `origin/<branch>`", text)
        self.assertIn('`git -C "<repo>" branch -f "<branch>" "origin/<branch>"`', text)
        self.assertIn("commit that is not in `origin/<branch>`", text)

    def test_correction_is_classified_by_the_contract_gate(self):
        text = MODES["correction"]
        for case in ("Covered by the contract", "Outside the contract", "Not reproducible in the repository"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn('The "approve" of the contract is the human decision on that framing', text)
        self.assertIn("write the failing test", text)
        for line in ("- framing: covered", "- framing: outside-contract", "- framing: not-reproducible"):
            with self.subTest(line=line):
                self.assertIn(f"`{line}`", text)
        self.assertIn("A correction contract without any of these lines is a check failure", text)

    def test_correction_is_delivered_by_the_idempotent_submission(self):
        text = MODES["correction"]
        self.assertIn("The handoff is the one of the skill's stage 6, through the profile's `handoff`", text)
        self.assertIn("the publication takes the new commits to the same branch", text)
        self.assertIn("reuses the open MR", text)
        self.assertIn("Do not push, open an MR, comment on the issue or ticket", text)

    def test_adjustment_requires_a_completed_run_that_can_be_dismantled(self):
        text = MODES["adjust"]
        for literal in ("`phase: completed`", "`teardown: pending`", "clean `HEAD`",
                        "`mode: qualification`", "`runid` gate"):
            with self.subTest(literal=literal):
                self.assertIn(literal, text)
        self.assertIn("refuses without changing the run", text)
        self.assertIn("`teardown: done`: point to `Fire fix <TICKET>`", text)
        self.assertIn("outside `completed`: point to the resume", text)

    def test_adjustment_refuses_without_discarding_or_ordering_terminal_resume(self):
        text = MODES["adjust"]
        self.assertIn("the human's changes stay as they are", text)
        self.assertIn("except in `closed`, which has no delivery to adjust", text)
        self.assertIsNotNone(AutodriveContractTest.__doc__)

    def test_adjustment_records_the_decision_without_a_new_ref(self):
        text = MODES["adjust"]
        self.assertIn('`- <ISO> adjustment contract-rN [adjustment]: "<text on one line>"`', text)
        self.assertIn("`--gate adjustment`", text)
        self.assertIn("**Adjustment in progress:** `## Decisions` has an `[adjustment]` line and the phase is "
                      "not terminal", text)

    def test_adjustment_classifies_and_observable_goes_through_the_contract(self):
        text = MODES["adjust"]
        self.assertIn("When in doubt, path A", text)
        self.assertIn("`fire-<RUN_ID>-planner-r(N+1)`", text)
        for case in ("Covered by the contract", "Outside the contract", "Not reproducible in the repository"):
            with self.subTest(case=case):
                self.assertIn(case, text)
        self.assertIn("write the failing test", text)
        self.assertIn("The `approval execution` already recorded still holds", text)

    def test_adjustment_respects_the_round_limit(self):
        self.assertIn("Limit already reached: the `limit` gate comes before opening the round", MODES["adjust"])

    def test_stage_6_offers_adjustment_and_correction_points_to_it(self):
        step4_text = SKILL.split("### 6. Complete the validated delivery")[1].split("## Alternate base")[0]
        self.assertIn("`Fire adjust <RUN_ID>`", step4_text)
        self.assertIn("An origin with `teardown: pending` points to `Fire adjust <RUN_ID>`", MODES["correction"])
        self.assertNotIn("An origin with `teardown: pending` first asks for `Fire teardown", MODES["correction"])

    def test_abandoned_adjustment_returns_to_completed(self):
        text = MODES["adjust"]
        self.assertIn("Closing or rejecting at a gate of the adjustment writes `phase: completed`, never `closed`", text)
        self.assertIn("commits above the `last validated commit`", text)
        self.assertIn("stage 6, steps 2 to 4", text)
        self.assertIn('the "approve" goes on to stage 4', text)

    def test_resume_reads_the_adjustment_mode(self):
        resume = SKILL.split("## Resume and answers")[1]
        self.assertIn("adjustment in progress", resume)
        self.assertIn("`modes/adjust.md`", resume)

    def test_skill_stays_self_contained(self):
        self.assertIn("Fire is self-contained", SKILL)
        self.assertIn("not even as a fallback", SKILL)


class FireQaVerifyContractTest(unittest.TestCase):
    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"pattern missing: {pattern}")

    def step1_text(self):
        return SKILL.split("### 5. Validate: QA")[1].split("\n2. Run `python3 <skill>/scripts/rounds.py qa "
                                                          "<run_dir>`")[0]

    def test_canonical_gate_only_runs_in_the_review_before_the_reviewer(self):
        stage4 = SKILL.split("### 4. Round: Developer")[1].split("### 5.")[0]
        step1_text, stages = self.step1_text(), MODES["review"].split("## Stages")[1].split("## Quick fix")[0]
        self.assertIn("The profile's `gate` does not run here: it belongs to the review (`modes/review.md`), and "
                      "the `PASS` does not depend on it.", step1_text)
        self.assertIn("It does not run the canonical gate, which is left for the review", stage4)
        self.assertNotIn("step.py gate <run_dir>`", stage4 + step1_text)
        self.assertNotIn("gate rNN", stage4 + step1_text)
        self.assertNotIn("justified diagnosis", SKILL)
        review = (Path(__file__).resolve().parents[1] / "skills/fire" / "modes/review.md").read_text()
        # second opening of `decision` in the same round: new key, otherwise the record returns "already written" or exits with 2
        self.assertIn("key `gate-rNN-K`", review)
        self.assertIn("`K` is the number of `gate` lines already in `pilot.md` plus 1", review)
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        self.assertNotIn("`step.py build` runs the gate", (root / "adapters/claude-code.md").read_text())
        self.assertNotIn("offered as optional", (root / "modes/adjust.md").read_text())
        self.assertLess(stages.index("python3 <skill>/scripts/step.py gate <run_dir>"),
                        stages.index("recruit `fire-<RUN_ID>-reviewer-NN`"))
        for excerpt in ("It is the only time Fire runs it", "in the background if it exceeds the host's time "
                                                             "limit",
                       "`<run_dir>/evidence/rNN-gate-orchestrator.txt`", "`- <ISO> gate rNN: <code>`",
                       "Already recorded for the same `HEAD`, it does not run again.", "`failed` does not pause",
                       "Exit 2: `awaiting-decision` with the `reason:`."):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, stages)
        self.assertIn("On resume and on the new request to QA, run `python3 <skill>/scripts/step.py build "
                      "<run_dir>` again, with the `--report` accepted in the round: with the note `build rNN: "
                      "rounds.py 0` it does not repeat `rounds.py build`", step1_text)
        self.assertIn("the profile's `test` instruction, with the placeholders replaced", step1_text)

    def test_sensitive_contract_goes_to_the_human_in_autodrive(self):
        section = MODES["autodrive"].split("## Sensitive contract\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("the `contract` gate belongs to the human", section)
        self.assertIn("`next action: sensitive contract gate: <files>`", section)
        self.assertIn("without `(pilot)` and without a `gate` line in the journal", section)
        self.assertIn("rounds.py sensitive <run_dir>", SKILL)
        self.assertIn("`next action: sensitive contract gate: …`", MODES["autodrive"].split("## Resume", 1)[1])

    def test_quick_fix_waives_the_fire_stages(self):
        section = MODES["review"].split("## Quick fix")[1].split("\n## ")[0]
        for excerpt in ("opens no round and does not count toward the limit", "does not go back to QA", "does not revise the contract",
                       "does not ask the human or the Pilot", "assemble <run_dir> Developer --variant gate",
                       "step.py gate <run_dir> --fix", "exits with 1 after the second",
                       "`- <ISO> quick fix rNN: <previous SHA>..<HEAD>`", "`decision` gate", "--rerun",
                       "Close writes `phase: completed`, without a handoff"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*quick fix of the gate blocked or exhausted")
        self.assertIn("citing `review-NN` or `quick fix`", SKILL)
        auto = MODES["review"].split("## Auto drive")[1]
        self.assertIn("without that line, the resume would take the gate as already answered", auto)

    def test_gate_edges_in_the_review(self):
        root = Path(__file__).resolve().parents[1] / "skills/fire"
        review, autodrive, teardown = ((root / f"modes/{m}.md").read_text() for m in ("review", "autodrive", "teardown"))
        self.assertIn("without Record erratum", review)
        self.assertIn("Any other exit 2 (`HEAD` that does not descend from the validated one, worktree changed "
                      "by the gate, wrong phase): step 3, with the `reason:`", review)
        self.assertLess(autodrive.index("Without a failure, first run `rounds.py submit <run_dir>`"),
                        autodrive.index("- Options on success:"))
        self.assertIn("gate-rNN-fix-K.md", teardown)
        self.assertIn("`developer-rNN-gate-K.md`", SKILL)
        # the qualification is not reviewable: the exception comes before the submission command
        self.assertLess(SKILL.index("In `mode: qualification`, without submission"), SKILL.index("The submission requires "
                                                                                        "a review: run"))

    def test_handoff_only_after_the_verified_submission(self):
        step4_text = SKILL.split("### 6. Complete the validated delivery")[1].split("\n4. ")[1].split("\n## ")[0]
        self.assertLess(step4_text.index("rounds.py submit <run_dir>"), step4_text.index("show its text"))
        self.assertIn("do not show a handoff or a publishing instruction, whatever the `handoff`", step4_text)
        self.assertIn("run `rounds.py submit <run_dir>` again: an exit other than 0 keeps the gate open", MODES["autodrive"])

    def test_qa_request_forbids_running_the_gate(self):
        qa = REQUESTS["qa"]
        self.assertIn("the prohibition on running the canonical gate", self.step1_text())
        self.assertIn("Do not run the canonical gate: the Orchestrator runs it in the review.", qa)
        self.assertIn("including the existing suites that exercise the changed files", qa)
        self.assertIn("A failure that does not come from the change is a `FAIL` whose symptom starts with "
                      "`baseline:`", qa)
        self.assertNotIn("gate-orchestrator", qa)

    def test_command_template_does_not_induce_a_zero_count(self):
        self.assertIn("- <command> → <exit code>; <N tests run, only when the command runs tests>", REQUESTS["qa"])
        self.assertNotIn("- <command> → <exit code>; <N tests run>\n", REQUESTS["qa"])

    def test_formal_pass_does_not_depend_on_the_gate(self):
        step2_text = SKILL.split("2. Run `python3 <skill>/scripts/rounds.py qa <run_dir>`")[1].split("\n3. ")[0]
        step3_text = SKILL.split("\n3. `result: formal defect`")[1].split("\n4. ")[0]
        self.assertIn("no mention of zero tests; clean worktree", step2_text)
        self.assertNotIn("gate", step2_text + step3_text)

    def test_qa_resume_checks_the_build_without_the_gate(self):
        resume = SKILL.split("## Resume and answers")[1]
        self.assertIn("before the request to QA, run `step.py build <run_dir>` (with the accepted `--report`) "
                      "again: it does not repeat `rounds.py build` and checks that the `HEAD` is the commit the "
                      "build accepted; otherwise, it exits 2: `awaiting-decision`.", resume)

    def test_fingerprint_defines_the_second_attempt(self):
        self.assertIn("one line per failure: `E<n>: <name of the test or check that failed>: <observable "
                      "symptom>`", REQUESTS["qa"])
        self.assertIn("baseline failure: `baseline: <command>: <log excerpt>`", REQUESTS["qa"])
        self.assertPattern(SKILL, r"The fingerprint of a failure is the line of `## Symptom` up to the second `: `")
        self.assertPattern(SKILL, r"the script marks the one that already appeared in an earlier `FAIL`\. A "
                                  r"marked fingerprint, or a symptom equivalent to one of an earlier round \(the "
                                  r"equivalence is your call\), is the second attempt at the same fix")

    def test_verify_baseline_failure_goes_to_the_human(self):
        self.assertIn("symptom starts with `baseline:`", SKILL)
        self.assertPattern(SKILL, r"A baseline or environment `FAIL` also calls for a decision")

    assertPattern = FireProcessContractTest.assertPattern


class FireContractDesignOntologyTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_contract_template_has_the_three_sections_in_order(self):
        template = REQUESTS["planner"]
        self.assertPattern(template, r"## Out of scope\n## Design\n\{\{#ontology\}\}## Ontology\n\{\{/ontology\}\}## Knowledge\n## Files")
        for line in ("- creates: <id>", "- changes: <id>", "- retires: <id>", "- terms: <Name>", "- unavailable at base",
                      "- adr: <path>", "- document: <path>"):
            self.assertIn(line, template)

    def test_design_triggers_in_a_closed_list_and_recorded(self):
        self.assertIn("Triggers of `## Design` (closed list)", SKILL)
        for trigger in ("`<database_trigger>`", "`sync`", "`security`", "`cross-module`",
                        "`ontology`", "`human`"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, SKILL)
        self.assertIn("- design trigger: none", SKILL)
        self.assertIn("- design trigger: <triggers separated by commas>", SKILL)
        self.assertIn("With a trigger, `## Design` is required", SKILL)

    def test_base_resolved_in_stage_2_before_the_contract(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertLess(stage2.index("fetch -q origin"), stage2.index("request.py assemble <run_dir> Planner"))
        self.assertIn("base: <base> @ <full SHA>", stage2)
        self.assertIn("do not `fetch` or recompute the base", stage2)
        self.assertIn("contract revision", stage2)
        self.assertIn("does not overwrite it", stage2)

    def test_stage_3_creates_worktree_from_the_recorded_sha_without_fetch(self):
        stage3 = SKILL.split("### 3. Prepare the worktree")[1].split("### 4.")[0]
        self.assertNotIn("fetch", stage3)
        self.assertIn("SHA recorded in `base` in stage 2", stage3)
        self.assertIn("worktree add -b", stage3)
        self.assertIn("step.py worktree <run_dir>", stage3)

    def test_planner_request_reads_the_base_with_show_and_grep(self):
        template = REQUESTS["planner"]
        self.assertIn("git -C {{repository}} show {{sha}}:<path>`, starting with `AGENTS.md` or `CLAUDE.md`", template)
        self.assertIn("git -C {{repository}} show {{sha}}:_docs/ontology/README.md", template)
        self.assertIn("git -C {{repository}} show {{sha}}:{{ontology_index}}", template)
        self.assertNotIn("ontology-index.json", template)
        self.assertIn("git -C {{repository}} grep -i <word> {{sha}} -- {{ontology_domain}}`", template)
        self.assertIn("Never use the working tree of the main checkout", template)

    def test_planner_request_requires_rules_outside_expectations(self):
        template = REQUESTS["planner"]
        for excerpt in ("each requirement once in Intent or Context", "Each expectation references its origin",
                       "clarify the requirement before the approval", "Keep validation scenarios and scripts for "
                                                                      "Expectations",
                       "the Developer does not receive Expectations"):
            self.assertIn(excerpt, template)

    def test_step_4_checks_design_trigger_and_knowledge(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        step4_text = stage2.split("4. Check the file:")[1].split("5.")[0]
        self.assertIn("- design trigger:", step4_text)
        self.assertIn("`none` or a list only of triggers from the closed list", step4_text)
        self.assertIn("`## Design` other than `-` when there is a trigger", step4_text)
        self.assertIn("every path of `## Knowledge` covered by `## Files`", step4_text)
        self.assertIn("Planner did not deliver contract-rN", step4_text)

    def test_step_4_has_a_single_planner_retry(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        step4_text = stage2.split("4. Check the file:")[1].split("\n5.")[0]
        self.assertIn("a single new request to the Planner", step4_text)
        self.assertIn("output `contract-r(N+1).md`", step4_text)
        self.assertIn("with the value read and the expected format", step4_text)
        self.assertIn("at most one retry", step4_text)
        self.assertIn("only the documentation destinations, without free text", REQUESTS["planner"])

    def test_contract_gate_shows_design_ontology_trigger_and_critique(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertIn("a summary of `## Design`", stage2)
        self.assertIn("Present `## Ontology` at the `contract` gate", ONTOLOGY)
        self.assertIn("`design trigger`", stage2)
        self.assertIn("summary of the critique", stage2)

    def test_changing_ontology_or_knowledge_after_approval_reopens_the_contract(self):
        self.assertPattern(
            SKILL,
            r"Changing `## Knowledge` after the approval.{0,160}contract-r\(N\+1\)`",
        )
        self.assertIn("Changing it after the approval is a change of behavior or scope", ONTOLOGY)


class FireCriticContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critic_is_a_read_only_role(self):
        self.assertPattern(SKILL, r"`role:` is exactly[^\n]*`Critic`")
        self.assertIn("| Critic | Reads the ticket, contract and repository at the base; points out flaws of the "
                      "contract; changes nothing.", SKILL)
        self.assertIn("You only read: you do not edit, commit, or run builds or tests.", SKILL)
        self.assertIn("fire-<RUN_ID>-critic-rN", SKILL)
        self.assertIn("Critic-rN=<name>", SKILL)
        self.assertIn("Critic-rN=dismissed=<name>", SKILL)

    def test_critique_only_with_trigger_and_isolated_context(self):
        self.assertIn("only when `design trigger` is not `none`", SKILL)
        self.assertIn("critique contract-rN: not run: isolated_context", SKILL)
        self.assertIn("`phase: critique`", SKILL)
        self.assertIn("does not, by itself, fire the trigger", SKILL)
        self.assertIn("no expectation may introduce a hidden requirement, even without a Critic", SKILL)

    def test_critique_phase_in_the_vocabulary(self):
        self.assertPattern(SKILL, r"`phase` only uses:[^\n]*`critique`")
        self.assertIn("critique", ff.PHASES)

    def test_critique_template_and_acceptance(self):
        for field in ("# Critique contract-rN", "- verdict: READY", "## Understanding",
                      "| Id | Type | Severity | Where | Source |", "## Readiness"):
            with self.subTest(field=field):
                self.assertIn(field, SKILL)
        self.assertIn("`READY` or `REVISE`", SKILL)
        for kind in ("`premise`", "`contradiction`", "`edge-case`", "`hidden-requirement`",
                     "`ontology`", "`unverifiable`", "`weak`"):
            with self.subTest(kind=kind):
                self.assertIn(kind, SKILL)
        self.assertIn("`hidden-requirement` only appears as `blocking`", SKILL)
        self.assertIn("`REVISE` brings at least one finding", SKILL)
        self.assertIn("contract-rN-critique-retry.md", SKILL)

    def test_critic_looks_for_a_wrong_implementation_that_passes(self):
        self.assertPattern(SKILL, r"`weak` is an expectation a wrong implementation also satisfies[^\n]*without that "
                                  r"support, it is not a finding")
        self.assertPattern(REQUESTS["critic"], r"simplest wrong implementation[^\n]*precondition so strong[^\n]*`weak` "
                                               r"finding[^\n]*in Intent or Context, which the Developer reads")

    def test_contract_without_expectation_id_outside_it_before_the_gate(self):
        # Regression: contract-r2 cited E<n> in Decisions and gaps; inputs.py only refused it
        # after the approval and the worktree, at the `decision` gate.
        stage2 = SKILL.split("### 2. Derive")[1].split("### 3.")[0]
        self.assertIn("Outside Expectations, do not cite the IDs `E<n>`, not even when answering a finding that "
                      "cites them", REQUESTS["planner"])
        step4_text = stage2.split("4. Check the file")[1].split("5. Contract critique")[0]
        self.assertIn("`python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md` exits with 0", step4_text)
        step5_text = stage2.split("5. Contract critique")[1].split("6. Inspect local refs")[0]
        self.assertIn("with the reminder not to cite `E<n>` outside Expectations even when the finding cites it", step5_text)

    def test_critique_capped_at_two_and_outside_the_round_limit(self):
        self.assertIn("At most 2 critiques per presentation of the `contract` gate", SKILL)
        self.assertIn("Critiques do not count in the limit of 5 rounds", SKILL)
        self.assertIn("residual findings", SKILL)

    def test_critic_request_does_not_carry_the_planner_history(self):
        self.assertIn("Never send the Planner's history, answers or request text", SKILL)

    def test_adjusting_with_a_blocking_finding_opens_a_new_contract(self):
        self.assertIn("critique contract-rN: REVISE → contract-r(N+1)", SKILL)
        self.assertIn("`Adjust` as the recommended one", SKILL)

    def test_limit_records_that_the_critique_does_not_prove_the_contract(self):
        self.assertIn("The critique does not prove the contract", SKILL)
        self.assertIn("does not promise an adversarial review", SKILL)

    def test_resume_in_contract_or_critique_phase(self):
        resume = SKILL.split("Resuming from `paused` or from a crash:")[1]
        self.assertIn("In `phase: contract` or `critique`: a contract or critique with a valid report on disk is "
                      "not requested again", resume)
        self.assertIn("single retry of the matching step of stage 2, with a new output", resume)


class FireKnowledgeContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_developer_receives_the_three_sections(self):
        stage4 = SKILL.split("### 4. Round: Developer")[1].split("### 5.")[0]
        template = REQUESTS["developer"]
        for section in ("`## Design`", "{{#ontology}}", "`## Knowledge`"):
            with self.subTest(section=section):
                self.assertIn(section, template)
        self.assertIn("without the Expectations section", stage4)
        for excerpt in ("current documentation destination", "test_<id>__<scenario>", "format of the neighboring "
                                                                               "documents"):
            self.assertIn(excerpt, template)

    def test_acceptance_requires_knowledge_in_the_diff(self):
        self.assertPattern(
            SKILL,
            r"diff `<base>\.\.HEAD` only in `## Files` and with every path of `## Knowledge`",
        )

    def test_review_lens_gains_ontology_and_knowledge_questions(self):
        text = MODES["review"]
        self.assertIn("did behavior change without an axiom created or changed", text)
        self.assertIn("an axiom changed without a criterion that justifies it", text)
        self.assertIn("a decision in `## Design` without a destination in `## Knowledge`", text)

    def test_correction_inherits_sections_and_critique_from_the_origin(self):
        text = MODES["correction"]
        self.assertIn("inherits `## Design`, `## Ontology` and `## Knowledge`", text)
        self.assertIn("starts from the origin's contract", text)
        self.assertIn("does not overwrite the correction's base", text)

    def test_final_summary_lists_ontology_and_knowledge(self):
        self.assertIn("known risks, the documents of `## Knowledge`", SKILL)
        self.assertIn("The summary carries the declared `## Ontology`", ONTOLOGY)


class FireOntologyContractTest(unittest.TestCase):
    assertPattern = FireProcessContractTest.assertPattern

    def test_critique_without_trigger_leaves_a_note(self):
        step5_text = SKILL.split("5. Contract critique")[1].split("6. Inspect local refs")[0]
        self.assertIn("`- <ISO> critique contract-rN: waived (no trigger)`", step5_text)
        self.assertIn("the note of waived or not run", SKILL)

    def test_ontology_detected_from_the_base_not_the_checkout(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("2. Write `contract:")[0]
        self.assertIn("With `ontology: yes` in the profile, read `modes/ontology.md` now", stage2)
        step1_text = ONTOLOGY.split("## Stage 2")[1].split("## Stage 4")[0]
        self.assertIn("never through the checkout", step1_text)
        self.assertIn("cat-file -e <SHA>:ontologia.json", step1_text)
        self.assertNotIn("ontology-tools", step1_text)
        self.assertIn("show <SHA>:Makefile` has the line `ontology-diff:`", step1_text)
        self.assertIn("`- <ISO> ontology: unavailable at base`", step1_text)

    def test_contract_with_axiom_covers_the_index_in_files(self):
        self.assertPattern(
            ONTOLOGY,
            r"with `creates`, `changes` or `retires`, `## Files` covers the base's index \(the `indice` field of "
            r"`ontologia\.json` at the SHA.{0,80}ontology-retirements\.json` with `retires`",
        )

    def test_developer_receives_the_ingestion_rule(self):
        template = REQUESTS["developer"]
        self.assertIn("`{{ontology_domain}}/<BC>/`, followed by `make ontology-index`", template)
        self.assertIn("`make ontology-retire ID=<id> REASON=<reason> TICKET=<ticket>`", template)

    def test_acceptance_by_set_equality_per_operation(self):
        stage4 = ONTOLOGY.split("## Stage 4")[1].split("## Stage 6")[0]
        self.assertIn("`make -s ontology-diff BASE=<base SHA>` in the worktree", stage4)
        self.assertIn("each set equals what the matching operation declares", stage4)
        for pair in ("`creates` with `created`", "`changes` with `changed`", "`retires` with `retired`",
                     "`terms` with `terms_changed`"):
            self.assertIn(pair, stage4)
        self.assertNotIn("the union of `created`", stage4)
        self.assertIn("empty when `## Ontology` is `-`", stage4)
        self.assertIn("cites each ID outside what was declared, or declared and not delivered", stage4)

    def test_base_without_fingerprint_turns_off_the_check(self):
        stage4 = ONTOLOGY.split("## Stage 4")[1].split("## Stage 6")[0]
        self.assertPattern(
            stage4,
            r"`fingerprints_in_base: false`, the check does not hold.{0,200}without treating the delivery as "
            r"invalid",
        )

    def test_qa_uses_the_axiom_test_as_evidence(self):
        self.assertIn("with the test `test_<id>__*` run by you", REQUESTS["qa"])
        self.assertNotIn("make verify", REQUESTS["qa"])

class FireProjectContractTest(unittest.TestCase):

    def test_selection_uses_the_script_and_the_project_gate(self):
        self.assertIn("python3 <skill>/scripts/step.py open --cwd <current directory>", SKILL)
        self.assertIn("Exit 2 with `reason: identity unavailable`: pause before creating files", SKILL)
        self.assertIn("Exit 2 without a `reason:` line (usage error)", SKILL)
        self.assertNotIn("without `candidates:` (identity unavailable)", SKILL)
        self.assertIn(
            "| `project` | project profile without a selection | one option per candidate profile, with the "
            "profile's `repository` in the description | none |",
            SKILL,
        )
        self.assertIn("Fire for <task> in <project>", SKILL)

    def test_stage_1_uses_open_and_teardown_keeps_the_recipe(self):
        stage1 = SKILL.split("### 1. Collect")[1].split("### 2.")[0]
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertNotIn("ioreg -rd1", stage1)
        self.assertIn("exit 2 with `reason: identity unavailable` pauses before creating files", stage1)
        # the skill installed as a plugin is not in a git repository: nothing may depend on its root
        for script in SCRIPTS.glob("*.py"):
            self.assertNotIn("--show-toplevel", script.read_text(), script.name)
        identity = "`python3 <skill>/scripts/step.py identity`"
        self.assertIn(f"Run {identity} and compare the `identity:` line with the manifest", TEARDOWN)
        # the correction does not run the selection, so it does not run `open`
        self.assertIn(f"get the identity and the `plugin` field with {identity}; if it is unavailable, pause before creating files", MODES["correction"])
        resume = SKILL.split("## Resume and answers")[1].split("## Limits")[0]
        self.assertIn(f"Recompute the identity with {identity}; an unavailable identity pauses, as in stage 1.", resume)
        self.assertIn("the same `environment` identity as the run, as on resume", MODES["review"])

    def test_selection_freezes_the_profile(self):
        self.assertIn("python3 <skill>/scripts/project.py freeze <profile> <run_dir>", SKILL)
        self.assertIn("never in the skill's file; the run never changes project", SKILL)
        self.assertIn("Exit 2 (copy missing, invalid or with a name different from the note", SKILL)

    def test_live_run_belongs_to_the_project_of_the_request(self):
        activation = SKILL.split("## Activation")[1].split("## Conventions")[0]
        for excerpt in ("first select the project of the request", "in `$FIRE_OUT/<TICKET>/` of that project",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "a run with an exit other than 0 stays out of the selection, cited to the human with the "
                       "`reason:` line",
                       "in this search, the selection only filters the runs by project, without asking for "
                       "approval of commands"):
            self.assertIn(excerpt, activation)
        self.assertIn("stage 1 reuses the chosen profile", activation)
        self.assertNotIn("stage 1 reuses that selection", activation)
        self.assertIn("| `runid` | choice between eligible runs | one option per run, with project, phase and "
                      "date", SKILL)

    def test_copy_before_run_md_and_note_with_origin(self):
        selection = SKILL.split("## Project selection")[1].split("## Platform")[0]
        self.assertIn("and before writing `run.md`, freeze the profile with", selection)
        self.assertIn("`- <ISO> project: <name> from <path of the copied profile>`", selection)
        self.assertIn("After writing `run.md`, confirm with `python3 <skill>/scripts/project.py run <run_dir>`", selection)
        self.assertNotIn("the line `- <ISO> project: <name>`.", SKILL)

    def test_resume_and_teardown_validate_the_run_profile(self):
        resume = SKILL.split("## Resume and answers")[1].split("Human answer")[0]
        step1_text = TEARDOWN.split("\n1. ")[1].split("\n2. ")[0]
        for text in (resume, step1_text):
            self.assertIn("`python3 <skill>/scripts/project.py run <run_dir>`", text)
        self.assertIn("an exit other than 0 and a terminal current phase (`completed` or `closed`): write "
                      "nothing, only report the `reason:` line and stop", resume)
        self.assertIn("in a non-terminal phase, write `phase: paused` with the `reason:` line in `next action` "
                      "and stop", resume)
        self.assertIn("an exit other than 0 refuses the teardown without changing anything", step1_text)
        self.assertNotIn("exit 2", resume + step1_text)
        self.assertNotIn("(or the legacy profile)", SKILL)

    def test_repository_and_key_come_from_the_profile(self):
        self.assertIn("`repository` = the profile's `repository`", SKILL)
        self.assertNotIn("Check PROJ-n and repository", SKILL)

    def test_stage_1_resume_and_gate_bind_the_profile(self):
        stage1 = SKILL.split("### 1. Collect")[1].split("### 2.")[0]
        step2_text = stage1.split("\n2. ")[1].split("\n3. ")[0]
        self.assertIn(
            'Before creating `<run_dir>`, select the project; right after, and before writing `run.md`, freeze '
            'the profile (see "Project selection").',
            step2_text,
        )
        self.assertIn("Discover the model profiles through the adapter", stage1)
        self.assertNotIn("Discover profiles through the adapter", SKILL)
        selection = SKILL.split("## Project selection")[1].split("## Host qualification")[0]
        self.assertIn(
            "Exit 2 without a `reason:` line (usage error) or an exit other than 0 and 2: show the script's "
            "output and pause without creating the run. With the choice, run it again with `--name <chosen>`",
            selection,
        )
        self.assertIn(
            "is an inconsistent run: the resume pauses and the teardown refuses, without changing anything else.",
            selection,
        )
        resume = SKILL.split("## Resume and answers")[1].split("Human answer")[0]
        self.assertIn("With exit 0, read `run.md`, the profile of the `profile:` line and the profile's platform", resume)
        self.assertIn("The resume does not change the run's project: it comes from `project.py run`.", resume)

    def test_skill_without_demo_ios_literals(self):
        LITERALS = ("demo-ios-fire", "DemoApp.xcodeproj", "sim-gate-delete",
                    "Swift e Foundation", "func test[", "`develop`", "origin/main",
                    "make verify SIMULATOR_DEVICE", "base: main @", "`realm`",
                    "make <alvo>", "'*Tests*'", "feat/PROJ-123")
        for name, text in (("SKILL", SKILL), ("qualification", QUALIFICATION), ("teardown", TEARDOWN),
                            ("alternate-base", ALTERNATE_BASE)):
            for literal in LITERALS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_skill_cites_the_profile_fields(self):
        references = (
            "<FIRE_WORKTREE_ROOT>/<worktree_prefix>-<TICKET>",
            "- base: <base> @ <full sha>",
            "- branch: <feature_branch>/PROJ-123-slug",
            "- proposed branch: <feature_branch>/PROJ-123-slug",
            "`<bug_branch>/` for a task with `- type: Bug` in `ticket.md`, `<feature_branch>/` for the others",
            "`test_pattern` and `test_paths`",
            "the profile's `test` instruction",
            "profile's `gate`",
            "or a branch listed in `forbidden_bases`",
            "`<database_trigger>` (database migration with risk of data loss)",
        )
        for reference in references:
            with self.subTest(reference=reference):
                self.assertIn(reference, SKILL)

        for reference, text in (
            ("A branch listed in `forbidden_bases` is refused.", ALTERNATE_BASE),
            ("with `teardown` other than `-`, run it with `{WORKTREE}` replaced by the worktree", TEARDOWN),
        ):
            with self.subTest(reference=reference):
                self.assertIn(reference, text)

    def test_skill_reads_the_platform(self):
        for excerpt in (
            "`<skill>/platforms/<platform>.md`, with `<platform>` from the run's profile",
            "The platform is not copied to `<run_dir>`",
            "A missing platform file pauses stage 3 before creating resources and refuses the teardown without "
            "changing anything",
            "in the teardown, tell it to the human without writing",
            "With exit 0, read `run.md`, the profile of the `profile:` line and the profile's platform, and check",
            "reading of the repository and the platform's `## Preflight`.",
            "Create the resources of the platform's `## Resources`, in its order",
            "the other `{...}` placeholders stand for what the platform's `## Resources` defines",
        ):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, SKILL)
        self.assertIn("follow the platform's `## Teardown`.", TEARDOWN)

    def test_skill_and_modes_without_platform_literals(self):
        LITERALS = ("xcrun", "xcodebuild", "simctl", "DerivedData", "deriveddata", "WorkspacePath", "xcodeproj",
                    "iPhone", "FIRE_SIM_DEVICE", "runtime", "simulator", "Simulador", "{SIMULATOR}", "No demo-ios")
        for name, text in (("SKILL", SKILL), ("correction", MODES["correction"]), ("review", MODES["review"]),
                            ("qualification", QUALIFICATION), ("teardown", TEARDOWN),
                            ("alternate-base", ALTERNATE_BASE)):
            for literal in LITERALS:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(literal, text)

    def test_adapters_without_platform_tools(self):
        for host, text in ADAPTER_FILES.items():
            for literal in ("xcodebuild", "xcrun", "simctl", "CoreSimulatorService"):
                with self.subTest(host=host, literal=literal):
                    self.assertNotIn(literal, text)
        for host in ("claude-code",):
            self.assertIn("`tools` of the project's platform", ADAPTER_FILES[host])

    def test_profile_stack_goes_in_with_its_own_number(self):
        stack = (ROOT / "tests/fixtures/projects/demo-ios.md").read_text().split("## Stack\n")[1]
        lines = [line for line in stack.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("3. "), lines[0])
        self.assertTrue(lines[1].startswith("4. "), lines[1])
        stage4 = SKILL.split("### 4. Round: Developer")[1].split("### 5.")[0]
        self.assertIn("2. What the project already has: look for an extension, helper, component or service "
                      "before creating another.\n{{stack}}\n5. A package the project already declares.", REQUESTS["developer"])
        self.assertIn("the two lines of `## Stack`", stage4)
        self.assertNotIn("line 3 of", SKILL)
        self.assertNotIn("line 4 of", SKILL)

    def test_field_rule_excludes_repository_and_name(self):
        selection = SKILL.split("## Project selection")[1].split("## Host qualification")[0]
        self.assertIn("every profile field cited in this skill, as `<field>` or by name (for example, \"the "
                      "profile's `test`\"), except `<repository>` and `<name>`, is the value in "
                      "`<run_dir>/project.md`", selection)
        self.assertNotIn("every `<field>` cited in this skill", SKILL)
        self.assertIn("`<repository>` is the `repository:` of `run.md`", selection)
        self.assertIn("`<name>` follows the context", selection)

    def test_project_gate_shows_reason_and_repository_of_each_candidate(self):
        selection = SKILL.split("## Project selection")[1].split("## Host qualification")[0]
        self.assertIn(
            "The gate shows the script's `reason:` line and, in each option, the `repository` of the candidate "
            "profile, from the script's `candidate:` line.",
            selection,
        )
        self.assertIn(
            "the current directory has no profile; choosing <X> runs in <repository of X>",
            selection,
        )

    def test_fire_projects_points_to_the_harness_profiles_folder(self):
        selection = SKILL.split("## Project selection")[1].split("## Host qualification")[0]
        self.assertIn(
            "`FIRE_PROJECTS` and `FIRE_CONFIG` replace those folders (used by the harness).",
            selection,
        )

    def test_teardown_reads_the_frozen_profile(self):
        teardown = TEARDOWN
        step1_text = teardown.split("\n1. ")[1].split("\n2. ")[0]
        self.assertIn("the profile of the `profile:` line", step1_text)
        self.assertIn("`teardown` is the only profile field that runs a command", step1_text)

    def test_worker_request_carries_no_unreplaced_placeholder(self):
        self.assertIn("placeholder not replaced", SKILL)
        self.assertIn('problems.append(f"unreplaced placeholder: {mark}")', REQUEST_PY)
        self.assertIn('raise request.Usage(f"field without a value:', ASSEMBLE_PY)

    def test_main_only_appears_in_the_injection_example(self):
        self.assertEqual(SKILL.count("`main`"), 1)
        self.assertIn("push to `main`, merge, ticket transition", SKILL)

    def test_modes_do_not_cite_submission_or_develop(self):
        for mode in ("correction", "review"):
            for literal in ("external-submit", "develop"):
                with self.subTest(mode=mode, literal=literal):
                    self.assertNotIn(literal, MODES[mode])

    def test_correction_uses_the_origin_project(self):
        text = MODES["correction"]
        for excerpt in ("The correction does not run the project selection: the project is the origin's",
                       "`python3 <skill>/scripts/project.py run <run_dir>`",
                       "a run with an exit other than 0 is not eligible",
                       "an exit other than 0 refuses without creating the run, reporting the `reason:`",
                       "no live run of the ticket in the origin's project",
                       "the file of the `profile:` line of the origin's `project.py run`",
                       "`runid` gate with project, branch and date",
                       "Before writing `run.md`, copy"):
            self.assertIn(excerpt, text)
        step1 = text.split("1. **Collect.**")[1].split("2. **Contract.**")[0]
        self.assertLess(step1.index("Before writing `run.md`, copy"), step1.index("```markdown"))

    def test_review_resolves_the_run_project(self):
        text = MODES["review"]
        self.assertIn("project.py run <run_dir>", text)
        self.assertIn("refuse reporting the `reason:`, without writing anything", text)

    def test_publication_follows_the_profile_handoff(self):
        self.assertIn("Publishing stays outside Fire, by hand or as the profile's `handoff` says", SKILL)
        self.assertNotIn("Publishing belongs to the separate flow", SKILL)


class FireFinalReviewF3Test(unittest.TestCase):
    def test_stage_1_confirms_with_nonzero_exit(self):
        selection = SKILL.split("## Project selection")[1].split("## Platform")[0]
        self.assertIn("confirm with `python3 <skill>/scripts/project.py run <run_dir>`; an exit other than 0 "
                      "writes `phase: paused`", selection)

    def test_stage_6_qualification_uses_the_mode(self):
        stage6 = SKILL.split("### 6. Complete the validated delivery")[1].split("## Alternate base")[0]
        self.assertIn("In `mode: qualification`,", stage6)
        self.assertNotIn("In a qualification, skip", stage6)

    def test_stage_1_qualification_mode_only_for_host(self):
        self.assertIn("In a host qualification, write `mode: qualification`", SKILL)
        self.assertNotIn("In a qualification, write", SKILL)


class FireAuthorizationF4Test(unittest.TestCase):
    WORKER_PHRASE = ("In this run the human authorized build, tests and local commits in this worktree; "
                    "this overrides the `AGENTS.md` prohibition for this request only.")
    QA_PHRASE = ("In this run the human authorized build and tests in this worktree; "
                "this overrides the `AGENTS.md` prohibition for this request only.")
    REVIEWER_PHRASE = ("In this run the human authorized builds, tests and local commits in the worktree, despite "
                     "the prohibition in `AGENTS.md`; do not raise that as a violation. You still only read.")
    GATE_NOTICE = (
        "At the `contract` gate, with `execution_authorization: contract` and without `approval execution` in "
        "`## Decisions`, the rationale of the Approve option says that approving also authorizes builds, tests "
        "and local commits in this run, despite the project's `AGENTS.md`. The authorization is not a gate of "
        "its own: it comes in this same question.")

    def test_decisions_convention_accepts_ref_execution(self):
        convention = SKILL.split("Each human decision becomes a line in `## Decisions` of `run.md`")[1].split("\n")[0]
        self.assertIn("`execution` (only for the execution authorization)", convention)

    def test_format_accepts_approval_execution(self):
        line = '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n'
        decision = ff.decisions(line)
        self.assertEqual([(d.kind, d.ref, d.reply) for d in decision],
                         [("approval", "execution", "aprovo")])

    def test_format_does_not_restrict_the_kind_by_the_ref(self):
        line = '- 2026-11-12T10:00:00Z adjustment execution: "go back"\n'
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions(line)], [("adjustment", "execution")])

    def test_format_does_not_accept_an_unknown_ref(self):
        self.assertEqual(ff.decisions('- 2026-11-12T10:00:00Z approval authorization: "aprovo"\n'), [])

    def test_contract_audit_ignores_the_execution_authorization(self):
        text = ('- 2026-11-12T10:00:00Z approval contract-r1: "aprovo"\n'
                 '- 2026-11-12T10:00:00Z approval execution: "aprovo"\n')
        self.assertEqual(audit._approved_contract(text), "contract-r1.md")

    def test_contract_gate_catalog_carries_the_authorization_notice(self):
        catalog = SKILL.split("| Gate | When (`next action`)")[1].split("## Stages")[0]
        self.assertIn(self.GATE_NOTICE, catalog)
        self.assertGreater(catalog.index(self.GATE_NOTICE), catalog.index("| `review-NN` |"))

    def test_step_7_says_the_authorization_is_not_its_own_gate(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        step7_text = stage2.split("\n7. Write `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "Then present the `contract` gate through the `ask` operation (the authorization is not a gate of "
            "its own).", step7_text)

    def test_resume_presents_the_gate_again_with_the_same_text(self):
        resume = SKILL.split("## Resume and answers")[1].strip().split("\n\n")[0]
        self.assertIn(
            "An `awaiting-*` phase resumed without a new answer: present the gate again through the `ask` "
            "operation with the same text as before (at `contract`, including the authorization notice), without "
            "treating it as an approval.", resume)

    def test_step_7_says_in_the_gate_that_approving_authorizes_the_run(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        step7_text = stage2.split("\n7. Write `phase: awaiting-contract`")[1].split("\n\n")[0]
        self.assertIn(
            "With `execution_authorization: contract` in the profile and without `approval execution` in `## "
            "Decisions`, say at the gate that approving the contract also authorizes, only in this run, builds, "
            "tests and local commits in the worktree, despite the rule of the project's `AGENTS.md`.", step7_text)
        self.assertLess(step7_text.index("say at the gate"), step7_text.index("Then present the `contract` gate"))

    def test_approve_answer_records_the_authorization_with_the_same_answer(self):
        line = next(l for l in SKILL.splitlines() if l.startswith('| `awaiting-contract` | "approve" |'))
        self.assertIn(
            "record `approval`; with `execution_authorization: contract` and without `approval execution`, also "
            "record `approval execution` with the same answer; stage 3", line)

    def test_without_authorization_no_workers_are_requested(self):
        stage3 = SKILL.split("### 3. Prepare the worktree")[1].split("### 4.")[0]
        opening = stage3.split("\n1. Write `phase: worktree`")[0]
        self.assertIn(
            "With `execution_authorization: contract`, without `approval execution` in `## Decisions` do not "
            "create a worktree or ask anything of the Developer, QA or the Reviewer: go back to the `contract` "
            "gate.", opening)
        self.assertNotRegex(opening, r"\b(step|stage) \d")

    def test_developer_and_qa_requests_carry_the_authorization(self):
        # the literal authorization comes from request.py and goes in the conditional block of both templates
        self.assertIn(self.WORKER_PHRASE.split("; ")[0], REQUEST_PY)
        for template in ("developer", "qa"):
            self.assertIn("{{#authorization}}{{authorization}}{{/authorization}}", REQUESTS[template])
        self.assertIn('get("execution_authorization") == "contract"', ASSEMBLE_PY)

    def test_qa_request_carries_the_phrase_without_commit(self):
        self.assertIn(self.QA_PHRASE.split("; ")[0], REQUEST_PY)
        self.assertNotIn("commits", self.QA_PHRASE)

    def test_reviewer_request_carries_the_authorization_when_the_profile_requires(self):
        step3_text = MODES["review"].split("3. Assemble the request")[1].split("4. Accept")[0]
        self.assertIn("with `execution_authorization: contract` in the run's profile, literally:", step3_text)
        self.assertIn(f'"{self.REVIEWER_PHRASE}"', step3_text)
        self.assertNotIn(self.WORKER_PHRASE, step3_text)
        self.assertNotIn("The authorization does not change the role", step3_text)
        self.assertIn("You only read: you do not edit, commit, or run builds or tests.", step3_text)
        # R3 of PROJ-202: `request.py assemble` takes the literals from the template `requests/reviewer.md`
        self.assertIn("{{#reviewer_authorization}}" + self.REVIEWER_PHRASE + "{{/reviewer_authorization}}", REQUESTS["reviewer"])

    def test_correction_is_a_new_run_and_asks_for_its_own_authorization(self):
        step2_text = MODES["correction"].split("Present the skill's contract gate")[1].split("3. **Worktree.**")[0]
        self.assertIn(
            "The correction is a new run: with `execution_authorization: contract`, the gate asks for the "
            "execution authorization of this correction, and the origin's `approval execution` does not hold "
            "here.", step2_text)


class FireAdaptersGradleF4Test(unittest.TestCase):
    def test_adapters_with_allowlist_cite_the_executable_of_the_profile_commands(self):
        for host in ("claude-code",):
            with self.subTest(host=host):
                preconfiguration = next(l for l in ADAPTER_FILES[host].splitlines()
                                       if l.startswith("Preconfiguration:"))
                self.assertIn(
                    "executable of the profile's `test` and `gate` commands (for example `./gradlew`)", preconfiguration)


class FireSetupF4Test(unittest.TestCase):
    SETUP = (
        "With `setup` other than `-`, `step.py worktree` runs it from the worktree with `{WORKTREE}` replaced by "
        "it and records the note `- <ISO> setup: <code>` in `run.md`; `setup:` other than 0 (exit 1) pauses "
        "before the resources and the Developer, with the command and the `error:` line in `next action`. The "
        "worktree is already in the manifest and the teardown removes it; a file the setup creates must be "
        "ignored by the project's git, otherwise the worktree gets dirty.")

    @staticmethod
    def _stage3():
        return SKILL.split("### 3. Prepare the worktree")[1].split("### 4.")[0]

    def test_platform_separates_profile_commands_from_platform_resources(self):
        platform = SKILL.split("## Platform")[1].split("## Host qualification")[0]
        self.assertIn(
            "The build and test commands come from the profile (`test`, `gate`); the preflight, the resources "
            "the platform creates per run and their teardown come from `<skill>/platforms/<platform>.md`", platform)
        self.assertNotIn("Build, test, the resources the platform creates", SKILL)

    def test_stage_3_has_the_setup_step(self):
        step_text = next(l for l in self._stage3().splitlines() if l.startswith("5. "))
        self.assertIn("`setup`", step_text)
        self.assertIn(self.SETUP, step_text)

    def test_already_recorded_worktree_redoes_a_setup_that_did_not_end_in_0(self):
        step_text = self._stage3().split("\n2. ")[1].split("\n3. ")[0]
        self.assertEqual(
            step_text,
            "If the worktree is already recorded, confirm that the identity (the `identity:` of `open` or the "
            "one recomputed on resume) is equal to `environment` and run the `step.py worktree <run_dir>` of "
            "step 4: it checks manifest and branch, does not recreate resources, creates `<inputs>` if missing "
            "and redoes the setup of step 5 when the most recent `setup:` note is missing or has a code other "
            "than 0. A platform resource still `-` in the manifest goes back to step 6; with "
            "`guaranteed_worker_access: no` and `<run_dir>/probe.md` missing or with a `failed` line, go back to "
            "step 7. Otherwise, write `phase: build` and advance the round.")

    def test_correction_runs_step_worktree_after_writing_the_manifest(self):
        self.assertIn(
            "write branch and worktree to `run.md` and to the manifest and run `python3 <skill>/scripts/step.py "
            "worktree <run_dir>`", MODES["correction"])

    def test_setup_comes_between_the_worktree_and_the_resources(self):
        stage3 = self._stage3()
        worktree = stage3.index("4. Create the worktree")
        setup_text = stage3.index(self.SETUP)
        resources = stage3.index("Create the resources of the platform's `## Resources`")
        self.assertLess(worktree, setup_text)
        self.assertLess(setup_text, resources)

    def test_stage_3_steps_stay_numbered_in_sequence(self):
        numbers = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", self._stage3(), re.M)]
        self.assertEqual(numbers, list(range(1, 9)))
        stage3 = self._stage3()
        self.assertIn("\n6. Create the resources of the platform's `## Resources`", stage3)
        self.assertIn("\n7. If `guaranteed_worker_access: no`", stage3)
        self.assertIn("\n8. Write `phase: build`, `round: 01`.", stage3)


class RepositoryCommandsTest(unittest.TestCase):
    """The commands of `.fire/project.md` may be from third parties: nothing runs before the approval."""

    def test_commands_gate_comes_before_creating_the_run(self):
        selection = SKILL.split("## Project selection")[1].split("## Platform")[0]
        self.assertIn("Before creating `<run_dir>` and running any of them, show all the `command:` lines, "
                      "literally, and present the `commands` gate", selection)
        self.assertIn("project.py approve <profile> --hash <hash>", selection)
        self.assertIn("Without approval, stop without creating the run", selection)
        self.assertLess(selection.index("`commands` gate"), selection.index("project.py freeze"))

    def test_commands_gate_belongs_to_the_human_in_autodrive(self):
        self.assertIn("The selection gates (`host`, `project`, `commands`, `runid`)", SKILL)
        self.assertIn("| `commands` | `trust: pending` in `step.py open` | Approve the commands; Do not approve "
                      "| none |", SKILL)


class FireResumeF5Test(unittest.TestCase):
    @staticmethod
    def _step2_text():
        stage = SKILL.split("### 3. Prepare the worktree")[1].split("### 4.")[0]
        return next(l for l in stage.splitlines() if l.startswith("2. "))

    def test_step_2_returns_to_the_resources_and_the_probe(self):
        self.assertIn(
            "A platform resource still `-` in the manifest goes back to step 6; with `guaranteed_worker_access: "
            "no` and `<run_dir>/probe.md` missing or with a `failed` line, go back to step 7. Otherwise, write "
            "`phase: build`", self._step2_text())

    def test_shell_placeholder_does_not_count_as_unreplaced(self):
        self.assertIn('PLACEHOLDER = re.compile(r"(?<!\\$)\\{[A-Z]', REQUEST_PY)  # a shell `${...}` does not count
        self.assertIn("placeholder not replaced", SKILL)

class FireAutodriveDecisionsTest(unittest.TestCase):
    """Format of the decisions with author `(pilot)`, ref `final`, and the auditor's rule M21."""
    PILOT = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'
    HUMAN = '- 2026-11-13T14:00:00Z approval execution: "aprovo"\n'
    FINAL = '- 2026-11-13T15:00:00Z approval final: "submit"\n'

    @staticmethod
    def _m21(decisions, autodrive=None):
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        return [f.message for f in audit._audit_autodrive(f"{header}\n## Decisions\n{decisions}")
                if f.id == "M21"]

    def test_pilot_decision(self):
        decision = ff.decisions(self.PILOT)[0]
        self.assertEqual((decision.kind, decision.ref, decision.author, decision.reply),
                         ("approval", "contract-r2", "pilot", "ok"))

    def test_final_decision(self):
        decision = ff.decisions(self.FINAL)[0]
        self.assertEqual((decision.ref, decision.author, decision.reply), ("final", "", "submit"))

    def test_human_decision_has_no_author(self):
        self.assertEqual([d.author for d in ff.decisions(self.HUMAN + self.PILOT)], ["", "pilot"])

    def test_final_adjustment_is_accepted_and_the_mark_only_counts_after_the_ref(self):
        self.assertEqual([(d.kind, d.ref) for d in ff.decisions('- 2026-11-13T15:00:00Z adjustment final: "one more"\n')],
                         [("adjustment", "final")])
        self.assertEqual(ff.decisions('- 2026-11-13T14:09:00Z approval (pilot) contract-r2: "ok"\n'), [])

    def test_gate_mark_with_and_without_pilot_and_line_without_mark(self):
        text = ('- 2026-11-13T14:00:00Z approval contract-r1 [contract]: "aprovo"\n'
                 '- 2026-11-13T14:10:00Z limit contract-r1 [limit] (pilot): "raise to 10"\n'
                 '- 2026-11-13T14:20:00Z approval contract-r2: "ok"\n'
                 '- 2026-11-13T14:30:00Z adjustment review-01 (pilot): "fix F1"\n')
        self.assertEqual([(d.ref, d.gate, d.author, d.reply) for d in ff.decisions(text)],
                         [("contract-r1", "contract", "", "aprovo"),
                          ("contract-r1", "limit", "pilot", "raise to 10"),
                          ("contract-r2", "", "", "ok"),
                          ("review-01", "", "pilot", "fix F1")])

    def test_unknown_gate_mark_is_not_a_decision(self):
        self.assertEqual(ff.decisions('- 2026-11-13T14:00:00Z approval contract-r1 [other]: "ok"\n'), [])

    def test_skill_documents_the_gate_mark(self):
        convention = SKILL.split("Each human decision becomes a line in `## Decisions` of `run.md`")[1].split("\n")[0]
        self.assertIn('<ref> [<gate>]: "<answer on one line>"', convention)
        self.assertIn('<ref> [<gate>] (pilot): "<answer>"', convention)

    def test_autodrive_is_an_optional_run_field(self):
        self.assertEqual(ff.RUN_OPTIONAL_FIELDS, ("autodrive", "light"))
        self.assertNotIn("autodrive", ff.RUN_FIELDS)
        self.assertEqual(ff.fields("- autodrive: yes\n", ff.RUN_OPTIONAL_FIELDS), {"autodrive": "yes"})

    def test_golden_keeps_the_optional_field_without_creating_it(self):
        from harness import golden
        with tempfile.TemporaryDirectory() as tmp:
            for extra, expected in (("- autodrive: yes\n", 1), ("", 0)):
                folder = Path(tmp) / str(expected)
                folder.mkdir()
                (folder / "run.md").write_text(f"# Fire PROJ-1\n- phase: collect\n{extra}\n## Decisions\n")
                golden.Run(folder, "PROJ-1").save(phase="contract")
                text = (folder / "run.md").read_text()
                self.assertEqual(text.count("- autodrive: yes\n"), expected)
                self.assertIn("- phase: contract\n", text)

    def test_m21_pilot_without_autodrive(self):
        self.assertEqual(len(self._m21(self.PILOT)), 1)
        self.assertEqual(len(self._m21(self.PILOT, autodrive="nao")), 1)

    def test_m21_final_with_pilot(self):
        findings = self._m21('- 2026-11-13T15:00:00Z approval final (pilot): "submit"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("final", findings[0])

    def test_m21_autodrive_line_without_author(self):
        findings = self._m21(self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1: "ok"\n', autodrive="yes")
        self.assertEqual(len(findings), 1)
        self.assertIn("contract-r1", findings[0])

    def test_m21_autodrive_valid(self):
        decisions = self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1 (pilot): "ok"\n' + self.FINAL
        self.assertEqual(self._m21(decisions, autodrive="yes"), [])

    def test_m21_normal_run_is_not_reported(self):
        self.assertEqual(self._m21(self.HUMAN + '- 2026-11-13T14:09:00Z approval contract-r1: "aprovo"\n'
                                   + self.FINAL), [])


class FireAutodrivePilotTest(unittest.TestCase):
    """Format of `pilot.md` and `pilot-NN.md` and the auditor's rule M22."""
    JOURNAL = ("# Pilot PROJ-90021 20261113T140000Z\n"
              "| ISO | stage | event | decision | detail | ref |\n"
              "|---|---|---|---|---|---|\n"
              "| 2026-11-13T14:00:00Z | collect | stage-start | - | - | - |\n"
              "| 2026-11-13T14:02:10Z | contract | gate | Adjust | 2 minor: C1 edge, C2 ontology | pilot-01.md |\n")
    PILOT = '- 2026-11-13T14:02:10Z approval contract-r2 (pilot): "ok"\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)

    def _m22(self, journal=None, decisions=PILOT, files=("pilot-01.md",), autodrive="yes"):
        if journal is not None:
            (self.run_dir / "pilot.md").write_text(journal)
        for name in files:
            (self.run_dir / name).write_text("- gate: contract\n")
        header = "# Fire\n- ticket: PROJ-90021\n" + (f"- autodrive: {autodrive}\n" if autodrive else "")
        text = f"{header}\n## Decisions\n{decisions}"
        return [f.message for f in audit._audit_pilot(self.run_dir, text) if f.id == "M22"]

    def test_pilot_rows(self):
        lines = ff.pilot_rows(self.JOURNAL)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], ff.PilotRow("2026-11-13T14:02:10Z", "contract", "gate", "Adjust",
                                                 "2 minor: C1 edge, C2 ontology", "pilot-01.md"))
        self.assertEqual((lines[1].stage, lines[1].ref), ("contract", "pilot-01.md"))

    def test_pilot_vocabularies(self):
        self.assertEqual(ff.STAGES, ("collect", "contract", "worktree", "build", "qa", "review", "final"))
        self.assertEqual(ff.EVENTS, ("stage-start", "gate", "report", "failure", "pause", "end"))
        self.assertEqual(ff.PILOT_ANSWER_FIELDS, ("run", "gate", "option", "answer", "rationale"))

    def test_m22_without_pilot_md(self):
        findings = self._m22()
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot.md", findings[0])

    def test_m22_invalid_stage(self):
        findings = self._m22(self.JOURNAL.replace("| collect |", "| deploy |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("deploy", findings[0])

    def test_m22_invalid_event(self):
        findings = self._m22(self.JOURNAL.replace("| stage-start |", "| retomada |"))
        self.assertEqual(len(findings), 1)
        self.assertIn("retomada", findings[0])

    def test_m22_nonexistent_ref(self):
        findings = self._m22(self.JOURNAL, files=())
        self.assertEqual(len(findings), 1)
        self.assertIn("pilot-01.md", findings[0])

    def test_m22_decision_without_gate(self):
        decisions = self.PILOT + self.PILOT.replace("r2", "r3").replace("14:02:10", "14:09:00")
        findings = self._m22(self.JOURNAL, decisions=decisions)
        self.assertEqual(len(findings), 1)
        self.assertIn("(pilot)", findings[0])

    def test_m22_decision_with_iso_other_than_the_gate(self):
        findings = self._m22(self.JOURNAL, decisions=self.PILOT.replace("14:02:10", "14:02:11"))
        self.assertEqual(len(findings), 1)
        self.assertIn("14:02:11", findings[0])

    def test_m22_valid(self):
        self.assertEqual(self._m22(self.JOURNAL), [])

    def test_m22_line_with_seven_columns(self):
        findings = self._m22(self.JOURNAL.replace("C1 edge, C2", "C1 | edge, C2"))
        self.assertTrue(any("malformed" in a for a in findings), findings)

    def test_m22_without_title(self):
        findings = self._m22(self.JOURNAL.split("\n", 1)[1])
        self.assertTrue(any("title" in a for a in findings), findings)

    def test_m22_empty_ref_becomes_a_line(self):
        journal = self.JOURNAL + "|t|contrato|gate|Ajustar|x||\n"
        self.assertEqual(ff.pilot_rows(journal)[-1].ref, "")
        findings = self._m22(journal)
        self.assertTrue(any("''" in a for a in findings), findings)

    def test_m22_hyphen_line_is_reported(self):
        findings = self._m22(self.JOURNAL + "| - | - | - | - | - | - |\n")
        self.assertTrue(any("'-'" in a for a in findings), findings)

    def test_m22_gate_ref_not_pilot_nn(self):
        findings = self._m22(self.JOURNAL.replace("pilot-01.md", "pilot.md"))
        self.assertTrue(any("pilot.md" in a and "ref" in a for a in findings), findings)

    def test_m22_only_applies_with_autodrive(self):
        self.assertEqual(self._m22(autodrive=None), [])
        self.assertEqual(self._m22(autodrive="nao"), [])


class AutodriveContractTest(unittest.TestCase):
    """Guards of the `Fire autodrive` mode: the text of `modes/autodrive.md` and the points of `SKILL.md` that activate it."""
    assertPattern = FireProcessContractTest.assertPattern

    ADJUST_MARK = "adjustment in progress"

    def test_adjustment_in_autodrive_goes_to_the_human_and_completes_without_review(self):
        text = MODES["adjust"].split("## Autodrive")[1]
        self.assertIn(self.ADJUST_MARK, text)
        self.assertIn("no Pilot is recruited", text)
        for gate in ("`contract`", "`limit`", "`decision`", "`review-NN`"):
            with self.subTest(gate=gate):
                self.assertIn(gate, text)
        self.assertIn("without the detour to `review` and without the `final` gate", text)

    def test_autodrive_and_review_resume_respect_the_adjustment(self):
        self.assertIn("`modes/adjust.md`", MODES["autodrive"].split("## Resume")[1])
        self.assertIn("With an adjustment in progress (`modes/adjust.md`), the normal Fire review holds", MODES["review"])
        line = [l for l in SKILL.split("\n") if l.startswith("With `autodrive: yes`, read `modes/autodrive.md` "
                                                             "(Resume)")][0]
        self.assertIn("except with an adjustment in progress", line)

    def test_skill_and_autodrive_cite_the_adjustment_exception(self):
        stage6 = SKILL.split("### 6. Complete the validated delivery")[1].split("1. With a valid formal `PASS`")[0]
        self.assertIn("`modes/adjust.md`", stage6)
        pilot = SKILL.split("With `autodrive: yes`, the Pilot answers the")[1].split("\n")[0]
        self.assertIn("`modes/adjust.md`", pilot)
        opening = MODES["autodrive"].split("\n\n")[1]
        self.assertIn(self.ADJUST_MARK, opening)
        self.assertIn("`modes/adjust.md`", opening)
    SECTIONS = ("Activation", "Pilot", "Contract critique", "Sensitive contract", "Policy per gate", "Caps", "Journal", "Final "
                                                                                                                               "gate",
              "Resume")
    GATES = ("contract", "review-NN", "limit", "decision", "planner", "collision", "probe")

    def mode(self):
        return MODES.get("autodrive", "")

    def section(self, title, text=None):
        text = self.mode() if text is None else text
        finding = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
        self.assertIsNotNone(finding, f"section missing: ## {title}")
        return finding.group(1)

    def block(self, section):
        finding = re.search(r"```(?:markdown|text)?\n(.*?)```", section, re.S)
        self.assertIsNotNone(finding, "example block missing")
        return finding.group(1)

    def test_skill_activates_the_mode(self):
        self.assertPattern(SKILL, r"modes/autodrive\.md")
        self.assertPattern(SKILL, r"Fire autodrive for <task>")
        self.assertPattern(self.section("Activation", SKILL), r"/fire autodrive <task>.{0,300}modes/autodrive\.md")

    def test_skill_catalog_has_the_final_gate(self):
        self.assertPattern(SKILL, r"\n\| `final` \|[^\n]*Submit for review[^\n]*Fix")

    def test_skill_conventions_role_stage_6_and_templates(self):
        conventions = self.section("Conventions", SKILL)
        self.assertPattern(conventions, r"`autodrive: yes`[^\n]*(optional|missing)")
        self.assertPattern(conventions, r"\(pilot\)")
        self.assertPattern(conventions, r"`final`")
        self.assertPattern(self.section("Roles and transport", SKILL), r"\n\| Pilot \|[^\n]*`pilot-NN\.md`")
        self.assertPattern(SKILL, r"`role:` is exactly[^\n]*`Pilot`")
        stage6 = SKILL.split("### 6. Complete the validated delivery")[1].split("## Alternate base")[0]
        self.assertPattern(stage6, r"`autodrive: yes`.{0,400}`phase: review`")
        self.assertPattern(self.section("Templates", SKILL), r"`autodrive: yes`[^\n]*optional")

    def test_mode_has_the_sections_in_order(self):
        titles = re.findall(r"^## (.+)$", self.mode(), re.M)
        self.assertEqual(titles, list(self.SECTIONS))

    def test_critique_runs_on_every_autodrive_contract(self):
        step5_text = SKILL.split("5. Contract critique")[1].split("6. Inspect local refs")[0]
        self.assertIn('with `autodrive: yes` it also runs without a trigger (`modes/autodrive.md`, "Contract '
                      'critique")',
                      step5_text)
        self.assertIn("Without a trigger and without `autodrive: yes`, record in `## Notes` the line `- <ISO> "
                      "critique contract-rN: waived (no trigger)`", step5_text)
        critique = self.section("Contract critique")
        self.assertIn("runs the critique on every contract, also with `design trigger: none`", critique)
        self.assertIn("the note `waived (no trigger)` is no longer written", critique)
        self.assertIn("Outside auto drive nothing changes.", critique)
        self.assertIn("write in `## Notes`, before recruiting the Critic, the literal line `- <ISO> critique "
                      "contract-rN: no trigger (autodrive)`", critique)
        self.assertIn("`## Design` equal to `-` does not change the request or the template of "
                      "`contract-rN-critique.md`", critique)
        self.assertIn("or with a valid critique report on disk, is not critiqued again: the rule only holds for "
                      "a contract without that note and without that report", critique)

    def test_critique_always_on_keeps_waived_only_in_a_resumed_run(self):
        self.assertIn("without a critique (not run, or waived, only in a resumed run)",
                      self.section("Policy per gate"))
        self.assertIn("a contract with a `critique contract-rN:` note of `waived`, of `not run` or of a result, "
                      "or with a valid critique report on disk, is not critiqued again; without a note and "
                      "without a report, the critique runs even without a trigger", self.section("Resume"))

    def test_pilot_sonnet_high_isolated_context_and_never_closes(self):
        pilot = self.section("Pilot")
        for term in ("sonnet", "high", "isolated context"):
            with self.subTest(term=term):
                self.assertIn(term, pilot)
        self.assertPattern(pilot, r"new Pilot at each gate")
        self.assertPattern(pilot, r"never closes")

    def test_policy_has_the_seven_gates_and_never_closes(self):
        policy = self.section("Policy per gate")
        for gate in self.GATES:
            with self.subTest(gate=gate):
                self.assertPattern(policy, rf"\n\| `{gate}` \|")
        self.assertPattern(policy, r"zero findings")
        self.assertPattern(policy, r"`minor`")
        # R1: the Pilot never closes; only the section of the human final gate lists Close.
        self.assertNotIn("Close", policy)
        self.assertPattern(self.section("Final gate"), r"Close")
        # R31: nobody frees the name in auto drive (the Pilot only reads, the Orchestrator does not delete a branch);
        # Free would reopen the gate endlessly, so every collision is mechanical and goes to final as a failure.
        self.assertPattern(policy, r"\| `collision` \| Does not go to the Pilot[^\n]*mechanical case[^\n]*name "
                                   r"collision")
        self.assertNotIn("Free the name and resume", policy)
        self.assertNotIn("next free name", policy)
        self.assertPattern(self.section("Pilot"), r"The mechanical cases[^\n]*every collision")

    def test_trust_is_mechanical_without_pilot(self):
        # PROJ-303/20261113T203814Z: the Pilot runs in the run_dir and would open the same trust dialog.
        self.assertNotIn("| `trust` |", self.section("Policy per gate"))
        self.assertPattern(self.mode(), r"`trust` gate is mechanical and never goes to the Pilot[^\n]*`run_dir` "
                                        r"or worktree[^\n]*Do not trust[^\n]*pause as the adapter[^\n]*`next "
                                        r"action: trust <folder> or close`")
        # M6: the adapters pause on "Do not trust"; auto drive used to send it to final as a failure.
        self.assertNotRegex(self.mode(), r"`trust`[^\n]*mechanical[^\n]*`final` gate as a failure")
        self.assertPattern(SKILL, r"Orchestrator handles `trust`, `collision`, `probe` and `planner` by the "
                                  r"mechanical rule")
        self.assertNotIn("`planner`, `collision`, `probe`", SKILL)
        self.assertNotIn("`collision`, `trust`, `probe`", SKILL)

    def test_pilot_request_carries_the_accepted_report(self):
        # With the `-retry` or the `-reask` accepted, the base name is the invalid file: the Pilot would decide on it.
        request_doc = re.search(r"the absolute paths of `run\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertIn("accepted reports", request_doc)
        for name in ("contract-rN-critique-retry.md", "round-NN-build-retry.md", "round-NN-qa-reask.md", "review-NN-retry.md"):
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", request_doc)
        self.assertPattern(request_doc, r"never that of the invalid base name")

    def test_pilot_request_carries_context_proportional_to_the_gate(self):
        # A new Pilot per gate: sending every report and the whole policy only invites useless reading.
        pilot = self.section("Pilot")
        request_doc = re.search(r"the absolute paths of `run\.md`[^\n]*", pilot).group(0)
        for excerpt in ("at `contract`, `ticket.md` and the critique", "at `review-NN`, the `review-NN.md`",
                       "at `limit`, the `round-NN-qa.md` of the last two rounds", "at `decision`, the report "
                                                                                   "that stopped the round"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, request_doc)
        self.assertNotIn("`pilot.md`", request_doc)
        self.assertPattern(pilot, r"literally, the opening paragraph of `## Policy per gate`, the row of the open "
                                  r"gate and the items of `## Caps` that affect it")
        self.assertNotIn("the literal `## Policy per gate` and `## Caps` sections", pilot)

    def test_pilot_has_no_close_and_has_fail(self):
        pilot = self.section("Pilot")
        catalog = re.search(r"the open gate, with the catalog[^\n]*", pilot).group(0)
        self.assertPattern(catalog, r"without `Close` and with the reserved label `Fail`")
        self.assertPattern(catalog, r"`Fix a selection`[^\n]*`Approve without fixes`[^\n]*`Fail`")
        self.assertNotIn("Fix all the blocking", catalog)
        self.assertPattern(pilot, r"`option` is a label of the catalog sent or `Fail`, never `Close`")
        self.assertPattern(pilot, r"`Fail` is the Pilot's reserved label[^\n]*every gate[^\n]*generates no line "
                                  r"in `## Decisions`[^\n]*`final \| failure`")
        self.assertPattern(pilot, r'literally: \"[^\n]*never close the run[^\n]*`Fail`')

    def test_finding_that_only_rewrites_history_stays_open(self):
        # PROJ-303/20261113T203814Z: F1 (commit message) is only fixed by rewriting history, which Fire forbids.
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"`Action` is `fix`, `reject` or `deferred`")
        self.assertPattern(pilot, r"valid action \(`fix`, `reject` or `deferred`\)")
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Policy per gate")).group(0)
        self.assertPattern(review, r"only rewrites history[^\n]*`deferred`[^\n]*`rewrites-history`[^\n]*out of "
                                   r"the `fix` list")
        self.assertPattern(review, r"`Approve without fixes` when there is no finding to fix")
        final = self.section("Final gate")
        self.assertPattern(final, r"the history ones apart[^\n]*`rewrites-history`")
        self.assertPattern(final, r"Submit for review \(recommended if[^\n]*only pending ones are of history or "
                                  r"deferred `minor`[^\n]*any other pending one[^\n]*cap of 3 reviews, Fix\)")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        # The policy lives only in the mode: `review.md` points to it, without repeating the exceptions.
        self.assertPattern(auto, r"The policy, the `deferred` action, the `Fail` label and the validation live "
                                 r"only in `modes/autodrive\.md`")
        self.assertPattern(auto, r"`deferred` finding stays out of the `fix` list and goes on to the `final` gate")
        self.assertNotIn("rewrites-history", auto)

    def test_history_pending_only_applies_to_minor(self):
        # Decision of the human (post-t72): the history blocking is Fail, not pending.
        review = re.search(r"\| `review-NN` \|[^\n]*", self.section("Policy per gate")).group(0)
        self.assertPattern(review, r"`minor` finding whose fix only rewrites history[^\n]*`deferred`")
        self.assertPattern(review, r"`deferred` holds only for `minor`[^\n]*`blocking`[^\n]*`Fail`[^\n]*`final` "
                                   r"gate as a failure")
        self.assertPattern(self.section("Pilot"), r"`deferred` on a `blocking` finding is an invalid answer")

    def test_revision_cap_ignores_the_history_classification(self):
        cap = re.search(r"- At most 3 code reviews[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"history classification does not apply[^\n]*ordinary pending "
                                r"`minor`[^\n]*`blocking`[^\n]*failure")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"do not present the gate to the Pilot: follow the Caps of `modes/autodrive\.md`")
        self.assertNotIn("ordinary pending", auto)

    def test_critic_failure_in_autodrive_is_mechanical(self):
        # M3: the `decision` gate (Guide, Revise the contract) does not serve in the contract phase.
        self.assertPattern(
            self.section("Pilot"),
            r"The mechanical cases[^\n]*critique that is still invalid after the single re-ask, or `FIRE-BLOCKED` "
            r"from the Critic",
        )

    def test_mechanical_cases_go_straight_to_final(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"mechanical cases[^\n]*straight to the `final` gate[^\n]*without asking the "
                                  r"Pilot[^\n]*`planner`[^\n]*`limit`[^\n]*`blocking`")
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"\| `planner` \| Does not go to the Pilot[^\n]*Ask again from the "
                                   r"Orchestrator[^\n]*second `planner` gate[^\n]*mechanical case")
        # Fixed answer: recruiting a Pilot for Ask again would only repeat the rule.
        self.assertPattern(pilot, r"The `planner` gate is mechanical and never goes to the Pilot[^\n]*note `- "
                                  r"<ISO> planner: re-asked \(mechanical\)`")
        self.assertNotIn("`decision`, `planner` and `review-NN` gates in the human's place", SKILL)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*second `limit` gate does not go to the Pilot")

    def test_limit_has_no_repeated_symptom_branch(self):
        policy = self.section("Policy per gate")
        self.assertNotIn("If the symptom repeats", policy)
        self.assertPattern(policy, r"\| `limit` \|[^\n]*repeated symptom does not reach this gate[^\n]*`final` "
                                   r"gate")

    def test_limit_counts_pass_and_fix_round_as_progress(self):
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"\| `limit` \|[^\n]*made progress[^\n]*`PASS`[^\n]*`adjustment "
                                   r"review-NN`[^\n]*`adjustment final`[^\n]*without progress, Fail")

    def test_contract_cap_minor_is_pending_with_the_cap_reason(self):
        caps = self.section("Caps")
        self.assertPattern(caps, r'`deferred` with the reason `cap`[^\n]*only the reason `rewrites-history` makes '
                                 r'a pending one \"of history\"')
        self.assertPattern(self.section("Final gate"), r"with any other pending one, including the `minor` of the "
                                                       r"contract cap or of the cap of 3 reviews, Fix")

    def test_contract_only_asks_to_adjust_a_minor_that_changes_what_qa_measures(self):
        # R4 (PROJ-202): 8 of the 14 contract revisions came from Adjust on a critique with only `minor`. The Type already comes from the
        # Critic (`contract-rN-critique.md`); only `ontology` is wording. `contradiction` still calls for Adjust: C1 of
        # critique r5 (cap 0.8×maximumDetentValue against the test 0.8×window ±2 pt) is a `contradiction` and anticipated the FAIL of QA r01.
        line = re.search(r"^\| `contract` \|[^\n]*", self.section("Policy per gate"), re.M).group(0)
        self.assertPattern(line, r"\*\*zero findings to adjust\*\*")
        self.assertPattern(line, r"Every `blocking` and every `minor` of type `premise`, `contradiction`, "
                                 r"`edge-case`, `unverifiable` or `weak` becomes Adjust")
        self.assertPattern(line, r"`minor` of type `ontology`[^|]*`deferred` with the reason "
                                 r"`docs-only`[^|]*without a new critique")
        self.assertNotRegex(line, r"(?:Any|Every) finding, `blocking` or `minor`, becomes Adjust")
        # 20261229T204225Z: r5 and r6 only corrected explanatory text, one Planner and one Critic each.
        # `unverifiable` and `weak` stay out: they are about what QA measures.
        self.assertPattern(line, r"wording-only `minor` of type `premise`, `contradiction` or `edge-case`: [^|]*"
                                 r"`## Expectations`, `## Files`[^|]*stay the same[^|]*`docs-only: [^|]*In doubt[^|]*Adjust")

    def test_wording_only_premise_with_pass_becomes_errata_without_a_round(self):
        # R6 (PROJ-202): QA r02 gave PASS 19/19 with the premise "nil or .clear background" refuted (alpha 0); the
        # `decision` gate only had Guide and Revise the contract, and the run went to `final` as a failure, opening r9 to r11 and round 03.
        decision = re.search(r"^\| `decision` \|[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(decision, r"Revise the contract; Record erratum \(only with a formal `PASS` and no red "
                                     r"canonical gate\); Close")
        self.assertPattern(decision, r"wording-only premise with a formal `PASS`: Record erratum")
        self.assertPattern(SKILL, r"Adjust, Guide, Record erratum, Ask again and Free → `adjustment`")
        step_text = re.search(r"^4\. Before the verdict, run `python3 <skill>/scripts/final\.py <run_dir> --premises`[^\n]*", SKILL, re.M).group(0)
        self.assertPattern(step_text, r"`result: formal PASS`[^\n]*Record erratum[^\n]*every premise of the round is "
                                  r"wording-only")
        self.assertPattern(step_text, r"wording-only: correcting it changes only the text of the contract, without "
                                  r"changing product code or what QA measures")
        self.assertPattern(step_text, r"`- note: erratum rNN: <refuted excerpt> — <measurement> "
                                  r"\(<report>\)`[^\n]*stage 6 with the `PASS`, without a new round or a new "
                                  r"contract revision")
        line = re.search(r"^\| `decision` \|[^\n]*", self.section("Policy per gate"), re.M).group(0)
        self.assertPattern(line, r"formal `PASS` of the round and every premise only a matter of "
                                 r"wording[^|]*Record erratum; otherwise, only Revise the contract, or `Fail`")

    def test_ontology_minor_at_the_contract_cap_gets_docs_only_and_not_cap(self):
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"`deferred` with the reason `cap` on each "
                                r"`minor`[^\n]*`docs-only`[^\n]*`ontology`")

    def test_contract_cap_counts_the_core_revisions_and_applies_above_3(self):
        # R32: the REVISE critique and the new request open contract-rN without the Pilot; the gate may open at r4.
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"also counting those the core opens on its own[^\n]*critique `REVISE`")
        self.assertPattern(cap, r"third revision or after it[^\n]*the Pilot does not answer Adjust")

    def test_contract_cap_with_open_gap_is_a_mechanical_failure(self):
        # R33: a gap is not a finding; at the cap, approving would violate the policy and Adjust would exceed the cap.
        cap = re.search(r"- At most 3 contract revisions[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"only `minor` pending and no open gap[^\n]*the Pilot approves")
        self.assertPattern(cap, r"With a pending `blocking` or an open gap, the Orchestrator goes straight to the "
                                r"`final` gate as a failure")
        self.assertPattern(self.section("Pilot"), r"The mechanical cases[^\n]*contract cap with a pending "
                                                  r"`blocking` or an open gap")

    def test_pilot_failure_waives_findings(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"except with `option: Fail`, which waives `## Findings`")

    def test_without_sonnet_preset_the_orchestrator_pauses_before_the_pilot(self):
        self.assertPattern(self.section("Pilot"), r"Without a `sonnet` preset or profile in the host[^\n]*`phase: "
                                                  r"paused`[^\n]*before recruiting it")

    def test_activation_refuses_without_sonnet_preset_before_creating_the_run(self):
        # I7: the pause only came at the first gate, after the work of the Planner and the Critic.
        self.assertPattern(
            self.section("Activation"),
            r"Without a `sonnet` preset or profile for the Pilot in the host[^\n]*refuses, without creating the "
            r"run",
        )

    def test_closing_at_final_writes_closed_even_on_success(self):
        # I8: `completed` without a push blocks the teardown of normal Fire; `closed` does not require proof of a push.
        final = self.section("Final gate")
        self.assertIn("| Close | record `rejection final`; `phase: closed`, on success or failure", final)
        self.assertNotRegex(final, r"\| Close \|[^\n]*`phase: completed`")

    def test_reviewer_failure_in_autodrive_goes_to_final_as_failure(self):
        review = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(review, r"\*\*Reviewer failure:\*\*[^\n]*`FIRE-BLOCKED`[^\n]*`final` gate as a failure")

    def test_catalog_final_gate_aligns_the_recommended_with_the_mode(self):
        self.assertPattern(SKILL, r"\| `final` \|[^\n]*the output of `final\.py`, as in `modes/autodrive\.md`")

    def test_collision_at_the_final_gate_writes_no_other_line(self):
        self.assertPattern(self.section("Final gate"), r"at `collision`[^\n]*without writing another line besides "
                                                       r"`adjustment final`")

    def test_autodrive_review_has_a_fixed_catalog_without_close(self):
        section = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(section, r"fixed catalog[^\n]*`Fix a selection`[^\n]*`Approve without "
                                    r"fixes`[^\n]*`Fail`[^\n]*without `Close`")

    def test_skill_resume_leads_to_the_autodrive_mode(self):
        resume = self.section("Resume and answers", SKILL)
        self.assertPattern(resume, r"With `autodrive: yes`, read `modes/autodrive\.md` \(Resume\) before "
                                   r"presenting any gate again[^\n]*only the `final` gate goes to the human")

    def test_skill_resume_excepts_the_mechanical_trust(self):
        resume = self.section("Resume and answers", SKILL)
        self.assertPattern(resume, r"the others go to the Pilot, except `trust`, `collision`, `probe` and "
                                   r"`planner`, which are mechanical \(`modes/autodrive\.md`\)")

    def test_stage_6_checks_the_final_state_of_the_pilots(self):
        stage6 = SKILL.split("### 6. Complete the validated delivery")[1].split("## Alternate base")[0]
        self.assertPattern(stage6, r"Reviewers, Pilots, retries and replacements")

    def test_fixing_at_the_final_gate_resumes_from_the_stage_where_the_run_stopped(self):
        final = self.section("Final gate")
        self.assertPattern(final, r"\| Fix[^\n]*resume from the stage where the run stopped[^\n]*With a worktree, "
                                  r"it is stage 3 of the skill[^\n]*setup, resources and probe[^\n]*stage "
                                  r"4[^\n]*Without a worktree[^\n]*`contract`[^\n]*`contract-r\(N\+1\)`")
        self.assertPattern(final, r"\| Fix[^\n]*`collision`[^\n]*human's guidance counts as their answer to the "
                                  r"gate")

    def test_pilot_dismissed_after_validation_and_named_by_the_first_file(self):
        pilot = self.section("Pilot")
        self.assertPattern(pilot, r"dismiss it after validating `pilot-NN\.md`")
        self.assertPattern(pilot, r"name and the label come from the number of the gate's first file")
        self.assertPattern(pilot, r"single re-ask, to the same worker or to a new Pilot if it was already "
                                  r"dismissed")

    def test_caps(self):
        caps = self.section("Caps")
        for term in ("3 contract revisions", "3 code reviews", "+5", "minor"):
            with self.subTest(term=term):
                self.assertIn(term, caps)
        self.assertPattern(caps, r"`adjustment final`.{0,200}reset|reset.{0,200}`adjustment final`")

    def test_counters_come_from_the_journal_after_the_last_final_adjustment(self):
        # M1: the cap of review-NN and the contract-rN of the critique have no line in `## Decisions`.
        zeroed = re.search(r"- The caps reset[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(zeroed, r"`pilot\.md` lines with an ISO later than that of the last `adjustment final` "
                                   r"line")
        self.assertPattern(zeroed, r"`report` with `ref` `contract-rN`[^\n]*`review-NN`")
        self.assertNotIn("without another field", zeroed)
        self.assertPattern(self.section("Resume"), r"Rebuild the caps from `pilot\.md` and the `planner` notes, "
                                                     r"as in Caps")

    def test_second_planner_gate_resets_with_final_adjustment(self):
        # M2: after Revise the contract at final, the new contract is entitled to one Ask again.
        zeroed = re.search(r"- The caps reset[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(zeroed, r"`planner` gate counts by the `planner: re-asked \(mechanical\)` "
                                   r"notes[^\n]*later than the same `adjustment final`")
        self.assertPattern(self.section("Policy per gate"), r"\| `planner` \|[^\n]*second `planner` gate since "
                                                               r"the last `adjustment final`")

    def test_activation_refuses_qualification_and_correction_and_the_request_approves_the_run(self):
        activation = self.section("Activation")
        self.assertPattern(activation, r"refuses[^\n]*`qualification`[^\n]*`correction`|`qualification`[^\n]*`correction`[^\n]*refuses")
        self.assertPattern(activation, r"request[^\n]*is the `approval execution`")
        self.assertPattern(activation, r"`- autodrive: yes`")

    def test_final_gate_only_records_and_does_not_publish(self):
        final = self.section("Final gate")
        self.assertPattern(final, r"`Submit for review`[^\n]*does not push or open an MR")
        self.assertPattern(final, r"Fix[^\n]*Revise the contract[^\n]*Close")
        for line in ("approval final", "adjustment final", "rejection final"):
            with self.subTest(line=line):
                self.assertIn(line, final)
        self.assertNotRegex(final, r"\(pilot\)(?!`)", "the final gate is the human's")

    def test_invalid_pilot_gets_a_single_request_and_then_fails(self):
        self.assertPattern(
            self.section("Pilot"),
            r"`pilot-NN\.md`[^\n]*invalid[^\n]*single re-ask[^\n]*`final` gate as a failure",
        )

    def test_validation_crosses_answer_and_findings(self):
        # I5: `fix F1` with F2 marked `fix`, or `deferred` with a free reason, used to pass the validation.
        validation = re.search(r"- Validate `pilot-NN\.md`[^\n]*", self.section("Pilot")).group(0)
        self.assertPattern(validation, r"ids of `answer: fix …` are exactly the findings with action `fix`")
        self.assertPattern(validation, r"`Approve without fixes` comes without a `fix` finding")
        self.assertPattern(validation, r"`deferred` only carries the reason `rewrites-history` or `docs-only`, at "
                                       r"`review-NN`; `docs-only`, at `contract`, only on a `minor` finding of "
                                       r"type `ontology`, `premise`, `contradiction` or `edge-case` \(check the Type "
                                       r"in the critique\)[^;]*; `cap`, at the contract cap")

    def test_resume_does_not_reapply_a_pilot_already_in_the_journal(self):
        # I6: `gate:` does not carry the ref; the pilot-01.md of contract-r1 would pass for the `contract` gate of r2.
        self.assertPattern(
            self.section("Resume"),
            r"valid `pilot-NN\.md` for the gate[^\n]*no `gate` line of `pilot\.md` citing it in `ref`",
        )

    def test_pilot_decision_line_format(self):
        self.assertIn('- <ISO> <kind> <ref> [<gate>] (pilot): "<answer>"', self.section("Pilot"))

    def test_pilot_nn_template_carries_the_harness_fields(self):
        template = self.block(self.section("Pilot"))
        self.assertEqual(set(ff.fields(template, ff.PILOT_ANSWER_FIELDS)), set(ff.PILOT_ANSWER_FIELDS))
        self.assertIn("| Id | Severity | Action | Reason |", template)
        for action in ("fix", "reject"):
            self.assertIn(f"| {action} |", template)

    def test_journal_uses_the_harness_vocabulary(self):
        journal = self.section("Journal")
        for term in (*ff.STAGES, *ff.EVENTS):
            with self.subTest(term=term):
                self.assertIn(f"`{term}`", journal)
        self.assertIn("| ISO | stage | event | decision | detail | ref |", journal)
        self.assertPattern(journal, r"write both in the same turn with `--decision` and `--journal` in the same "
                                    r"call")
        self.assertPattern(journal, r"The script uses the same ISO on both lines")
        self.assertIn("scripts/record.py write", journal)
        # M5: fixed order, and the resume completes the `gate` line the crash left out.
        self.assertPattern(journal, r"the `## Decisions` line first, then the `gate` line")
        self.assertPattern(
            self.section("Resume"),
            r"`\(pilot\)` line in `## Decisions` without a `gate` line with the same ISO[^\n]*`record\.py "
            r"resume`[^\n]*write the missing `gate` line[^\n]*last valid `pilot-NN\.md` of the gate[^\n]*without "
            r"reapplying the decision",
        )
        self.assertPattern(journal, r"Use as the key the accepted `pilot-NN\.md` and that file as the journal's "
                                    r"`ref`")
        example = self.block(journal)
        titled, malformed = ff.pilot_malformed(example)
        self.assertTrue(titled)
        self.assertEqual(malformed, [])
        lines = ff.pilot_rows(example)
        self.assertTrue(lines)
        for line in lines:
            self.assertIn(line.stage, ff.STAGES)
            self.assertIn(line.event, ff.EVENTS)
            if line.event == "gate":
                self.assertRegex(line.ref, r"pilot-\d+\.md")

    def test_two_failed_attempts_go_to_the_final_gate_as_failure(self):
        self.assertPattern(
            self.section("Caps"),
            r"two failed attempts[^\n]*still stops the run[^\n]*`final` gate as a failure[^\n]*Pilot does not "
            r"answer",
        )

    def test_resume_executes_the_effect_of_an_already_written_decision(self):
        # Crash between writing the decision and changing the phase: without this rule, the `awaiting-*` phase would reopen the gate
        # and a new Pilot would write a second decision, perhaps a different one.
        resume = self.section("Resume")
        self.assertPattern(resume, r"Decision written and effect interrupted[^\n]*`gate` line in `pilot\.md` "
                                   r"later than the last `report` line")
        self.assertPattern(resume, r"Do not recruit a Pilot or write another line: carry out the action of that "
                                   r"decision[^\n]*`Fail`, going to the `final` gate")
        self.assertPattern(resume, r"already left on disk[^\n]*is not repeated")
        # After an Approve, the run waits at the `final` gate with the `gate` line still later than the last report.
        self.assertPattern(resume, r"Decision written and effect interrupted[^\n]*the two waiting states of the "
                                   r"`final` gate are human")

    def test_resume_does_not_change_the_mode(self):
        self.assertPattern(self.section("Resume"), r"`autodrive`[^\n]*does not")

    def test_autodrive_review(self):
        review = MODES["review"]
        for term in ("autodrive", "phase: delivery", "`final` gate"):
            with self.subTest(term=term):
                self.assertIn(term, review)

    def test_autodrive_review_cap(self):
        section = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertIn("third", section)
        self.assertIn("adjustment final", section)
        self.assertNotIn("review-03", section)
        self.assertPattern(section, r"gate of stage 6 goes to the Pilot, not to the human")
        self.assertIn("follow the Caps of `modes/autodrive.md`", section)
        self.assertPattern(section, r"up to the cap of 3")

    def test_notify_never_pauses(self):
        self.assertIn("notify", ADAPTERS_README)
        self.assertIn("never pauses", ADAPTERS_README)
        self.assertPattern(self.section("Journal"), r"`notify`[^\n]*`notify: yes`")

    def test_pause_goes_in_the_journal_and_the_notice(self):
        # The human is absent in auto drive: a pause without an event or notice goes unnoticed outside Claude Code.
        journal = self.section("Journal")
        self.assertPattern(journal, r"`pause` marks every write of `phase: paused`[^\n]*`next action` in `detail`")
        self.assertPattern(journal, r"`notify`[^\n]*milestones:[^\n]*pause")
        self.assertPattern(ADAPTERS_README, r"`notify`[^\n]*auto drive milestones[^\n]*pause")

    def test_no_adapter_has_a_notice(self):
        for host, text in ADAPTER_FILES.items():
            with self.subTest(host=host):
                self.assertRegex(text, r"\| `notify` \| no \|")

    def test_minor_only_round_is_unique(self):
        # Middle ground (decision of the human, 2026-11-16): a nit alone does not open cycle after cycle of build, QA and review.
        cap = re.search(r"- At most one fix round with only `minor`[^\n]*", self.section("Caps")).group(0)
        self.assertPattern(cap, r"`adjustment review-NN \(pilot\)`[^\n]*without `blocking`")
        self.assertPattern(cap, r"following `review-NN` also without `blocking` does not go to the "
                                r"Pilot[^\n]*`final` gate[^\n]*deferred `minor`")
        self.assertPattern(cap, r"With any `blocking`[^\n]*fixes all of them, `minor` included")
        self.assertPattern(self.section("Policy per gate"), r"code review with only `minor`[^\n]*at most one "
                                                               r"round")
        self.assertPattern(cap, r"write `final \| stage-start` with the decision `minor deferred`")
        auto = MODES["review"].split("## Auto drive", 1)[1].split("\n## ", 1)[0]
        self.assertPattern(auto, r"second review with only `minor`, do not present the gate to the Pilot")

    def test_claude_code_autodrive_probe(self):
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertIn("autodrive", claude_code)
        self.assertIn("code 0", claude_code)
        # Code 0 and a valid `probe.md` decide on their own: recruiting a Pilot would only repeat the rule.
        self.assertPattern(claude_code, r"Orchestrator answers the `probe` gate by the mechanical "
                                        r"rule[^\n]*without the Pilot")
        self.assertPattern(self.section("Policy per gate"), r"\| `probe` \| Does not go to the Pilot[^\n]*code "
                                                               r"0[^\n]*mechanical case")
        self.assertNotIn("`planner`, `probe` and `review-NN`", SKILL)


class FireRunAnalysisProj304Test(unittest.TestCase):
    """Rules that close the findings of the analysis of run PROJ-304 (autodrive, demo-ios)."""

    def assertPattern(self, text, pattern, message=None):
        self.assertIsNotNone(re.search(pattern, text, re.S), message or f"pattern missing: {pattern}")

    def section(self, title):
        return MODES["autodrive"].split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]

    def test_m1_profile_command_that_does_not_run_goes_to_the_decision_gate(self):
        self.assertPattern(SKILL, r"A profile command that does not run in the repository[^\n]*nobody replaces "
                                  r"`test` or `gate` on their own[^\n]*`decision` gate")
        self.assertIn("`- <ISO> effective gate: <full command>`", SKILL)
        self.assertPattern(SKILL, r"\| `decision` \|[^\n]*profile command that does not run in the repository")
        # QA and the validation of the PASS accept the command of the note, and only that one
        self.assertPattern(MODES["review"], r"with the `effective gate:` note in `## Notes`, its command")
        self.assertPattern(SKILL, r"from then on it holds, in every round, in place of the profile field, in the "
                                  r"request and in the validation of the `PASS`")
        self.assertIn("`effective test:`", SKILL)

    def test_m2_evidence_harness_stays_in_evidence_and_leaves_the_worktree(self):
        qa = REQUESTS["qa"]
        self.assertPattern(qa, r"evidence harness[^\n]*source is also kept in "
                               r"`\{\{run_dir\}\}/\{\{prefix\}\}<name>`[^\n]*remove it from the worktree and `git "
                               r"status --porcelain` comes back empty with the same `HEAD`")
        self.assertPattern(qa, r"`## Observations` says the harness is not part of the commit")
        # the permanent test still requires a commit by the Developer
        self.assertPattern(qa, r"A new test you propose as permanent coverage[^\n]*only counts after the "
                               r"Developer includes it in a commit")

    def test_m2_generator_in_qa_comes_back_clean(self):
        self.assertPattern(REQUESTS["qa"], r"a command that rewrites a repository file \(code generator\) is "
                                           r"followed by `git status --porcelain`, which must come back empty")

    def test_m3_test_list_uses_extended_regex_and_predictable_name(self):
        self.assertIn("`python3 <skill>/scripts/rounds.py before <run_dir>`", SKILL)
        self.assertIn("`tests-before-rNN.txt`", SKILL)

    def test_m4_open_and_resolved_gap_have_their_own_format(self):
        for format_name in ("`- open gap: <what is missing> (decides: <who>)`",
                        "`- resolved gap: <what was missing> (reading: <which>; reason: <why>)`",
                        "`- note: <text>`"):
            with self.subTest(format_name=format_name):
                self.assertGreaterEqual(REQUESTS["planner"].count(format_name), 2)  # literal and explanation of the template
        self.assertIn("Only an `open gap` requires a decision before the contract is approved.", SKILL)
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"no `open gap:` line[^|]*`resolved gap:` and `note:` do not block")
        self.assertPattern(policy, r"a reading that widens the ticket's scope is an `open gap` and becomes Adjust")
        self.assertPattern(self.section("Pilot"), r"`## Gaps` section carries one row `\| gap \| class \| "
                                                  r"decision \|`")

    def test_m5_docs_only_minor_does_not_open_a_round(self):
        policy = self.section("Policy per gate")
        self.assertPattern(policy, r"purely documentary `minor`[^.]*opens no round[^.]*`deferred` with the reason "
                                   r"`docs-only`[^.]*deferred `minor`")
        self.assertPattern(policy, r"documentary `minor` finding, in the terms of the paragraph above, gets "
                                   r"`deferred`")
        self.assertPattern(self.section("Pilot"), r"`deferred` carries the reason `rewrites-history` or "
                                                  r"`docs-only` at `review-NN`")
        self.assertPattern(self.section("Final gate"), r"the deferred `minor` \(the `docs-only` deferred ones go "
                                                       r"here\)")

    def test_final_gate_brings_the_qa_observations(self):
        self.assertPattern(self.section("Final gate"), r"QA observations of the last round \(`## Observations` of "
                                                       r"`round-NN-qa.md`")

    def test_reviewer_describes_the_final_state_and_the_developer_fixes_the_finding(self):
        review = MODES["review"]
        self.assertPattern(review, r"the Suggestion describes the final state of the excerpt[^\n]*with the "
                                   r"Suggestion applied, the Finding no longer holds")
        self.assertPattern(review, r"Fix what the Finding describes; the Suggestion is one way, not the limit")

    def test_reviewer_cites_path_line_and_inferred_stays_in_the_observations(self):
        review = MODES["review"]
        self.assertPattern(review, r"Every finding cites in `Location` the `path:line`[^\n]*`- inferred: ")
        self.assertPattern(review, r"scripts/rounds\.py review <run_dir>")
        self.assertPattern(review, r"- inferred: <only when there is one")

    def test_b2_request_is_kept_and_the_check_leaves_a_note(self):
        self.assertIn("`<run_dir>/requests/<role in lowercase>-rNN.md`", SKILL)
        self.assertIn("the new request gets `-retry` (Developer, Critic, Reviewer) or `-reask` (QA) before `.md`", SKILL)
        self.assertIn("the script writes in `## Notes` the line `- <ISO> request <role>-rNN: request.py 0`", SKILL)
        self.assertNotIn("and record in `## Notes` the line `- <ISO> request", SKILL)

    def test_b2b_request_written_once_and_the_worker_reads_from_the_file(self):
        self.assertIn("prints `send: <path>`", SKILL)
        self.assertIn("`<inputs>/request-developer-rNN.md`", SKILL)
        claude_code = ADAPTER_FILES["claude-code"]
        self.assertNotIn("initial instruction equal to the request", claude_code)
        self.assertNotIn("Deliver a complete request", claude_code)
        self.assertIn('`role: <Role>` and, on the next line, "Read the file <path> and follow the request '
                      'written in it."',
                      claude_code)
        self.assertPattern(claude_code, r"never copy the text of the request into the `prompt`")
        self.assertPattern(claude_code, r"Developer[^\n]*never[^\n]*`<run_dir>`")
        self.assertPattern(claude_code, r"Retry and reask[^\n]*`SendMessage`[^\n]*short prompt")
        for host, text in ADAPTER_FILES.items():
            self.assertNotIn("Whole request", text, host)
            self.assertNotIn("manual request", text, host)

    def test_b3_exact_developer_command_with_the_run_resource(self):
        self.assertPattern(REQUESTS["developer"], r"In `## Checks`, write the exact command of each check, copied "
                                                  r"from the terminal")
        self.assertPattern(SKILL, r"this run's destination \(the RUN_ID or the UDID recorded in "
                                  r"`environment.md`\) in the `test` and `gate` commands in `## Checks`, when the "
                                  r"platform defines a resource placeholder")
        self.assertPattern(SKILL, r"the other commands of `## Checks` \(item listed\): check that they use this "
                                  r"run's resource")

    def test_b5_ios_platform_declares_visual_validation(self):
        text = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text()
        section = text.split("## Visual validation", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("Real-screen harness", "It does not give `PASS` on a full-screen expectation", "system "
                                                                                                  "permission "
                                                                                                  "alerts",
                       "xcresulttool get test-results summary", "- reproducible variants:", "fire-measurements/1"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)
        self.assertIn("platform's optional `## Visual validation`", SKILL)


class AutodriveFindingsProj305Test(unittest.TestCase):
    """Guards of the fixes from the analysis of the PROJ-305 autodrive."""

    def test_final_gate_comes_from_a_script_and_repeats_what_decides_in_the_question(self):
        final = MODES["autodrive"].split("## Final gate", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`python3 <skill>/scripts/final.py <run_dir>`", final)
        self.assertIn("Show the full output before the question", final)
        self.assertIn("Use the printed recommendation", final)
        self.assertIn("Repeat in the question itself", final)

    def test_fix_without_guidance_keeps_the_gate_open(self):
        mode = MODES["autodrive"]
        answer = next(line for line in mode.splitlines() if line.startswith("| Fix without guidance |"))
        self.assertIn("`phase: awaiting-decision`", answer)
        self.assertIn("`next action: guide the final adjustment`", answer)
        self.assertIn("only after receiving the guidance", answer)
        resume = mode.split("## Resume", 1)[1]
        self.assertIn("`next action: guide the final adjustment`: take up the guidance question", resume)
        # Crash between the final decision and the effect: applies the effect by the line already written, without a new question.
        self.assertIn("A final answer already recorded in `final | end` after the last opening closes that "
                      "gate's question", resume)
        self.assertIn("If the effect already left a new contract or round on disk, go on from there", resume)
        self.assertIn("Use `final-N-opening` for the opening and `final-N-answer` for the answer", mode)
        self.assertIn("scripts/record.py resume", SKILL)

    def test_reduced_qa_only_for_a_test_adjustment(self):
        self.assertIn("Reduced QA, only for an adjustment that changes only tests", SKILL)
        self.assertIn("`git diff --name-only <commit of the PASS>..HEAD` lists only `test_paths` paths", SKILL)
        self.assertIn("`- <ISO> reduced qa rNN: <commit of the PASS>..<HEAD>`", SKILL)
        self.assertIn("`evidence/rNN-discriminates.txt`", SKILL)
        self.assertIn("`inherited rMM` in the evidence", SKILL)
        self.assertIn("A file outside `test_paths` or a counterproof that does not discriminate: full QA", SKILL)

    def test_test_only_minor_does_not_open_a_round(self):
        policy = MODES["autodrive"].split("## Policy per gate", 1)[1].split("| Gate |", 1)[0]
        self.assertIn("a test title or test code, without changing product code", policy)
        self.assertIn("the last round's QA proved the behavior with its own evidence", policy)

    def test_new_test_enters_the_canonical_gate(self):
        self.assertIn("platform's optional `## New tests`", SKILL)
        self.assertIn("QA checks the selection in the file and runs the new test, and the Reviewer checks in the "
                      "log and artifacts that the gate ran it", SKILL)
        self.assertIn("does the new test run in the `gate`", MODES["review"])
        ios = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text()
        section = ios.split("## New tests", 1)[1].split("\n## ", 1)[0]
        for excerpt in ("DemoAppFastTests.xctestplan", "FAST_SWIFT_TESTING_SUITES", "`## Files`"):
            with self.subTest(excerpt=excerpt):
                self.assertIn(excerpt, section)

    def test_real_use_reaches_the_planner_and_qa(self):
        self.assertRegex(SKILL, r"platform's optional `## Real use`[^\n]*to the Planner, in every contract, and to "
                                r"QA, when some expectation of the contract carries `by real use:`")
        self.assertIn("uses the product through its real entry point", REQUESTS["qa"])

    def test_expectations_does_not_prescribe_the_test_method(self):
        self.assertIn("Expectations describes observable behavior and does not prescribe the method of the "
                      "permanent test", REQUESTS["planner"])
        self.assertIn("goes in Intent or Context, which the Developer receives", REQUESTS["planner"])
        self.assertIn("never the text of an expectation as a demand on the method of the test", MODES["review"])

    def test_run_md_is_written_by_literal_path_to_open_the_panel(self):
        conventions = SKILL.split("## Conventions", 1)[1].split("\n## ", 1)[0]
        self.assertIn("The live panel opens on its own when the `Write` or `Edit` tool writes `run.md`", conventions)
        self.assertIn("literal absolute path", conventions)
        self.assertIn('never through `cat > "$RD/run.md"`', conventions)

    def test_forms_the_guard_refuses_are_the_ones_the_skill_warns_about(self):
        conventions = SKILL.split("## Conventions", 1)[1].split("\n## ", 1)[0]
        warning = next(line for line in conventions.splitlines() if "always open a permission prompt" in line)
        guard = (ROOT / "hooks/guard.ts").read_text(encoding="utf-8")
        for warned, refused in (("a shell variable", "without a shell variable"), ("`$(...)`", "write its value literally"),
                                ("a loop", "without a loop"), ("`sed -i`", "not with `sed -i`"),
                                ("`cd` followed by git", "`git -C <directory>`"), ("`-exec`", "without `-exec`")):
            with self.subTest(form=warned):
                self.assertIn(warned, warning)
                self.assertIn(refused, guard)

    def test_panel_reads_the_vocabulary_that_the_skill_writes(self):
        sys.path.insert(0, str(ROOT / "skills/fire/scripts"))
        import record

        parse = (ROOT / "hooks/parse.ts").read_text(encoding="utf-8")

        def listed(pattern):
            return set(re.findall(r"[a-z][a-z-]*", re.search(pattern, parse)[1]))

        self.assertEqual(listed(r"STAGES: Stage\[\] = \[(.*?)\]"), record.STAGES)
        self.assertEqual(listed(r"const EVENTS = \[(.*?)\]"), record.EVENTS)
        self.assertEqual(set(re.search(r"\((approval\|[^)]*)\)", parse)[1].split("|")), record.KINDS)
        self.assertEqual(set(re.search(r"\((contract\|limit\|[^)]*)\)", parse)[1].split("|")), set(record.GATES))
        for literal in ("guide the final adjustment", "sensitive contract gate", "gate final"):
            with self.subTest(literal=literal):
                self.assertIn(literal, parse)
                self.assertIn(f"next action: {literal}", MODES["autodrive"])
        self.assertIn("PROTOCOL = 'fire/2'", parse)
        self.assertIn("- protocol: fire/2", SKILL)


class FireProbeReturnTest(unittest.TestCase):
    def test_probe_literal_asks_for_the_return_line(self):
        self.assertIn("Run, without changing or rewriting it, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' "
                      "'{{inputs_dir}}' '{{run_dir}}/probe.md' {{probe}}` and return the output and the exit "
                      "code. Finally, answer on a single line `FIRE-DONE {{run_dir}}/probe.md`, or `FIRE-BLOCKED "
                      "{{run_dir}}/probe.md <reason>` if you could not run the script.", REQUESTS["probe"])

class FireStepWrapperAdapterTest(unittest.TestCase):
    def test_claude_code_chains_the_next_script_to_wait(self):
        cc = ADAPTER_FILES["claude-code"]
        for excerpt in ("wait.py --name <name> <output> && python3 <skill>/scripts/inputs.py --check "
                        "<run_dir>/contract-rN.md && cat <output>",
                       "wait.py --name <name> <output> && python3 <skill>/scripts/rounds.py qa <run_dir>"):
            self.assertIn(excerpt, cc)
        self.assertNotIn("&& python3 <skill>/scripts/step.py build", cc)
        # the phrase test_isolation pins stays
        self.assertIn("run without changing or rewriting it `python3 <skill>/scripts/wait.py --name <name> "
                      "<output>`", cc)

    def test_claude_code_waits_in_the_same_turn_as_the_request(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertIn("In the same message as the `Agent` or `SendMessage`", cc)
        self.assertNotIn("agentId", cc)
        self.assertNotIn("the path of the worker's transcript", cc)
        self.assertIn("Code 3", cc)

    def test_claude_code_requests_before_waiting(self):
        cc = ADAPTER_FILES["claude-code"]
        self.assertNotIn("parallel Bash call", cc)
        self.assertNotIn("even before the `Agent` creates it", cc)
        self.assertIn("first the `Agent` or `SendMessage`, then the Bash call", cc)
        self.assertIn("Agent(description=<core name>,", cc)
        self.assertNotIn("Agent(name=", cc)
        self.assertIn("`agent:` line", cc)

    def test_without_a_signal_the_default_host_does_not_open_the_gate(self):
        self.assertIn("No signal: use `claude-code`, without asking", SKILL)
        self.assertIn("Without an explicit host, only the `supported` ones count", SKILL)

    def test_herdr_only_cites_commands_of_its_script(self):
        text = ADAPTER_FILES["herdr"]
        self.assertEqual(set(re.findall(r"`herdr\.py (\w+)", text)),
                         {"check", "show", "recruit", "trust", "send", "wait", "dismiss"})
        self.assertIn("`python3 <skill>/scripts/herdr.py`", text)

    def test_claude_code_only_stops_an_active_worker(self):
        dismiss = ADAPTER_FILES["claude-code"].split("## Dismiss", 1)[1]
        self.assertIn("`worker: stopped`", dismiss)
        self.assertIn("`worker: active`", dismiss)
        self.assertIn("TaskStop(<agent id>)", dismiss)

class OpenCandidatesTest(unittest.TestCase):
    def test_project_gate_uses_the_candidate_line(self):
        self.assertIn("from the script's `candidate:` line", SKILL)
        self.assertIn("in each option, the `repository` of the candidate profile", SKILL)
        self.assertNotIn("read from the candidate's file in the profiles folder", SKILL)


class PlatformArtifactsTest(unittest.TestCase):
    def test_ios_says_who_copied_the_summaries(self):
        ios = (ROOT / "skills/fire/platforms/ios-simulator.md").read_text(encoding="utf-8")
        self.assertNotIn("that it copied", ios)
        self.assertIn("`xcresult` summaries that `step.py gate` copied", ios)


if __name__ == "__main__":
    unittest.main()


class FireAssembledRequestTest(unittest.TestCase):
    def test_skill_orders_assembling_the_four_requests(self):
        self.assertIn("python3 <skill>/scripts/request.py assemble <run_dir> <Role>", SKILL)
        self.assertIn("in the same Bash call", SKILL)
        for role in ("Planner", "Probe", "Developer", "QA", "Critic"):
            with self.subTest(role=role):
                self.assertIn(f"request.py assemble <run_dir> {role}", SKILL)
        self.assertIn("request.py assemble <run_dir> Reviewer", MODES["review"])
        self.assertIn("request.py assemble <run_dir> Pilot --gate <gate>", MODES["autodrive"])

    def test_reader_literals_in_the_docs_and_templates_are_the_same(self):
        # R3 of PROJ-202: the template is what the worker reads; the doc says what it carries, and the two may not diverge
        literal = re.compile(r'literally:? "([^"]+)"')
        pilot = MODES["autodrive"].split("\n## Pilot\n", 1)[1].split("\n## ", 1)[0]
        step3_text = MODES["review"].split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        fix = MODES["review"].split("## Fix review", 1)[1].split("\n## ", 1)[0]
        step5_text = re.search(r"^   - With `isolated_context: yes`, write `phase: critique`[^\n]*", SKILL, re.M).group(0)
        for template, excerpt, how_many in (("pilot", pilot, 1), ("reviewer", step3_text, 6), ("reviewer", fix, 1),
                                        ("critic", step5_text, 1)):
            findings = literal.findall(excerpt)
            self.assertEqual(len(findings), how_many, template)
            for phrase in findings:
                with self.subTest(template=template, phrase=phrase[:50]):
                    self.assertIn(phrase.replace("review-MM", "review-{{mm}}"), REQUESTS[template])

    def test_skill_no_longer_has_the_worker_literals(self):
        for literal in ("Work only in `directory:`: enter it", "Record each requirement once",
                        "Do not run the canonical gate", "The shell of your commands is zsh",
                        "Write the least code that fully meets the contract"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, SKILL)
                self.assertTrue(any(literal in text for text in (*REQUESTS.values(), REQUEST_PY)))

    def test_stage_1_planner_receives_the_stage_2_request(self):
        stage2 = SKILL.split("### 2. Derive and present the contract")[1].split("### 3.")[0]
        self.assertIn("to the Planner recruited in stage 1", stage2)
        self.assertNotIn("recruit `fire-<RUN_ID>-planner-rN`", stage2)

    def test_planner_template_triggers_keep_without_opening_a_critique(self):
        self.assertIn("or record a relevant technical decision without opening a critique.", REQUESTS["planner"])


class FireOpenSheetTest(unittest.TestCase):
    """Target 12: the Orchestrator uses the sheet of `step.py open` instead of exploring the skill and the environment."""

    def test_skill_does_not_order_reading_roots_by_shell(self):
        self.assertNotIn("printf 'FIRE_OUT=", SKILL)

    def test_skill_uses_the_sheet_from_open(self):
        self.assertIn("`roots:`", SKILL)
        self.assertIn("`trust:`", SKILL)
        self.assertIn("do not read the profile or the variables", SKILL)

    def test_adapter_applies_the_permission_line(self):
        text = ADAPTER_FILES["claude-code"]
        self.assertIn("`permission:` line of `step.py open`", text)
        self.assertIn("printenv CLAUDE_PID", text)

    def test_roots_without_open_by_shell(self):  # resume, teardown and correction do not run open
        self.assertRegex(SKILL, r"Without `open`[^\n]*shell[^\n]*empty")

    def test_repository_checked_by_the_sheet(self):
        self.assertIn("by the `repository:` and `origin:` lines of `open`, without another command", SKILL)

    def test_contract_revision_without_new_code_goes_back_to_qa(self):
        self.assertRegex(SKILL, r"Contract revision without new code[^\n]*`round-NN-qa-contract-rM\.md`[^\n]*`evidence-contract-rM/`"
                                r"[^\n]*new QA")

    def test_size(self):
        self.assertLessEqual(len(CORE.encode()), 43600)
        self.assertLessEqual(len(SKILL.encode()), 75400)  # with the stages; +800: the contract revision without new code
        self.assertLessEqual(len(ADAPTER_FILES["claude-code"].encode()), 10248)
