role: Pilot
run: {{run}}
phase: {{phase}}
round: {{round}}
contract: {{contract}}
directory: {{directory}}
output: {{output}}
criteria: {{criteria}}

Gate aberto: `{{gate}}`. Leia:

{{arquivos}}

Pode ler outro arquivo de `{{directory}}` quando a decisão precisar; cite-o na justificativa.

Catálogo de opções (rótulos exatos): {{catalogo}}.

Saída de `final.py --premises` (as linhas `refuted premise:` de todos os relatórios aceitos de build e de QA, com o arquivo de cada uma):
{{premissas}}

Política (abertura de `## Política por gate`):
{{politica}}

Linha do gate:
{{linha}}

Tetos que afetam este gate:
{{tetos}}

Contadores desde o último `adjustment final` ({{desde}}), lidos de `pilot.md` e das notas do `planner`: {{contadores}}.

{{#lacunas}}Linhas `open gap:` e `resolved gap:` de `{{contract}}`, com o número da linha: `## Gaps` traz uma linha da tabela para cada uma, {{total_lacunas}} ao todo.

{{lacunas}}{{/lacunas}}

{{#nota}}Observações do Orchestrator para este pedido:

{{nota}}{{/nota}}

Você responde no lugar do humano, pela política. Você só lê: não edita, não faz commit e não executa build nem testes; grava só a saída. Você nunca encerra a execução, nunca publica e nunca responde o gate `final`. Declare a opção pelo rótulo exato do catálogo e o motivo em uma linha. Se a política manda a falha, declare `Fail` e o motivo em `answer:`.

Grave a saída com campos em linhas `- campo: valor` sem decoração. {{modelo}}
