# Fire

Fire is a Claude Code plugin that takes a task in a git repository to a validated delivery: it writes a contract, waits for your approval, builds in an isolated worktree, and has separate agents test and review the result.

**Status:** in development, not ready to use.

## Setup

Run `/fire:setup` in the repository. It detects the test and gate commands, asks what it cannot find, runs them in a throwaway worktree of the base after you approve them, and writes the project profile. It also writes `~/.config/fire/sessions/<name>.json`, with the permissions a Fire session needs and `git push` denied, and shows the command that opens the session with it. A repository without tests is refused.

## Project profile

Fire reads `.fire/project.md` in your repository, or a profile in `~/.config/fire/projects/`. The fields are in `skills/fire/references/profile.md`. Commands that come from `.fire/project.md` only run after you approve them.

The task can be plain text, a file, a GitHub or GitLab issue (through `gh` or `glab`) or a Jira ticket. The test suite passes on macOS and Linux; no real run on Linux yet.

## Live panel

A pane opens when a Fire run starts in the session, with the stage, the round, the decisions and the findings. A band above the prompt sums it up, and a toast says when the run waits for you. It only reads the run files.

- `/fire-panel <RUN_ID>` binds it to a run, for example one of another session.
- `/fire-panel off` unbinds it.

## Light

`Fire light for <task>` is for a small change: the orchestrator writes a short contract itself, no critic runs and the run asks you after 2 rounds. You still approve the contract and a separate agent still tests the result. A contract with a design decision, a sensitive path, a visual requirement, more than 3 expectations or more than 5 files goes on as a normal run. `Fire light autodrive for <task>` combines the two.

## Auto drive

In auto drive nobody is there to answer a permission prompt. While the run does not wait for you, the plugin refuses a shell command that would open one and tells the agent how to rewrite it. It never allows a command that your permissions do not. The same command run a second time opens the prompt as usual.

## Tests

```bash
python3 tests/parallel.py
claude plugin test .
```

The second command runs the tests of the panel and of the auto drive guard.

`tests/test_internal_terms.py` is skipped unless you keep a private list of forbidden terms (see the file's docstring).

## License

MIT
