# Teardown mode: `Fire teardown <RUN_ID>`

Removes the resources of a terminal run (worktree, platform resources, inputs) without changing the phase or recruiting workers again. Whether the mode applies, and the choice of the RUN_ID, is decided by "Modo teardown" in `SKILL.md`. Everything in the skill applies (conventions, limits, adapter), except what this file says.

## Steps

1. Run `python3 <skill>/scripts/project.py run <run_dir>`; an exit other than 0 refuses the teardown without changing anything, reporting the `reason:` line to the human. Read `run.md`, `environment.md`, the profile of the `profile:` line and the profile's platform; `teardown` is the only profile field that runs a command. Require `protocol: fire/2`; refuse legacy runs without changing them.
2. Accept only `phase: closed` or `phase: completed`. For a normal `completed` Fire, prove that `origin/<branch>` contains the `last validated commit`: compare the SHAs from `git ls-remote`; if they differ, `fetch` the branch and confirm `git merge-base --is-ancestor <V> <S>`. Remote unreachable, branch missing or ancestry not proven refuses the teardown. With the note `publication: <published branch> <P>..<S>` in `run.md` (the human published by cherry-pick on another branch), the proof also holds by patch: confirm that `origin/<published branch>` contains `<S>`, by the same `ls-remote` and ancestry comparison, and that the output of `git diff <base SHA> <V> | git patch-id --stable` equals that of `git diff <P> <S> | git patch-id --stable`. A different or empty patch-id refuses the teardown. The only exception is `mode: qualification` in `environment.md` and in `run.md`, with a formal QA `PASS` of the same `last validated commit`; revalidate the QA report and the evidence per expectation, and confirm that this commit is the clean `HEAD` of the worktree. The exception does not apply to normal Fire.
3. Require `teardown: pending` or `partial`; `done` is a no-op. Run `python3 <skill>/scripts/step.py identity` and compare the `identity:` line with the manifest. A different identity refuses.
4. Confirm that no worker can write. If `external_verification: yes`, use the adapter's `verify` and accept only `confirmed absent` (finished or was closed and can no longer write). If `no`, each worker must appear as `dismissed=<name>` or `absent=<name>` in `agents`; otherwise, refuse.
5. Remove only the resources identified in the manifest, from the main checkout:
   - Project command: with `teardown` other than `-`, run it with `{WORKTREE}` replaced by the worktree, before removing it. A failure or missing target is ignored. A preserved worktree also preserves what this command would remove.
   - Worktree: `git -C "<repository>" worktree remove "<worktree>"`, without `--force`. If it is dirty or cannot be removed, preserve it and mark the teardown partial.
   - Platform resources: after the attempt to remove the worktree, follow the platform's `## Teardown`.
   - Inputs: `rm -r "<FIRE_WORKTREE_ROOT>/.fire-inputs-<RUN_ID>"`, with the recorded root; first, copy to `<run_dir>` any build or quick fix report (`gate-rNN-fix-K.md`) that is not there yet.
6. Never remove a branch, the `run_dir` or the main checkout. Record `teardown: done <ISO>` when all the resources were removed or were already absent; if any remains, record `teardown: partial <reason>`. Add a note to `run.md`. A later call in `partial` tries only the remaining resources.

Uncommitted work is never removed: a dirty worktree stays. Without proof of ownership, preserve the resource and report the reason.
