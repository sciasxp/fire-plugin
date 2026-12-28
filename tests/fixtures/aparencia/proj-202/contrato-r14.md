# Contract PROJ-202 r14: recorte da tabela Appearance, com a coluna vista pelo bloco de cada sheet; as linhas `minimum target` levam a E19 ("nenhum alvo de toque abaixo de 42 pt no vidro") à tabela
## Context
### Appearance

| view | mode | element | property | class | value | source |
| --- | --- | --- | --- | --- | --- | --- |
| prioridade | vidro | "sheet de Prioridade" | forma | fixed | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda | ticket §1 item 1 |
| prioridade | vidro | "sheet de Prioridade" | left margin | fixed | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); QA r01 (8 pt na tela real) |
| prioridade | vidro | "sheet de Prioridade" | right margin | fixed | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); QA r01 (8 pt na tela real) |
| prioridade | vidro | "sheet de Prioridade" | bottom margin | fixed | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); QA r01 (8 pt na tela real) |
| prioridade | vidro | "sheet de Prioridade" | content | relative | fits without scrolling | ticket §1 item 1 ("ocupa só a altura do conteúdo") |
| prioridade | compatibilidade | "sheet de Prioridade" | material | fixed | fundo branco sólido, sem vidro; título preto, divisor sob as 4 opções, botões em cápsula empilhados, com alça; se o sistema flutuar o detent do conteúdo, a flutuação é aceita e registrada | ticket §1 item 4; critério 2; ticket D2 (aceita pelo humano) |
| prioridade | all | "Prioridade" | typography | fixed | 17 semibold; largura do texto em pt-BR: 82 pt na compatibilidade, 79 pt no vidro (×0,96) | design/PROJ-201-prototipo.png (largura do texto 82 pt = SF 17 semibold); QA r01 (79,1 pt no vidro) |
| prioridade | all | "Prioridade" | text color | fixed | (0, 0, 0) ±40 | ticket §2 ("protótipo: preto semibold"); design/PROJ-201-prototipo.png |
| prioridade | all | "Prioridade" | position | relative | centered in "sheet de Prioridade" ±2 | design/PROJ-201-prototipo.png |
| prioridade | compatibilidade | "Urgente" | height | fixed | 54 ±2 | ticket §2 ("protótipo: cerca de 54 pt"); design/PROJ-201-prototipo.png |
| prioridade | compatibilidade | "Alta" | height | fixed | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | compatibilidade | "Normal" | height | fixed | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | compatibilidade | "Baixa" | height | fixed | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | vidro | "Urgente" | height | fixed | 52 ±2 | ticket §2 e design/PROJ-201-prototipo.png (54 pt) × 0,96 da escala do vidro; QA r01 (51,8 pt na tela real) |
| prioridade | vidro | "Alta" | height | fixed | 52 ±2 | 54 pt do protótipo × 0,96; QA r01 (51,9 pt) |
| prioridade | vidro | "Normal" | height | fixed | 52 ±2 | 54 pt do protótipo × 0,96; QA r01 (51,9 pt) |
| prioridade | vidro | "Baixa" | height | fixed | 52 ±2 | 54 pt do protótipo × 0,96; QA r01 (51,9 pt) |
| prioridade | all | "Urgente" | typography | fixed | 14 regular | design/PROJ-201-prototipo.png |
| prioridade | all | "check da opção marcada da Prioridade" | color | fixed | (13, 166, 84) ±3 | design/PROJ-201-prototipo.png; ticket D1 (cor fixa, decidida pelo humano) |
| prioridade | all | "Selecionar" | forma | fixed | cápsula | ticket §2 item 1 |
| prioridade | compatibilidade | "Selecionar" | height | fixed | 50 ±2 | design/PROJ-201-prototipo.png (y 652–701); QA r01 (51 pt) |
| prioridade | vidro | "Selecionar" | height | fixed | 48 ±2 | 50 pt do protótipo × 0,96; QA r01 (49,0 pt na tela real) |
| prioridade | all | "Selecionar" | typography | fixed | 17 semibold | design/PROJ-201-prototipo.png |
| prioridade | all | "Selecionar" | width | relative | fills available width with margin 16 ±2 | design/PROJ-201-prototipo.png (x 24–347 na sheet 8–363); QA r01 (15,4 pt no vidro, 16 pt na compatibilidade) |
| prioridade | vidro | "Selecionar" | material | fixed | vidro proeminente (`.glassProminent`) com a cor da empresa | ticket §1 item 2; critério 8 |
| prioridade | compatibilidade | "Selecionar" | material | fixed | cápsula preenchida com a cor da empresa, sem vidro | ticket §1 item 4 |
| prioridade | all | "Limpar seleção" | text | fixed | Limpar seleção | ticket §2 item 2 |
| prioridade | all | "Limpar seleção" | forma | fixed | cápsula | ticket §2 item 2 |
| prioridade | all | "Limpar seleção" | height | relative | equal to "Selecionar" ±1 | ticket §2 item 4 ("botões com alturas diferentes") |
| prioridade | all | "Limpar seleção" | typography | fixed | a mesma do "Selecionar": 17 semibold | ticket §2 item 4 ("textos dos botões com tamanhos diferentes") |
| prioridade | all | "Limpar seleção" | text color | fixed | (0, 0, 0) ±40 | ticket §2 item 2 ("texto escuro"); ticket §1 item 3 |
| prioridade | vidro | "Limpar seleção" | material | fixed | vidro claro (`.glass`), sem tint | ticket §1 item 2; ticket §2 item 2 |
| prioridade | compatibilidade | "Limpar seleção" | material | fixed | cápsula contornada, borda `outline` de 1 pt, sem tint | ticket D2 (decisão do humano: contornada, fundo branco, sem tint) |
| prioridade | compatibilidade | "Limpar seleção" | color | fixed | (255, 255, 255) ±3 | ticket D2 (decisão do humano: fundo branco) |
| prioridade | vidro | "Limpar seleção" | bottom margin | fixed | 46 ±6 | design/PROJ-201-prototipo.png (botão até y 770, base da sheet em y≈815); QA r01 mediu 68,5 pt com o padding do r5, a recalibrar (R4) |
| pendencias | vidro | "sheet de Pendências" | forma | fixed | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda, também com mais de 7 áreas (altura limitada abaixo do `.large`, só a lista rola); medida com o teclado fechado. Com a busca em foco, o sistema sobe a sheet, opaca, em largura total e presa às bordas: comportamento do sistema, aceito e registrado na evidência | ticket §1 item 1; decisão do humano (cap de altura); evidence/r01-vidro-ios27-iphone17-ptbr-pendencias-busca.png (busca em foco) |
| pendencias | vidro | "sheet de Pendências" | left margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com a busca em foco, o sistema prende a sheet às bordas, R2) |
| pendencias | vidro | "sheet de Pendências" | right margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com a busca em foco, o sistema prende a sheet às bordas, R2) |
| pendencias | vidro | "sheet de Pendências" | bottom margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com a busca em foco, o sistema prende a sheet às bordas, R2) |
| pendencias | vidro | "sheet de Pendências" | height | fixed | 621–639 | decisão do humano (cap de altura, 0,8 × `maximumDetentValue`, de 1 pt abaixo dele a 16 pt acima, R9); medida com mais de 7 áreas no iPhone 17 (`maximumDetentValue` 778,0, detent 622,4 pt), com o teclado fechado: QA r01 (630,2 pt com 20 e 278 áreas) |
| pendencias | compatibilidade | "sheet de Pendências" | material | fixed | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| pendencias | all | "Detalhes do formulário" | presença | fixed | ausente; a lista começa na primeira área | ticket §3 item 1 |
| pendencias | compatibilidade | "anel de progresso" | width | fixed | 32 ±1 | ticket §3 item 2 ("quadro de 32 pt"); QA r01 (32,0 pt na compatibilidade) |
| pendencias | vidro | "anel de progresso" | width | fixed | 31 ±1 | ticket §3 item 2 (32 pt) × 0,96 da escala do vidro; QA r01 (30,7 pt na tela real) |
| pendencias | all | "anel de progresso" | forma | fixed | arco inteiro, sem trilho cinza, sem corte na borda; com 0 respondidos, só o texto central | ticket §3 item 2; critério 4 |
| pendencias | all | "rodapé de progresso" | text | fixed | porcentagem inteira, ex.: 58% de itens obrigatórios preenchidos | ticket §3 item 3; critério 5 |
| pendencias | vidro | "Concluir" | forma | fixed | cápsula, vidro proeminente com a cor da empresa | ticket §3 item 4; ticket §1 item 2 |
| pendencias | vidro | "Informações" | forma | fixed | círculo de vidro | ticket §3 item 5 |
| pendencias | vidro | "Pesquisar" | forma | fixed | cápsula (raio igual à metade da altura) | ticket §3 item 6 |
| pendencias | vidro | "Pesquisar" | color | fixed | (242, 242, 242) ±3 | decisão do humano (mantém `surfaceSunken`, `SearchField.swift:47`) |
| informacoes | vidro | "sheet de Informações" | forma | fixed | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda | ticket §1 item 1 |
| informacoes | vidro | "sheet de Informações" | left margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt) |
| informacoes | vidro | "sheet de Informações" | right margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt) |
| informacoes | vidro | "sheet de Informações" | bottom margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt) |
| informacoes | vidro | "sheet de Informações" | content | relative | fits without scrolling | ticket §1 item 1 ("ocupa só a altura do conteúdo") |
| informacoes | vidro | "texto da porcentagem" | bottom margin | fixed | 8–64 | ticket §1 item 1 ("ocupa só a altura do conteúdo"); QA r01 (≈190 pt com a sheet no teto, a corrigir); limite superior calibrado pela sobra da Prioridade (R2) |
| informacoes | compatibilidade | "sheet de Informações" | material | fixed | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| informacoes | all | "grabber de Informações" | presença | fixed | visível (iOS 16+) | ticket §4 item 1; R2 |
| informacoes | all | "título de Informações" | position | relative | centered in "sheet de Informações" ±2 | ticket §4 item 1 |
| informacoes | all | "título de Informações" | text color | fixed | (33, 33, 33) ±40 | ticket §4 item 1 ("escuro"); base `PendingInfoView.swift` (`textHighEmphasis`), referência ausente aceita pelo humano |
| informacoes | vidro | "Fechar" | forma | fixed | cápsula de vidro | ticket §4 item 1 |
| informacoes | all | "introdução" | position | relative | centered in "sheet de Informações" ±2 | ticket §4 item 4 |
| informacoes | all | "Área 1 do exemplo" | estrutura | fixed | linha de lista: nome à esquerda, anel com "2" à direita, divisor abaixo; arco em 0,4 da volta (2 de 5), conferido pelo teste permanente na contagem do exemplo (`answeredItems` 2, `completionFraction` 0,4 ±0,001, R6); na captura, arco parcial sem trilho | ticket §4 item 2; resolved gap da fração do anel "2" (2 de 5) |
| informacoes | all | "Área 4 do exemplo" | estrutura | fixed | linha de lista: nome à esquerda, anel com check à direita, divisor abaixo | ticket §4 item 2 |
| informacoes | all | "Área 4 do exemplo" | position | relative | vertical order: "introdução", "Área 1 do exemplo", "texto do número", "Área 4 do exemplo", "texto do check", "barra de exemplo", "texto da porcentagem" | ticket §4 itens 2 a 4; base `PendingInfoView.swift:51-68` (cada texto explicativo logo abaixo do seu exemplo) |
| informacoes | all | "barra de exemplo" | text | fixed | 10% de itens obrigatórios preenchidos | ticket §4 item 3 |
| filtro | vidro | "sheet Filtro de unidades" | forma | fixed | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda, também com todos os campos (altura limitada abaixo do `.large`, só a lista rola); medida com o teclado fechado. Com o campo Endereço em foco, o sistema pode subir a sheet, opaca e presa às bordas: comportamento do sistema, aceito e registrado na evidência | ticket §5; ticket §1 item 1; decisão do humano (cap de altura); R2 (campo Endereço) |
| filtro | vidro | "sheet Filtro de unidades" | left margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com o campo Endereço em foco, o sistema pode prender a sheet às bordas, R2) |
| filtro | vidro | "sheet Filtro de unidades" | right margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com o campo Endereço em foco, o sistema pode prender a sheet às bordas, R2) |
| filtro | vidro | "sheet Filtro de unidades" | bottom margin | fixed | 4–16 | ticket §1 item 1; design/PROJ-201-prototipo.png (8 pt); padrão comum das sheets; QA r01 (8 pt); medida com o teclado fechado (com o campo Endereço em foco, o sistema pode prender a sheet às bordas, R2) |
| filtro | vidro | "sheet Filtro de unidades" | height | fixed | 621–639 | decisão do humano (cap de altura, 0,8 × `maximumDetentValue`, de 1 pt abaixo dele a 16 pt acima, R9); medida com todos os campos no iPhone 17 (detent 622,4 pt), com o teclado fechado: QA r01 (630,2 pt) |
| filtro | compatibilidade | "sheet Filtro de unidades" | material | fixed | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| filtro | vidro | "FILTRAR" | forma | fixed | cápsula, vidro proeminente com a cor da empresa | ticket §5; ticket §1 item 2 |
| filtro | vidro | "LIMPAR SELEÇÃO" | forma | fixed | cápsula de vidro claro, texto escuro sem azul | ticket §5; ticket §1 itens 2 e 3 |
| filtro | all | "sheet Filtro de unidades" | layout | fixed | campos e disposição como na base | ticket §5; referência ausente aceita pelo humano |
| prioridade | vidro | "sheet de Prioridade" | minimum target | fixed | 42 | E19 (escala de ≈0,96 do vidro) |
| pendencias | vidro | "sheet de Pendências" | minimum target | fixed | 42 | E19 (escala de ≈0,96 do vidro) |
| informacoes | vidro | "sheet de Informações" | minimum target | fixed | 42 | E19 (escala de ≈0,96 do vidro) |
| filtro | vidro | "sheet Filtro de unidades" | minimum target | fixed | 42 | E19 (escala de ≈0,96 do vidro) |

- variants: mode: vidro, compatibilidade; system: iOS 27.2, iOS 26.5; screen: iPhone 17, iPhone 17 Pro; language: pt-BR, es, en
