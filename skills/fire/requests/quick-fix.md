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

Correção rápida {{attempt}} de 2. O gate canônico falhou neste commit: log em `{{gate_log}}`, comando `{{gate}}`. A entrega já passou pelo QA; falta só o que o gate aponta (lint, documentação, teste existente que quebrou). Não procure nem leia contrato, relatório de QA ou a skill Fire.

Conserte a causa com a menor mudança possível e faça o commit local, só com os arquivos do conserto (`git add` por arquivo), sem publicar nem reescrever histórico (nada de amend, push, rebase ou force). Deixe `git status --porcelain` vazio. Confira só o que falhou, pelo alvo ou script que o log mostra ou por `{{test}}`, com comando lento em segundo plano; não rode o gate inteiro: o Orchestrator o roda depois.{{#command_wrapper}} Rode builds e testes por `{{command_wrapper}} <comando>`; saída 75 com `sem vaga` quer dizer que nada rodou: rode de novo.{{/command_wrapper}}

Não desligue regra, teste nem verificação para passar, e não mude a expectativa de um teste existente. O comportamento entregue está em `{{implementation}}` e não muda. Se o conserto exigir mudá-lo, ou se a falha já existir na base ou for do ambiente (simulador, rede, ferramenta), não faça commit: grave o motivo na saída e responda `FIRE-BLOCKED`.

{{#note}}Observações do Orchestrator para este pedido:

{{note}}{{/note}}

Grave em `output:` só estas linhas, sem crase nem negrito:

```markdown
- commit: <SHA completo do HEAD, ou - se bloqueado>
- cause: <o que falhou e o que você mudou, ou por que não dá para consertar aqui>
```
