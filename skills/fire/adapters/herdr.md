# Herdr

Status: supported
Signal: HC_TERMINAL_SOCKET;HC_TERMINAL_ID
Detection: `HC_TERMINAL_SOCKET` and `HC_TERMINAL_ID` set (terminal of Herdr.app, served by herdr-core `hc`). `HERDR_ENV` belongs to the TUI's `herdr` CLI, another server; this adapter does not use it.
Preconfiguration: the Orchestrator is a Claude Code in a Herdr terminal, with `hc` (herdr-core 0.1.23 or later) on the `PATH`, opened with the command `/fire:setup` prints. The worker is another `claude` process and does not inherit the Orchestrator's arguments: `herdr.py recruit` starts it in `acceptEdits` with `~/.config/fire/sessions/<name>.json`, the same rules and the same denied push. Without that file, the worker inherits the mode and the rules of the user's settings, and the push is not denied: say so to the human before the first worker. The `permission:` line of `step.py open` is about the Orchestrator only and does not pause. The `hc` server gives the worker a minimal environment; `recruit` passes the Orchestrator's `PATH`, `CLAUDE_CONFIG_DIR`, `JAVA_HOME`, `ANDROID_HOME` and `DEVELOPER_DIR` and checks them. A `--cwd` never trusted opens Claude Code's folder trust dialog; a subfolder of a trusted folder opens without it, so trusting `FIRE_OUT` once covers every `run_dir`.

| Capability | Value | Operational rule |
| --- | --- | --- |
| `persistent_session` | yes | Reuse the QA of the revision in force while the Orchestrator's session lives. The worker is born with `die_with_parent: true`: if the Orchestrator exits, it ends too, and the resume recruits a new QA. |
| `followup` | yes | Send the retry or reask to the same address after confirming `status.state` `idle` or `done`. |
| `blocking_wait` | no | `send` returns when the request starts; follow the state in Verify. Claude Code may end the turn while waiting for a background job and open another when the job ends. |
| `detectable_absence` | yes | Require the proof of absence below: `state: finished` in `hc get` and the recorded PID ended. |
| `confirmable_cancel` | yes | `hc kill` is synchronous and returns `state: finished`; apply the same proof of absence before recording `dismissed=`. |
| `isolated_context` | yes | Each worker is a new `claude` process, without the Orchestrator's history. It inherits the global configuration (CLAUDE.md, rules, skills, hooks). Never ask the worker to describe its own context. `recruit` takes `FIRE_OUT` out of the Developer's folders, so opening `<run_dir>` asks for permission. |
| `external_verification` | yes | `hc get <t> --json` answers any process of the user through the herdr-core socket. Record the addresses, so another session can check `state` and `status`. |
| `guaranteed_worker_access` | no | Run the probe before the first round. A trust dialog follows the `trust` gate (see Recruit). A permission prompt leaves the worker `blocked` and pauses the run, also in auto drive: the refusal of such commands only covers the Orchestrator's session. |
| `notify` | no | `hc` has no command that notifies the human; `pilot.md` is enough. |

Every mechanical step goes through `python3 <skill>/scripts/herdr.py`, written below as `herdr.py`: its commands are allowed by the session file, and a loose `hc` is not. `<skill>` is the skill's folder in the current session, never a path read from `run.md`.

## Discover

1. Run `herdr.py check`. Code 2 pauses with the printed `next action:`.
2. The models come from `<skill>/references/model-roles.md` and go in `--model` and `--effort` at recruitment.

## Recruit

1. Name in `[a-z0-9_-]`, 1 to 32 characters, exclusive among the live terminals: `f<hhmmss of the RUN_ID>-<short role>[-rNN]`, such as `f143821-dev-r01`; `-sub` only for an authorized replacement. The short roles are `plan`, `crit`, `dev`, `qa`, `rev`, `probe` and `pil` (Pilot, with the `NN` of the gate's first `pilot-NN.md`). This name replaces the core's `fire-<RUN_ID>-<role>`, which Herdr refuses.
2. Recruit with `herdr.py recruit <run_dir> --name <name> --cwd <directory> --model <model> --effort <effort> <extra directories as --add-dir>`. The script runs `hc run`, tries a second time if it fails, checks PID, directory, `PATH` and parent, writes `<run_dir>/.herdr/<t>.json` and the note `recruitment <t>: ...`, and waits for the boot. It turns the context-mode plugin off in the worker and sets its compaction limit. Use `<run_dir>` as the directory of Planner, Critic and Pilot, and the worktree for Developer, QA, Reviewer and Probe. A directory the session file already covers, such as the ones under `FIRE_OUT` and `FIRE_WORKTREE_ROOT`, is left out of the command by the script, because it would open a dialog in each worker. Extra directories per role:

   | Role | Extra directories |
   | --- | --- |
   | Planner, Critic, Pilot | none |
   | Developer | `--add-dir <inputs>`; never `<run_dir>`, which the Developer does not receive |
   | Probe | `--add-dir <inputs> --add-dir <run_dir>` |
   | QA, Reviewer | `--add-dir <run_dir>` |
3. Record the address of the `address:` line (such as `t10`) in the `agents` field, as `<label>=t10`. Use the address in every later command: a name is only unique among live terminals.
4. The code of `recruit` decides the next step. With 0 (`ready: <t>`), send the request. With 2, pause with the printed `next action:`. With 1, there is a trust dialog on the screen, with the `folder:` and `kind:` lines: present the `trust` gate with the folder and the worker.
   - Trust the folder: run `herdr.py trust <run_dir> <t> --folder <folder>`. It moves the cursor, confirms it is on "Yes" and only then presses enter. Code 2: pause with the printed `next action:`, without repeating. Code 1: another dialog, which is a gate of its own. The approval of an extra directory holds only for that worker's session, so the dialog comes back in each new worker with `--add-dir <inputs>`.
   - Do not trust: dismiss the worker and pause with `next action: trust <folder> or close`.
   - Keys only reach the worker through `trust`, after the gate. Never use `hc send --force`.

## Request

1. Send with `herdr.py send <run_dir> <t> --role <Role> --request <path of send:>`. Before sending, it checks that the worker is live and `idle` or `done`, with the recorded PID and directory, and that the request's `directory:` is that directory; a divergence exits with 2, without sending.
2. In every role the text sent is two lines: `role: <Role>` and "Read the file <path> and follow the request written in it.". Never copy the request into the message. The Developer receives the copy in `<inputs>`.
3. Use a new `output` for each request, with `-retry`, `-sub` or `-reask` when it applies.
4. Code 0 confirms the start: go on to Verify. Code 2: pause with the printed `next action:`; the script already resent once when Herdr refused with `still starting`. Code 4 is an undetermined delivery: check the same terminal with `herdr.py show <t>`. A terminal marker of the request with a valid report, or the request delivered as a message in the transcript of that session, confirms it. An echo, a draft or a missing artifact does not: pause with `next action: check the delivery of the request to <t>`, keep the worker and do not resend.

## Verify

1. Wait with `herdr.py wait <t> <output>` in a Bash call with `run_in_background: true` and end the turn: Claude Code resumes the Orchestrator when the command ends. This turn ends with the `phase` of the stage, the only exception to the rule on the end of a turn. An update of `run.md` in the same turn goes before, in another call. `hc wait` alone does not serve: it returns at once with the worker in `done` or `idle`, which may be waiting for a background job.
2. The worker only finished with the marker and the report written and validated.
3. Code 0 is `FIRE-DONE`; 1 is `FIRE-BLOCKED`, with the reason on the printed line.
4. Code 2 (limit exhausted) is undetermined, not a failure: pause with `next action: resume the wait for <t>`, without a replacement.
5. Code 3 (`hc` error) or 4 (`finished`, `blocked`, `null`) ends the wait: read `herdr.py show <t>`. `blocked` pauses for the human; `finished` only becomes an absence with the proof of absence.

## Dismiss

1. After validating the reports, run `herdr.py dismiss <run_dir> <t>` for each worker of this run. It only accepts a terminal with `<run_dir>/.herdr/<t>.json`, kills the live worker, applies the proof of absence, removes the terminal and writes the note `dismissal <t>: ...`.
2. Code 0: record `<label>=dismissed=<t>`. Code 2: pause and preserve the resources. The same proof holds for `absent=<t>` and for authorizing a replacement.

## Proof of absence

`hc get <t> --json` with `state: finished` and `reason` `killed` or `exited`, plus `ps -p <PID> -o pid=` of the recorded PID with code 1 and empty stdout and stderr. A socket error, a timeout, an invalid PID or an ambiguous output is undetermined: pause and preserve the resources. `dismiss` writes both observations in `## Notes`; do not summarize them.

## Ask

Use `AskUserQuestion` in the Orchestrator's session, never in the workers: one question per call, the options in catalog order with the recommended one first, marked "(recommended)" in the label and justified in the description. `multiSelect` only at the review gate. "Other" is the free answer and follows the skill's classification. A question skipped or refused is not an answer: present it again once; if there is still no valid answer, `paused` with `next action: answer <gate>`. The open question covers the text written before it: at the `final` gate, what the human needs to decide also goes in the question or in the description of the recommended option.

## Qualification

Qualified in `fire/2` with a complete run on macOS: trust gate, probe, Planner, Developer and QA in terminals of their own, formal QA `PASS` and teardown with proof of absence of every worker. The `PASS` came after the human revised the expectation on the Developer's inputs, to accept the contract's file name in the request and the read access to `FIRE_OUT` every worker had. Permission prompts stopped workers four times on read-only commands, each answered by the human. `recruit` changed after that run, tested with a fake `hc` and with the resulting settings in the real `claude`, but not in a complete run: the Developer loses `FIRE_OUT` and every worker may read the repository. Not exercised: a fix round after a code `FAIL`, a resume with the Orchestrator closed, auto drive and the review.
