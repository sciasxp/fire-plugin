# Perfil do projeto

O perfil diz ao Fire como trabalhar num repositório. O Fire procura nesta ordem, e o primeiro que existir vale:

1. `.fire/project.md` no repositório, versionado e dividido com o time.
2. `~/.config/fire/projects/<nome>.md`, para quem não quer arquivo no repositório. Precisa do campo `repository`, com o caminho absoluto (aceita `~`).

`scripts/project.py` é a autoridade das regras do formato. Confira um perfil com:

```bash
python3 scripts/project.py validate .fire/project.md
```

## Exemplo

```markdown
# Project minha-api
- profile: fire-project/1
- name: minha-api
- base: main
- test: npm test -- <arquivo>
- gate: npm run lint && npm test
- test_pattern: (^|[^A-Za-z0-9_])(test|it)\(
- test_paths: *.test.js
- setup: npm ci --prefix "{WORKTREE}"
```

## Campos

Obrigatórios: `profile`, `name`, `base`, `test` (um teste focado), `gate` (a verificação completa), `test_pattern` (regex que acha a declaração de um teste) e `test_paths` (pathspec do git dos arquivos de teste).

| Opcional | O que faz | Sem ele |
| --- | --- | --- |
| `repository` | caminho do checkout principal; proibido em `.fire/project.md` | a pasta do `.fire` |
| `worktree_prefix` | começo do nome da worktree | `<nome>-fire` |
| `key` | regex das chaves de ticket aceitas | qualquer uma |
| `bug_branch`, `feature_branch` | prefixo das branches | `fix`, `feat` |
| `forbidden_bases` | branches que nunca são base, separadas por `;` | none |
| `platform` | `generic`, `ios-simulator`, `jvm-gradle` ou uma de `~/.config/fire/platforms/` | `generic` |
| `xcodeproj` | só na `ios-simulator` | `-` |
| `database_trigger` | nome do gatilho de crítica para migração de banco | `database` |
| `setup` | comando que prepara a worktree nova; contém `{WORKTREE}` | none |
| `teardown` | comando rodado antes de remover a worktree; contém `{WORKTREE}` | none |
| `execution_authorization` | `contract`: aprovar o contrato também autoriza build, testes e commits locais, quando o `AGENTS.md` os proíbe | `-` |
| `sensitive_paths` | globs, separados por `;`, cujo contrato o humano aprova mesmo no auto drive | none |
| `red` | `verify`: o Fire roda o teste novo sem o código e reprova se ele passa | `-` |
| `command_wrapper` | comando que recebe os builds e testes como argumentos, como uma fila | none |
| `knowledge` | caminhos na base com lições e decisões, separados por `;` | none |
| `knowledge_command` | consulta que o Planner roda, com o título da tarefa no fim | none |
| `ontology` | `yes`: o repositório tem `ontologia.json` e os alvos `ontology-*` | desligada |
| `handoff` | texto mostrado ao humano no fim, com `{BRANCH}`, `{BASE}` e `{RUN_DIR}`; o Fire nunca o executa | publicação manual |

A seção opcional `## Stack` tem duas linhas, começadas por `3. ` e `4. `: a biblioteca padrão e a plataforma que o Developer consulta antes de escrever código novo.

O `command_wrapper` que desiste sem rodar o comando sai com 75 e termina a saída com uma linha `<nome>: sem vaga ... nada rodou`; o Fire não conta isso como teste reprovado.

## Aprovação dos comandos

`.fire/project.md` traz comandos de um repositório que pode ser de terceiros. No primeiro uso, e sempre que um deles muda, o Fire mostra `test`, `gate`, `setup`, `teardown`, `command_wrapper` e `knowledge_command` e pede aprovação. O registro fica em `~/.config/fire/approved.json`, fora do repositório. A aprovação cobre o texto dos comandos, não o conteúdo dos scripts que eles chamam.
