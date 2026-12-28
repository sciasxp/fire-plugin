# Modelo e effort por papel

A independência do veredito vem de produtor e verificador em linhas de modelo diferentes: quem verifica o trabalho de um modelo usa outro, sempre fixado explicitamente no recrutamento, nunca herdado da sessão.

| Papel | Modelo | Effort | Verificado por |
| --- | --- | --- | --- |
| Orquestrador | opus | low | humano (gates) |
| Planejador | opus | medium | Crítico e humano |
| Crítico | sonnet | high | humano (gate do contrato) |
| Programador | sonnet | high | QA e Revisor |
| QA | opus | medium | `rounds.py qa` |
| Revisor | opus | medium | humano |
| Piloto (auto drive) | sonnet | high | humano (gate final) |
| Sonda | haiku | low | saída do script |
