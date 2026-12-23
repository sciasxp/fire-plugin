# Modo teardown: `Fire teardown <RUN_ID>`

Remove os recursos de uma execução terminal (worktree, recursos da plataforma, insumos) sem mudar a fase nem recrutar workers. Quem decide se o modo se aplica, e a escolha do RUN_ID, é "Modo teardown" do `SKILL.md`. Vale tudo da skill (convenções, limites, adapter), salvo o que este arquivo diz.

## Passos

1. Rode `python3 <skill>/scripts/perfil.py execucao <run_dir>`; saída diferente de 0 recusa o teardown sem alterar nada, informando a linha `motivo:` ao humano. Leia `run.md`, `ambiente.md`, o perfil da linha `perfil:` e a plataforma do perfil; `teardown_extra` é o único campo do perfil que executa comando. Exija `protocolo: fire-multiharness/1`; recuse runs legadas sem alterá-las.
2. Aceite somente `fase: encerrada` ou `fase: concluida`. Para Fire normal `concluida`, prove que `origin/<branch>` contém `último commit validado`: compare os SHAs de `git ls-remote`; se forem diferentes, faça `fetch` da branch e confirme `git merge-base --is-ancestor <V> <S>`. Remoto inacessível, branch ausente ou ancestralidade não comprovada recusa o teardown. Com a nota `publicação: <branch publicada> <P>..<S>` em `run.md` (envio por pilha, `modos/base-alternativa.md`), a prova também vale por patch: confirme que `origin/<branch publicada>` contém `<S>`, pela mesma comparação de `ls-remote` e ancestralidade, e que a saída de `git diff <SHA da base> <V> | git patch-id --stable` é igual à de `git diff <P> <S> | git patch-id --stable`. Patch-id diferente ou vazio recusa o teardown. A única exceção é `modo: qualificacao` em `ambiente.md` e em `run.md`, com QA formal `PASS` do mesmo `último commit validado`; revalide o relatório QA e as evidências por expectativa, e confirme que esse commit é o `HEAD` limpo da worktree. A exceção não se aplica a Fire normal.
3. Exija `teardown: pendente` ou `parcial`; `feito` é no-op. Recalcule `macos:<IOPlatformUUID>:<usuário>` com `ioreg -rd1 -c IOPlatformExpertDevice` e `id -un` e compare com o manifesto. Identidade diferente recusa.
4. Confirme que nenhum worker pode escrever. Se `verificacao_externa: sim`, use `verificar` do adapter e aceite somente `ausente confirmado` (terminou ou foi encerrado e não pode mais escrever). Se `não`, cada worker deve constar como `dispensado=<nome>` ou `ausente=<nome>` em `agentes`; caso contrário, recuse.
5. Remova somente os recursos identificados no manifesto, a partir do checkout principal:
   - Comando do projeto: com `teardown_extra` diferente de `-`, rode-o com `{WORKTREE}` trocado pela worktree, antes de removê-la. Falha ou alvo ausente é ignorada. Worktree preservada preserva também o que esse comando removeria.
   - Worktree: `git -C "<repositório>" worktree remove "<worktree>"`, sem `--force`. Se estiver suja ou não puder ser removida, preserve-a e marque teardown parcial.
   - Recursos da plataforma: depois da tentativa de remover a worktree, siga `## Teardown` da plataforma.
   - Insumos: `rm -r "<FIRE_WORKTREE_ROOT>/.fire-insumos-<RUN_ID>"`, com a raiz registrada; antes, copie para `<run_dir>` relatório de build ou de correção rápida (`gate-rNN-correcao-K.md`) que ainda não esteja lá.
6. Nunca remova branch, `run_dir` ou checkout principal. Registre `teardown: feito <ISO>` quando todos os recursos forem removidos ou já estiverem ausentes; se algum permanecer, registre `teardown: parcial <motivo>`. Acrescente uma nota em `run.md`. Uma chamada posterior em `parcial` tenta somente os recursos restantes.

Trabalho não commitado nunca é removido: worktree suja fica. Sem prova de posse, preserve o recurso e informe o motivo.
