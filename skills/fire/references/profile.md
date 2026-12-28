# Project profile

The profile tells Fire how to work in a repository. Fire looks in this order, and the first one that exists holds:

1. `.fire/project.md` in the repository, versioned and shared with the team.
2. `~/.config/fire/projects/<name>.md`, for those who do not want a file in the repository. It needs the `repository` field, with the absolute path (accepts `~`).

`/fire:setup` detects the values, proves them at the base and writes the file. `scripts/project.py` is the authority on the format rules. Check a profile with:

```bash
python3 scripts/project.py validate .fire/project.md
```

## Example

```markdown
# Project my-api
- profile: fire-project/1
- name: my-api
- base: main
- test: npm test -- <file>
- gate: npm run lint && npm test
- test_pattern: (^|[^A-Za-z0-9_])(test|it)\(
- test_paths: *.test.js
- setup: npm ci --prefix "{WORKTREE}"
```

## Fields

Required: `profile`, `name`, `base`, `test` (one focused test), `gate` (the full check), `test_pattern` (regex that finds a test declaration) and `test_paths` (git pathspec of the test files).

| Optional | What it does | Without it |
| --- | --- | --- |
| `repository` | path of the main checkout; forbidden in `.fire/project.md` | the folder of `.fire` |
| `worktree_prefix` | start of the worktree name | `<name>-fire` |
| `key` | regex of the accepted ticket keys | any |
| `bug_branch`, `feature_branch` | branch prefix | `fix`, `feat` |
| `forbidden_bases` | branches that are never a base, separated by `;` | none |
| `platform` | `generic`, `ios-simulator`, `jvm-gradle` or one from `~/.config/fire/platforms/` | `generic` |
| `xcodeproj` | only on `ios-simulator` | `-` |
| `database_trigger` | name of the critique trigger for a database migration | `database` |
| `setup` | command that prepares the new worktree; contains `{WORKTREE}` | none |
| `teardown` | command run before removing the worktree; contains `{WORKTREE}` | none |
| `execution_authorization` | `contract`: approving the contract also authorizes local builds, tests and commits, when `AGENTS.md` forbids them | `-` |
| `sensitive_paths` | globs, separated by `;`, whose contract the human approves even in auto drive | none |
| `red` | `verify`: Fire runs the new test without the code and fails it if it passes | `-` |
| `command_wrapper` | command that receives the builds and tests as arguments, such as a queue | none |
| `knowledge` | paths at the base with lessons and decisions, separated by `;` | none |
| `knowledge_command` | query the Planner runs, with the task title at the end | none |
| `ontology` | `yes`: the repository has `ontologia.json` and the `ontology-*` targets | off |
| `handoff` | text shown to the human at the end, with `{BRANCH}`, `{BASE}` and `{RUN_DIR}`; Fire never runs it | manual publication |

The optional `## Stack` section has two lines, starting with `3. ` and `4. `: the standard library and the platform the Developer consults before writing new code.

A `command_wrapper` that gives up without running the command exits with 75 and ends the output with a line `<name>: no slot ... nothing ran` (or `<name>: sem vaga ... nada rodou`); Fire does not count that as a failed test.

## Approval of the commands

`.fire/project.md` carries commands from a repository that may belong to someone else. On first use, and whenever one of them changes, Fire shows `test`, `gate`, `setup`, `teardown`, `command_wrapper` and `knowledge_command` and asks for approval. The record stays in `~/.config/fire/approved.json`, outside the repository. The approval covers the text of the commands, not the content of the scripts they call.

## Verified baseline

`scripts/setup.py check` runs `setup`, one focused `test` and the `gate` in a throwaway worktree of the base. When all pass, it records the SHA and the date in `~/.config/fire/verified.json`, for those exact commands: changing one drops the seal. Fire warns about a profile without it and goes on.
