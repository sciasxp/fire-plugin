# Modo retro: retrospectiva ao fim da execução

Mostra ao humano o que os workers tropeçaram e contornaram sem avisar (obstáculos declarados e erros de ferramenta nos transcripts) e oferece corrigir as instruções do Fire que causaram o tropeço. O Orchestrator faz a retro sozinho: não recruta worker, não lê nem grava a worktree ou o repositório do produto e nunca altera `run.md` nem a fase. Tudo o que a retro produz fica em `<run_dir>/retro.md` e `<run_dir>/retro-proposal.md`.

## Quando

- No mesmo turno em que grava `phase: completed` ou `phase: closed`, em qualquer modo (normal, auto drive, correção, qualificação), depois do resumo da execução. Execução sem nenhum worker em `agents` não tem retro.
- Pedido explícito "Fire retro <RUN_ID>": só com a execução em `completed` ou `closed`; em outra fase, responda que a retro vale para execução terminal e pare, sem gravar nada.
- Resposta do humano ao gate `retro` ou `retro-apply` de uma execução terminal: siga daqui, pelo passo do gate respondido. Não passa por "Retomada e respostas" da skill.
- No auto drive, os gates `retro` e `retro-apply` são do humano, como o `final`: o Pilot não os responde.

## Passos

1. Sem `<run_dir>/retro.md`, rode `python3 <skill>/scripts/retro.py <run_dir>` e grave a saída em `<run_dir>/retro.md`. Saída 2: informe a linha do stderr e pare; a execução continua terminal. Com `retro.md` existente, reaproveite-o.
2. Com `- findings: 0`, acrescente ao resumo uma linha: `retro: nenhum obstáculo declarado nem erro de ferramenta`, mais `(transcripts não encontrados: erros não verificados)` quando `- transcripts: 0`. Fim.
3. Com achados, apresente no texto antes da pergunta o caminho de `retro.md`, as contagens do cabeçalho e as linhas de `## Declared obstacles` e `## Tool errors` (até 10 no total, as de maior contagem primeiro). Pergunte pelo gate `retro`: Propor correção; Ignorar. Recomende Propor correção quando um erro se repete em mais de um worker ou um obstáculo cita `source:` dentro de `<skill>/`; senão, Ignorar.
   - Ignorar: acrescente a `retro.md` a seção `## Fix` com `- <ISO> ignorada` e pare.
4. Propor correção. Para cada causa, leia o achado e, quando preciso, o trecho do transcript ao redor do erro (o caminho está em `## Transcripts`). Uma proposta por causa, não por achado; no máximo 5. O alvo é:
   - `skill`: a instrução que o worker seguiu, ou que faltou no Pedido, está num arquivo de `<skill>/` fora de `scripts/` e `tests/` (adapter, plataforma, modo ou `SKILL.md`);
   - `outside`: a causa está no repositório do produto (`AGENTS.md`, `Makefile`), no ambiente, no host ou no harness, ou exige mudar código de `scripts/` ou `tests/`. Só recomendação, sem edição.

   Achado sem causa clara não vira proposta: liste-o em `## No proposal` com o motivo. Grave `<run_dir>/retro-proposal.md`:

   ```markdown
   # Retro proposal <RUN_ID>

   ## P1
   - finding: <linha de retro.md>
   - target: skill
   - file: <caminho absoluto>
   - reason: <por que a mudança evita o achado na próxima execução>
   ### Current
   <trecho exato do arquivo, ou `-` para inserção, com a linha âncora em `reason`>
   ### New
   <texto que substitui o trecho>

   ## No proposal
   - <achado>: <motivo>
   ```

   Proposta `outside` leva `- file: -` e a recomendação em `### New`, sem `### Current`.
5. Apresente cada proposta (alvo, arquivo, atual → novo, em poucas linhas) e pergunte pelo gate `retro-apply`: Aplicar; Adjust (detalhe pela resposta livre); Descartar. Recomende Aplicar quando há proposta `skill`; só com `outside`, Descartar (as recomendações já foram mostradas). A resposta livre pode restringir o que se aplica ("aplique P1 e P3").
   - Ajustar: reescreva as propostas citadas e reapresente o gate. No máximo dois ajustes; no terceiro gate, as opções são só Aplicar e Descartar.
   - Descartar: acrescente `## Fix` com `- <ISO> descartada` em `retro.md` e pare.
6. Aplicar, só propostas `skill` escolhidas:
   - Skill instalada como plugin (`git -C <skill> rev-parse` falha): não edite, porque a próxima atualização apagaria a mudança. Acrescente a `retro.md` a seção `## Fix` com `- <ISO> proposta para o repositório do Fire: <P…>`, mostre o texto pronto para uma issue em `sciasxp/fire-plugin` e pare.
   - Rode `git -C <skill> status --porcelain -- <arquivo>`: arquivo com alteração pendente não é tocado, e a proposta fica pendente com o motivo `alteração pendente no arquivo`.
   - Troque o trecho de `### Current` pelo de `### New` por substituição exata. Trecho não encontrado, ou encontrado mais de uma vez: proposta pendente, sem edição aproximada.
   - Não faça commit nem push. Com algum arquivo alterado, rode da raiz do repositório da skill (`git -C <skill> rev-parse --show-toplevel`) `python3 -m unittest tests.test_process_contract`. Falhou: desfaça só as suas trocas com a substituição inversa, marque essas propostas como pendentes com o teste que falhou e informe.
   - Acrescente a `retro.md` a seção `## Fix` com `- <ISO> applied: <P…>; pendentes: <P… (motivo)> ou -; arquivos: <caminhos> ou -; testes: <comando> → <código>`. Informe o `git -C <skill> diff --stat` e diga que o commit fica com o humano.
