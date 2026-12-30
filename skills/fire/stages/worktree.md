# Stage 3. Prepare the worktree

Only after `approval contract-rN` in `## Decisions`, and before any request to the Developer.

With `execution_authorization: contract`, without `approval execution` in `## Decisions` do not create a worktree or ask anything of the Developer, QA or the Reviewer: go back to the `contract` gate.

1. Write `phase: worktree`. Confirm the identity, writing in `FIRE_WORKTREE_ROOT` and `run_dir`, reading of the repository and the platform's `## Preflight`. If any check fails, pause without creating resources and record the dependency in `next action`.
2. If the worktree is already recorded, confirm that the identity (the `identity:` of `open` or the one recomputed on resume) is equal to `environment` and run the `step.py worktree <run_dir>` of step 4: it checks manifest and branch, does not recreate resources, creates `<inputs>` if missing and redoes the setup of step 5 when the most recent `setup:` note is missing or has a code other than 0. A platform resource still `-` in the manifest goes back to step 6; with `guaranteed_worker_access: no` and `<run_dir>/probe.md` missing or with a `failed` line, go back to step 7. Otherwise, write `phase: build` and advance the round.
3. For a new worktree, reserve `environment.md` with identity, `branch: -`, `worktree: -` and planned resources before the first creation.
4. Create the worktree with `python3 <skill>/scripts/step.py worktree <run_dir>`. It inspects local refs, remote refs and worktrees and creates the worktree from the SHA recorded in `base` in stage 2 (`git -C "<repo>" worktree add -b "<branch>" "<worktree>" "<SHA>"`); never use the HEAD of the checkout or a branch listed in `forbidden_bases`. Then it writes branch and worktree in `run.md` and in the manifest, creates `<inputs>` and runs step 5. It prints `branch:`, `worktree:`, `inputs:` and `setup:`. Exit 1 with `collision:`: `proposed branch` or `proposed worktree` was taken; go back to the contract gate without choosing another name. Exit 1 with `diverging manifest:` or exit 2, including the `reason:` of a mixed or partial state, which says what to record: `paused` with the printed line in `next action`.
5. With `setup` other than `-`, `step.py worktree` runs it from the worktree with `{WORKTREE}` replaced by it and records the note `- <ISO> setup: <code>` in `run.md`; `setup:` other than 0 (exit 1) pauses before the resources and the Developer, with the command and the `error:` line in `next action`. The worktree is already in the manifest and the teardown removes it; a file the setup creates must be ignored by the project's git, otherwise the worktree gets dirty.
6. Create the resources of the platform's `## Resources`, in its order, and write each one in the manifest, and its note in `run.md`, before going on.
7. If `guaranteed_worker_access: no`, assemble the request with `python3 <skill>/scripts/request.py assemble <run_dir> Probe` in the same Bash call as `step.py worktree` and recruit `fire-<RUN_ID>-probe` in the next turn. The request says to run `probe.sh` without changing it and answer `FIRE-DONE <run_dir>/probe.md` or `FIRE-BLOCKED <run_dir>/probe.md <reason>`. The script creates and deletes `.fire-probe` in the worktree and in `<inputs>`, runs `<probe>` and writes the report in `run_dir`; it exits with 0 only when everything worked. A code other than 0 or a missing report pauses before the Developer; do not mark the probe as an implementation worker. When the adapter requires the human's attestation about the probe, present the `probe` gate.
8. Write `phase: build`, `round: 01`. Update the manifest after each resource created; a crash or failure leaves the resources recorded, without a broad sweep.

A branch or worktree of another flow, or of uncertain authorship, is never used or changed, and no human answer adopts it. The branch and worktree recorded in `run.md` as this run's are not a collision. The only existing branch Fire adopts is the one recorded in the `run.md` of the origin of a `mode: correction` run, under the conditions of `modes/correction.md`.

## Templates

`environment.md` is reserved before creating resources and updated atomically after each creation:

```markdown
# Environment PROJ-123 20261016T120000Z
- ticket: PROJ-123
- run: 20261016T120000Z
- environment: <identity from step.py open>
- repository: /absolute/path/of/the/repo
- branch: <feature_branch>/PROJ-123-slug
- worktree: /absolute/path/<worktree_prefix>-PROJ-123
- <resource field>: <value>
- teardown: pending
```

In a qualification, add `- host: <selected>` and `- mode: qualification` when reserving `environment.md`, before creating the worktree or a platform resource. In normal runs, omit those optional fields. The resource fields come from the platform's `## Resources`, in its order, between `worktree` and `teardown`.
