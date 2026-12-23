# Projetos do Fire

Um perfil é o arquivo `projetos/<nome>.md` que diz ao Fire como trabalhar num repositório: chave do ticket, branches, gates, testes e teardown.

## Formato

Cada perfil tem os 18 campos obrigatórios e os opcionais, no formato `- campo: valor`, e a seção `## Pilha`. Os opcionais são `preparo_worktree`, `autorizacao_execucao`, `handoff_pilha`, `caminhos_sensíveis` e `vermelho`; ausentes valem `-`. `caminhos_sensíveis` são globs separados por `;` (`*` casa também `/`) dos arquivos cujo contrato o humano aprova mesmo no auto drive (`modos/autodrive.md`, "Contrato sensível"). `handoff_pilha` é o prefixo da branch de envio por pilha nos épicos (`modos/base-alternativa.md`). `vermelho: verificar` faz o `rodada.py build` rodar o comando de `## Vermelho` do Programador com a worktree no commit só de teste e reprovar se ele passa sem o código; custa uma execução do `teste_alvo` por rodada. As regras do formato (campos, valores aceitos, placeholders e seleção do perfil pelo repositório) estão em `scripts/perfil.py`, que é a autoridade: este README não as repete.

```bash
python3 scripts/perfil.py validar projetos/<nome>.md
python3 scripts/perfil.py selecionar --cwd <repositório>
```

## Matriz de projetos

Status: `suportado`, `em qualificação` ou `planejado (Fn)`.
`em qualificação` passa a `suportado` pela regra de "Qualificação de projeto" em `modos/qualificacao.md`; a coluna Evidência leva o RUN_ID da execução que qualificou.
Plataforma `em qualificação` em `plataformas/README.md` sobe a `suportado` junto com o projeto: a mesma evidência e a mesma alteração da matriz.

| Projeto | Status | Evidência |
| --- | --- | --- |
| demo-ios | suportado | perfil de exemplo |
| demo-uikit | suportado | perfil de exemplo |
| demo-android | suportado | perfil de exemplo |

Projeto novo: perfil em `projetos/` mais qualificação; plataforma inédita também ganha `plataformas/<id>.md`.

## Notas

demo-ios: o `teardown_extra` apaga só o simulador gate cujo nome deriva do caminho da worktree (a posse vem do caminho).

demo-ios: o `Makefile` trata `SIMULATOR_DEVICE` como modelo de aparelho (`iPhone 17`), nunca como nome de simulador; o simulador da execução entra por `SIM_DESTINATION`, o override que o próprio `Makefile` documenta. `tests/test_projetos.py` trava isso.

Todo perfil da matriz roda no harness (`MatrizDePerfisTest`) sobre um repositório sintético; perfil novo entra na matriz e no `synth.make_repo` da plataforma dele.
