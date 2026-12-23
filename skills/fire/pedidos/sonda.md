papel: Sonda
execução: {{execucao}}
fase: {{fase}}
rodada: {{rodada}}
contrato: {{contrato}}
diretório: {{diretorio}}
saída: {{saida}}
critério: {{criterio}}

Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/sonda.sh' '{{worktree}}' '{{insumos}}' '{{run_dir}}/sonda.md' {{sonda}}` e devolva a saída e o código de saída. Por fim, responda numa linha só `FIRE-DONE {{run_dir}}/sonda.md`, ou `FIRE-BLOCKED {{run_dir}}/sonda.md <motivo>` se não conseguiu executar o script.
