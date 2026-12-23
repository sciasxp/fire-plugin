# Modo qualificação: `Fire qualifique ...`

Qualifica um host ou um projeto ainda não `suportado`, com uma execução Fire sobre um ticket dedicado. Quem decide se o modo se aplica é "Ativação" do `SKILL.md`; este arquivo diz como a execução de qualificação roda. Vale tudo da skill (etapas 1 a 6, adapter, convenções, limites, teardown), salvo o que este arquivo diz.

## Qualificação de host

- Ative somente com o pedido explícito `Fire qualifique <Host> para PROJ-n`. O host nomeado seleciona o adapter pelo pedido explícito e deve estar ainda não `suportado` em `adapters/README.md`; um host `suportado` recusa o modo. Exija que o humano forneça a chave de um ticket dedicado à qualificação ou um export completo do ticket e comentários; não escolha um ticket nem reutilize runs abandonadas. O projeto da execução precisa estar `suportado`. O pedido de projeto prevalece sobre o de host: "Fire qualifique o projeto <nome> para PROJ-n" nunca é qualificação de host.
- Registre `modo: qualificacao` em `run.md` na criação e `host: <selecionado>` com o mesmo modo em `ambiente.md` antes de criar recursos. Mantenha a aprovação humana do contrato antes de criar worktree ou iniciar workers.
- Inclua no contrato expectativas verificáveis para modelo disponível, workers conforme a semântica do adapter selecionado com insumos limitados por papel, sonda de acesso na worktree e em `run_dir` onde `acesso_worker_garantido: não`, relatórios persistidos, QA com testes executados e teardown dos recursos da execução.
- Use o fluxo normal de Planejador, Programador e QA, no transporte do adapter selecionado. Não publique, abra MR, acione `envio-externo` nem altere o Jira.
- Após um `PASS` formal, conclua a execução como qualificação, sem handoff de entrega nem revisão; o gate canônico, que é da revisão, não roda. O status do adapter não muda até QA e teardown terminarem com sucesso e a evidência ser revisada.
- Só depois da evidência completa atualize a matriz para `suportado` em uma alteração separada e revisável. A qualificação não autoriza suporte para outros hosts.

## Qualificação de projeto

- Ative somente com o pedido explícito `Fire qualifique o projeto <nome> para PROJ-n`. Rode a seleção com `--nome <nome>`; o projeto precisa estar `em qualificação` na matriz de `projetos/README.md`. Projeto `suportado` ou `planejado` recusa o modo, e nenhuma resposta troca o projeto nomeado: saída diferente de 0 de `etapa.py abrir --nome` recusa o modo, sem gate `projeto`, exceto a saída 2 com `motivo: identidade indisponível`, que pausa antes de criar arquivos, como na etapa 1. Exija que o humano forneça a chave de um ticket dedicado à qualificação ou um export completo do ticket e comentários; não escolha um ticket nem reutilize runs abandonadas.
- O host precisa estar `suportado`: qualificação de projeto e de host não se combinam numa execução.
- Grave em `## Notas` de `run.md`, na criação, a linha `- <ISO> qualificação de projeto: <nome>`. O resto é Fire normal: contrato aprovado, rodadas, QA, o handoff do perfil e o teardown com as mesmas provas.
- O projeto se qualifica com uma execução que tenha essa nota e: `fase: concluida` com `PASS` formal; uma revisão por `Fire revise <RUN_ID>`, antes do teardown, com o `gate_canônico` do Orquestrador com código 0 (nota `gate rNN: 0` e `evidence/rNN-gate-orquestrador.txt`) e testes executados no log; branch, worktree e base com os valores do perfil; o perfil aceito por `perfil.py execucao`; e `teardown: feito`. Na conclusão, liste esses itens com a evidência de cada um; o teardown vem depois, com `Fire teardown <RUN_ID>`.
- Só depois da revisão humana dessa evidência atualize a matriz para `suportado`, com o RUN_ID na coluna Evidência, em uma alteração separada e revisável. Se a plataforma do projeto estiver `em qualificação` em `plataformas/README.md`, a mesma evidência a promove a `suportado` na mesma alteração da matriz. A qualificação não autoriza suporte para outros projetos nem hosts.
