# Ticket visual: coleta das referências de design

Ticket visual é o que cita protótipo (link de design, imagem embutida ou anexo de imagem) ou tem critério de aparência (cor, forma, tamanho, posição, material). Vale tudo da skill; este arquivo diz só o que o Orquestrador faz a mais na etapa 1, passo 3, depois de gravar `ticket.md`.

1. Baixe cada anexo de imagem do Jira para `<run_dir>/design/`: os ids vêm de `getJiraIssue` com `fields: ["attachment"]`; chame `executeRead` com `name: "downloadJiraIssueAttachment"`, `cloudId` no nível de cima e `inputs: {attachmentId, outputPath}`, e rode o `downloadCommand` devolvido.
2. Exporte cada node de design citado pelo conector de design do host (MCP do Figma): a imagem do node em `design/<node>.png` e, em `design/<node>.md`, as propriedades que o ticket não traz (raio, cor, altura, margem) e, por elemento do frame, o layout: dimensionamento horizontal e vertical (`FIXED`, `FILL` ou `HUG`), padding, espaçamento entre itens, direção do auto layout e constraints, com variáveis e estilos de cor e tipografia pelo nome. O Planejador tira daí a classe de cada linha da tabela `Aparência` (`pedidos/planejador.md`); frame sem auto layout fica com as constraints e a observação `sem auto layout`.
3. Em `## Anexos` de `ticket.md`, dê a cada referência o caminho relativo ou o motivo exato da falha:

   ```markdown
   ## Anexos
   - tela.png: design/tela.png
   - Figma node 8085-28222 (indisponível: conector de design sem conexão)
   ```

Referência indisponível não pausa a execução: o Planejador a registra como `lacuna aberta` (`pedidos/planejador.md`). Com o Figma indisponível, a classe das linhas passa a depender do humano: o Planejador a propõe e o gate de contrato a confirma. Os caminhos de `design/` valem para o Planejador e o Crítico (ao lado de `ticket.md`), para o QA (no `run_dir`), para o Programador (o `inputs.py` copia a pasta para `<insumos>/design/`) e para o Revisor (`modos/revisao.md`).

## Gate de contrato e QA

- Na conferência do contrato (etapa 2, passo 4), rode `python3 <skill>/scripts/appearance.py contrato <run_dir>/contract-rN.md --plataforma <plataforma do perfil>`: saída diferente de 0 é falha de conteúdo, com o retry do Planejador citando cada linha do script. Ele confere a coluna `classe` em toda linha, a relação da lista fechada em `relativo`, o valor legível e a linha `- variantes:` com cada dimensão reproduzível pela plataforma ou com lacuna.
- No gate `contrato`, mostre também as linhas `pela captura:` do script, a nota `classe proposta sem o Figma` e as lacunas de variante não reproduzível. Mudança de classe, relação ou variante depois do gate é revisão de contrato e volta ao gate.
- Na etapa 5, passo 2, o `rounds.py qa` imprime as linhas `aparência:` do aceite visual e as grava em `round-NN-qa-aparencia.txt`, o registro que mede a divergência com o QA. Registre também `- <ISO> aparência rNN: <linha validador>` e, havendo, a linha de divergência em `## Notas`. Elas são informativas e não mudam o resultado nem o veredito, até a exigência ser decidida.
