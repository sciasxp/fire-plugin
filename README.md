# Fire

Fire is a Claude Code plugin that takes a task in a git repository to a validated delivery: it writes a contract, waits for your approval, builds in an isolated worktree, and has separate agents test and review the result.

**Status:** in development, not ready to use. The skill text is still in Portuguese and the live panel is not included yet.

## Project profile

Fire reads `.fire/project.md` in your repository, or a profile in `~/.config/fire/projects/`. The fields are in `skills/fire/references/perfil.md`. Commands that come from `.fire/project.md` only run after you approve them.

The task can be plain text, a file, a GitHub or GitLab issue (through `gh` or `glab`) or a Jira ticket. The test suite passes on macOS and Linux; no real run on Linux yet.

## Tests

```bash
python3 tests/paralelo.py
```

`tests/test_termos_internos.py` is skipped unless you keep a private list of forbidden terms (see the file's docstring).

## License

MIT
