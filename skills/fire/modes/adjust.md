# Adjust mode: `Fire adjust <RUN_ID>`

Fixes, in the same run and the same worktree, a problem the human found in a delivery already completed and not yet torn down. The run returns to `completed` only with a new QA `PASS`. Everything in the skill applies (stages 2 to 6, adapter, conventions, limits, resume, teardown), except what this file says.

## Preconditions

- Require the RUN_ID. Without it, present the `runid` gate with the ticket's runs in `phase: completed` and `teardown: pending`, and stop; never choose the most recent one.
- The run must have `protocol: fire/2`, `phase: completed`, `teardown: pending` in `environment.md` and `last validated commit` equal to the clean `HEAD` of the worktree, and must not have `mode: qualification`. `autodrive: yes` is accepted ("Autodrive" section).
- Submission does not matter: the handoff is idempotent and reuses the open MR.
- Any divergence refuses without changing the run and says which condition failed. With `teardown: done`: point to `Fire fix <TICKET>`. With the run outside `completed`: point to the resume, except in `closed`, which has no delivery to adjust. With a dirty worktree or `HEAD` at another commit: cite the state found; the human's changes stay as they are, and the new adjustment waits for the human to bring the worktree back to the `last validated commit`.

## Flow

1. **Collect the problem.** With no text in the request, ask only for the free text, without options. Record in `## Decisions`, through `record.py write` with `--gate adjustment`, the line `- <ISO> adjustment contract-rN [adjustment]: "<text on one line>"`, with the `N` of the contract in force. The `[adjustment]` mark names the request, not a gate of the table.
2. **Classify.** By the skill's rule on a change of behavior or scope:
   - **Observable** (behavior, screen, data, something QA would verify): path A.
   - **Not observable** (name, structure, comment, code organization without a verifiable effect): path B.
   - When in doubt, path A, so the human sees the contract.
3. **Path A: contract revision.** Write `phase: contract` and `contract: contract-r(N+1).md` to `run.md` before `request.py assemble` (the script takes the output from the `contract` field; without the change, the request points to the approved contract), and ask a new Planner, `fire-<RUN_ID>-planner-r(N+1)`, for `contract-r(N+1).md`, with the human's text through `--note`. The Planner frames the problem in `Decisions and gaps`:
   - **Covered by the contract:** a defect QA did not catch. Add an expectation that reproduces the symptom.
   - **Outside the contract:** a change of behavior or scope. Add the new expectation and record that it changes the contract.
   - **Not reproducible in the repository:** the report depends on data, environment or integration the repository does not have. It goes to `Out of scope`, with the justification; with "approve", follow stage 6, steps 2 to 4, without opening a round: the `last validated commit` stays the same.

   Present the skill's `contract` gate with the framing; the critique of stage 2 applies the same way. The `approval execution` already recorded still holds: it is the same run. The worktree already exists: the "approve" goes on to stage 4, with the round after the last one recorded.
4. **Path B: round on the contract in force.** Open the next round through stage 4, with the human's text through the `--note` of `request.py assemble`.
5. **Rounds.** Stages 4 and 5 of the skill. In path A, the first request to the Developer carries through `--note` the symptom and the instruction: "First write the failing test that reproduces the symptom; then fix it." QA validates the whole contract at the new `HEAD`.
6. **Complete.** Stage 6 of the skill: new `last validated commit`, `completed`, retro and, after a new review (`Fire review <RUN_ID>`), the same handoff.

## Adjustment in progress

- **Adjustment in progress:** `## Decisions` has an `[adjustment]` line and the phase is not terminal. The mark comes from `run.md` and holds on resume, which rereads this file.
- Closing or rejecting at a gate of the adjustment writes `phase: completed`, never `closed`: the validated delivery still stands. With commits above the `last validated commit`, the `next action` cites the unvalidated range and warns that the handoff waits for the human to bring the branch back to the validated commit.

## Autodrive

An `autodrive: yes` run only reaches `completed` through the human `final` gate, and after it the Pilot no longer decides. With an adjustment in progress:

- no Pilot is recruited, and the `contract`, `limit`, `decision` and `review-NN` gates go to the human, as in normal Fire;
- stage 6 follows steps 3 and 4 of the skill, without the detour to `review` and without the `final` gate; `Fire review` is the next step, because the submission requires a review.

## Limits

- The adjustment's rounds count toward the run's round limit. Limit already reached: the `limit` gate comes before opening the round.
- A text with several problems gets a single classification; one observable problem is enough for the whole set to follow path A.
- The human's text reaches the Developer only as a symptom or guidance, never as a contract.
- There is no new phase or field in `run.md`: the resume follows the recorded phase.
