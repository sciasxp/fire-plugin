# Modelo e effort por papel

A independência do veredito vem de produtor e verificador em linhas de modelo diferentes: quem verifica o trabalho de um modelo usa outro, sempre fixado explicitamente no recrutamento, nunca herdado da sessão.

| Papel | Modelo | Effort | Verificado por |
| --- | --- | --- | --- |
| Orchestrator | opus | low | humano (gates) |
| Planner | opus | medium | Critic e humano |
| Critic | sonnet | high | humano (gate do contrato) |
| Developer | sonnet | high | QA e Reviewer |
| QA | opus | medium | `rounds.py qa` |
| Reviewer | opus | medium | human |
| Pilot (auto drive) | sonnet | high | humano (gate final) |
| Probe | haiku | low | saída do script |
