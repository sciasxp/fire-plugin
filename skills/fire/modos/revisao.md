# Modo revisão: `Fire revise <RUN_ID>`

Uma segunda leitura do código validado pelo QA, feita por um worker que não implementou nem testou a mudança. O Revisor aponta achados; o humano decide quais viram correção; a correção segue pela rodada normal do Fire. Vale tudo da skill (convenções, adapter, `run.md`, retomada), salvo o que este arquivo diz.

## Quando aceitar

- Exija o RUN_ID. Sem ele, apresente o gate `runid` com as execuções do ticket em `fase: concluida` e pare; nunca escolha a mais recente.
- A execução precisa estar em `fase: concluida`, com `protocolo: fire-multiharness/1`, `teardown: pendente` em `ambiente.md` e `último commit validado` igual ao `HEAD` limpo da worktree. Qualquer divergência recusa sem alterar a execução.
- `modo: qualificacao` recusa: qualificação não tem entrega a revisar.
- A revisão acontece antes do handoff da etapa 6 da skill. Ela não reabre entrega enviada ou publicada; reprovação depois disso usa `modos/correcao.md`.
- Resolva o projeto da execução como na retomada, por `python3 <skill>/scripts/project.py execucao <run_dir>`; com saída diferente de 0, recuse informando o `motivo:`, sem gravar nada.
- Use o mesmo `host` e a mesma identidade `ambiente` da execução, como na retomada. Com `contexto_isolado: não`, recuse: o Revisor precisa de contexto próprio.

## Etapas

1. Numere a revisão: `NN` é o próximo número livre de `review-NN.md` em `<run_dir>`, começando em `01`. Decida se ela é de correção ou completa (seção "Revisão de correção") e grave `fase: revisao` e `próxima ação: aguardar Revisor review-NN (correção review-MM)` ou `aguardar Revisor review-NN (completa)`. Esse registro é a decisão: a etapa 4, o novo pedido e a retomada o leem, não recalculam; registro sem o parêntese (execução antiga) vale como completa.
2. Rode o gate canônico com `python3 <skill>/scripts/step.py gate <run_dir>`, em segundo plano se ele passar do limite de tempo do host. É a única vez que o Fire o roda: `gate_canônico` do perfil, com os placeholders trocados (com a nota `gate_canônico efetivo:` de `## Notas`, o comando dela), na worktree e no `último commit validado`. Ele grava `<run_dir>/evidence/rNN-gate-orquestrador.txt` (com o `NN` da rodada vigente), que começa por `commit: <SHA>` e `$ <comando rodado>`, a nota `- <ISO> gate rNN: <código>` em `## Notas` e os artefatos da plataforma em `evidence/rNN-gate-*` (linha `artefatos:`; `falhou` não pausa). Já registrado para o mesmo `HEAD`, não roda de novo. `gate rNN: 0`: siga. Outro código: "Correção rápida", abaixo, antes de recrutar o Revisor. Saída 2: `aguardando-decisao` com o `motivo:`. Com o gate em 0, recrute `fire-<RUN_ID>-revisor-NN` pelo adapter, com `diretório:` na worktree, e registre `Revisor-NN=<nome>` em `agentes`.
3. Monte o pedido com `python3 <skill>/scripts/request.py montar <run_dir> Revisor` numa chamada Bash que já faria outro passo antes do envio, e envie o caminho de `envie:`, sem ler nem reescrever o arquivo; o novo pedido da etapa 4 é `--variante retry --nota -`. O `NN` e o escopo vêm do registro da etapa 1. Os campos são `papel: Revisor`, `fase: revisao`, `rodada:` vigente, `contrato:` vigente, `diretório:` a worktree, `commit:` o `último commit validado` e `saída: <run_dir>/review-NN.md`. O texto livre leva, além do texto de `pedidos/comum.md` e de `pedidos/hosts/<host>.md` no fim:
   - os caminhos absolutos do contrato vigente, de `ticket.md` e, quando existe, de `<run_dir>/design/` (o protótipo e as imagens do ticket), e o intervalo `<SHA de base>..<último commit validado>` (na revisão de correção, o intervalo e os achados da seção "Revisão de correção");
   - as cinco lentes: aderência ao contrato; regressão e risco; regras do projeto em `AGENTS.md` da worktree e nos arquivos que ele indica (com as perguntas: comportamento mudou sem axioma criado ou alterado; axioma alterado sem critério que o justifique; decisão de `## Design` sem destino em `## Conhecimento`); qualidade dos testes (com a pergunta: o teste novo roda no `gate_canônico`, ou o plano ou a lista que o gate lê não o inclui?); proporção;
   - para a lente proporção, literalmente: "Aponte código que a mudança não precisava: o que nada usa (delete), o que Swift/Foundation já faz (stdlib), o que a plataforma já faz (native), o que o projeto já tem (reuse), o que serve a uma necessidade que ninguém pediu (yagni), o mesmo comportamento em menos linhas (shrink). Comece o Achado pela etiqueta (ex.: `reuse: ...`) e termine a Sugestão com o saldo (`saldo: -K linhas`). Afirme o achado e a substituição, sem perguntas. Nunca sugira remover validação de entrada, tratamento de erro que evita perda de dados, segurança, acessibilidade nem teste. No máximo 3 achados de proporção, os de maior corte primeiro, com severidade `menor`, salvo regra do projeto violada.";
   - literalmente: "Em cada achado, a Sugestão descreve o estado final do trecho (como ele deve ficar, inclusive o que sai), não só o acréscimo: com a Sugestão aplicada, o Achado deixa de valer.";
   - literalmente: "Todo achado cita em `Local` o `caminho:linha` (ou `caminho:linha-linha`) que você leu no commit revisado; o que você não consegue localizar assim não entra na tabela e vai em `## Observações` como `- inferido: <o que e por quê>`.";
   - literalmente: "O QA julga cada expectativa pelo comportamento. Um achado sobre teste cita o requisito de Intent ou Context que o teste não cobre, nunca o texto de uma expectativa como exigência sobre o método do teste.";
   - literalmente: "Você só lê: não edita, não faz commit e não executa build nem testes. O gate canônico já passou neste commit. Use `git -C <diretório>` para ler o diff e o código.";
   - o caminho do log e dos artefatos do gate e, quando houve correção rápida na rodada, o intervalo dela, com o aviso de que o QA não a validou (o `request.py` tira os dois de `run.md`; sem `gate rNN: 0`, ele sai com 1);
   - quando o intervalo altera ou apaga arquivo de `testes_caminhos` que já existia no início dele, a lista desses arquivos, com o aviso de que teste enfraquecido sem mudança de comportamento pedida no contrato é `bloqueante` (o `request.py` a tira do `git diff`; se ele falha, sai com 1);
   - com `autorizacao_execucao: contrato` no perfil da execução, literalmente: "Nesta execução o humano autorizou build, testes e commits locais na worktree, apesar da proibição do `AGENTS.md`; não aponte isso como violação. Você continua só lendo.";
   - o modelo de `review-NN.md` abaixo, com a regra de campo da skill.
   Não envie os relatórios do Programador nem do QA: o Revisor forma opinião própria a partir do contrato e do código.
4. Aceite o relatório só se: existe; `execução` e `commit` batem com `run.md`; `revisão` é `NN`; `escopo` presente e `correção review-MM`, com `MM` do registro de `próxima ação`, se a revisão é de correção, e ausente se é completa; o `veredito` é `APROVA` ou `PEDE-MUDANÇAS`; cada achado tem `Id`, severidade `bloqueante` ou `menor` e local; `python3 <skill>/scripts/rounds.py revisao <run_dir>` (no retry, `--relatorio review-NN-retry.md`) sai 0, ou seja, todo `Local` cita `caminho:linha` existente no `commit`; o `HEAD` não mudou e a worktree continua limpa. Relatório inválido ou ausente depois de `FIRE-DONE` recebe um único novo pedido ao mesmo worker, com saída `review-NN-retry.md` e o campo errado apontado. Continuou inválido, ou veio `FIRE-BLOCKED`: `aguardando-decisao` com o motivo.
5. Dispense o Revisor e registre `Revisor-NN=dispensado=<nome>` assim que o adapter confirmar.
6. Gate único: grave `fase: aguardando-decisao` e `próxima ação: decidir achados de review-NN`. Apresente no texto o veredito e a tabela de achados, os bloqueantes primeiro, e depois o gate `review-NN` pela operação `perguntar`. Com multi-seleção no host e até 3 achados, as opções são os achados: a seleção responde "corrigir <ids>", a seleção vazia respondida vale "aprovar sem correções" e "encerrar" vai pela resposta livre. Sem multi-seleção ou com 4+ achados, as opções são "Corrigir todos os bloqueantes", "Corrigir uma seleção" (detalhe pela resposta livre, ex.: "F1 F3"), "Aprovar sem correções" e "Encerrar". Recomendada: corrigir os bloqueantes quando há; sem bloqueantes, "Aprovar sem correções". Termine o turno.

## Correção rápida

O que o gate aponta depois do `PASS` (lint, documentação, teste existente fora do `teste_alvo`) é consertado aqui, sem as etapas do Fire: não abre rodada nem conta no limite, não tem `rounds.py antes` nem `build`, não se prende a `## Arquivos`, não volta ao QA, não revisa o contrato e não pergunta ao humano nem ao Piloto.

1. Continue em `fase: revisao`, com a `próxima ação` da etapa 1. Monte o pedido com `python3 <skill>/scripts/request.py montar <run_dir> Programador --variante gate` e recrute um Programador novo, registrado em `agentes` como `Programador-rNN-gate-K=<nome>`. O script copia o log do gate para `<insumos>`, numera a tentativa `K` e sai com 1 depois da segunda.
2. Com `FIRE-DONE`, dispense o worker e rode `python3 <skill>/scripts/step.py gate <run_dir> --correcao`. Com `gate rNN: 0`, ele grava a nota `- <ISO> correção rápida rNN: <SHA anterior>..<HEAD>` e troca o `último commit validado`: siga a etapa 2 no recrutamento do Revisor, que lê o diff já com o conserto. Outro código: volte ao passo 1, com a segunda tentativa. Saída 2 por falta de commit ou worktree suja conta como tentativa: volte ao passo 1, com o `motivo:` na `--nota -`. Outra saída 2 (`HEAD` que não descende do validado, worktree alterada pelo gate, fase errada): passo 3, com o `motivo:`.
3. `FIRE-BLOCKED` (o conserto mudaria o comportamento do contrato, a falha já existe na base ou é do ambiente) ou segunda tentativa sem gate em 0: grave `fase: aguardando-decisao` e `próxima ação: decidir a correção rápida rNN`, e apresente o gate `decisao` da skill, sem Registrar errata (ela concluiria com o gate vermelho), com o comando, o código, o trecho do log e a `causa` de cada tentativa.

Respostas a esse gate: Orientar com falha de ambiente já resolvida roda `step.py gate <run_dir> --repetir` (com `--correcao`, se o `HEAD` já tem commit de correção); outra orientação abre a rodada N+1 pela etapa 4 da skill, e Rever o contrato abre `contract-r(N+1)`: nos dois, a revisão seguinte é completa. Encerrar grava `fase: concluida`, sem handoff; com commits acima do `último commit validado`, a `próxima ação` cita o intervalo não validado e avisa que uma nova revisão espera a branch voltar ao commit validado.

Na retomada de `fase: revisao` sem `gate rNN: 0` no `HEAD`: com `<insumos>/gate-rNN-correcao-K.md` gravado e `HEAD` diferente do `último commit validado`, siga o passo 2; sem correção pedida, rode a etapa 2.

## Respostas ao gate

Esta tabela vale para `aguardando-decisao` cuja `próxima ação` cita `review-NN`, inclusive na retomada. Retomar `fase: revisao` reaproveita `review-NN.md` válido (segundo o registro de `próxima ação`) e vai ao gate; sem relatório válido, siga a etapa 4.

| Resposta | Ação |
|---|---|
| "Aprovar sem correções", seleção vazia ou "aprovo" | registre `aprovação review-NN`; grave `fase: concluida`, `próxima ação: nenhuma`; repita o passo 4 da etapa 6 da skill, em que o `rounds.py envio` libera o handoff |
| seleção de achados, ou "corrigir F1 F3" | registre `ajuste review-NN` com a seleção; abra a rodada seguinte pela etapa 4 da skill |
| "Encerrar", ou "encerrar" em texto | registre `recusa review-NN`; grave `fase: concluida` sem alterar o commit validado, sem handoff |

Na rodada de correção:

- Os achados escolhidos entram no pedido do Programador como sintomas, pela `--nota` do `request.py montar`: local, achado e sugestão, sem o restante do relatório. Antes de enviar, troque toda citação de ID de Expectations (`E<n>`) no texto do achado pela descrição do comportamento ou pelo requisito de Intent ou Context: o Programador não recebe Expectations. Diga ao Programador, literalmente: "Corrija o que o Achado descreve; a Sugestão é um caminho, não o limite. Se aplicá-la como está deixaria o Achado de pé (texto ainda contraditório, caso ainda descoberto), corrija o trecho inteiro e diga isso em `## Mudanças`."
- A rodada conta no limite de rodadas da skill. Se o limite já foi atingido, apresente o gate de limite antes.
- Achado que muda comportamento ou escopo abre `contract-r(N+1)`, pela regra da skill, antes de qualquer rodada.
- O QA valida no novo `HEAD` pela etapa 5 da skill: pela seção "QA proporcional" abaixo quando a rodada é elegível, o contrato inteiro nos demais casos. Com `PASS`, a etapa 6 da skill grava o novo `último commit validado` e volta a `concluida`.
- O `HEAD` mudou: o envio espera nova revisão, com o gate no `HEAD` novo. A revisão seguinte só roda com novo `Fire revise <RUN_ID>`; ela é de correção ou completa, pela regra da seção "Revisão de correção".

## QA proporcional

Só na rodada aberta por `ajuste review-MM` (com ou sem `(piloto)`). Vale quando há `PASS` formal em rodada anterior no mesmo contrato, sem `contract-r(N+1)` desde ele, nenhum achado selecionado é `bloqueante` e nenhuma rodada depois do `PASS` teve `FAIL`; fora disso, QA completo. Grave antes do pedido ao QA a nota `- <ISO> qa proporcional rNN: <commit do PASS>..<HEAD> (review-MM)` em `## Notas`. A `--nota` do pedido ao QA leva o intervalo, o caminho do relatório do `PASS` herdado e, literalmente: "Revalide com evidência desta rodada toda expectativa cuja evidência anterior exercita arquivo, teste ou símbolo tocado pelo diff; as demais levam `herdada rMM` e uma linha `- E<n>: <por que o diff não a alcança>` em `## Herança`. Na dúvida, revalide." Quando o diff toca `testes_caminhos`, exija também a contraprova de `evidence/rNN-discrimina.txt`, como no passo 6. Faça o passo 1 por inteiro; o `rounds.py qa` confere nota, elegibilidade, herança e ao menos uma expectativa com evidência da própria rodada. Defeito formal só de elegibilidade (linhas `qa proporcional:` de decisão, review ausente, seleção, `FAIL` ou contrato): refaça o pedido ao QA como QA completo, sem herança, no lugar do novo pedido do passo 3.

## Revisão de correção

`MM` é a última `review` aceita. A `review-NN` é de correção quando a última decisão de `## Decisões` para a `review-MM` é `ajuste review-MM`, existe ao menos uma rodada aberta depois dela, e não há `contract-r(N+1)` nem outra decisão que abra rodada (`ajuste final`, orientação no gate `decisao`) depois dela. Os achados selecionados vêm da resposta gravada na linha `ajuste review-MM`, expandida pelo `review-MM.md` (por exemplo "Corrigir todos os bloqueantes"). `FAIL` do QA dentro da correção não a torna completa: a correção que precisou de mais de uma rodada por `FAIL` continua de correção, porque o intervalo abaixo cobre todas as rodadas dela. Vale no Fire normal (novo `Fire revise <RUN_ID>` depois da correção) e no auto drive. Em qualquer outro caso a revisão é completa: primeira revisão, sem `ajuste review-MM` ou sem rodada depois dele, `contract-r(N+1)` aberto desde a `review-MM`, `ajuste final` ou orientação no gate `decisao`. No Fire normal, `Fire revise <RUN_ID> completa` pede a completa; sem a palavra, vale a regra acima.

Na revisão de correção:

- O intervalo do pedido é `<commit de review-MM.md>..<último commit validado>`; `commit:` do pedido segue o `último commit validado`.
- O texto livre leva os achados corrigidos (`Id`, local, achado e sugestão, só os selecionados em `ajuste review-MM`) e, literalmente: "Esta é uma revisão de correção: você julga só duas coisas, se cada achado listado foi resolvido e se o diff da correção introduziu problema novo. Pode ler o resto do código para contexto, mas não aponta achado em código fora do diff, salvo o que a correção quebrou. Não reabre achado da review-MM que não foi selecionado. Achado listado que não foi resolvido volta com o mesmo Id e o mesmo Local da review-MM. A lente de proporção vale só para o diff.";
- `review-NN.md` leva `- escopo: correção review-MM` (modelo abaixo).
- As demais frases literais do pedido valem como na revisão completa.

## Auto drive

Com `autodrive: sim` em `run.md` (`modos/autodrive.md`), a revisão é uma etapa do próprio run, não um pedido à parte. Com ajuste em curso (`modos/ajuste.md`), vale a revisão do Fire normal, e esta seção não se aplica. O resto do arquivo vale, salvo:

- **Pré-condição:** aceita `fase: entrega` (a etapa 6 da skill, passos 1 e 2, grava `fase: revisao` e segue para cá) e, na retomada, `fase: revisao`. Não exige `Fire revise` nem RUN_ID, e a execução não passa por `concluida`. `teardown: pendente`, `último commit validado` igual ao `HEAD` limpo da worktree, `contexto_isolado` e as demais conferências continuam valendo. O modo `qualificacao` e o `correcao` nunca têm `autodrive`.
- **Diário:** ao pedir a `review-NN`, grave `revisao | inicio-etapa` pelo `record.py`, com a chave `revisao-NN` e, no detalhe, completa ou correção review-MM e o intervalo. Vale para toda revisão, inclusive a que começa sozinha depois do `PASS` de uma correção.
- **Gate:** o `review-NN` da etapa 6 vai ao Piloto, não ao humano, com o catálogo fixo dele (`Corrigir uma seleção`, `Aprovar sem correções` e `Falha`, sem `Encerrar`, qualquer que seja o host). A política, a ação `pendente`, o rótulo `Falha` e a validação ficam só em `modos/autodrive.md` (Piloto, Política por gate e Tetos); aqui, aplique a resposta pela tabela de respostas acima, como a do humano, com a linha em `## Decisões` marcada `(piloto)`. Achado `pendente` fica fora da lista `corrigir` e segue ao gate `final`. Exceção: com o terceiro `review-NN` aceito desde o último `ajuste final` (ou desde o início do run) e com achados, ou com a segunda revisão só de `menor`, não apresente o gate ao Piloto: siga os Tetos de `modos/autodrive.md`.
- **Aprovar ou bater o teto:** `Aprovar sem correções` (inclusive quando o Piloto recusa todos os achados ou os deixa `pendente`) não grava `fase: concluida` nem repete o handoff: leva ao gate `final`. O mesmo vale para o terceiro `review-NN` aceito desde o último `ajuste final` (ou desde o início do run), com ou sem achados, e para a segunda revisão só de `menor`, como descrito no gate.
- **Correção rápida:** roda sozinha, sem Piloto. Bloqueada ou esgotada, vai ao Piloto pelo gate `decisao`. Antes de abri-lo, grave `revisao | relatorio` no diário com a chave `gate-rNN-K`, `gate <código>` em `detalhe` e `evidence/rNN-gate-orquestrador.txt` em `ref`: sem essa linha, a retomada tomaria o gate por já respondido. `K` é o número de linhas `gate` já no `piloto.md` mais 1, para cada abertura ter a sua chave. Encerrar não é opção do Piloto.
- **Falha do Revisor:** relatório que continua inválido depois do único novo pedido, ou `FIRE-BLOCKED`, não vai a `aguardando-decisao` (passo 4 acima): o run vai ao gate `final` como falha, com o motivo, como os demais casos mecânicos.
- **Corrigir:** a correção segue a rodada normal (etapa 4 da skill). Com `PASS`, a etapa 6 grava `fase: entrega` e a próxima revisão (`review-(NN+1)`) começa sozinha, sem novo `Fire revise`, de correção ou completa pela regra da seção "Revisão de correção", só até o teto de 3: depois do terceiro `review-NN` aceito desde o último `ajuste final` não há outra revisão sem novo `ajuste final`.

## Modelo

`review-NN.md` (uma linha por achado; sem achados, a tabela fica só com o cabeçalho; `escopo` só na revisão de correção, com `MM` a revisão cujos achados foram corrigidos, e a revisão completa não leva o campo):

```markdown
# Revisão NN
- execução: <RUN_ID>
- revisão: NN
- commit: <sha completo revisado>
- escopo: correção review-MM
- veredito: APROVA

| Id | Severidade | Local | Achado | Sugestão |
|---|---|---|---|---|
| F1 | bloqueante | Caminho/Arquivo.swift:42 | <o que está errado e por quê> | <correção sugerida> |

## Observações
- <opcional: o que foi lido e o que ficou fora>
- inferido: <só quando houver; o que não tem `caminho:linha` verificável, e por quê>
```

## Limites

- A revisão de correção não vê o que o diff da correção não toca: defeito que nasce da interação da correção com código fora do diff só aparece se a correção o quebrou de forma visível; o QA integral e o gate são a rede.
- O Revisor e o Programador podem ser o mesmo modelo. O humano no gate é o contrapeso; o Fire não promete revisão adversarial.
- O Revisor só lê por convenção. A conferência do `HEAD` e da worktree limpa pega o erro honesto, não um worker que tente esconder alteração.
- A revisão não publica, não comenta na issue nem no ticket e não substitui a revisão humana do MR.
