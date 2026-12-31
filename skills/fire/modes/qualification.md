# Qualification mode: `Fire qualify ...`

Qualifies a host that is not yet `supported`, with a Fire run on a dedicated ticket. Whether the mode applies is decided by "Activation" in `SKILL.md`; this file says how the qualification run works. Everything in the skill applies (stages 1 to 6, adapter, conventions, limits, teardown), except what this file says.

## Host qualification

- Activate only with the explicit request `Fire qualify <Host> for <ticket>`. The named host selects the adapter through the explicit request and must not yet be `supported` in `adapters/README.md` or in the `adapter:` line of `step.py open`; a `supported` host refuses the mode. Require the human to provide the key of a ticket dedicated to the qualification or a complete file with the ticket and comments; do not choose a ticket or reuse abandoned runs.
- Record `mode: qualification` in `run.md` at creation and `host: <selected>` with the same mode in `environment.md` before creating resources. Keep the human approval of the contract before creating the worktree or starting workers.
- Include in the contract verifiable expectations for an available model, workers following the selected adapter's semantics with inputs limited per role, an access probe in the worktree and in `run_dir` where `guaranteed_worker_access: no`, persisted reports, QA with tests run and teardown of the run's resources.
- Use the normal Planner, Developer and QA flow, on the selected adapter's transport. Do not publish, open an MR or change the issue or ticket.
- After a formal `PASS`, complete the run as a qualification, without a delivery handoff or a review; the canonical gate, which belongs to the review, does not run. The adapter status does not change until QA and teardown finish successfully and the evidence is reviewed.
- Only after the complete evidence, update the matrix (or the `Status:` of an adapter outside the skill) to `supported` in a separate, reviewable change. The qualification does not authorize support for other hosts.
