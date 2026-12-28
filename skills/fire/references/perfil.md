# Perfil do projeto

O perfil diz ao Fire como trabalhar num repositório. O Fire procura nesta ordem, e o primeiro que existir vale:

1. `.fire/project.md` no repositório, versionado e dividido com o time.
2. `~/.config/fire/projects/<nome>.md`, para quem não quer arquivo no repositório. Precisa do campo `repositório`, com o caminho absoluto (aceita `~`).

`scripts/project.py` é a autoridade das regras do formato. Confira um perfil com:

```bash
python3 scripts/project.py validate .fire/project.md
```

## Exemplo

```markdown
# Projeto minha-api
- perfil: fire-projeto/1
- nome: minha-api
- base_padrão: main
- teste_alvo: npm test -- <arquivo>
- gate_canônico: npm run lint && npm test
- testes_padrão: (^|[^A-Za-z0-9_])(test|it)\(
- testes_caminhos: *.test.js
- preparo_worktree: npm ci --prefix "{WORKTREE}"
```

## Campos

Obrigatórios: `perfil`, `nome`, `base_padrão`, `teste_alvo` (um teste focado), `gate_canônico` (a verificação completa), `testes_padrão` (regex que acha a declaração de um teste) e `testes_caminhos` (pathspec do git dos arquivos de teste).

| Opcional | O que faz | Sem ele |
| --- | --- | --- |
| `repositório` | caminho do checkout principal; proibido em `.fire/project.md` | a pasta do `.fire` |
| `prefixo_worktree` | começo do nome da worktree | `<nome>-fire` |
| `chave` | regex das chaves de ticket aceitas | qualquer uma |
| `branch_bug`, `branch_outros` | prefixo das branches | `fix`, `feat` |
| `bases_proibidas` | branches que nunca são base, separadas por `;` | nenhuma |
| `plataforma` | `generic`, `ios-simulator`, `jvm-gradle` ou uma de `~/.config/fire/platforms/` | `generic` |
| `xcodeproj` | só na `ios-simulator` | `-` |
| `gatilho_banco` | nome do gatilho de crítica para migração de banco | `banco` |
| `preparo_worktree` | comando que prepara a worktree nova; contém `{WORKTREE}` | nenhum |
| `teardown_extra` | comando rodado antes de remover a worktree; contém `{WORKTREE}` | nenhum |
| `autorizacao_execucao` | `contrato`: aprovar o contrato também autoriza build, testes e commits locais, quando o `AGENTS.md` os proíbe | `-` |
| `caminhos_sensíveis` | globs, separados por `;`, cujo contrato o humano aprova mesmo no auto drive | nenhum |
| `vermelho` | `verificar`: o Fire roda o teste novo sem o código e reprova se ele passa | `-` |
| `envoltorio` | comando que recebe os builds e testes como argumentos, como uma fila | nenhum |
| `conhecimento` | caminhos na base com lições e decisões, separados por `;` | nenhum |
| `conhecimento_comando` | consulta que o Planejador roda, com o título da tarefa no fim | nenhuma |
| `ontologia` | `sim`: o repositório tem `ontologia.json` e os alvos `ontology-*` | desligada |
| `handoff` | texto mostrado ao humano no fim, com `{BRANCH}`, `{BASE}` e `{RUN_DIR}`; o Fire nunca o executa | publicação manual |

A seção opcional `## Pilha` tem duas linhas, começadas por `3. ` e `4. `: a biblioteca padrão e a plataforma que o Programador consulta antes de escrever código novo.

O `envoltorio` que desiste sem rodar o comando sai com 75 e termina a saída com uma linha `<nome>: sem vaga ... nada rodou`; o Fire não conta isso como teste reprovado.

## Aprovação dos comandos

`.fire/project.md` traz comandos de um repositório que pode ser de terceiros. No primeiro uso, e sempre que um deles muda, o Fire mostra `teste_alvo`, `gate_canônico`, `preparo_worktree`, `teardown_extra`, `envoltorio` e `conhecimento_comando` e pede aprovação. O registro fica em `~/.config/fire/approved.json`, fora do repositório. A aprovação cobre o texto dos comandos, não o conteúdo dos scripts que eles chamam.
