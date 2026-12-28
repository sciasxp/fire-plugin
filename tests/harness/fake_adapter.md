# Fake Adapter

Detection: explicit only; test adapter, without an associated host.
Preconfiguration: `FIRE_HARNESS_SANDBOX` points to a disposable sandbox; the `PATH` uses the stubs of `env_fake.py`.

| Capability | Value | Operational rule |
| --- | --- | --- |
| `persistent_session` | yes | The fake worker stays identified between requests. |
| `followup` | configurable | `scenario.json` controls the follow-up; without support, the CLI refuses the second request. |
| `blocking_wait` | yes | `request` waits for the fake worker's process and returns the marker. |
| `detectable_absence` | yes | `verify` requires two observations of absence before `absent_confirmed`. |
| `confirmable_cancel` | configurable | `yes`: `cancel` takes the worker to `cancelled` and confirms that it can no longer write, authorizing a replacement; `no`: the CLI refuses the cancellation and the replacement stays blocked. |
| `isolated_context` | configurable | The harness records the request and the role delivered, without conversation history. |
| `external_verification` | yes | The state persisted in `workers.json` can be read in another process. |
| `guaranteed_worker_access` | configurable | The test can enable or fail the access probe. |

## Discover

Run `python3 fake_adapter.py discover` with empty JSON on stdin. The result lists the scripted profiles.

## Recruit

Run `python3 fake_adapter.py recruit` with `role`, `name`, `profile` and `directory` in JSON. The return contains `worker_id` and the real name.

## Request

Run `python3 fake_adapter.py request` with `worker_id` and the JSON request. The fake worker writes the report and answers with `FIRE-DONE`, `FIRE-BLOCKED`, `FIRE-ABSENT` or `FIRE-LIVE`.

## Verify

Run `python3 fake_adapter.py verify` with `worker_id`. The return tells apart `finished`, `blocked`, `alive`, `absent_pending`, `absent_confirmed` and `indeterminate`.

## Cancel

Run `python3 fake_adapter.py cancel` with `worker_id`. It only works when the scenario declares `confirmable_cancel: yes`: it takes the worker to `cancelled` (final state, dismissable). Without the capability or on a worker already final, the CLI refuses.

## Ask

The gate reaches the scripted human as a `human_gate` event with `gate`, `options` and `recommended`; the bot answers with the label of an option or free text from the scenario. The classification follows the skill: the "Approve" option and a plain "aprovo" count as approval; the other labels follow the catalog mapping.

## Dismiss

Run `python3 fake_adapter.py dismiss` with `worker_id`. The CLI refuses to dismiss any worker that may still write.
