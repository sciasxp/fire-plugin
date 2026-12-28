# Alternate base mode: `Fire for <task>, base <branch>`

For tickets of an epic that stack up and only reach `<base>` together. The human creates and publishes `epic/<slug>` from `<base>`; each ticket runs in series, on top of what the previous one already integrated into the epic branch.

Everything in the skill applies (stages 1 to 6, adapter, conventions, limits, teardown), except what this file says.

## Rules

- Validate the `base-branch`: `git -C <repo> fetch -q origin <base-branch>` and `git ls-remote origin refs/heads/<base-branch>` must work. Remote unreachable or branch missing: `paused` with the dependency in `next action`, without falling back to the local branch. A branch listed in `forbidden_bases` is refused.
- Record `base: <base-branch> @ <full SHA of origin/<base-branch>>`. From then on the recorded SHA holds, as with the `<base>` base. Stages 2 to 5, teardown and correction do not change.
- Before starting, check that the epic's previous ticket is already merged into the `base-branch`. Without proof, pause and report: the base will not have its code.
- The stage 6 handoff cites the `base-branch` as the MR target.
- The final MR of the epic branch belongs to the human, outside Fire.
