# Fake Adapter

Detection: somente explícita; adapter de teste, sem host associado.
Preconfiguration: `FIRE_HARNESS_SANDBOX` aponta para um sandbox descartável; o `PATH` usa os stubs de `env_fake.py`.

| Capability | Valor | Regra operacional |
| --- | --- | --- |
| `persistent_session` | yes | Worker fake permanece identificado entre pedidos. |
| `followup` | configurável | `scenario.json` controla follow-up; sem suporte, o CLI recusa o segundo pedido. |
| `blocking_wait` | yes | `request` aguarda o processo do worker fake e devolve o marcador. |
| `detectable_absence` | yes | `verify` exige duas observações de ausência antes de `absent_confirmed`. |
| `confirmable_cancel` | configurável | `yes`: `cancel` leva o worker a `cancelled` e confirma que ele não pode mais escrever, autorizando substituto; `no`: o CLI recusa o cancelamento e a substituição segue bloqueada. |
| `isolated_context` | configurável | O harness registra o Pedido e o papel entregues, sem histórico de conversa. |
| `external_verification` | yes | Estado persistido em `workers.json` pode ser lido em outro processo. |
| `guaranteed_worker_access` | configurável | O teste pode habilitar ou falhar a sonda de acesso. |

## Discover

Execute `python3 fake_adapter.py discover` com JSON vazio em stdin. O resultado lista os perfis roteirizados.

## Recruit

Execute `python3 fake_adapter.py recruit` com `role`, `name`, `profile` e `directory` em JSON. O retorno contém `worker_id` e o nome real.

## Request

Execute `python3 fake_adapter.py request` com `worker_id` e o Pedido JSON. O worker fake grava o relatório e responde com `FIRE-DONE`, `FIRE-BLOCKED`, `FIRE-ABSENT` ou `FIRE-LIVE`.

## Verify

Execute `python3 fake_adapter.py verify` com `worker_id`. O retorno distingue `finished`, `blocked`, `alive`, `absent_pending`, `absent_confirmed` e `indeterminate`.

## Cancel

Execute `python3 fake_adapter.py cancel` com `worker_id`. Só opera quando o cenário declara `confirmable_cancel: yes`: leva o worker a `cancelled` (estado final, dispensável). Sem a capability ou em worker já final, o CLI recusa.

## Ask

O gate chega ao humano roteirizado como evento `human_gate` com `gate`, `options` e `recommended`; o bot responde com o rótulo de uma opção ou texto livre do cenário. A classificação segue a skill: a opção "Approve" e o "aprovo" puro contam como aprovação; demais rótulos seguem o mapeamento do catálogo.

## Dismiss

Execute `python3 fake_adapter.py dismiss` com `worker_id`. O CLI recusa dispensar qualquer worker que ainda possa escrever.
