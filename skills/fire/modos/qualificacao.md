# Modo qualificação: `Fire qualifique ...`

Qualifica um host ainda não `suportado`, com uma execução Fire sobre um ticket dedicado. Quem decide se o modo se aplica é "Ativação" do `SKILL.md`; este arquivo diz como a execução de qualificação roda. Vale tudo da skill (etapas 1 a 6, adapter, convenções, limites, teardown), salvo o que este arquivo diz.

## Qualificação de host

- Ative somente com o pedido explícito `Fire qualifique <Host> para <ticket>`. O host nomeado seleciona o adapter pelo pedido explícito e deve estar ainda não `suportado` em `adapters/README.md`; um host `suportado` recusa o modo. Exija que o humano forneça a chave de um ticket dedicado à qualificação ou um arquivo completo do ticket e comentários; não escolha um ticket nem reutilize runs abandonadas.
- Registre `modo: qualificacao` em `run.md` na criação e `host: <selecionado>` com o mesmo modo em `ambiente.md` antes de criar recursos. Mantenha a aprovação humana do contrato antes de criar worktree ou iniciar workers.
- Inclua no contrato expectativas verificáveis para modelo disponível, workers conforme a semântica do adapter selecionado com insumos limitados por papel, sonda de acesso na worktree e em `run_dir` onde `acesso_worker_garantido: não`, relatórios persistidos, QA com testes executados e teardown dos recursos da execução.
- Use o fluxo normal de Planejador, Programador e QA, no transporte do adapter selecionado. Não publique, abra MR nem altere a issue ou o ticket.
- Após um `PASS` formal, conclua a execução como qualificação, sem handoff de entrega nem revisão; o gate canônico, que é da revisão, não roda. O status do adapter não muda até QA e teardown terminarem com sucesso e a evidência ser revisada.
- Só depois da evidência completa atualize a matriz para `suportado` em uma alteração separada e revisável. A qualificação não autoriza suporte para outros hosts.
