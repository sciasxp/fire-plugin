# Contrato PROJ-201 r2 (calibração do aceite visual)

Tabela `Aparência` do `contract-r2.md` da execução `20261127T175334Z`, reescrita com a coluna `classe`. As medidas
ao lado vêm das rodadas 01 (`775d61b`) e 02 (`cf5bfb9`) dessa execução: árvore de acessibilidade, amostras de
pixel e geometria do harness que apresentou o hosting real na cena do simulador.

## Intent
Calibração.
## Context
### Aparência
| modo | elemento | propriedade | classe | valor | fonte |
| --- | --- | --- | --- | --- | --- |
| vidro | contêiner | forma | fixo | flutuante, 4 cantos arredondados (desenho do sistema) | design/prototipo.png |
| vidro | contêiner | fundo | fixo | translúcido, vidro do sistema | ticket, cenário "Abertura da sheet" |
| vidro | contêiner | margem esquerda | fixo | 8 ±1 | design/prototipo.png (≈ 8 pt nas laterais) |
| vidro | contêiner | margem direita | fixo | 8 ±1 | design/prototipo.png (≈ 8 pt nas laterais) |
| vidro | contêiner | margem inferior | fixo | 7 ±1.5 | design/prototipo.png (≈ 7 pt embaixo) |
| vidro | contêiner | largura | livre | - | protótipo de 370 pt, simulador de 402 pt |
| vidro | tela de trás | escurecimento | fixo | escurecimento padrão do sistema (≈ 20%) | design/prototipo.png |
| compatibilidade | contêiner | margem esquerda | fixo | 0 ±0.5 | ticket, critério 5.1 (rente às bordas) |
| compatibilidade | contêiner | margem inferior | fixo | 0 ±0.5 | ticket, critério 5.1 (rente às bordas) |
| compatibilidade | contêiner | cor | fixo | (255, 255, 255) ±1 | decisão do humano no gate do contract-r1 |
| todos | contêiner | altura | livre | - | altura do conteúdo, depende do device |
| todos | "Limpar Seleção" | margem inferior | relativo | margem do sistema + 11 ±5 | design/prototipo.png (45 pt sob o secundário, dos quais 34 pt são área segura) |
| todos | Prioridade | posição | relativo | centralizado em contêiner | ticket, critério 1.1 |
| todos | Prioridade | texto | fixo | semibold, `subtitle2Style` (16 pt), `textHighEmphasis` | design/prototipo.png |
| todos | opções | posição | relativo | ordem vertical: Urgente, Alta, Normal, Baixa | ticket, critério 1.3 |
| vidro | Urgente | altura | fixo | 54 ±2.5 | design/prototipo.png (centros a 446/500/554/608 px); o vidro desenha o conteúdo a ≈ 0,96 |
| compatibilidade | Urgente | altura | fixo | 54 ±2 | design/prototipo.png |
| todos | Alta | altura | relativo | igual a Urgente | design/prototipo.png |
| todos | Normal | altura | relativo | igual a Urgente | design/prototipo.png |
| todos | Baixa | altura | relativo | igual a Urgente | design/prototipo.png |
| todos | Urgente | largura | relativo | ocupa a largura disponível com margem 16 | design/prototipo.png |
| todos | opção | divisor | fixo | divisor sob cada opção | design/prototipo.png |
| todos | check | cor | fixo | (13, 166, 84) ±1 | ticket, critérios 2.1 e 2.2 |
| todos | Baixa | espaço até "Selecionar" | fixo | 16 ±1 | design/prototipo.png (634→651 px) |
| todos | "Selecionar" | altura | fixo | 48–54 | design/prototipo.png (652–703 px; 50–52 ±2) |
| todos | "Selecionar" | largura | relativo | ocupa a largura disponível com margem 16 | design/prototipo.png |
| todos | "Selecionar" | forma | fixo | cápsula | design/prototipo.png |
| vidro | "Selecionar" | cor | fixo | (13, 166, 84) ±4 | ticket, critério 2.1; sob `.glassProminent` |
| compatibilidade | "Selecionar" | cor | fixo | (13, 166, 84) ±1 | ticket, critério 2.1 |
| todos | "Selecionar" | espaço até "Limpar Seleção" | fixo | 16 ±1 | design/prototipo.png (703→719 px) |
| todos | "Limpar Seleção" | altura | relativo | igual a "Selecionar" | design/prototipo.png |
| todos | "Limpar Seleção" | largura | relativo | ocupa a largura disponível com margem 16 | design/prototipo.png |
| todos | "Limpar Seleção" | texto | fixo | preto `Color.primary`, semibold | design/prototipo.png |

- variantes: modo: vidro, compatibilidade; sistema: iOS 27.2, iOS 26.5
## Expectations
- E1: Calibração.
## Fora de escopo
## Design
-
## Ontologia
-
## Conhecimento
-
## Arquivos
- Sources/
## Decisões e lacunas
- gatilho de design: nenhum
