# Fire

English | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md)

Fire is a Claude Code plugin that takes a task in a git repository to a validated delivery. It writes a contract with verifiable expectations, waits for your approval, builds in an isolated worktree, and has separate agents test and review the result. It never pushes and never opens a pull request: the delivery is a local branch, and publishing it is up to you.

A run costs real money: from US$ 8.74 to US$ 55.58 in the runs measured. See [Cost](#cost) before the first one.

## Install

In Claude Code:

```text
/plugin install fire --marketplace sciasxp/fire-plugin
```

### Requirements

- Claude Code 2.1.275 or later for the one-line install. Fire was tested on 2.1.357 and 2.1.358.
- Access to the Opus, Sonnet and Haiku models. Whoever checks a piece of work runs on a different model line from whoever made it.
- macOS or Linux. Windows only through WSL, not tested.
- `git` and Python 3.9 or later. The scripts use only the standard library.
- A git repository with automated tests. Without them, the setup refuses.
- Optional: `gh` for GitHub issues, Xcode for the iOS simulator.

## First run

1. In the repository, run `/fire:setup`. It detects the test and gate commands, asks what it cannot find and, after you approve them, runs them in a throwaway worktree of the base branch. Then it writes the project profile and the permissions file.
2. Open a new session with the command the setup prints:

   ```bash
   claude --permission-mode acceptEdits --settings ~/.config/fire/sessions/<name>.json
   ```

3. Ask for the task: `/fire:fire <task>`. The task can be plain text, the path of a file, or a GitHub issue. For a ticket of another tracker, paste its text or give it in a file.
4. Approve, adjust or reject the contract. The build, the tests and the rounds of fixes follow.
5. When the delivery is ready, publish the branch your way and ask for `Fire teardown <RUN_ID>`, which removes the worktree.

| Request | What it does |
| --- | --- |
| `Fire for <task>, base <branch>` | Starts from another base branch |
| `Fire light for <task>` | Small change: no Planner or Critic, and it asks you after 2 rounds |
| `Fire autodrive for <task>` | A Pilot agent answers most of the gates; the final one is yours |
| `Fire light autodrive for <task>` | Both |
| `Fire review <RUN_ID>` | Independent code review of the delivery |
| `Fire adjust <RUN_ID>` | Fixes a problem you found before the teardown |
| `Resume the Fire run <RUN_ID>` | Continues a run in another session |

In `Fire light` you still approve the contract and a separate agent still tests the result. A contract with a design decision, a sensitive path, a visual requirement, more than 3 expectations or more than 5 files goes on as a normal run.

## Permissions

Fire runs in `acceptEdits` and refuses a session in `auto` or `bypassPermissions`. The setup shows the rules before writing `~/.config/fire/sessions/<name>.json`, and they only hold for sessions opened with that file:

- **Allowed:** the plugin's scripts, reading the plugin's folder and the profile, some `git` subcommands in the repository and in the run's worktrees, the project's test command, and the tools of its platform.
- **Folders added:** `~/.fire-out` (run files) and `~/.fire-worktrees` (worktrees).
- **Denied:** `git push`.
- **Only if you say yes:** reading the Xcode logs, which also hold data of your other projects.

These rules avoid prompts and an accidental push. They are not a sandbox: whoever edits code and runs tests can run anything on your machine.

Commands from `.fire/project.md` come from the repository, which may belong to someone else. Fire shows them and asks for approval on first use and whenever one changes. The approval covers the text of the command, not the content of the scripts it calls.

In auto drive nobody is there to answer a prompt, so the plugin refuses a shell command that would open one and tells the agent how to rewrite it. The same command run a second time opens the prompt as usual. It never allows a command that your permissions do not.

## Cost

Six real runs on macOS, in December 2026, at API prices calculated from the transcripts. The setup is not included.

| Stack | Mode | Rounds | Cost |
| --- | --- | --- | --- |
| Node and TypeScript | light, auto drive | 1 | US$ 8.74 |
| Node and TypeScript | normal | 1 | US$ 11.62 |
| Node and TypeScript | auto drive | 1 | US$ 14.94 |
| Node | auto drive | 2 | US$ 24.30 |
| Swift Package | normal | 5 | US$ 54.33 |
| Xcode app | auto drive | 3 | US$ 55.58 |

The tasks were different, so the table does not compare modes. What weighs most is the number of rounds and of contract revisions. A run stops and asks after 5 rounds (2 in light), but there is no spending cap.

## Limits

- No real run on Linux yet: there, only the test suite was run.
- GitHub is the only issue tracker it reads.
- The real runs covered Node, Swift Package and Xcode. For Go, Rust and Gradle, only the detection was tested, on synthetic repositories.
- Fire works only in Claude Code. In a Herdr terminal it can run each agent in a terminal of its own, but that adapter is still in qualification and a normal run does not use it.
- A run started in one major version of the plugin may not resume in another.

## Project profile

Fire reads `.fire/project.md` in the repository, shared with the team, or a profile in `~/.config/fire/projects/`, only yours. The setup writes it, and the fields are in [`profile.md`](skills/fire/references/profile.md).

## Live panel

A pane opens when a run starts in the session, with the stage, the round, the decisions and the findings. A band above the prompt sums it up, and a toast says when the run waits for you. The panel only reads the run files, and Fire works without it.

- `/fire-panel <RUN_ID>` binds it to a run, for example one of another session.
- `/fire-panel off` unbinds it.

## Development

```bash
python3 tests/parallel.py
claude plugin test .
```

The second command tests the panel and the auto drive guard. `tests/test_internal_terms.py` is skipped unless you keep a private list of forbidden terms (see the file's docstring).

## License

[MIT](LICENSE)
