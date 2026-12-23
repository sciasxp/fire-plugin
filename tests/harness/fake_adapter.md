# Fake Adapter

Detecção: somente explícita; adapter de teste, sem host associado.
Pré-configuração: `FIRE_HARNESS_SANDBOX` aponta para um sandbox descartável; o `PATH` usa os stubs de `env_fake.py`.

| Capability | Valor | Regra operacional |
| --- | --- | --- |
| `sessao_persistente` | sim | Worker fake permanece identificado entre pedidos. |
| `followup` | configurável | `scenario.json` controla follow-up; sem suporte, o CLI recusa o segundo pedido. |
| `espera_bloqueante` | sim | `pedir` aguarda o processo do worker fake e devolve o marcador. |
| `ausencia_detectavel` | sim | `verificar` exige duas observações de ausência antes de `ausente_confirmado`. |
| `cancelamento_confirmavel` | configurável | `sim`: `cancelar` leva o worker a `cancelled` e confirma que ele não pode mais escrever, autorizando substituto; `não`: o CLI recusa o cancelamento e a substituição segue bloqueada. |
| `contexto_isolado` | configurável | O harness registra o Pedido e o papel entregues, sem histórico de conversa. |
| `verificacao_externa` | sim | Estado persistido em `workers.json` pode ser lido em outro processo. |
| `acesso_worker_garantido` | configurável | O teste pode habilitar ou falhar a sonda de acesso. |

## Descobrir

Execute `python3 fake_adapter.py descobrir` com JSON vazio em stdin. O resultado lista os perfis roteirizados.

## Recrutar

Execute `python3 fake_adapter.py recrutar` com `role`, `name`, `profile` e `directory` em JSON. O retorno contém `worker_id` e o nome real.

## Pedir

Execute `python3 fake_adapter.py pedir` com `worker_id` e o Pedido JSON. O worker fake grava o relatório e responde com `FIRE-DONE`, `FIRE-BLOCKED`, `FIRE-ABSENT` ou `FIRE-LIVE`.

## Verificar

Execute `python3 fake_adapter.py verificar` com `worker_id`. O retorno distingue `finished`, `blocked`, `alive`, `absent_pending`, `absent_confirmed` e `indeterminate`.

## Cancelar

Execute `python3 fake_adapter.py cancelar` com `worker_id`. Só opera quando o cenário declara `cancelamento_confirmavel: sim`: leva o worker a `cancelled` (estado final, dispensável). Sem a capability ou em worker já final, o CLI recusa.

## Perguntar

O gate chega ao humano roteirizado como evento `human_gate` com `gate`, `options` e `recommended`; o bot responde com o rótulo de uma opção ou texto livre do cenário. A classificação segue a skill: a opção "Aprovar" e o "aprovo" puro contam como aprovação; demais rótulos seguem o mapeamento do catálogo.

## Dispensar

Execute `python3 fake_adapter.py dispensar` com `worker_id`. O CLI recusa dispensar qualquer worker que ainda possa escrever.
