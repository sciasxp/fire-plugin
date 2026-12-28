role: Probe
run: {{run}}
phase: {{phase}}
round: {{round}}
contract: {{contract}}
directory: {{directory}}
output: {{output}}
criteria: {{criteria}}

Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/probe.sh' '{{worktree}}' '{{inputs_dir}}' '{{run_dir}}/probe.md' {{probe}}` e devolva a saída e o código de saída. Por fim, responda numa linha só `FIRE-DONE {{run_dir}}/probe.md`, ou `FIRE-BLOCKED {{run_dir}}/probe.md <motivo>` se não conseguiu executar o script.
