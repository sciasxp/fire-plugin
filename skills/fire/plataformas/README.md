# Plataformas do Fire

Uma plataforma é o arquivo `plataformas/<id>.md` que diz ao Fire como construir e testar numa pilha e quais recursos cada execução reserva e devolve no teardown. O perfil do projeto aponta para ela no campo `plataforma`.

## Formato

Os campos `- campo: valor` (`plataforma`, `id`, `ferramentas`, `sonda`, `placeholder`, `campos_do_perfil`) e as seções `## Preflight`, `## Recursos` e `## Teardown`, mais `## Hosts`, `## Validação visual` e `## Testes novos` opcionais. As regras do formato estão em `scripts/project.py`, que é a autoridade: este README não as repete.

Cada seção diz ao orquestrador:

- `ferramentas` e `sonda`: o que a máquina precisa ter e o comando que prova isso, sem metacaractere de shell.
- `placeholder`: o marcador `{NOME}` que o perfil usa em `teste_alvo` e `gate_canônico` para o recurso da execução (`{SIMULADOR}` no ios-simulator), ou `-` quando a plataforma não reserva um.
- `campos_do_perfil`: os campos do perfil que a plataforma exige preenchidos (hoje só `xcodeproj`), ou `-`.
- `## Preflight`: o que conferir antes de criar a worktree.
- `## Recursos`: o que a execução reserva em `ambiente.md` e como cria.
- `## Teardown`: como devolver cada recurso, preservando o que a posse não prova ser da execução.
- `## Validação visual`: como provar expectativa de tela ou de aparência (método viável, onde a medida vale e o que copiar para `evidence/`).
- `## Testes novos`: o que faz um teste permanente novo rodar no gate canônico (arquivo de plano ou lista que o gate lê) e como o contrato declara isso. O QA confere a seleção; o Revisor, a execução no gate.
- `## Hosts`: ajustes de um host específico.

## Plataformas da skill

| Plataforma | Para |
| --- | --- |
| generic | qualquer pilha que se testa por linha de comando: Node, Python, Go, Rust, Swift Package |
| ios-simulator | app iOS com projeto Xcode |
| jvm-gradle | Android e JVM com Gradle |

Quem usa o Fire pode ter outras em `~/.config/fire/platforms/<id>.md`; com o mesmo id, vale a da skill.

Plataforma nova também ganha modelo em `tests/harness/plataformas.py`.
