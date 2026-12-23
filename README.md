# Fire

Fire is a Claude Code plugin that takes a task in a git repository to a validated delivery: it writes a contract, waits for your approval, builds in an isolated worktree, and has separate agents test and review the result.

**Status:** in development, not ready to use. The skill text is still in Portuguese, the live panel is not included yet, and only the example profiles in `skills/fire/projetos/` exist.

## Tests

```bash
python3 tests/paralelo.py
```

`tests/test_termos_internos.py` is skipped unless you keep a private list of forbidden terms (see the file's docstring).

## License

MIT
