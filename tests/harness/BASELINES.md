# Baselines do harness

Os módulos implementam `fire-multiharness/1`: `golden`, `runner`, `audit`, `metrics`, `tolerance`, `fire_format`, `human`, `env_fake`, `sandbox_v1`, `fake_adapter`, `fake_worker`, `fake_mcp` e `simctl_fake`, com `synth.py` (tickets e repositórios sintéticos) e `ledger.py` (registro de eventos do sandbox).

`../baselines/v1.json` congela as métricas do cenário mínimo v1. Mudança deliberada no fluxo exige novo motivo e atualização explícita da baseline.
