role: Developer
run: {{run}}
phase: {{phase}}
round: {{round}}
contract: {{contract}}
directory: {{directory}}
output: {{output}}
criteria: {{criteria}}

{{work_only}}

{{#authorization}}{{authorization}}{{/authorization}}

Quick fix {{attempt}} of 2. The canonical gate failed at this commit: log in `{{gate_log}}`, command `{{gate}}`. The delivery already passed QA; only what the gate points out is missing (lint, documentation, an existing test that broke). Do not look for or read the contract, a QA report or the Fire skill.

Fix the cause with the smallest possible change and make the local commit, with only the files of the fix (`git -C {{directory}} add` per file), without publishing or rewriting history (no amend, push, rebase or force). Leave `git status --porcelain` empty. Check only what failed, through the target or script the log shows or through `{{test}}`, with slow commands in the background; do not run the whole gate: the Orchestrator runs it afterwards.{{#command_wrapper}} Run builds and tests through `{{command_wrapper}} <command>`; exit 75 with `sem vaga` or `no slot` means nothing ran: run it again.{{/command_wrapper}}

Do not turn off a rule, test or check to pass, and do not change the expectation of an existing test. The delivered behavior is in `{{implementation}}` and does not change. If the fix requires changing it, or if the failure already exists at the base or comes from the environment (simulator, network, tool), do not commit: write the reason to the output and answer `FIRE-BLOCKED`.

{{#note}}Orchestrator's notes for this request:

{{note}}{{/note}}

Write to `output:` only these lines, without backticks or bold:

```markdown
- commit: <full SHA of HEAD, or - if blocked>
- cause: <what failed and what you changed, or why it cannot be fixed here>
```
