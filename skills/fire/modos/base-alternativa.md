# Modo base alternativa: `Fire para <tarefa>, base <branch>`

Para tickets de um épico que se empilham e só chegam à `<base_padrão>` juntos. O humano cria e publica `epic/<slug>` a partir de `<base_padrão>`; cada ticket roda em série, sobre o que o anterior já integrou na branch do épico.

Vale tudo da skill (etapas 1 a 6, adapter, convenções, limites, teardown), salvo o que este arquivo diz.

## Regras

- Valide a `base-branch`: `git -C <repo> fetch -q origin <base-branch>` e `git ls-remote origin refs/heads/<base-branch>` precisam funcionar. Remoto inacessível ou branch ausente: `pausada` com a dependência em `próxima ação`, sem recorrer à branch local. Branch listada em `bases_proibidas` é recusada.
- Registre `base: <base-branch> @ <SHA completo de origin/<base-branch>>`. Daí em diante vale o SHA registrado, como na base `<base_padrão>`. Etapas 2 a 5, teardown e correção não mudam.
- Antes de começar, confira que o ticket anterior do épico já está mergeado na `base-branch`. Sem prova, pause e informe: a base não terá o código dele.
- O handoff da etapa 6 cita a `base-branch` como alvo do MR.
- O MR final da branch do épico é do humano, fora do Fire.
