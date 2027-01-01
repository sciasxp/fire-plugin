# Review mode: `Fire review <RUN_ID>`

A second reading of the code validated by QA, done by a worker that neither implemented nor tested the change. The Reviewer raises findings; the human decides which become a fix; the fix follows Fire's normal round. Everything in the skill applies (conventions, adapter, `run.md`, resume), except what this file says.

## When to accept

- Require the RUN_ID. Without it, present the `runid` gate with the ticket's runs in `phase: completed` and stop; never choose the most recent one.
- The run must be in `phase: completed`, with `protocol: fire/2`, `teardown: pending` in `environment.md` and `last validated commit` equal to the clean `HEAD` of the worktree. Any divergence refuses without changing the run.
- `mode: qualification` refuses: a qualification has no delivery to review.
- The review happens before the handoff of the skill's stage 6. It does not reopen a delivery already submitted or published; a failure after that uses `modes/correction.md`.
- Resolve the run's project as on resume, through `python3 <skill>/scripts/project.py run <run_dir>`; with an exit other than 0, refuse reporting the `reason:`, without writing anything.
- Use the same `host` and the same `environment` identity as the run, as on resume. With `isolated_context: no`, refuse: the Reviewer needs its own context.

## Stages

1. Number the review: `NN` is the next free number of `review-NN.md` in `<run_dir>`, starting at `01`. Decide whether it is a fix review or a full one ("Fix review" section) and write `phase: review` and `next action: await Reviewer review-NN (fix review-MM)` or `await Reviewer review-NN (full)`. This record is the decision: stage 4, the re-ask and the resume read it, they do not recompute it; a record without the parenthesis (old run) counts as full.
2. Run the canonical gate with `python3 <skill>/scripts/step.py gate <run_dir>`, in the background if it exceeds the host's time limit. It is the only time Fire runs it: the profile's `gate`, with the placeholders replaced (with the `effective gate:` note in `## Notes`, its command), in the worktree and at the `last validated commit`. It writes `<run_dir>/evidence/rNN-gate-orchestrator.txt` (with the `NN` of the round in force), which starts with `commit: <SHA>` and `$ <command run>`, the note `- <ISO> gate rNN: <code>` in `## Notes` and the platform's artifacts in `evidence/rNN-gate-*` (`artifacts:` line; `failed` does not pause). Already recorded for the same `HEAD`, it does not run again. `gate rNN: 0`: go on. Any other code: "Quick fix", below, before recruiting the Reviewer. Exit 2: `awaiting-decision` with the `reason:`. With the gate at 0, the same command runs the breaks QA declared in `## Counterproof`, each one a patch applied, tested and undone, and prints `counterproof:` lines: they do not stop the review, `request.py` takes them to the Reviewer, and a `survived` one has to come back as a `blocking` finding. Then recruit `fire-<RUN_ID>-reviewer-NN` through the adapter, with `directory:` at the worktree, and record `Reviewer-NN=<name>` in `agents`.
3. Assemble the request with `python3 <skill>/scripts/request.py assemble <run_dir> Reviewer` in a Bash call that would already do another step before sending, and send the path of `send:`, without reading or rewriting the file; the re-ask of stage 4 is `--variant retry --note -`. The `NN` and the scope come from the stage 1 record. The fields are `role: Reviewer`, `phase: review`, the `round:` in force, the `contract:` in force, `directory:` the worktree, `commit:` the `last validated commit` and `output: <run_dir>/review-NN.md`. The free text carries, besides the text of `requests/common.md` and `requests/hosts/<host>.md` at the end:
   - the absolute paths of the contract in force, of `ticket.md` and, when it exists, of `<run_dir>/design/` (the ticket's prototype and images), and the range `<base SHA>..<last validated commit>` (in a fix review, the range and the findings of the "Fix review" section);
   - the five lenses: adherence to the contract; regression and risk; project rules in the worktree's `AGENTS.md` and the files it points to (with the questions: did behavior change without an axiom created or changed; an axiom changed without a criterion that justifies it; a decision in `## Design` without a destination in `## Knowledge`); test quality (with the question: does the new test run in the `gate`, or does the plan or list the gate reads leave it out?); proportion;
   - for the proportion lens, literally: "Point out code the change did not need: what nothing uses (delete), what Swift/Foundation already does (stdlib), what the platform already does (native), what the project already has (reuse), what serves a need nobody asked for (yagni), the same behavior in fewer lines (shrink). Start the Finding with the tag (e.g.: `reuse: ...`) and end the Suggestion with the balance (`balance: -K lines`). State the finding and the replacement, without questions. Never suggest removing input validation, error handling that prevents data loss, security, accessibility or tests. At most 3 proportion findings, the largest cuts first, with severity `minor`, unless a project rule is violated.";
   - literally: "Probe the diff: for each new or changed behavior, which reachable input (empty, limit, repeated, out of order, interrupted, data stored before the change) gives a wrong result and still passes every test? When the ticket carries `- type: Bug`, also which variation of the reported input still reproduces it. A counterexample, with the input, the wrong result and the `path:line`, is a `blocking` finding; a suspicion that reading could not prove goes in `## Observations` as `- unconfirmed: <what is missing to confirm>`, at most 3.";
   - literally: "Fill `risk` with the risk of merging: `high` when a failure loses or corrupts data, crosses accounts or breaks authentication, or cannot be undone by shipping the previous version; `medium` when it breaks one flow and the data stays intact; `low` otherwise. The reason says what would break and, above `low`, what to check. It never changes the `verdict`.";
   - literally: "In each finding, the Suggestion describes the final state of the excerpt (how it should end up, including what goes out), not just the addition: with the Suggestion applied, the Finding no longer holds.";
   - literally: "Every finding cites in `Location` the `path:line` (or `path:line-line`) you read at the reviewed commit; what you cannot locate this way does not go in the table and goes in `## Observations` as `- inferred: <what and why>`.";
   - literally: "QA judges each expectation by the behavior. A finding about a test cites the Intent or Context requirement the test does not cover, never the text of an expectation as a demand on the method of the test.";
   - literally: "You only read: you do not edit, commit, or run builds or tests. The canonical gate already passed at this commit. Use `git -C <directory>` to read the diff and the code.";
   - the path of the gate's log and artifacts and, when there was a quick fix in the round, its range, with the warning that QA did not validate it (`request.py` takes both from `run.md`; without `gate rNN: 0`, it exits with 1);
   - when the range changes or deletes a `test_paths` file that already existed at its start, the list of those files, with the warning that a test weakened without a behavior change asked for in the contract is `blocking` (`request.py` takes it from `git diff`; if that fails, it exits with 1);
   - when a test changed after the red commit recorded in `## Red` of a build report, within the range, the list of those files with that commit, with the same warning (`request.py` takes it from the reports and from `git diff`);
   - with `execution_authorization: contract` in the run's profile, literally: "In this run the human authorized builds, tests and local commits in the worktree, despite the prohibition in `AGENTS.md`; do not raise that as a violation. You still only read.";
   - the `review-NN.md` template below, with the skill's field rule.
   Do not send the Developer's or QA's reports: the Reviewer forms its own opinion from the contract and the code.
4. Accept the report only if: it exists; `run` and `commit` match `run.md`; `review` is `NN`; `scope` is present and `fix review-MM`, with the `MM` of the `next action` record, if it is a fix review, and absent if it is full; the `verdict` is `APPROVE` or `REQUEST-CHANGES`; each finding has an `Id`, severity `blocking` or `minor` and a location; `python3 <skill>/scripts/rounds.py review <run_dir>` (on the retry, `--report review-NN-retry.md`) exits 0, that is, every `Location` cites a `path:line` that exists at the `commit` and every `survived` break of the counterproof has a `blocking` finding that cites it; the `HEAD` did not change and the worktree is still clean. A report invalid or missing after `FIRE-DONE` gets a single re-ask to the same worker, with output `review-NN-retry.md` and the wrong field pointed out. Still invalid, or `FIRE-BLOCKED` came: `awaiting-decision` with the reason.
5. Dismiss the Reviewer and record `Reviewer-NN=dismissed=<name>` as soon as the adapter confirms.
6. Single gate: write `phase: awaiting-decision` and `next action: decide the findings of review-NN`. Present in the text the verdict, the `risk` line and the table of findings, the blocking ones first, and then the `review-NN` gate through the `ask` operation. With multi-select in the host and up to 3 findings, the options are the findings: the selection answers "fix <ids>", an answered empty selection counts as "approve without fixes" and "close" goes through the free answer. Without multi-select or with 4+ findings, the options are "Fix all blocking", "Fix a selection" (detail through the free answer, e.g.: "F1 F3"), "Approve without fixes" and "Close". Recommended: fix the blocking ones when there are any; without blocking, "Approve without fixes". End the turn.

## Quick fix

What the gate points out after the `PASS` (lint, documentation, an existing test outside `test`) is fixed here, without Fire's stages: it opens no round and does not count toward the limit, has no `rounds.py before` or `build`, is not bound to `## Files`, does not go back to QA, does not revise the contract and does not ask the human or the Pilot.

1. Stay in `phase: review`, with the `next action` of stage 1. Assemble the request with `python3 <skill>/scripts/request.py assemble <run_dir> Developer --variant gate` and recruit a new Developer, recorded in `agents` as `Developer-rNN-gate-K=<name>`. The script copies the gate log to `<inputs>`, numbers the attempt `K` and exits with 1 after the second.
2. With `FIRE-DONE`, dismiss the worker and run `python3 <skill>/scripts/step.py gate <run_dir> --fix`. With `gate rNN: 0`, it writes the note `- <ISO> quick fix rNN: <previous SHA>..<HEAD>` and changes the `last validated commit`: go on with stage 2 at the recruitment of the Reviewer, who reads the diff already with the fix. Any other code: return to step 1, with the second attempt. Exit 2 for a missing commit or a dirty worktree counts as an attempt: return to step 1, with the `reason:` in `--note -`. Any other exit 2 (`HEAD` that does not descend from the validated one, worktree changed by the gate, wrong phase): step 3, with the `reason:`.
3. `FIRE-BLOCKED` (the fix would change the contract's behavior, the failure already exists at the base or comes from the environment) or a second attempt without the gate at 0: write `phase: awaiting-decision` and `next action: decide the quick fix rNN`, and present the skill's `decision` gate, without Record erratum (it would complete with a red gate), with the command, the code, the log excerpt and the `cause` of each attempt.

Answers to this gate: Guide with an environment failure already solved runs `step.py gate <run_dir> --rerun` (with `--fix`, if the `HEAD` already has a fix commit); any other guidance opens round N+1 through stage 4 of the skill, and Revise the contract opens `contract-r(N+1)`: in both, the next review is full. Close writes `phase: completed`, without a handoff; with commits above the `last validated commit`, the `next action` cites the unvalidated range and warns that a new review waits for the branch to return to the validated commit.

On resuming `phase: review` without `gate rNN: 0` at the `HEAD`: with `<inputs>/gate-rNN-fix-K.md` written and `HEAD` different from the `last validated commit`, follow step 2; without a fix requested, run stage 2.

## Answers to the gate

This table holds for `awaiting-decision` whose `next action` cites `review-NN`, including on resume. Resuming `phase: review` reuses a valid `review-NN.md` (according to the `next action` record) and goes to the gate; without a valid report, follow stage 4.

| Answer | Action |
|---|---|
| "Approve without fixes", empty selection or "approve" | record `approval review-NN`; write `phase: completed`, `next action: none`; repeat step 4 of the skill's stage 6, in which `rounds.py submit` releases the handoff |
| selection of findings, or "fix F1 F3" | record `adjustment review-NN` with the selection; open the next round through stage 4 of the skill |
| "Close", or "close" in text | record `rejection review-NN`; write `phase: completed` without changing the validated commit, without a handoff |

In the fix round:

- The chosen findings go into the Developer's request as symptoms, through the `--note` of `request.py assemble`: location, finding and suggestion, without the rest of the report. Before sending, replace every citation of an Expectations ID (`E<n>`) in the finding's text with the description of the behavior or with the Intent or Context requirement: the Developer does not receive Expectations. Tell the Developer, literally: "Fix what the Finding describes; the Suggestion is one way, not the limit. If applying it as is would leave the Finding standing (text still contradictory, case still uncovered), fix the whole excerpt and say so in `## Changes`."
- The round counts toward the skill's round limit. If the limit was already reached, present the limit gate first.
- A finding that changes behavior or scope opens `contract-r(N+1)`, by the skill's rule, before any round.
- QA validates at the new `HEAD` through stage 5 of the skill: by the "Proportional QA" section below when the round is eligible, the whole contract otherwise. With `PASS`, stage 6 of the skill writes the new `last validated commit` and returns to `completed`.
- The `HEAD` changed: the submission waits for a new review, with the gate at the new `HEAD`. The next review only runs with a new `Fire review <RUN_ID>`; it is a fix review or a full one, by the rule of the "Fix review" section.

## Proportional QA

Only in the round opened by `adjustment review-MM` (with or without `(pilot)`). It holds when there is a formal `PASS` in an earlier round on the same contract, with no `contract-r(N+1)` since then, no selected finding is `blocking` and no round after the `PASS` had a `FAIL`; otherwise, full QA. Before the request to QA, write the note `- <ISO> proportional qa rNN: <PASS commit>..<HEAD> (review-MM)` in `## Notes`. The `--note` of the request to QA carries the range, the path of the inherited `PASS` report and, literally: "Revalidate with evidence from this round every expectation whose earlier evidence exercises a file, test or symbol touched by the diff; the others carry `inherited rMM` and a line `- E<n>: <why the diff does not reach it>` in `## Inheritance`. When in doubt, revalidate." When the diff touches `test_paths`, also require the counterproof of `evidence/rNN-discriminates.txt`, as in step 6. Do step 1 in full; `rounds.py qa` checks the note, eligibility, inheritance and at least one expectation with evidence from the round itself. Formal defect only of eligibility (`proportional qa:` lines about decision, missing review, selection, `FAIL` or contract): redo the request to QA as full QA, without inheritance, in place of the re-ask of step 3.

## Fix review

`MM` is the last accepted `review`. `review-NN` is a fix review when the last decision in `## Decisions` for `review-MM` is `adjustment review-MM`, there is at least one round opened after it, and there is no `contract-r(N+1)` or other decision that opens a round (`adjustment final`, guidance at the `decision` gate) after it. The selected findings come from the answer recorded in the `adjustment review-MM` line, expanded by `review-MM.md` (for example "Fix all blocking"). A QA `FAIL` inside the fix does not make it full: a fix that needed more than one round because of a `FAIL` is still a fix review, because the range below covers all its rounds. It holds in normal Fire (new `Fire review <RUN_ID>` after the fix) and in auto drive. In any other case the review is full: first review, without `adjustment review-MM` or without a round after it, `contract-r(N+1)` opened since `review-MM`, `adjustment final` or guidance at the `decision` gate. In normal Fire, `Fire review <RUN_ID> full` asks for the full one; without the word, the rule above holds.

In a fix review:

- The range of the request is `<commit of review-MM.md>..<last validated commit>`; `commit:` of the request is still the `last validated commit`.
- The free text carries the fixed findings (`Id`, location, finding and suggestion, only those selected in `adjustment review-MM`) and, literally: "This is a fix review: you judge only two things, whether each listed finding was resolved and whether the fix diff introduced a new problem. You may read the rest of the code for context, but you do not raise a finding in code outside the diff, except what the fix broke. You do not reopen a finding of review-MM that was not selected. A listed finding that was not resolved comes back with the same Id and the same Location as in review-MM. The proportion lens applies only to the diff.";
- `review-NN.md` carries `- scope: fix review-MM` (template below).
- The other literal phrases of the request hold as in the full review.

## Auto drive

With `autodrive: yes` in `run.md` (`modes/autodrive.md`), the review is a stage of the run itself, not a separate request. With an adjustment in progress (`modes/adjust.md`), the normal Fire review holds, and this section does not apply. The rest of the file holds, except:

- **Precondition:** accepts `phase: delivery` (stage 6 of the skill, steps 1 and 2, writes `phase: review` and comes here) and, on resume, `phase: review`. It requires neither `Fire review` nor a RUN_ID, and the run does not go through `completed`. `teardown: pending`, `last validated commit` equal to the clean `HEAD` of the worktree, `isolated_context` and the other checks still hold. The `qualification` and `correction` modes never have `autodrive`.
- **Journal:** when requesting `review-NN`, write `review | stage-start` through `record.py`, with the key `review-NN-start` and, in the detail, full or fix review-MM and the range. This holds for every review, including the one that starts on its own after the `PASS` of a fix.
- **Gate:** the `review-NN` gate of stage 6 goes to the Pilot, not to the human, with its fixed catalog (`Fix a selection`, `Approve without fixes` and `Fail`, without `Close`, whatever the host). The policy, the `deferred` action, the `Fail` label and the validation live only in `modes/autodrive.md` (Pilot, Policy per gate and Caps); here, apply the answer by the answer table above, like the human's, with the line in `## Decisions` marked `(pilot)`. A `deferred` finding stays out of the `fix` list and goes on to the `final` gate. Exception: with the third `review-NN` accepted since the last `adjustment final` (or since the start of the run) and with findings, or with the second review with only `minor`, do not present the gate to the Pilot: follow the Caps of `modes/autodrive.md`.
- **Approve or hit the cap:** `Approve without fixes` (including when the Pilot rejects all the findings or leaves them `deferred`) does not write `phase: completed` or repeat the handoff: it leads to the `final` gate. The same holds for the third `review-NN` accepted since the last `adjustment final` (or since the start of the run), with or without findings, and for the second review with only `minor`, as described under the gate.
- **Quick fix:** runs on its own, without the Pilot. Blocked or exhausted, it goes to the Pilot through the `decision` gate. Before opening it, write `review | report` in the journal with the key `gate-rNN-K`, `gate <code>` in `detail` and `evidence/rNN-gate-orchestrator.txt` in `ref`: without that line, the resume would take the gate as already answered. `K` is the number of `gate` lines already in `pilot.md` plus 1, so that each opening has its own key. Closing is not an option of the Pilot.
- **Reviewer failure:** a report still invalid after the single re-ask, or `FIRE-BLOCKED`, does not go to `awaiting-decision` (step 4 above): the run goes to the `final` gate as a failure, with the reason, like the other mechanical cases.
- **Fix:** the fix follows the normal round (stage 4 of the skill). With `PASS`, stage 6 writes `phase: delivery` and the next review (`review-(NN+1)`) starts on its own, without a new `Fire review`, fix or full by the rule of the "Fix review" section, only up to the cap of 3: after the third `review-NN` accepted since the last `adjustment final` there is no other review without a new `adjustment final`.

## Template

`review-NN.md` (one row per finding; without findings, the table has only the header; `scope` only in a fix review, with `MM` the review whose findings were fixed, and the full review does not carry the field):

```markdown
# Review NN
- run: <RUN_ID>
- review: NN
- commit: <full reviewed sha>
- scope: fix review-MM
- verdict: APPROVE
- risk: <low|medium|high> — <reason>

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|
| F1 | blocking | Path/File.swift:42 | <what is wrong and why> | <suggested fix> |

## Observations
- <optional: what was read and what was left out>
- inferred: <only when there is one; what has no verifiable `path:line`, and why>
```

## Limits

- The fix review does not see what the fix diff does not touch: a defect born from the interaction of the fix with code outside the diff only shows up if the fix broke it visibly; the full QA and the gate are the safety net.
- The Reviewer and the Developer may be the same model. The human at the gate is the counterweight; Fire does not promise an adversarial review.
- The Reviewer only reads by convention. The check of the `HEAD` and the clean worktree catches the honest mistake, not a worker that tries to hide a change.
- The review does not publish, does not comment on the issue or ticket and does not replace the human review of the MR.
