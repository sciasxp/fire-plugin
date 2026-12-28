# Fire

Fire is a Claude Code plugin that takes a task in a git repository to a validated delivery: it writes a contract, waits for your approval, builds in an isolated worktree, and has separate agents test and review the result.

**Status:** in development, not ready to use. The live panel is not included yet.

## Setup

Run `/fire:setup` in the repository. It detects the test and gate commands, asks what it cannot find, runs them in a throwaway worktree of the base after you approve them, and writes the project profile. It also writes `~/.config/fire/sessions/<name>.json`, with the permissions a Fire session needs and `git push` denied, and shows the command that opens the session with it. A repository without tests is refused.

## Project profile

Fire reads `.fire/project.md` in your repository, or a profile in `~/.config/fire/projects/`. The fields are in `skills/fire/references/profile.md`. Commands that come from `.fire/project.md` only run after you approve them.

The task can be plain text, a file, a GitHub or GitLab issue (through `gh` or `glab`) or a Jira ticket. The test suite passes on macOS and Linux; no real run on Linux yet.

## Tests

```bash
python3 tests/parallel.py
```

`tests/test_internal_terms.py` is skipped unless you keep a private list of forbidden terms (see the file's docstring).

## License

MIT
