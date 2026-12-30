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

## Real use
It holds for an expectation whose behavior shows at an entry point the product already has: a command, an HTTP endpoint, a process that reads and writes files. A library, a refactor without behavior change, documentation and configuration are proven through `test` alone.

- Planner: end the expectation with `by real use: <entry point>`, such as `by real use: node bin/cli.js export` or `by real use: POST /orders`. When the entry point only works with an external service, a credential or data the repository does not have, and no local substitute exists in it, leave the mark out and record the reason in a `- note:` line.
- QA: prove each expectation with the mark through an evidence harness, a test file run through `test` that starts the product as the user does (a subprocess of the command, or the server on a free port of `127.0.0.1` and a real request). Do not import the code under test or replace part of it with a mock. The harness goes through `test` because a command that starts the product directly may open a permission prompt.
- The harness uses a temporary folder for the data the product writes, sets a time limit, ends every process it started, also on failure, and never reaches a production service or uses a real credential.
- The harness writes to `<run_dir>/evidence/rNN-<name>.txt` the command or the request, the exit code or the status, and the output, and fails when they differ from the expectation. That file is the evidence of the expectation; the output of an existing unit test does not replace it.
- A product that does not start or answers wrong is `FAIL`. A dependency the environment lacks is `BLOCKED`, with the dependency described.

## New tests
Check at the base how the `gate` picks the tests. If it discovers the files by name pattern, the new test only needs to follow the pattern; if it reads a list or a plan, that file goes in `## Files`.
