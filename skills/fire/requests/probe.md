role: Probe
run: {{run}}
phase: {{phase}}
round: {{round}}
contract: {{contract}}
directory: {{directory}}
output: {{output}}
criteria: {{criteria}}

Run, without changing or rewriting it, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' '{{inputs_dir}}' '{{run_dir}}/probe.md' {{probe}}` and return the output and the exit code. Finally, answer on a single line `FIRE-DONE {{run_dir}}/probe.md`, or `FIRE-BLOCKED {{run_dir}}/probe.md <reason>` if you could not run the script.
