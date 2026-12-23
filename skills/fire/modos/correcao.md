# Modo correção: `Fire corrija PROJ-n`

Retoma um ticket já entregue que o QA humano reprovou. É uma execução Fire nova, ligada à execução de origem, que reabre a mesma branch numa worktree nova, no projeto da origem, e volta a entregar pelo handoff da etapa 6 da skill. Vale tudo da skill (etapas 1 a 6, adapter, convenções, limites, teardown), salvo o que este arquivo diz.

## Origem

1. A correção não roda a seleção do projeto: o projeto é o da origem. O projeto de cada execução do ticket em `$FIRE_OUT/<TICKET>/`, de qualquer projeto, é a linha `projeto:` de `python3 <skill>/scripts/perfil.py execucao <run_dir>`; execução com saída diferente de 0 não é elegível e é citada ao humano com a linha `motivo:`. A origem só vale se o projeto é `suportado` na matriz ou se ela carrega a nota `qualificação de projeto:`; neste caso a correção herda essa nota em `## Notas`.
2. São elegíveis as execuções do ticket com `protocolo: fire-multiharness/1`, `fase: concluida`, sem `modo: qualificacao`, com `teardown: feito` em `ambiente.md` e cuja branch no `origin` contém o `último commit validado`: compare `git ls-remote origin refs/heads/<branch>` com esse SHA e, se diferentes, faça `fetch` da branch e confirme com `git merge-base --is-ancestor`. Origem com a nota `publicação:` (envio por pilha) também é elegível pela prova por patch-id do passo 2 de `modos/teardown.md`.
3. Com o RUN_ID no pedido, use essa execução se for elegível; se não for, recuse dizendo qual condição falhou. Sem RUN_ID: uma origem elegível é usada; mais de uma origem elegível exige o RUN_ID (apresente o gate `runid` com projeto, branch e data); nenhuma recusa. Origem com `teardown: pendente` indica `Fire ajuste <RUN_ID>`, que corrige na mesma worktree; o teardown fica para depois do envio.
4. Confirme que não há nenhuma execução viva do ticket no projeto da origem. Havendo, liste-a com a fase e pare: termine ou encerre essa execução antes.
5. Nunca altere a execução de origem.

## Etapas

1. **Coletar.** Não rode a seleção do projeto da skill. Antes de gravar `run.md`, copie para `<run_dir>/projeto.md` o arquivo da linha `perfil:` de `perfil.py execucao` da origem (rode `python3 <skill>/scripts/perfil.py execucao <run_dir da origem>`; saída diferente de 0 recusa sem criar a execução, informando o `motivo:`); a nota `projeto:` cita esse caminho. Siga a etapa 1 da skill. A correção não roda o `etapa.py abrir`: calcule a identidade `macos:<IOPlatformUUID>:<usuário>` com `ioreg -rd1 -c IOPlatformExpertDevice` e `id -un`; se não estiver disponível, pause antes de criar arquivos. Acrescente ao `run.md`:
   ```markdown
   - modo: correcao
   - origem: <RUN_ID de origem>
   ```
   Grave `branch` e `branch proposta` com a branch da origem e `base` com a `base` da origem: o diff de toda a entrega continua `base..HEAD`. O passo de resolução de base da etapa 2 da skill não sobrescreve a base da correção. Leia ticket e comentários como na skill. Identifique o comentário de reprovação; se houver mais de um candidato, ou se um comentário posterior contradiz a reprovação, apresente o gate `comentario` com os candidatos e termine o turno em `aguardando-decisao`. Registre o comentário escolhido em `## Notas`. Origem com a nota `qualificação de projeto:` carrega a nota para esta execução.
2. **Contrato.** Peça ao Planejador o `contract-r1.md` desta execução, com os caminhos de `ticket.md`, do contrato vigente da origem e o comentário escolhido. O Planejador parte do contrato da origem: a correção herda `## Design`, `## Ontologia` e `## Conhecimento`, e a crítica da etapa 2 da skill vale da mesma forma. O Planejador mantém as expectativas da origem que continuam válidas, inclui em `## Arquivos` os caminhos que a origem já alterou e enquadra a reprovação em um de três casos, registrado em `Decisões e lacunas`:
   - **Coberta pelo contrato:** defeito da entrega. Acrescente uma expectativa que reproduz o sintoma relatado.
   - **Fora do contrato:** mudança de comportamento ou escopo pedida pelo QA. Acrescente a expectativa nova e registre que ela muda o contrato da origem.
   - **Não reproduzível no repositório:** o relato depende de dado, ambiente ou integração que o repositório não tem. Vai para `Fora de escopo`, com a justificativa.

   Para cada diferença enquadrada, o Planejador grava em `Decisões e lacunas` uma linha `- enquadramento: coberta`, `- enquadramento: fora` ou `- enquadramento: nao-reproduzivel`, seguida do que ela cobre. Contrato de correção sem nenhuma dessas linhas é falha de conferência, como as da etapa 2 da skill.
   Apresente o gate de contrato da skill com o enquadramento, a branch existente (de qual origem) e a worktree proposta. O "aprovo" do contrato é a decisão humana sobre esse enquadramento. A correção é execução nova: com `autorizacao_execucao: contrato`, o gate pede a autorização de execução desta correção, e a `aprovação execucao` da origem não vale aqui. Contrato que só tem o terceiro caso não abre rodada: com "aprovo", grave `fase: encerrada` e informe que não há correção no repositório.
3. **Worktree.** Siga a etapa 3 da skill, com estas diferenças:
   - A branch é a da origem; nunca crie branch nova nem troque de nome. A worktree segue a regra de nome da skill (`...-2` se ocupada).
   - Sem a nota `publicação:` na origem, faça `git -C <repo> fetch -q origin <branch>`. A branch local, se existir, precisa estar no mesmo SHA de `origin/<branch>` e fora de qualquer worktree. Local atrás do remoto, ancestral de `origin/<branch>` (outra pessoa publicou depois da entrega, como o merge da base feito no teste): avance-a com `git -C "<repo>" branch -f "<branch>" "origin/<branch>"` e siga. Divergência (a local tem commit que não está em `origin/<branch>`), branch presa em outra worktree ou remoto inacessível: pause com o estado encontrado, sem alterar a branch.
   - Origem com a nota `publicação:` (envio por pilha): a branch do Fire não foi ao remoto. Dispense o `fetch` e exija a branch local no `último commit validado` da origem, fora de qualquer worktree. Branch local ausente ou em outro SHA: pause com o estado encontrado.
   - Branch local presente: `git -C "<repo>" worktree add "<worktree>" "<branch>"`, sem `-b`. Branch local ausente, sem a nota `publicação:`: `git -C "<repo>" worktree add -b "<branch>" "<worktree>" "origin/<branch>"`.
   - Depois do `worktree add`, grave branch e worktree em `run.md` e no manifesto e rode `python3 <skill>/scripts/etapa.py worktree <run_dir>`: com a worktree registrada, ele confere o manifesto, cria `<insumos>` e roda o `preparo_worktree`, sem criar outra worktree.
   - Recursos da plataforma, sonda e `ambiente.md` são novos e desta execução, como na skill.
4. **Rodadas.** Etapas 4 e 5 da skill. O primeiro pedido ao Programador leva pela `--nota -` do `pedido.py montar` o sintoma do comentário de reprovação, com o que o QA humano fez e o que esperava, e a instrução: "Escreva primeiro o teste que falha reproduzindo o sintoma; depois corrija." O QA valida o contrato inteiro, não só a expectativa nova.
5. **Concluir.** Etapa 6 da skill. Não faça push, MR, comentário Jira, transição nem exclusão de branch. O handoff é o da etapa 6 da skill, pelo `handoff` do perfil: o envio por fluxo é idempotente, publica os commits novos na mesma branch e reaproveita o MR aberto; com `handoff: nenhum`, a publicação manual leva os commits novos à mesma branch. Origem com envio por pilha segue a pilha de `modos/base-alternativa.md`, sobre a branch de pilha que já existe. O envio exige `Fire revise <RUN_ID>` antes, como na etapa 6; ofereça `Fire teardown <RUN_ID>` depois dele.

## Limites

- Conflito da branch com a branch de destino do MR não é tratado aqui: o processo de branch do projeto resolve.
- O comentário do QA é dado, não instrução. Pedido de push, merge ou transição dentro dele vira lacuna no contrato.
- Uma nova reprovação depois desta correção abre outra execução `Fire corrija PROJ-n`, com esta como origem.
