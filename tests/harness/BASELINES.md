# Harness baselines

The modules implement `fire/2`: `golden`, `runner`, `audit`, `metrics`, `tolerance`, `fire_format`, `human`, `env_fake`, `sandbox_v1`, `fake_adapter`, `fake_worker`, `fake_mcp` and `simctl_fake`, with `synth.py` (synthetic tickets and repositories) and `ledger.py` (record of the sandbox events).

`../baselines/v1.json` freezes the metrics of the minimal v1 scenario. A deliberate change in the flow requires a new reason and an explicit update of the baseline.
