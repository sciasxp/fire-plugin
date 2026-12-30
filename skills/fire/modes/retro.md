# Retro mode: retrospective at the end of the run

Shows the human what the workers stumbled on and worked around without saying so (declared obstacles and tool errors in the transcripts) and offers to fix the Fire instructions that caused the stumble. The Orchestrator does the retro alone: it recruits no worker, does not read or write the worktree or the product repository and never changes `run.md` or the phase. Everything the retro produces stays in `<run_dir>/retro.md` and `<run_dir>/retro-proposal.md`.

## When

- In the same turn that writes `phase: completed` or `phase: closed`, in any mode (normal, auto drive, correction, qualification), after the run summary. A run without any worker in `agents` has no retro.
- Explicit request "Fire retro <RUN_ID>": only with the run in `completed` or `closed`; in any other phase, answer that the retro applies to a terminal run and stop, without writing anything.
- The human's answer to the `retro` or `retro-apply` gate of a terminal run: go on from here, at the step of the answered gate. It does not go through "Resume and answers" of the skill.
- In auto drive, the `retro` and `retro-apply` gates belong to the human, like `final`: the Pilot does not answer them.

## Steps

1. Without `<run_dir>/retro.md`, run `python3 <skill>/scripts/retro.py <run_dir>` and write the output to `<run_dir>/retro.md`. Exit 2: report the stderr line and stop; the run stays terminal. With an existing `retro.md`, reuse it.
2. With `- findings: 0`, add one line to the summary: `retro: no declared obstacle or tool error`, plus `(transcripts not found: errors not checked)` when `- transcripts: 0`. Done.
3. With findings, present in the text before the question the path of `retro.md`, the header counts and the lines of `## Declared obstacles` and `## Tool errors` (up to 10 in all, the highest counts first). Ask through the `retro` gate: Propose fix; Ignore. Recommend Propose fix when an error repeats in more than one worker or an obstacle cites `source:` inside `<skill>/`; otherwise, Ignore.
   - Ignore: add to `retro.md` the section `## Fix` with `- <ISO> ignored` and stop.
4. Propose fix. For each cause, read the finding and, when needed, the transcript excerpt around the error (the path is in `## Transcripts`). One proposal per cause, not per finding; at most 5. The target is:
   - `skill`: the instruction the worker followed, or that was missing from the request, is in a file of `<skill>/` outside `scripts/` and `tests/` (adapter, platform, mode, stage or `SKILL.md`);
   - `outside`: the cause is in the product repository (`AGENTS.md`, `Makefile`), in the environment, in the host or in the harness, or requires changing code in `scripts/` or `tests/`. Recommendation only, without editing.

   A finding without a clear cause does not become a proposal: list it in `## No proposal` with the reason. Write `<run_dir>/retro-proposal.md`:

   ```markdown
   # Retro proposal <RUN_ID>

   ## P1
   - finding: <line of retro.md>
   - target: skill
   - file: <absolute path>
   - reason: <why the change avoids the finding in the next run>
   ### Current
   <exact excerpt of the file, or `-` for an insertion, with the anchor line in `reason`>
   ### New
   <text that replaces the excerpt>

   ## No proposal
   - <finding>: <reason>
   ```

   An `outside` proposal carries `- file: -` and the recommendation in `### New`, without `### Current`.
5. Present each proposal (target, file, current → new, in a few lines) and ask through the `retro-apply` gate: Apply; Adjust (detail through the free answer); Discard. Recommend Apply when there is a `skill` proposal; with only `outside`, Discard (the recommendations were already shown). The free answer may restrict what is applied ("apply P1 and P3").
   - Adjust: rewrite the cited proposals and present the gate again. At most two adjustments; at the third gate, the options are only Apply and Discard.
   - Discard: add `## Fix` with `- <ISO> discarded` to `retro.md` and stop.
6. Apply, only the chosen `skill` proposals:
   - Skill installed as a plugin (`git -C <skill> rev-parse` fails): do not edit, because the next update would erase the change. Add to `retro.md` the section `## Fix` with `- <ISO> proposal for the Fire repository: <P…>`, show the text ready for an issue in `sciasxp/fire-plugin` and stop.
   - Run `git -C <skill> status --porcelain -- <file>`: a file with a pending change is not touched, and the proposal stays pending with the reason `pending change in the file`.
   - Replace the `### Current` excerpt with the `### New` one by exact substitution. Excerpt not found, or found more than once: pending proposal, without approximate editing.
   - Do not commit or push. With any file changed, run from the root of the skill's repository (`git -C <skill> rev-parse --show-toplevel`) `python3 -m unittest tests.test_process_contract`. If it fails: undo only your own replacements with the reverse substitution, mark those proposals as pending with the test that failed and report.
   - Add to `retro.md` the section `## Fix` with `- <ISO> applied: <P…>; pending: <P… (reason)> or -; files: <paths> or -; tests: <command> → <code>`. Report the `git -C <skill> diff --stat` and say that the commit is left to the human.
