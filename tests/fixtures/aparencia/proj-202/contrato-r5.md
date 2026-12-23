# Contrato PROJ-202 r5: recorte da tabela Aparência, com a coluna vista pelo bloco de cada sheet
## Context
### Aparência

| vista | modo | elemento | propriedade | classe | valor | fonte |
| --- | --- | --- | --- | --- | --- | --- |
| prioridade | vidro | "sheet de Prioridade" | forma | fixo | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda | ticket §1 item 1 |
| prioridade | vidro | "sheet de Prioridade" | margem esquerda | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt) |
| prioridade | vidro | "sheet de Prioridade" | margem direita | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt) |
| prioridade | vidro | "sheet de Prioridade" | margem inferior | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt) |
| prioridade | vidro | "sheet de Prioridade" | conteúdo | relativo | cabe sem rolar | ticket §1 item 1 ("ocupa só a altura do conteúdo") |
| prioridade | compatibilidade | "sheet de Prioridade" | material | fixo | fundo branco sólido, sem vidro; título preto, divisor sob as 4 opções, botões em cápsula empilhados, com alça; se o sistema flutuar o detent do conteúdo, a flutuação é aceita e registrada | ticket §1 item 4; critério 2; ticket D2 (aceita pelo humano) |
| prioridade | todos | "Prioridade" | fonte | fixo | 17 semibold | design/PROJ-201-prototipo.png (largura do texto 82 pt = SF 17 semibold) |
| prioridade | todos | "Prioridade" | cor do texto | fixo | (0, 0, 0) ±40 | ticket §2 ("protótipo: preto semibold"); design/PROJ-201-prototipo.png |
| prioridade | todos | "Prioridade" | posição | relativo | centralizado em "sheet de Prioridade" ±2 | design/PROJ-201-prototipo.png |
| prioridade | todos | "Urgente" | altura | fixo | 54 ±2 | ticket §2 ("protótipo: cerca de 54 pt"); design/PROJ-201-prototipo.png |
| prioridade | todos | "Alta" | altura | fixo | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | todos | "Normal" | altura | fixo | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | todos | "Baixa" | altura | fixo | 54 ±2 | ticket §2; design/PROJ-201-prototipo.png |
| prioridade | todos | "Urgente" | fonte | fixo | 14 regular | design/PROJ-201-prototipo.png |
| prioridade | todos | "check da opção marcada" | cor | fixo | (13, 166, 84) ±3 | design/PROJ-201-prototipo.png; ticket D1 (cor fixa, decidida pelo humano) |
| prioridade | todos | "Selecionar" | forma | fixo | cápsula | ticket §2 item 1 |
| prioridade | todos | "Selecionar" | altura | fixo | 50 ±2 | design/PROJ-201-prototipo.png (y 652–701) |
| prioridade | todos | "Selecionar" | fonte | fixo | 17 semibold | design/PROJ-201-prototipo.png |
| prioridade | todos | "Selecionar" | largura | relativo | ocupa a largura disponível com margem 16 ±2 | design/PROJ-201-prototipo.png (x 24–347 na sheet 8–363) |
| prioridade | vidro | "Selecionar" | material | fixo | vidro proeminente (`.glassProminent`) com a cor da empresa | ticket §1 item 2; critério 8 |
| prioridade | compatibilidade | "Selecionar" | material | fixo | cápsula preenchida com a cor da empresa, sem vidro | ticket §1 item 4 |
| prioridade | todos | "Limpar seleção" | texto | fixo | Limpar seleção | ticket §2 item 2 |
| prioridade | todos | "Limpar seleção" | forma | fixo | cápsula | ticket §2 item 2 |
| prioridade | todos | "Limpar seleção" | altura | relativo | igual a "Selecionar" ±1 | ticket §2 item 4 ("botões com alturas diferentes") |
| prioridade | todos | "Limpar seleção" | fonte | relativo | igual a "Selecionar" | ticket §2 item 4 ("textos dos botões com tamanhos diferentes") |
| prioridade | todos | "Limpar seleção" | cor do texto | fixo | (0, 0, 0) ±40 | ticket §2 item 2 ("texto escuro"); ticket §1 item 3 |
| prioridade | vidro | "Limpar seleção" | material | fixo | vidro claro (`.glass`), sem tint | ticket §1 item 2; ticket §2 item 2 |
| prioridade | compatibilidade | "Limpar seleção" | material | fixo | cápsula contornada, borda `outline` de 1 pt, sem tint | ticket D2 (decisão do humano: contornada, fundo branco, sem tint) |
| prioridade | compatibilidade | "Limpar seleção" | cor | fixo | (255, 255, 255) ±3 | ticket D2 (decisão do humano: fundo branco) |
| prioridade | vidro | "Limpar seleção" | margem inferior | fixo | 46 ±6 | design/PROJ-201-prototipo.png (botão até y 770, base da sheet em y≈815) |
| pendencias | vidro | "sheet de Pendências" | forma | fixo | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda, também com mais de 7 áreas (altura limitada abaixo do `.large`, só a lista rola) | ticket §1 item 1; decisão do humano (teto de altura) |
| pendencias | vidro | "sheet de Pendências" | margem esquerda | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| pendencias | vidro | "sheet de Pendências" | margem direita | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| pendencias | vidro | "sheet de Pendências" | margem inferior | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| pendencias | compatibilidade | "sheet de Pendências" | material | fixo | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| pendencias | todos | "Detalhes do formulário" | presença | fixo | ausente; a lista começa na primeira área | ticket §3 item 1 |
| pendencias | todos | "anel de progresso" | largura | fixo | 32 ±1 | ticket §3 item 2 ("quadro de 32 pt") |
| pendencias | todos | "anel de progresso" | forma | fixo | arco inteiro, sem trilho cinza, sem corte na borda; com 0 respondidos, só o texto central | ticket §3 item 2; critério 4 |
| pendencias | todos | "rodapé de progresso" | texto | fixo | porcentagem inteira, ex.: 58% de itens obrigatórios preenchidos | ticket §3 item 3; critério 5 |
| pendencias | vidro | "Concluir" | forma | fixo | cápsula, vidro proeminente com a cor da empresa | ticket §3 item 4; ticket §1 item 2 |
| pendencias | vidro | "Informações" | forma | fixo | círculo de vidro | ticket §3 item 5 |
| pendencias | vidro | "Pesquisar" | forma | fixo | cápsula (raio igual à metade da altura) | ticket §3 item 6 |
| pendencias | vidro | "Pesquisar" | cor | fixo | (242, 242, 242) ±3 | decisão do humano (mantém `surfaceSunken`, `SearchField.swift:47`) |
| informacoes | vidro | "sheet de Informações" | forma | fixo | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda | ticket §1 item 1 |
| informacoes | vidro | "sheet de Informações" | margem esquerda | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| informacoes | vidro | "sheet de Informações" | margem direita | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| informacoes | vidro | "sheet de Informações" | margem inferior | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| informacoes | compatibilidade | "sheet de Informações" | material | fixo | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| informacoes | todos | "grabber de Informações" | presença | fixo | visível (iOS 16+) | ticket §4 item 1; R2 |
| informacoes | todos | "título de Informações" | posição | relativo | centralizado em "sheet de Informações" ±2 | ticket §4 item 1 |
| informacoes | todos | "título de Informações" | cor do texto | fixo | (33, 33, 33) ±40 | ticket §4 item 1 ("escuro"); base `PendingInfoView.swift` (`textHighEmphasis`), referência ausente aceita pelo humano |
| informacoes | vidro | "Fechar" | forma | fixo | cápsula de vidro | ticket §4 item 1 |
| informacoes | todos | "introdução" | posição | relativo | centralizado em "sheet de Informações" ±2 | ticket §4 item 4 |
| informacoes | todos | "Área 1" | estrutura | fixo | linha de lista: nome à esquerda, anel com "2" (2 de 5, arco em 0,4) à direita, divisor abaixo | ticket §4 item 2 |
| informacoes | todos | "Área 4" | estrutura | fixo | linha de lista: nome à esquerda, anel com check à direita, divisor abaixo | ticket §4 item 2 |
| informacoes | todos | "Área 4" | posição | relativo | ordem vertical: "introdução", "Área 1", "texto do número", "Área 4", "texto do check", "barra de exemplo", "texto da porcentagem" | ticket §4 itens 2 a 4; base `PendingInfoView.swift:51-68` (cada texto explicativo logo abaixo do seu exemplo) |
| informacoes | todos | "barra de exemplo" | texto | fixo | 10% de itens obrigatórios preenchidos | ticket §4 item 3 |
| filtro | vidro | "sheet Filtro de unidades" | forma | fixo | flutuante, 4 cantos arredondados, translúcida: os pixels de uma faixa vazia da sheet mudam quando a tela de trás muda, também com todos os campos (altura limitada abaixo do `.large`, só a lista rola) | ticket §5; ticket §1 item 1; decisão do humano (teto de altura) |
| filtro | vidro | "sheet Filtro de unidades" | margem esquerda | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| filtro | vidro | "sheet Filtro de unidades" | margem direita | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| filtro | vidro | "sheet Filtro de unidades" | margem inferior | fixo | 4–16 | ticket §1 item 1 (margem nas laterais e embaixo); design/PROJ-201-prototipo.png (sheet em x 8–363: 8 pt); padrão comum das sheets |
| filtro | compatibilidade | "sheet Filtro de unidades" | material | fixo | fundo sólido, sem vidro, sem flutuação | ticket §1 item 4; critério 2 |
| filtro | vidro | "FILTRAR" | forma | fixo | cápsula, vidro proeminente com a cor da empresa | ticket §5; ticket §1 item 2 |
| filtro | vidro | "LIMPAR SELEÇÃO" | forma | fixo | cápsula de vidro claro, texto escuro sem azul | ticket §5; ticket §1 itens 2 e 3 |
| filtro | todos | "sheet Filtro de unidades" | layout | fixo | campos e disposição como na base | ticket §5; referência ausente aceita pelo humano |

- variantes: modo: vidro, compatibilidade; sistema: iOS 27.2, iOS 26.5; tela: iPhone 17, iPhone 17 Pro; idioma: pt-BR, es, en
