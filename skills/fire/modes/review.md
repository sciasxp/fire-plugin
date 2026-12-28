# Modo review: `Fire revise <RUN_ID>`

Uma segunda leitura do código validado pelo QA, feita por um worker que não implementou nem testou a mudança. O Reviewer aponta achados; o humano decide quais viram correção; a correção segue pela rodada normal do Fire. Vale tudo da skill (convenções, adapter, `run.md`, retomada), salvo o que este arquivo diz.

## Quando aceitar

- Exija o RUN_ID. Sem ele, apresente o gate `runid` com as execuções do ticket em `phase: completed` e pare; nunca escolha a mais recente.
- A execução precisa estar em `phase: completed`, com `protocol: fire/2`, `teardown: pending` em `environment.md` e `last validated commit` igual ao `HEAD` limpo da worktree. Qualquer divergência recusa sem alterar a execução.
- `mode: qualification` recusa: qualificação não tem entrega a revisar.
- A revisão acontece antes do handoff da etapa 6 da skill. Ela não reabre entrega enviada ou publicada; reprovação depois disso usa `modes/correction.md`.
- Resolva o projeto da execução como na retomada, por `python3 <skill>/scripts/project.py run <run_dir>`; com saída diferente de 0, recuse informando o `reason:`, sem gravar nada.
- Use o mesmo `host` e a mesma identidade `environment` da execução, como na retomada. Com `isolated_context: no`, recuse: o Reviewer precisa de contexto próprio.

## Etapas

1. Numere a revisão: `NN` é o próximo número livre de `review-NN.md` em `<run_dir>`, começando em `01`. Decida se ela é de correção ou completa (seção "Revisão de correção") e grave `phase: review` e `next action: await Reviewer review-NN (fix review-MM)` ou `await Reviewer review-NN (full)`. Esse registro é a decisão: a etapa 4, o novo pedido e a retomada o leem, não recalculam; registro sem o parêntese (execução antiga) vale como completa.
2. Rode o gate canônico com `python3 <skill>/scripts/step.py gate <run_dir>`, em segundo plano se ele passar do limite de tempo do host. É a única vez que o Fire o roda: `gate` do perfil, com os placeholders trocados (com a nota `effective gate:` de `## Notes`, o comando dela), na worktree e no `last validated commit`. Ele grava `<run_dir>/evidence/rNN-gate-orchestrator.txt` (com o `NN` da rodada vigente), que começa por `commit: <SHA>` e `$ <comando rodado>`, a nota `- <ISO> gate rNN: <código>` em `## Notes` e os artefatos da plataforma em `evidence/rNN-gate-*` (linha `artifacts:`; `falhou` não pausa). Já registrado para o mesmo `HEAD`, não roda de novo. `gate rNN: 0`: siga. Outro código: "Correção rápida", abaixo, antes de recrutar o Reviewer. Saída 2: `awaiting-decision` com o `reason:`. Com o gate em 0, recrute `fire-<RUN_ID>-reviewer-NN` pelo adapter, com `directory:` na worktree, e registre `Reviewer-NN=<nome>` em `agents`.
3. Monte o pedido com `python3 <skill>/scripts/request.py assemble <run_dir> Reviewer` numa chamada Bash que já faria outro passo antes do envio, e envie o caminho de `send:`, sem ler nem reescrever o arquivo; o novo pedido da etapa 4 é `--variant retry --note -`. O `NN` e o escopo vêm do registro da etapa 1. Os campos são `role: Reviewer`, `phase: review`, `round:` vigente, `contract:` vigente, `directory:` a worktree, `commit:` o `last validated commit` e `output: <run_dir>/review-NN.md`. O texto livre leva, além do texto de `requests/common.md` e de `requests/hosts/<host>.md` no fim:
   - os caminhos absolutos do contrato vigente, de `ticket.md` e, quando existe, de `<run_dir>/design/` (o protótipo e as imagens do ticket), e o intervalo `<SHA de base>..<last validated commit>` (na revisão de correção, o intervalo e os achados da seção "Revisão de correção");
   - as cinco lentes: aderência ao contrato; regressão e risco; regras do projeto em `AGENTS.md` da worktree e nos arquivos que ele indica (com as perguntas: comportamento mudou sem axioma criado ou alterado; axioma alterado sem critério que o justifique; decisão de `## Design` sem destino em `## Knowledge`); qualidade dos testes (com a pergunta: o teste novo roda no `gate`, ou o plano ou a lista que o gate lê não o inclui?); proporção;
   - para a lente proporção, literalmente: "Aponte código que a mudança não precisava: o que nada usa (delete), o que Swift/Foundation já faz (stdlib), o que a plataforma já faz (native), o que o projeto já tem (reuse), o que serve a uma necessidade que ninguém pediu (yagni), o mesmo comportamento em menos linhas (shrink). Comece o Achado pela etiqueta (ex.: `reuse: ...`) e termine a Sugestão com o saldo (`saldo: -K linhas`). Afirme o achado e a substituição, sem perguntas. Nunca sugira remover validação de entrada, tratamento de erro que evita perda de dados, segurança, acessibilidade nem teste. No máximo 3 achados de proporção, os de maior corte primeiro, com severidade `minor`, salvo regra do projeto violada.";
   - literalmente: "Em cada achado, a Sugestão descreve o estado final do trecho (como ele deve ficar, inclusive o que sai), não só o acréscimo: com a Sugestão aplicada, o Achado deixa de valer.";
   - literalmente: "Todo achado cita em `Local` o `caminho:linha` (ou `caminho:linha-linha`) que você leu no commit revisado; o que você não consegue localizar assim não entra na tabela e vai em `## Observations` como `- inferred: <o que e por quê>`.";
   - literalmente: "O QA julga cada expectativa pelo comportamento. Um achado sobre teste cita o requisito de Intent ou Context que o teste não cobre, nunca o texto de uma expectativa como exigência sobre o método do teste.";
   - literalmente: "Você só lê: não edita, não faz commit e não executa build nem testes. O gate canônico já passou neste commit. Use `git -C <diretório>` para ler o diff e o código.";
   - o caminho do log e dos artefatos do gate e, quando houve correção rápida na rodada, o intervalo dela, com o aviso de que o QA não a validou (o `request.py` tira os dois de `run.md`; sem `gate rNN: 0`, ele sai com 1);
   - quando o intervalo altera ou apaga arquivo de `test_paths` que já existia no início dele, a lista desses arquivos, com o aviso de que teste enfraquecido sem mudança de comportamento pedida no contrato é `blocking` (o `request.py` a tira do `git diff`; se ele falha, sai com 1);
   - com `execution_authorization: contract` no perfil da execução, literalmente: "Nesta execução o humano autorizou build, testes e commits locais na worktree, apesar da proibição do `AGENTS.md`; não aponte isso como violação. Você continua só lendo.";
   - o modelo de `review-NN.md` abaixo, com a regra de campo da skill.
   Não envie os relatórios do Developer nem do QA: o Reviewer forma opinião própria a partir do contrato e do código.
4. Aceite o relatório só se: existe; `run` e `commit` batem com `run.md`; `revisão` é `NN`; `scope` presente e `fix review-MM`, com `MM` do registro de `next action`, se a revisão é de correção, e ausente se é completa; o `verdict` é `APPROVE` ou `REQUEST-CHANGES`; cada achado tem `Id`, severidade `blocking` ou `minor` e local; `python3 <skill>/scripts/rounds.py review <run_dir>` (no retry, `--report review-NN-retry.md`) sai 0, ou seja, todo `Local` cita `caminho:linha` existente no `commit`; o `HEAD` não mudou e a worktree continua limpa. Relatório inválido ou ausente depois de `FIRE-DONE` recebe um único novo pedido ao mesmo worker, com saída `review-NN-retry.md` e o campo errado apontado. Continuou inválido, ou veio `FIRE-BLOCKED`: `awaiting-decision` com o motivo.
5. Dispense o Reviewer e registre `Reviewer-NN=dismissed=<nome>` assim que o adapter confirmar.
6. Gate único: grave `phase: awaiting-decision` e `next action: decidir achados de review-NN`. Apresente no texto o veredito e a tabela de achados, os blocking primeiro, e depois o gate `review-NN` pela operação `ask`. Com multi-seleção no host e até 3 achados, as opções são os achados: a seleção responde "corrigir <ids>", a seleção vazia respondida vale "aprovar sem correções" e "encerrar" vai pela resposta livre. Sem multi-seleção ou com 4+ achados, as opções são "Fix todos os blocking", "Fix a selection" (detalhe pela resposta livre, ex.: "F1 F3"), "Approve without fixes" e "Close". Recomendada: corrigir os blocking quando há; sem blocking, "Approve without fixes". Termine o turno.

## Fix rápida

O que o gate aponta depois do `PASS` (lint, documentação, teste existente fora do `test`) é consertado aqui, sem as etapas do Fire: não abre rodada nem conta no limite, não tem `rounds.py before` nem `build`, não se prende a `## Files`, não volta ao QA, não revisa o contrato e não pergunta ao humano nem ao Pilot.

1. Continue em `phase: review`, com a `next action` da etapa 1. Monte o pedido com `python3 <skill>/scripts/request.py assemble <run_dir> Developer --variant gate` e recrute um Developer novo, registrado em `agents` como `Developer-rNN-gate-K=<nome>`. O script copia o log do gate para `<insumos>`, numera a tentativa `K` e sai com 1 depois da segunda.
2. Com `FIRE-DONE`, dispense o worker e rode `python3 <skill>/scripts/step.py gate <run_dir> --fix`. Com `gate rNN: 0`, ele grava a nota `- <ISO> quick fix rNN: <SHA anterior>..<HEAD>` e troca o `last validated commit`: siga a etapa 2 no recrutamento do Reviewer, que lê o diff já com o conserto. Outro código: volte ao passo 1, com a segunda tentativa. Saída 2 por falta de commit ou worktree suja conta como tentativa: volte ao passo 1, com o `reason:` na `--note -`. Outra saída 2 (`HEAD` que não descende do validado, worktree alterada pelo gate, fase errada): passo 3, com o `reason:`.
3. `FIRE-BLOCKED` (o conserto mudaria o comportamento do contrato, a falha já existe na base ou é do ambiente) ou segunda tentativa sem gate em 0: grave `phase: awaiting-decision` e `next action: decidir a quick fix rNN`, e apresente o gate `decision` da skill, sem Record erratum (ela concluiria com o gate vermelho), com o comando, o código, o trecho do log e a `causa` de cada tentativa.

Respostas a esse gate: Guide com falha de ambiente já resolvida roda `step.py gate <run_dir> --rerun` (com `--fix`, se o `HEAD` já tem commit de correção); outra orientação abre a rodada N+1 pela etapa 4 da skill, e Revise the contract abre `contract-r(N+1)`: nos dois, a revisão seguinte é completa. Encerrar grava `phase: completed`, sem handoff; com commits acima do `last validated commit`, a `next action` cita o intervalo não validado e avisa que uma nova revisão espera a branch voltar ao commit validado.

Na retomada de `phase: review` sem `gate rNN: 0` no `HEAD`: com `<insumos>/gate-rNN-fix-K.md` gravado e `HEAD` diferente do `last validated commit`, siga o passo 2; sem correção pedida, rode a etapa 2.

## Respostas ao gate

Esta tabela vale para `awaiting-decision` cuja `next action` cita `review-NN`, inclusive na retomada. Retomar `phase: review` reaproveita `review-NN.md` válido (segundo o registro de `next action`) e vai ao gate; sem relatório válido, siga a etapa 4.

| Resposta | Ação |
|---|---|
| "Approve without fixes", seleção vazia ou "aprovo" | registre `approval review-NN`; grave `phase: completed`, `next action: none`; repita o passo 4 da etapa 6 da skill, em que o `rounds.py submit` libera o handoff |
| seleção de achados, ou "fix F1 F3" | registre `adjustment review-NN` com a seleção; abra a rodada seguinte pela etapa 4 da skill |
| "Close", ou "encerrar" em texto | registre `rejection review-NN`; grave `phase: completed` sem alterar o commit validado, sem handoff |

Na rodada de correção:

- Os achados escolhidos entram no pedido do Developer como sintomas, pela `--note` do `request.py assemble`: local, achado e sugestão, sem o restante do relatório. Antes de enviar, troque toda citação de ID de Expectations (`E<n>`) no texto do achado pela descrição do comportamento ou pelo requisito de Intent ou Context: o Developer não recebe Expectations. Diga ao Developer, literalmente: "Corrija o que o Achado descreve; a Sugestão é um caminho, não o limite. Se aplicá-la como está deixaria o Achado de pé (texto ainda contraditório, caso ainda descoberto), corrija o trecho inteiro e diga isso em `## Changes`."
- A rodada conta no limite de rodadas da skill. Se o limite já foi atingido, apresente o gate de limite antes.
- Achado que muda comportamento ou escopo abre `contract-r(N+1)`, pela regra da skill, antes de qualquer rodada.
- O QA valida no novo `HEAD` pela etapa 5 da skill: pela seção "QA proporcional" abaixo quando a rodada é elegível, o contrato inteiro nos demais casos. Com `PASS`, a etapa 6 da skill grava o novo `last validated commit` e volta a `completed`.
- O `HEAD` mudou: o envio espera nova revisão, com o gate no `HEAD` novo. A revisão seguinte só roda com novo `Fire revise <RUN_ID>`; ela é de correção ou completa, pela regra da seção "Revisão de correção".

## QA proporcional

Só na rodada aberta por `adjustment review-MM` (com ou sem `(pilot)`). Vale quando há formal `PASS` em rodada anterior no mesmo contrato, sem `contract-r(N+1)` desde ele, nenhum achado selecionado é `blocking` e nenhuma rodada depois do `PASS` teve `FAIL`; fora disso, QA completo. Grave antes do pedido ao QA a nota `- <ISO> proportional qa rNN: <commit do PASS>..<HEAD> (review-MM)` em `## Notes`. A `--note` do pedido ao QA leva o intervalo, o caminho do relatório do `PASS` herdado e, literalmente: "Revalide com evidência desta rodada toda expectativa cuja evidência anterior exercita arquivo, teste ou símbolo tocado pelo diff; as demais levam `inherited rMM` e uma linha `- E<n>: <por que o diff não a alcança>` em `## Inheritance`. Na dúvida, revalide." Quando o diff toca `test_paths`, exija também a contraprova de `evidence/rNN-discriminates.txt`, como no passo 6. Faça o passo 1 por inteiro; o `rounds.py qa` confere nota, elegibilidade, herança e ao menos uma expectativa com evidência da própria rodada. Defeito formal só de elegibilidade (linhas `proportional qa:` de decisão, review ausente, seleção, `FAIL` ou contrato): refaça o pedido ao QA como QA completo, sem herança, no lugar do novo pedido do passo 3.

## Review de correção

`MM` é a última `review` aceita. A `review-NN` é de correção quando a última decisão de `## Decisions` para a `review-MM` é `adjustment review-MM`, existe ao menos uma rodada aberta depois dela, e não há `contract-r(N+1)` nem outra decisão que abra rodada (`adjustment final`, orientação no gate `decision`) depois dela. Os achados selecionados vêm da resposta gravada na linha `adjustment review-MM`, expandida pelo `review-MM.md` (por exemplo "Fix todos os blocking"). `FAIL` do QA dentro da correção não a torna completa: a correção que precisou de mais de uma rodada por `FAIL` continua de correção, porque o intervalo abaixo cobre todas as rodadas dela. Vale no Fire normal (novo `Fire revise <RUN_ID>` depois da correção) e no auto drive. Em qualquer outro caso a revisão é completa: primeira revisão, sem `adjustment review-MM` ou sem rodada depois dele, `contract-r(N+1)` aberto desde a `review-MM`, `adjustment final` ou orientação no gate `decision`. No Fire normal, `Fire revise <RUN_ID> completa` pede a completa; sem a palavra, vale a regra acima.

Na revisão de correção:

- O intervalo do pedido é `<commit de review-MM.md>..<last validated commit>`; `commit:` do pedido segue o `last validated commit`.
- O texto livre leva os achados corrigidos (`Id`, local, achado e sugestão, só os selecionados em `adjustment review-MM`) e, literalmente: "Esta é uma revisão de correção: você julga só duas coisas, se cada achado listado foi resolvido e se o diff da correção introduziu problema novo. Pode ler o resto do código para contexto, mas não aponta achado em código fora do diff, salvo o que a correção quebrou. Não reabre achado da review-MM que não foi selecionado. Achado listado que não foi resolvido volta com o mesmo Id e o mesmo Local da review-MM. A lente de proporção vale só para o diff.";
- `review-NN.md` leva `- scope: fix review-MM` (modelo abaixo).
- As demais frases literais do pedido valem como na revisão completa.

## Auto drive

Com `autodrive: yes` em `run.md` (`modes/autodrive.md`), a revisão é uma etapa do próprio run, não um pedido à parte. Com ajuste em curso (`modes/adjust.md`), vale a revisão do Fire normal, e esta seção não se aplica. O resto do arquivo vale, salvo:

- **Pré-condição:** aceita `phase: delivery` (a etapa 6 da skill, passos 1 e 2, grava `phase: review` e segue para cá) e, na retomada, `phase: review`. Não exige `Fire revise` nem RUN_ID, e a execução não passa por `completed`. `teardown: pending`, `last validated commit` igual ao `HEAD` limpo da worktree, `isolated_context` e as demais conferências continuam valendo. O modo `qualification` e o `correction` nunca têm `autodrive`.
- **Diário:** ao pedir a `review-NN`, grave `revisao | stage-start` pelo `record.py`, com a chave `revisao-NN` e, no detalhe, completa ou fix review-MM e o intervalo. Vale para toda revisão, inclusive a que começa sozinha depois do `PASS` de uma correção.
- **Gate:** o `review-NN` da etapa 6 vai ao Pilot, não ao humano, com o catálogo fixo dele (`Fix a selection`, `Approve without fixes` e `Fail`, sem `Close`, qualquer que seja o host). A política, a ação `deferred`, o rótulo `Fail` e a validação ficam só em `modes/autodrive.md` (Pilot, Política por gate e Tetos); aqui, aplique a resposta pela tabela de respostas acima, como a do humano, com a linha em `## Decisions` marcada `(pilot)`. Achado `deferred` fica fora da lista `fix` e segue ao gate `final`. Exceção: com o terceiro `review-NN` aceito desde o último `adjustment final` (ou desde o início do run) e com achados, ou com a segunda revisão só de `minor`, não apresente o gate ao Pilot: siga os Tetos de `modes/autodrive.md`.
- **Approve ou bater o teto:** `Approve without fixes` (inclusive quando o Pilot recusa todos os achados ou os deixa `deferred`) não grava `phase: completed` nem repete o handoff: leva ao gate `final`. O mesmo vale para o terceiro `review-NN` aceito desde o último `adjustment final` (ou desde o início do run), com ou sem achados, e para a segunda revisão só de `minor`, como descrito no gate.
- **Correção rápida:** roda sozinha, sem Pilot. Bloqueada ou esgotada, vai ao Pilot pelo gate `decision`. Antes de abri-lo, grave `revisao | relatorio` no diário com a chave `gate-rNN-K`, `gate <código>` em `detalhe` e `evidence/rNN-gate-orchestrator.txt` em `ref`: sem essa linha, a retomada tomaria o gate por já respondido. `K` é o número de linhas `gate` já no `pilot.md` mais 1, para cada abertura ter a sua chave. Encerrar não é opção do Pilot.
- **Falha do Reviewer:** relatório que continua inválido depois do único novo pedido, ou `FIRE-BLOCKED`, não vai a `awaiting-decision` (passo 4 acima): o run vai ao gate `final` como falha, com o motivo, como os demais casos mecânicos.
- **Corrigir:** a correção segue a rodada normal (etapa 4 da skill). Com `PASS`, a etapa 6 grava `phase: delivery` e a próxima revisão (`review-(NN+1)`) começa sozinha, sem novo `Fire revise`, de correção ou completa pela regra da seção "Revisão de correção", só até o teto de 3: depois do terceiro `review-NN` aceito desde o último `adjustment final` não há outra revisão sem novo `adjustment final`.

## Modelo

`review-NN.md` (uma linha por achado; sem achados, a tabela fica só com o cabeçalho; `scope` só na revisão de correção, com `MM` a revisão cujos achados foram corrigidos, e a revisão completa não leva o campo):

```markdown
# Review NN
- run: <RUN_ID>
- review: NN
- commit: <sha completo revisado>
- scope: fix review-MM
- verdict: APPROVE

| Id | Severity | Location | Finding | Suggestion |
|---|---|---|---|---|
| F1 | blocking | Caminho/Arquivo.swift:42 | <o que está errado e por quê> | <correção sugerida> |

## Observations
- <opcional: o que foi lido e o que ficou fora>
- inferred: <só quando houver; o que não tem `caminho:linha` verificável, e por quê>
```

## Limites

- A revisão de correção não vê o que o diff da correção não toca: defeito que nasce da interação da correção com código fora do diff só aparece se a correção o quebrou de forma visível; o QA integral e o gate são a rede.
- O Reviewer e o Developer podem ser o mesmo modelo. O humano no gate é o contrapeso; o Fire não promete revisão adversarial.
- O Reviewer só lê por convenção. A conferência do `HEAD` e da worktree limpa pega o erro honesto, não um worker que tente esconder alteração.
- A revisão não publica, não comenta na issue nem no ticket e não substitui a revisão humana do MR.
