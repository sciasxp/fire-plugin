# Modo base alternativa: `Fire para PROJ-n, base <branch>`

Para tickets de um épico que se empilham e só chegam à `<base_padrão>` juntos. O humano cria e publica `epic/PROJ-XXXX-slug` a partir de `<base_padrão>`; cada ticket roda em série, sobre o que o anterior já integrou na branch do épico.

Vale tudo da skill (etapas 1 a 6, adapter, convenções, limites, teardown), salvo o que este arquivo diz.

## Regras

- Valide a `base-branch`: `git -C <repo> fetch -q origin <base-branch>` e `git ls-remote origin refs/heads/<base-branch>` precisam funcionar. Remoto inacessível ou branch ausente: `pausada` com a dependência em `próxima ação`, sem recorrer à branch local. Branch listada em `bases_proibidas` é recusada.
- Registre `base: <base-branch> @ <SHA completo de origin/<base-branch>>`. Daí em diante vale o SHA registrado, como na base `<base_padrão>`. Etapas 2 a 5, teardown e correção não mudam.
- Antes de começar, confira que o ticket anterior do épico já está mergeado na `base-branch`. Sem prova, pause e informe: a base não terá o código dele.
- Com `handoff: envio-externo`, o handoff da etapa 6 cita a `base-branch` como alvo do MR e leva `--fire-run "<run_dir>"`. Com `handoff: nenhum`, o handoff cita `<base-branch>` como alvo do MR manual.
- Com `handoff_pilha: <prefixo>` no perfil, diferente de `-`, o envio é por pilha. O handoff da etapa 6 descreve três passos, todos fora da worktree e da branch do Fire:
  1. Crie `<prefixo>-<n>`, com `<n>` o número do ticket, a partir de `origin/<prefixo>-<n anterior>`, a branch do ticket anterior do épico. Aplique por cherry-pick os commits de `<SHA da base>..<último commit validado>`.
  2. Rode o `gate_canônico` do perfil na pilha. Só envie com código 0. É a única execução dele fora da revisão: o cherry-pick cria outro SHA, que a revisão não viu.
  3. Envie com `--branch "<prefixo>-<n>"`.
  Sem `<prefixo>-<n anterior>` no remoto, o handoff diz que a pilha não tem ponto de partida e pede a branch ao humano.
- Na correção (`modos/correcao.md`), `<prefixo>-<n>` já existe: o handoff aplica por cherry-pick só `<último commit validado da origem>..<último commit validado>` sobre `origin/<prefixo>-<n>`, roda o mesmo gate e envia pela mesma branch. A nota de publicação repete o `<SHA de partida>` da nota da origem, para que o patch-id compare a entrega inteira.
- Quando o humano informar a publicação da pilha, grave em `## Notas` a linha `- <ISO> publicação: <branch> <SHA de partida>..<SHA publicado>`. O teardown aceita essa nota como prova de posse (`modos/teardown.md`, passo 2).
- O handoff por pilha não leva `--fire-run`: o cherry-pick muda os SHAs e a validação do HEAD no skill de envio falharia sempre.
- O MR final da branch do épico é do humano, fora do Fire.
