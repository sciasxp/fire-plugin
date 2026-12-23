# Ontologia: perfil com `ontologia: sim`

Para repositórios com `ontologia.json` na raiz e o alvo `ontology-diff` no `Makefile`. Acrescenta estas regras às etapas da skill.

## Etapa 2: contrato

- A ontologia vale só quando a base a tem, nunca pelo checkout: `git -C <repo> cat-file -e <SHA>:ontologia.json` funciona e `git -C <repo> show <SHA>:Makefile` traz a linha `ontology-diff:`. Sem isso, registre em `## Notas` a linha `- <ISO> ontologia: indisponível na base`: o contrato leva `- indisponível na base` em `## Ontologia` e a checagem da etapa 4 fica desligada.
- `## Ontologia` traz `- cria: <id>`, `- muda: <id>`, `- aposenta: <id>`, `- termos: <Nome>`, `- indisponível na base` ou `-`. A lista de gatilhos de `## Design` ganha `ontologia` (conflito ou lacuna de regra ainda não resolvido).
- Na conferência do contrato: com `cria`, `muda` ou `aposenta`, `## Arquivos` cobre o índice da base (o campo `indice` do `ontologia.json` no SHA; mais `_docs/ddd/state/ontology-retirements.json` com `aposenta`). Com a nota de indisponível, essas três operações são falha de conferência.
- Apresente `## Ontologia` no gate `contrato`. Mudá-la depois da aprovação é mudança de comportamento ou escopo.

## Etapa 4: build

- `make -s ontology-diff BASE=<SHA da base>` na worktree sai com 0 e devolve JSON em que cada conjunto é igual ao declarado na operação correspondente (`cria` com `created`, `muda` com `changed`, `aposenta` com `retired`, `termos` com `terms_changed` como `term_<Nome>`; vazio quando `## Ontologia` é `-`; mesmo ID em operação diferente é divergência).
- Divergência é relatório inválido: o retry cita cada ID fora do declarado ou declarado e não entregue, com a operação e o conjunto esperado.
- Com `fingerprints_in_base: false`, a checagem não vale: registre em `## Notas` a linha `- <ISO> ontologia rNN: checagem desligada: fingerprints_in_base false` e siga sem tratar a entrega como inválida.

## Etapa 6: conclusão

- O resumo traz a `## Ontologia` declarada.
