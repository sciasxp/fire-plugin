papel: Programador
execução: {{execucao}}
fase: {{fase}}
rodada: {{rodada}}
contrato: {{contrato}}
diretório: {{diretorio}}
saída: {{saida}}
critério: {{criterio}}

{{trabalhe_so}}

{{#autorizacao}}{{autorizacao}}{{/autorizacao}}

Correção rápida {{tentativa}} de 2. O gate canônico falhou neste commit: log em `{{gate_log}}`, comando `{{gate}}`. A entrega já passou pelo QA; falta só o que o gate aponta (lint, documentação, teste existente que quebrou). Não procure nem leia contrato, relatório de QA ou a skill Fire.

Conserte a causa com a menor mudança possível e faça o commit local, só com os arquivos do conserto (`git add` por arquivo), sem publicar nem reescrever histórico (nada de amend, push, rebase ou force). Deixe `git status --porcelain` vazio. Confira só o que falhou, pelo alvo ou script que o log mostra ou por `{{teste_alvo}}`, com comando lento em segundo plano; não rode o gate inteiro: o Orquestrador o roda depois.{{#envoltorio}} Rode builds e testes por `{{envoltorio}} <comando>`; saída 75 com `sem vaga` quer dizer que nada rodou: rode de novo.{{/envoltorio}}

Não desligue regra, teste nem verificação para passar, e não mude a expectativa de um teste existente. O comportamento entregue está em `{{implementacao}}` e não muda. Se o conserto exigir mudá-lo, ou se a falha já existir na base ou for do ambiente (simulador, rede, ferramenta), não faça commit: grave o motivo na saída e responda `FIRE-BLOCKED`.

{{#nota}}Observações do Orquestrador para este pedido:

{{nota}}{{/nota}}

Grave em `saída:` só estas linhas, sem crase nem negrito:

```markdown
- commit: <SHA completo do HEAD, ou - se bloqueado>
- causa: <o que falhou e o que você mudou, ou por que não dá para consertar aqui>
```
