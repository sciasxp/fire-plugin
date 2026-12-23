# Adapters do Fire

O núcleo usa o contrato `WorkerTransport` descrito nesta referência e apontado por `SKILL.md`. Cada arquivo de adapter traduz esse contrato para um host e declara suas capabilities; operações indisponíveis nunca viram fallback silencioso.

## Operações

Todo adapter descreve como:

1. `descobrir` perfis de modelo e identificar quando nenhum é utilizável;
2. `recrutar` um worker exclusivo para a execução e devolver seu identificador;
3. `pedir` uma tarefa e informar se a chamada bloqueia ou devolve um handle;
4. `verificar` se o worker terminou, continua vivo, está ausente confirmado ou ficou indeterminado;
5. `dispensar` um worker próprio e confirmar o encerramento antes de registrar seu estado final;
6. `perguntar` um gate de decisão ao humano: apresenta uma pergunta por vez com as opções do catálogo, a recomendada marcada e a resposta livre, e devolve a escolha; o menu canônico em texto da skill é a forma declarada quando o host não tem ferramenta de pergunta.
7. `avisar` (opcional) uma linha curta ao humano nos marcos do auto drive (contrato aprovado, QA PASS/FAIL, revisão, pausa, gate final). Não bloqueia e não tem garantia de entrega; a falha nunca pausa o run. Só vale com a capability `aviso: sim`.

Timeout, expiração ou perda de contato não provam que um worker parou de escrever. Estado indeterminado pausa a execução e impede iniciar outro worker na mesma worktree.

## Capabilities

Cada adapter declara todas as capabilities abaixo como `sim` ou `não`, com a regra operacional correspondente:

| Capability | `sim` | `não` |
| --- | --- | --- |
| `sessao_persistente` | O mesmo worker pode ser retomado entre rodadas da mesma revisão do contrato. | Recrute QA novo por rodada e reconstrua o contexto permitido. |
| `followup` | Um novo pedido pode ser enviado ao mesmo worker. | Recrute worker novo com contexto reconstruído. |
| `espera_bloqueante` | `pedir` retorna após a conclusão. | `pedir` devolve handle e `verificar` acompanha o estado. |
| `ausencia_detectavel` | `verificar` distingue conclusão/ausência confirmada. | Sem prova, classifique como indeterminado e pause. |
| `cancelamento_confirmavel` | O adapter confirma que o worker cancelado não pode mais escrever. | Perda de contato nunca permite substituição automática. |
| `contexto_isolado` | O worker começa sem histórico herdado e recebe somente os insumos do papel. | O adapter não pode executar papéis que exigem separação de contexto. |
| `verificacao_externa` | O estado do worker pode ser verificado de outra sessão ou processo. | Fora da sessão de origem, somente `dispensado=` ou `ausente=` provam estado final. |
| `acesso_worker_garantido` | Recrutamento garante escrita na worktree e em `run_dir`, sem aprovação durante a rodada. | Execute a sonda do worker antes da primeira rodada. |
| `aviso` | O adapter tem a operação `avisar`. | Sem canal de aviso: o `piloto.md` basta, e nenhum aviso é simulado. |

## Forma fixa do adapter

Cada adapter declara:

```markdown
# <Host>

Detecção: <sinal verificável ou somente explícita>
Pré-configuração: <permissões e ferramentas necessárias antes da execução>

| Capability | Valor | Regra operacional |
| --- | --- | --- |
| sessao_persistente | sim ou não | <comportamento> |
| followup | sim ou não | <comportamento> |
| espera_bloqueante | sim ou não | <comportamento> |
| ausencia_detectavel | sim ou não | <comportamento> |
| cancelamento_confirmavel | sim ou não | <comportamento> |
| contexto_isolado | sim ou não | <comportamento> |
| verificacao_externa | sim ou não | <comportamento> |
| acesso_worker_garantido | sim ou não | <comportamento> |
| aviso | sim ou não | <comportamento> |

## Descobrir
## Recrutar
## Pedir
## Verificar
## Dispensar
## Perguntar
```

Um adapter só é suportado depois de passar pelos critérios de conformidade da skill e pela validação nativa no host. Um host ainda não `suportado` se qualifica na própria sessão com o pedido explícito `Fire qualifique <Host> para <ticket>` e um ticket dedicado — modo `qualificacao`, sem efeitos de entrega; o selo só vem depois da evidência revisada.

## Estado de suporte

| Host | Estado | Evidência |
| --- | --- | --- |
| `claude-code` | suportado | Qualificado com uma execução completa em macOS: QA PASS, workers em contexto isolado, sonda sem prompt de permissão atestada pelo humano e teardown feito. |
