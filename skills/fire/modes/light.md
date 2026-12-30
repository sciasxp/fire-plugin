# Light mode: `Fire light for <task>`

For a small task: the Orchestrator writes the contract in the Planner's place, no Critic runs and the run has at most 2 rounds before the human is asked. The isolated Developer and QA, the approval of the contract, the evidence per expectation and the review stay as they are. Everything in the skill applies, except what this file says.

## Activation

- Explicit request `Fire light for <task>`, or `Fire light autodrive for <task>` (`modes/autodrive.md` applies too), with `, base <branch>` and `in <project>` as in normal Fire. Never propose or choose light on your own, not even for a task that looks small.
- It does not combine with `mode: qualification` or `mode: correction`: refuse, without creating the run.
- Write `- light: yes` in `run.md` at creation. An existing run never gains the field.

## Contract

1. In stage 1, do not recruit the Planner: `agents` stays `-`. A visual ticket (`modes/visual-ticket.md`) leaves light now (see "Leaving light").
2. In stage 2, step 2, assemble the Planner's request as usual, with the same notes, and read the file of `send:`: here you follow it yourself, reading only the files the change needs. Write `<run_dir>/contract-rN.md` with the `Write` tool, without answering `FIRE-DONE`. Keep it short: only the requirements, at most 3 expectations and at most 5 files in `## Files`, each one named, without a directory. Do not squeeze two behaviors into one expectation or leave out a file to fit.
3. Check it as in step 4 and run `python3 <skill>/scripts/rounds.py light <run_dir>`. A format failure you fix in the same file, before any gate. Exit 1 lists why the contract is not light: leave light. Exit 2: `awaiting-decision` with the error.
4. In place of the critique, write the note `- <ISO> critique contract-rN: waived (no trigger)`, also in auto drive, and go on to step 6. At the `contract` gate, say that the Orchestrator wrote the contract and that no Critic read it.
5. After an Adjust, or a revision asked for later, you write `contract-r(N+1)` and repeat steps 3 and 4. The `planner` gate does not exist while the run is light.

## Rounds

The limit is 2 rounds instead of 5. At the limit, the `limit` gate works as in the skill: raising takes it to 7.

## Leaving light

The run goes on as normal Fire, with the same RUN_ID, and never goes back to light:

1. Run `python3 <skill>/scripts/record.py state <run_dir> light=no` and write in `## Notes` the line `- <ISO> light: dropped (<reasons>)`.
2. Recruit the Planner. Without a contract yet, it writes `contract-r1.md`; with a contract refused in "Contract", step 3, it writes `contract-r(N+1).md`, and the `--note` carries the reasons.
3. Follow stage 2 of the skill from step 2, with the critique when it applies. The limit goes back to 5 rounds.
4. At the `contract` gate, say that the run left light and why.
