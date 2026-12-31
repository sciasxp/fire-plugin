# Claude Code

Status: supported
Detection: explicit only; without another signal it is the default. The `claude` binary does not identify the session.
Preconfiguration: open the session in the main checkout with `claude --permission-mode acceptEdits --settings ~/.config/fire/sessions/<name>.json`, the file `/fire:setup` writes. Without that file, open it with `--add-dir <FIRE_WORKTREE_ROOT> --add-dir <FIRE_OUT>`, `--permission-mode acceptEdits` and an allowlist of shell, `git`, `make`, the `tools` of the project's platform, the executable of the profile's `test` and `gate` commands (for example `./gradlew`), `printenv` and `/bin/ps`, without auto or bypass mode. Add `--settings '{"autoCompactWindow":400000}'`: the limit in the repository's `.claude/settings.local.json` may be lower and would make QA compact in the middle of the validation. The workers inherit the settings file, that limit and the session's `permissionMode`. A permission prompt appears only to the human; the worker does not notice it and returns a normal result. That is why the probe is still mandatory, and the human attests that no prompt appeared during it.

| Capability | Value | Operational rule |
| --- | --- | --- |
| `persistent_session` | yes | Identify the worker by the `description` of `Agent` and resume it through `SendMessage` to the same agent between rounds of the same contract revision. |
| `followup` | yes | Retry and reask go to the same worker through `SendMessage`, including after `idleReason=failed`. |
| `blocking_wait` | no | `Agent` returns at once; `verify` checks the output and the transcript in the same turn until the terminal or undetermined state. |
| `detectable_absence` | no | An error, `idleReason=failed` or an exhausted wait without a return line is undetermined: pause and resume by follow-up to the same worker, without a replacement. |
| `confirmable_cancel` | no | `TaskStop` ends the process, but does not persist a terminal state; an interruption does not authorize a new worker in the same worktree. |
| `isolated_context` | yes | Recruit only `general-purpose` or a dedicated profile, never `fork`. The worker receives the environment configuration (CLAUDE.md, AGENTS.md, rules, memory index, git status, skills), but not the Orchestrator's history. |
| `external_verification` | no | Transcript and meta in `~/.claude/projects/**/subagents/` do not record a terminal state; teardown requires a persisted `dismissed=` or `absent=`. |
| `guaranteed_worker_access` | no | Run the probe after the preconfiguration; the human confirms that no permission prompt appeared. |
| `notify` | no | No notice channel to the human; `pilot.md` is enough. |

## Discover

Apply the `permission:` line of `step.py open` (`conflicting` pauses and `not checked` becomes a note, as below). Without it (resume, `Fire fix`), read the arguments in two commands without a variable, which `acceptEdits` refuses: `printenv CLAUDE_PID` and then `/bin/ps -o args= -p <PID>` with the literal number; a hook may turn a bare `ps` into `rtk ps`. `--dangerously-skip-permissions` and `--permission-mode` `bypassPermissions` or `auto` conflict with the preconfiguration; without `--permission-mode` in the arguments, `permissions.defaultMode` of `~/.claude/settings.json` holds, and `auto` or `bypassPermissions` there also conflict: pause with `next action: reopen the session with --permission-mode acceptEdits`. `CLAUDE_PID` empty, command refused or a process that is not `claude`: note that the preconfiguration was not checked and go on. A later mode change does not show there. Its sign: a Fire script the session file allows is denied. Pause with `next action: leave auto mode and resume`.

Use the subagent types and models available in the current session; `Agent` accepts `model` per call. Without a usable profile, pause before recruiting.

## Recruit

Create the worker with `Agent(description=<core name>, subagent_type=general-purpose, model=<model>, effort=<effort>)`, never `fork`. In every role, the `prompt` is the short prompt of "Request". Do not use worktree `isolation`: the directory arrives through the absolute path in the `directory` field, because the worker inherits the session's cwd. Record the core name in `run.md` in the Bash call of the wait. `SendMessage` and `TaskStop` take the agent id, from `Agent` or the `agent:` line of `wait.py`; if lost, run `wait.py` with the last `output` and limit 0.

## Request

The request carries the role's inputs. This host's literals, "Do not send messages to other workers." and "Do not add a co-author trailer to the commits.", are in `requests/hosts/claude-code.md`: `request.py assemble` appends them. That prohibition is a convention, without a technical block.

Every role: the request stays only in the file written and checked by `request.py assemble`; never copy the text of the request into the `prompt`. The `prompt` of `Agent` or `SendMessage` has two lines: `role: <Role>` and, on the next line, "Read the file <path> and follow the request written in it.", with `<Role>` equal to the `role:` line of the request (`Planner`, `Probe`, `Developer`, `QA`, `Critic`, `Reviewer` or `Pilot`) and `<path>` replaced by the path of the check's `send:` line. The `role:` line identifies the worker in the transcript. The Developer receives the copy in `<inputs>` and never a path inside `<run_dir>`; the other roles read the file in `<run_dir>/requests/`. Both paths are under the preconfiguration's `--add-dir`.

Retry and reask go to the same agent through `SendMessage`, with a new `output` and a short prompt for the `-retry` or `-reask` file. A follow-up after an undetermined state repeats the short prompt of the current request.

## Verify

In the same message as the `Agent` or `SendMessage`, first the `Agent` or `SendMessage`, then the Bash call, in the foreground and with a timeout of 600000 ms, run without changing or rewriting it `python3 <skill>/scripts/wait.py --name <name> <output>` (the `&&` of the next paragraph comes after it), where `<name>` is the core name passed in `description` and `<output>` is the absolute path requested. An update of `run.md` in the same turn goes before `wait.py`, in the same call. Claude Code runs the calls in the order of the message: a Bash placed before the request holds it until the wait is exhausted. The script finds the worker by that `description` as soon as `Agent` creates it. The script only accepts the line `FIRE-DONE <output>` or `FIRE-BLOCKED <output>` written by the worker, with the full path requested. In `FIRE-BLOCKED`, the optional reason comes after the path, separated by a space or tab: the text of the request and the return of an earlier request do not count. It prints the line and, on the next lines, `worker: stopped` or `worker: active` and `agent: <id>`, and exits with 0 on `FIRE-DONE`, 1 on `FIRE-BLOCKED` and 2 when the wait is exhausted (undetermined). Code 3 is an invalid `output` (relative path, nonexistent directory or root, as with an empty variable) and exits at once: the error is in the Orchestrator's command; fix the `output` and repeat the wait, without pausing and without a new request. Do not improvise a loop of your own; the harness hook blocks a standalone `sleep`. The `idle` state is not terminal: a worker that finished and one waiting for a message look the same. The completion notification does not arrive during the turn.

In the same Bash call, leave the `wait.py` command as it is and write after it `&&` and the stage's next script: after the Planner, `python3 <skill>/scripts/wait.py --name <name> <output> && python3 <skill>/scripts/inputs.py --check <run_dir>/contract-rN.md && cat <output>` (the printed contract serves the check of step 4, without `Read`); after QA, `python3 <skill>/scripts/wait.py --name <name> <output> && python3 <skill>/scripts/rounds.py qa <run_dir>` (on the reask, add to `rounds.py qa` the argument `--report round-NN-qa-reask.md`). Without `FIRE-DONE` the next script does not run: the printed line says whose code it is (`FIRE-BLOCKED` or an exhausted wait belongs to `wait.py`). The rules of each code are still in the SKILL. After the Developer do not chain: `step.py build` goes in the next call. `step.py gate` goes alone, in `run_in_background`.

Terminal requires the return line in the transcript and the validated `output`. An error, `idleReason=failed` or an exhausted wait without a return line is undetermined: write `phase: paused` with `next action: verify <name>` and end the turn. On resume, verify again and, if needed, follow up to the same agent through `SendMessage`, never recruit a replacement. The model's safety filter may drop an ordinary answer as a false positive; it arrives as `idleReason=failed` and recovers with a follow-up to the same worker.

## Dismiss

After validating the `output`: with `worker: stopped`, the worker already ended; do not call `TaskStop` and record `<label>=dismissed=<name>`. With `worker: active`, end the worker with `TaskStop(<agent id>)` and record the same. The QA kept between rounds of the same revision is only dismissed when the contract changes or on completion.

## Ask

Use `AskUserQuestion` in the Orchestrator's session, never in the workers: one question per call, the options in catalog order with the recommended one first, marked "(recommended)" in the label and justified in the description. `multiSelect` only at the review gate. "Other" is the free answer and follows the skill's classification. A question skipped or refused is not an answer: present it again once; if there is still no valid answer, `paused` with `next action: answer <gate>`.

The probe attestation ("no permission prompt appeared") uses the catalog's `probe` gate.

With `autodrive: yes` in `run.md`, the Orchestrator answers the `probe` gate by the mechanical rule of `modes/autodrive.md`, without the Pilot: code 0 and a valid `probe.md` attest "no prompt appeared" (a prompt would leave the worker waiting and the run would stop in plain sight); without that, the run goes to the `final` gate as a failure.

## Qualification

Transport, context isolation and the check of the session arguments were validated on macOS, with a complete run and the preconfiguration above.
