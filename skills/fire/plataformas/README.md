# Plataformas do Fire

Uma plataforma é o arquivo `plataformas/<id>.md` que diz ao Fire como construir e testar numa pilha e quais recursos cada execução reserva e devolve no teardown. O perfil do projeto aponta para ela no campo `platform`.

## Formato

Os campos `- campo: valor` (`platform`, `id`, `tools`, `probe`, `placeholder`, `profile_fields`) e as seções `## Preflight`, `## Resources` e `## Teardown`, mais `## Hosts`, `## Visual validation` e `## New tests` opcionais. As regras do formato estão em `scripts/project.py`, que é a autoridade: este README não as repete.

Cada seção diz ao orquestrador:

- `tools` e `probe`: o que a máquina precisa ter e o comando que prova isso, sem metacaractere de shell.
- `placeholder`: o marcador `{NOME}` que o perfil usa em `test` e `gate` para o recurso da execução (`{SIMULATOR}` no ios-simulator), ou `-` quando a plataforma não reserva um.
- `profile_fields`: os campos do perfil que a plataforma exige preenchidos (hoje só `xcodeproj`), ou `-`.
- `## Preflight`: o que conferir antes de criar a worktree.
- `## Resources`: o que a execução reserva em `environment.md` e como cria.
- `## Teardown`: como devolver cada recurso, preservando o que a posse não prova ser da execução.
- `## Visual validation`: como provar expectativa de tela ou de aparência (método viável, onde a medida vale e o que copiar para `evidence/`).
- `## New tests`: o que faz um teste permanente novo rodar no gate canônico (arquivo de plano ou lista que o gate lê) e como o contrato declara isso. O QA confere a seleção; o Reviewer, a execução no gate.
- `## Hosts`: ajustes de um host específico.

## Plataformas da skill

| Plataforma | Para |
| --- | --- |
| generic | qualquer pilha que se testa por linha de comando: Node, Python, Go, Rust, Swift Package |
| ios-simulator | app iOS com projeto Xcode |
| jvm-gradle | Android e JVM com Gradle |

Quem usa o Fire pode ter outras em `~/.config/fire/platforms/<id>.md`; com o mesmo id, vale a da skill.

Plataforma nova também ganha modelo em `tests/harness/plataformas.py`.
