# Fire

[English](README.md) | [Español](README.es.md) | Português (Brasil)

O Fire é um plugin do Claude Code que leva uma tarefa de um repositório git até uma entrega validada. Ele escreve um contrato com expectativas verificáveis, espera a sua aprovação, implementa numa worktree isolada e usa agentes separados para testar e revisar o resultado. Ele nunca faz push nem abre pull request: a entrega é uma branch local, e publicá-la fica com você.

Uma execução custa dinheiro de verdade: de US$ 8,74 a US$ 55,58 nas execuções medidas. Veja [Custo](#custo) antes da primeira.

## Instalação

No Claude Code:

```text
/plugin install fire --marketplace sciasxp/fire-plugin
```

### Requisitos

- Claude Code 2.1.275 ou mais novo para instalar em uma linha. O Fire foi testado na 2.1.357 e na 2.1.358.
- Acesso aos modelos Opus, Sonnet e Haiku. Quem verifica um trabalho usa uma linha de modelo diferente de quem o fez.
- macOS ou Linux. Windows só por WSL, não testado.
- `git` e Python 3.9 ou mais novo. Os scripts usam só a biblioteca padrão.
- Um repositório git com testes automatizados. Sem eles, o setup recusa.
- Opcionais: `gh` para issues do GitHub, Xcode para o simulador iOS.

## Primeira execução

1. No repositório, rode `/fire:setup`. Ele detecta os comandos de teste e de gate, pergunta o que não achar e, com a sua aprovação, roda esses comandos numa worktree descartável da branch base. Depois grava o perfil do projeto e o arquivo de permissões.
2. Abra uma sessão nova com o comando que o setup mostra:

   ```bash
   claude --permission-mode acceptEdits --settings ~/.config/fire/sessions/<name>.json
   ```

3. Peça a tarefa: `/fire:fire <tarefa>`. Ela pode ser um texto, o caminho de um arquivo ou uma issue do GitHub. Se o ticket está em outra ferramenta, cole o texto dele ou passe um arquivo.
4. Aprove, ajuste ou recuse o contrato. Depois vêm a implementação, os testes e as rodadas de correção.
5. Com a entrega pronta, publique a branch do seu jeito e peça `Fire teardown <RUN_ID>`, que remove a worktree.

| Pedido | O que faz |
| --- | --- |
| `Fire for <task>, base <branch>` | Parte de outra branch base |
| `Fire light for <task>` | Mudança pequena: sem Planner nem Critic, e pergunta a você depois de 2 rodadas |
| `Fire autodrive for <task>` | Um agente Pilot responde à maioria dos gates; o final é seu |
| `Fire light autodrive for <task>` | Os dois |
| `Fire review <RUN_ID>` | Revisão de código independente da entrega |
| `Fire adjust <RUN_ID>` | Corrige um problema que você achou antes do teardown |
| `Resume the Fire run <RUN_ID>` | Continua uma execução em outra sessão |

No `Fire light` você ainda aprova o contrato, e um agente separado ainda testa o resultado. Um contrato com decisão de design, caminho sensível, requisito visual, mais de 3 expectativas ou mais de 5 arquivos segue como execução normal.

## Permissões

O Fire roda em `acceptEdits` e recusa sessão em `auto` ou `bypassPermissions`. O setup mostra as regras antes de gravar `~/.config/fire/sessions/<name>.json`, e elas só valem para sessões abertas com esse arquivo:

- **Liberado:** os scripts do plugin, a leitura da pasta do plugin e do perfil, alguns subcomandos do `git` no repositório e nas worktrees da execução, o comando de teste do projeto e as ferramentas da plataforma dele.
- **Pastas acrescentadas:** `~/.fire-out` (arquivos das execuções) e `~/.fire-worktrees` (worktrees).
- **Negado:** `git push`.
- **Só se você aceitar:** a leitura dos logs do Xcode, que também têm dados dos seus outros projetos.

Essas regras evitam pedidos de aprovação e um push acidental. Elas não são um sandbox: quem edita código e roda testes pode executar qualquer coisa na sua máquina.

Os comandos de `.fire/project.md` vêm do repositório, que pode ser de outra pessoa. O Fire mostra esses comandos e pede aprovação no primeiro uso e sempre que um deles mudar. A aprovação cobre o texto do comando, não o conteúdo dos scripts que ele chama.

No auto drive ninguém está ali para responder a um pedido de aprovação, então o plugin recusa o comando de shell que abriria um e diz ao agente como reescrevê-lo. O mesmo comando, rodado pela segunda vez, abre o pedido normalmente. O plugin nunca libera um comando que as suas permissões não liberam.

## Custo

Seis execuções reais no macOS, em dezembro de 2026, a preço de API calculado pelos transcripts. O setup não está incluído.

| Pilha | Modo | Rodadas | Custo |
| --- | --- | --- | --- |
| Node e TypeScript | light, auto drive | 1 | US$ 8,74 |
| Node e TypeScript | normal | 1 | US$ 11,62 |
| Node e TypeScript | auto drive | 1 | US$ 14,94 |
| Node | auto drive | 2 | US$ 24,30 |
| Swift Package | normal | 5 | US$ 54,33 |
| App Xcode | auto drive | 3 | US$ 55,58 |

As tarefas eram diferentes, então a tabela não compara os modos. O que mais pesa é o número de rodadas e de revisões do contrato. A execução para e pergunta depois de 5 rodadas (2 no light), mas não há teto de gasto.

## Limites

- Ainda não houve execução real no Linux: lá só a suíte de testes rodou.
- O GitHub é o único rastreador de issues que ele lê.
- As execuções reais cobriram Node, Swift Package e Xcode. Em Go, Rust e Gradle, só a detecção foi testada, com repositórios sintéticos.
- O Fire só funciona no Claude Code. Num terminal do Herdr ele pode rodar cada agente num terminal próprio, mas esse adapter ainda está em qualificação e uma execução normal não o usa.
- Uma execução começada numa versão maior do plugin pode não ser retomada em outra.

## Perfil do projeto

O Fire lê `.fire/project.md` no repositório, dividido com o time, ou um perfil em `~/.config/fire/projects/`, só seu. O setup grava o arquivo, e os campos estão em [`profile.md`](skills/fire/references/profile.md) (em inglês).

## Painel ao vivo

Um painel abre quando uma execução começa na sessão, com a etapa, a rodada, as decisões e os achados. Uma faixa acima do prompt resume isso, e um aviso aparece quando a execução espera por você. O painel só lê os arquivos da execução, e o Fire funciona sem ele.

- `/fire-panel <RUN_ID>` liga o painel a uma execução, por exemplo a de outra sessão.
- `/fire-panel off` desliga.

## Desenvolvimento

```bash
python3 tests/parallel.py
claude plugin test .
```

O segundo comando testa o painel e a proteção do auto drive. `tests/test_internal_terms.py` sai como pulado, a não ser que você mantenha uma lista privada de termos proibidos (veja a docstring do arquivo).

## Licença

[MIT](LICENSE)
