# Fire adapters

The core uses the `WorkerTransport` contract described in this reference and pointed to by `SKILL.md`. Each adapter file translates that contract to a host and declares its capabilities; unavailable operations never become a silent fallback.

## Operations

Every adapter describes how to:

1. `discover` model profiles and identify when none is usable;
2. `recruit` a worker exclusive to the run and return its identifier;
3. `request` a task and say whether the call blocks or returns a handle;
4. `verify` whether the worker finished, is still alive, is confirmed absent or is undetermined;
5. `dismiss` a worker of its own and confirm the closing before recording its final state;
6. `ask` the human a decision gate: presents one question at a time with the catalog options, the recommended one marked and the free answer, and returns the choice; the skill's canonical text menu is the declared form when the host has no question tool.
7. `notify` (optional) the human with a short line at the auto drive milestones (contract approved, QA PASS/FAIL, review, pause, final gate). It does not block and has no delivery guarantee; a failure never pauses the run. It only holds with the capability `notify: yes`.

A timeout, expiry or loss of contact does not prove that a worker stopped writing. An undetermined state pauses the run and prevents starting another worker in the same worktree.

## Capabilities

Each adapter declares all the capabilities below as `yes` or `no`, with the matching operational rule:

| Capability | `yes` | `no` |
| --- | --- | --- |
| `persistent_session` | The same worker can be resumed between rounds of the same contract revision. | Recruit a new QA per round and rebuild the allowed context. |
| `followup` | A new request can be sent to the same worker. | Recruit a new worker with rebuilt context. |
| `blocking_wait` | `request` returns after completion. | `request` returns a handle and `verify` follows the state. |
| `detectable_absence` | `verify` tells completion from confirmed absence. | Without proof, classify as undetermined and pause. |
| `confirmable_cancel` | The adapter confirms that the cancelled worker can no longer write. | Loss of contact never allows automatic replacement. |
| `isolated_context` | The worker starts without inherited history and receives only the role's inputs. | The adapter cannot run roles that require context separation. |
| `external_verification` | The worker's state can be verified from another session or process. | Outside the origin session, only `dismissed=` or `absent=` prove a final state. |
| `guaranteed_worker_access` | Recruitment guarantees writing in the worktree and in `run_dir`, without approval during the round. | Run the worker probe before the first round. |
| `notify` | The adapter has the `notify` operation. | No notice channel: `pilot.md` is enough, and no notice is simulated. |

## Fixed form of the adapter

Each adapter declares:

```markdown
# <Host>

Status: <supported or in qualification>
Signal: <VAR>;<VAR>
Detection: <verifiable signal or explicit only>
Preconfiguration: <permissions and tools needed before the run>

| Capability | Value | Operational rule |
| --- | --- | --- |
| persistent_session | yes or no | <behavior> |
| followup | yes or no | <behavior> |
| blocking_wait | yes or no | <behavior> |
| detectable_absence | yes or no | <behavior> |
| confirmable_cancel | yes or no | <behavior> |
| isolated_context | yes or no | <behavior> |
| external_verification | yes or no | <behavior> |
| guaranteed_worker_access | yes or no | <behavior> |
| notify | yes or no | <behavior> |

## Discover
## Recruit
## Request
## Verify
## Dismiss
## Ask
```

- `Status: supported`: only this value makes it usable in normal Fire; any other leaves it for `Fire qualify`.
- `Signal: <VAR>;<VAR>`: environment variables that identify the host. `step.py open` prints `detected` when all have a value. Without the line, the host is explicit only. `claude-code` is the default when no signal is detected.

To add a host to the skill: `adapters/<host>.md`, its literals in `requests/hosts/<host>.md`, its mechanical steps, if any, in `scripts/`, where the session file already allows them, and a line in the table below.

An adapter is only supported after passing the skill's conformance criteria and the native validation in the host. A host not yet `supported` is qualified in its own session with the explicit request `Fire qualify <Host> for <ticket>` and a dedicated ticket: `qualification` mode, without delivery effects; the seal only comes after the evidence is reviewed.

## Adapters outside the skill

`~/.config/fire/adapters/<host>.md` adds a host without changing the plugin; with the same name, the skill's holds. The file has the fixed form above plus the section `## Request literals`: text `request.py assemble` appends to every request, in place of `requests/hosts/<host>.md`. Whoever writes the adapter answers for the qualification. Scripts it needs live next to it.

## Support status

| Host | Status | Evidence |
| --- | --- | --- |
| `claude-code` | supported | Qualified with a complete run on macOS: QA PASS, workers in isolated context, probe without a permission prompt attested by the human and teardown done. |
| `herdr` | supported | Qualified with a complete run on macOS: formal QA PASS and teardown done with proof of absence. Limits and what was not exercised are in "Qualification" of `herdr.md`. |
