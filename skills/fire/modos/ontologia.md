# Ontologia: perfil com `ontology: yes`

Para repositórios com `ontologia.json` na raiz e o alvo `ontology-diff` no `Makefile`. Acrescenta estas regras às etapas da skill.

## Etapa 2: contrato

- A ontologia vale só quando a base a tem, nunca pelo checkout: `git -C <repo> cat-file -e <SHA>:ontologia.json` funciona e `git -C <repo> show <SHA>:Makefile` traz a linha `ontology-diff:`. Sem isso, registre em `## Notes` a linha `- <ISO> ontology: unavailable at base`: o contrato leva `- unavailable at base` em `## Ontology` e a checagem da etapa 4 fica desligada.
- `## Ontology` traz `- creates: <id>`, `- changes: <id>`, `- retires: <id>`, `- terms: <Nome>`, `- unavailable at base` ou `-`. A lista de gatilhos de `## Design` ganha `ontology` (conflito ou lacuna de regra ainda não resolvido).
- Na conferência do contrato: com `creates`, `changes` ou `retires`, `## Files` cobre o índice da base (o campo `indice` do `ontologia.json` no SHA; mais `_docs/ddd/state/ontology-retirements.json` com `retires`). Com a nota de indisponível, essas três operações são falha de conferência.
- Apresente `## Ontology` no gate `contract`. Mudá-la depois da aprovação é mudança de comportamento ou escopo.

## Etapa 4: build

- `make -s ontology-diff BASE=<SHA da base>` na worktree sai com 0 e devolve JSON em que cada conjunto é igual ao declarado na operação correspondente (`creates` com `created`, `changes` com `changed`, `retires` com `retired`, `terms` com `terms_changed` como `term_<Nome>`; vazio quando `## Ontology` é `-`; mesmo ID em operação diferente é divergência).
- Divergência é relatório inválido: o retry cita cada ID fora do declarado ou declarado e não entregue, com a operação e o conjunto esperado.
- Com `fingerprints_in_base: false`, a checagem não vale: registre em `## Notes` a linha `- <ISO> ontology rNN: checagem desligada: fingerprints_in_base false` e siga sem tratar a entrega como inválida.

## Etapa 6: conclusão

- O resumo traz a `## Ontology` declarada.
