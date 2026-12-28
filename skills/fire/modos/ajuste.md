# Modo ajuste: `Fire ajuste <RUN_ID>`

Corrige, na mesma execução e na mesma worktree, um problema que o humano encontrou numa entrega já concluída e ainda não desmontada. A execução volta a `completed` só com novo `PASS` do QA. Vale tudo da skill (etapas 2 a 6, adapter, convenções, limites, retomada, teardown), salvo o que este arquivo diz.

## Pré-condições

- Exija o RUN_ID. Sem ele, apresente o gate `runid` com as execuções do ticket em `phase: completed` e `teardown: pending`, e pare; nunca escolha a mais recente.
- A execução precisa ter `protocol: fire/2`, `phase: completed`, `teardown: pending` em `environment.md` e `last validated commit` igual ao `HEAD` limpo da worktree, e não pode ter `mode: qualification`. `autodrive: yes` é aceito (seção "Autodrive").
- O envio não importa: o handoff é idempotente e reaproveita o MR aberto.
- Qualquer divergência recusa sem alterar a execução e diz a condição que falhou. Com `teardown: done`: indique `Fire corrija <TICKET>`. Com a execução fora de `completed`: indique a retomada, salvo em `closed`, que não tem entrega a ajustar. Com a worktree suja ou o `HEAD` em outro commit: cite o estado encontrado; as mudanças do humano ficam como estão, e o novo ajuste espera o humano voltar a worktree ao `last validated commit`.

## Fluxo

1. **Coletar o problema.** Sem texto no pedido, peça só o texto livre, sem opções. Registre em `## Decisions`, pelo `record.py write` com `--gate ajuste`, a linha `- <ISO> adjustment contract-rN [adjustment]: "<texto em uma linha>"`, com `N` do contrato vigente. A marca `[adjustment]` nomeia o pedido, não um gate da tabela.
2. **Classificar.** Pela regra da skill sobre mudança de comportamento ou scope:
   - **Observável** (comportamento, tela, dado, algo que o QA verificaria): caminho A.
   - **Não observável** (nome, estrutura, comentário, organização do código sem efeito verificável): caminho B.
   - Na dúvida, caminho A, para o humano ver o contrato.
3. **Caminho A: revisão do contrato.** Grave `phase: contract` e `contract: contract-r(N+1).md` em `run.md` antes do `request.py assemble` (o script tira a saída do campo `contract`; sem a troca, o pedido aponta o contrato aprovado), e peça `contract-r(N+1).md` a um Planner novo, `fire-<RUN_ID>-planner-r(N+1)`, com o texto do humano pela `--note`. O Planner enquadra o problema em `Decisions and gaps`:
   - **Coberto pelo contrato:** defeito que o QA não pegou. Acrescente uma expectativa que reproduz o sintoma.
   - **Fora do contrato:** mudança de comportamento ou escopo. Acrescente a expectativa nova e registre que ela muda o contrato.
   - **Não reproduzível no repositório:** o relato depende de dado, ambiente ou integração que o repositório não tem. Vai para `Out of scope`, com a justificativa; com "aprovo", siga a etapa 6, passos 2 a 4, sem abrir round: o `last validated commit` continua o mesmo.

   Apresente o gate `contract` da skill com o enquadramento; a crítica da etapa 2 vale da mesma forma. A `approval execution` já registrada continua valendo: é a mesma execução. A worktree já existe: o "aprovo" segue para a etapa 4, com a rodada seguinte à última gravada.
4. **Caminho B: rodada no contrato vigente.** Abra a rodada seguinte pela etapa 4, com o texto do humano pela `--note` do `request.py assemble`.
5. **Rodadas.** Etapas 4 e 5 da skill. No caminho A, o primeiro pedido ao Developer leva pela `--note` o sintoma e a instrução: "Escreva primeiro o teste que falha reproduzindo o sintoma; depois corrija." O QA valida o contrato inteiro no novo `HEAD`.
6. **Concluir.** Etapa 6 da skill: novo `last validated commit`, `completed`, retro e, depois de nova revisão (`Fire revise <RUN_ID>`), o mesmo handoff.

## Ajuste em curso

- **Ajuste em curso:** `## Decisions` tem uma linha `[adjustment]` e a fase não é terminal. A marca sai do `run.md` e vale na retomada, que relê este arquivo.
- Encerrar ou recusar num gate do ajuste grava `phase: completed`, nunca `closed`: a entrega validada continua de pé. Com commits acima do `last validated commit`, a `next action` cita o intervalo não validado e avisa que o handoff espera o humano voltar a branch ao commit validado.

## Autodrive

Uma execução `autodrive: yes` só chega a `completed` pelo gate `final` humano, e depois dele o Pilot não decide mais. Com ajuste em curso:

- nenhum Pilot é recrutado, e os gates `contract`, `limit`, `decision` e `review-NN` vão ao humano, como no Fire normal;
- a etapa 6 segue os passos 3 e 4 da skill, sem o desvio para `review` e sem o gate `final`; `Fire revise` é o próximo passo, porque o envio exige revisão.

## Limites

- As rodadas do ajuste contam no limite de rodadas da execução. Limite já atingido: o gate `limit` vem antes de abrir a rodada.
- Um texto com vários problemas recebe uma só classificação; basta um problema observável para o conjunto seguir o caminho A.
- O texto do humano chega ao Developer só como sintoma ou orientação, nunca como contrato.
- Não há fase nem campo novo em `run.md`: a retomada segue a fase gravada.
