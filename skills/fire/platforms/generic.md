# Platform generic
- platform: fire-platform/1
- id: generic
- tools: git
- probe: git status --short
- placeholder: -
- profile_fields: -

## Preflight
Confirm with `command -v` that the first word of `test` and of `gate` exists (one starting with `./` is checked in the worktree, after the setup) and record in `## Notes` the version of the language the project uses.

## Resources
None: the run uses only the worktree. A dependency the project installs outside git, such as `node_modules` or a virtual environment, comes from the profile's `setup`.

## Teardown
Nothing besides the worktree and the inputs.

## New tests
Check at the base how the `gate` picks the tests. If it discovers the files by name pattern, the new test only needs to follow the pattern; if it reads a list or a plan, that file goes in `## Files`.
