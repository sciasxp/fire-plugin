# Adapters do Fire

O núcleo usa o contrato `WorkerTransport` descrito nesta referência e apontado por `SKILL.md`. Cada arquivo de adapter traduz esse contrato para um host e declara suas capabilities; operações indisponíveis nunca viram fallback silencioso.

## Operações

Todo adapter descreve como:

1. `discover` perfis de modelo e identificar quando nenhum é utilizável;
2. `recruit` um worker exclusivo para a execução e devolver seu identificador;
3. `request` uma tarefa e informar se a chamada bloqueia ou devolve um handle;
4. `verify` se o worker terminou, continua vivo, está ausente confirmado ou ficou indeterminado;
5. `dismiss` um worker próprio e confirmar o encerramento antes de registrar seu estado final;
6. `ask` um gate de decisão ao humano: apresenta uma pergunta por vez com as opções do catálogo, a recomendada marcada e a resposta livre, e devolve a escolha; o menu canônico em texto da skill é a forma declarada quando o host não tem ferramenta de pergunta.
7. `notify` (opcional) uma linha curta ao humano nos marcos do auto drive (contrato aprovado, QA PASS/FAIL, revisão, pausa, gate final). Não bloqueia e não tem garantia de entrega; a falha nunca pausa o run. Só vale com a capability `notify: yes`.

Timeout, expiração ou perda de contato não provam que um worker parou de escrever. Estado indeterminado pausa a execução e impede iniciar outro worker na mesma worktree.

## Capabilities

Cada adapter declara todas as capabilities abaixo como `yes` ou `no`, com a regra operacional correspondente:

| Capability | `yes` | `no` |
| --- | --- | --- |
| `persistent_session` | O mesmo worker pode ser retomado entre rodadas da mesma revisão do contrato. | Recrute QA novo por rodada e reconstrua o contexto permitido. |
| `followup` | Um novo pedido pode ser enviado ao mesmo worker. | Recrute worker novo com contexto reconstruído. |
| `blocking_wait` | `request` retorna após a conclusão. | `request` devolve handle e `verify` acompanha o estado. |
| `detectable_absence` | `verify` distingue conclusão/ausência confirmada. | Sem prova, classifique como indeterminado e pause. |
| `confirmable_cancel` | O adapter confirma que o worker cancelado não pode mais escrever. | Perda de contato nunca permite substituição automática. |
| `isolated_context` | O worker começa sem histórico herdado e recebe somente os insumos do papel. | O adapter não pode executar papéis que exigem separação de contexto. |
| `external_verification` | O estado do worker pode ser verificado de outra sessão ou processo. | Fora da sessão de origem, somente `dismissed=` ou `absent=` provam estado final. |
| `guaranteed_worker_access` | Recrutamento garante escrita na worktree e em `run_dir`, sem aprovação durante a rodada. | Execute a sonda do worker antes da primeira rodada. |
| `notify` | O adapter tem a operação `notify`. | Sem canal de aviso: o `pilot.md` basta, e nenhum aviso é simulado. |

## Forma fixa do adapter

Cada adapter declara:

```markdown
# <Host>

Detection: <sinal verificável ou somente explícita>
Preconfiguration: <permissões e ferramentas necessárias antes da execução>

| Capability | Valor | Regra operacional |
| --- | --- | --- |
| persistent_session | yes ou no | <comportamento> |
| followup | yes ou no | <comportamento> |
| blocking_wait | yes ou no | <comportamento> |
| detectable_absence | yes ou no | <comportamento> |
| confirmable_cancel | yes ou no | <comportamento> |
| isolated_context | yes ou no | <comportamento> |
| external_verification | yes ou no | <comportamento> |
| guaranteed_worker_access | yes ou no | <comportamento> |
| notify | yes ou no | <comportamento> |

## Discover
## Recruit
## Request
## Verify
## Dismiss
## Ask
```

Um adapter só é suportado depois de passar pelos critérios de conformidade da skill e pela validação nativa no host. Um host ainda não `suportado` se qualifica na própria sessão com o pedido explícito `Fire qualifique <Host> para <ticket>` e um ticket dedicado — modo `qualification`, sem efeitos de entrega; o selo só vem depois da evidência revisada.

## Estado de suporte

| Host | Estado | Evidência |
| --- | --- | --- |
| `claude-code` | suportado | Qualificado com uma execução completa em macOS: QA PASS, workers em contexto isolado, sonda sem prompt de permissão atestada pelo humano e teardown feito. |
