# Contract PROJ-201 r2 (calibration of the visual acceptance)

`Appearance` table of the `contract-r2.md` of run `20261127T175334Z`, rewritten with the `class` column. The measurements
next to it come from rounds 01 (`775d61b`) and 02 (`cf5bfb9`) of that run: accessibility tree, pixel samples
and geometry from the harness that presented the real hosting in the simulator scene.

## Intent
Calibration.
## Context
### Appearance
| mode | element | property | class | value | source |
| --- | --- | --- | --- | --- | --- |
| vidro | container | forma | fixed | flutuante, 4 cantos arredondados (desenho do sistema) | design/prototipo.png |
| vidro | container | fundo | fixed | translúcido, vidro do sistema | ticket, cenário "Abertura da sheet" |
| vidro | container | left margin | fixed | 8 ±1 | design/prototipo.png (≈ 8 pt nas laterais) |
| vidro | container | right margin | fixed | 8 ±1 | design/prototipo.png (≈ 8 pt nas laterais) |
| vidro | container | bottom margin | fixed | 7 ±1.5 | design/prototipo.png (≈ 7 pt embaixo) |
| vidro | container | width | free | - | protótipo de 370 pt, simulador de 402 pt |
| vidro | tela de trás | escurecimento | fixed | escurecimento padrão do sistema (≈ 20%) | design/prototipo.png |
| compatibilidade | container | left margin | fixed | 0 ±0.5 | ticket, critério 5.1 (rente às bordas) |
| compatibilidade | container | bottom margin | fixed | 0 ±0.5 | ticket, critério 5.1 (rente às bordas) |
| compatibilidade | container | color | fixed | (255, 255, 255) ±1 | decisão do humano no gate do contract-r1 |
| all | container | height | free | - | altura do conteúdo, depende do device |
| all | "Limpar Seleção" | bottom margin | relative | system margin + 11 ±5 | design/prototipo.png (45 pt sob o secundário, dos quais 34 pt são área segura) |
| all | Prioridade | position | relative | centered in container | ticket, critério 1.1 |
| all | Prioridade | text | fixed | semibold, `subtitle2Style` (16 pt), `textHighEmphasis` | design/prototipo.png |
| all | opções | position | relative | vertical order: Urgente, Alta, Normal, Baixa | ticket, critério 1.3 |
| vidro | Urgente | height | fixed | 54 ±2.5 | design/prototipo.png (centros a 446/500/554/608 px); o vidro desenha o conteúdo a ≈ 0,96 |
| compatibilidade | Urgente | height | fixed | 54 ±2 | design/prototipo.png |
| all | Alta | height | relative | equal to Urgente | design/prototipo.png |
| all | Normal | height | relative | equal to Urgente | design/prototipo.png |
| all | Baixa | height | relative | equal to Urgente | design/prototipo.png |
| all | Urgente | width | relative | fills available width with margin 16 | design/prototipo.png |
| all | option | divisor | fixed | divisor sob cada opção | design/prototipo.png |
| all | check | color | fixed | (13, 166, 84) ±1 | ticket, critérios 2.1 e 2.2 |
| all | Baixa | space to "Selecionar" | fixed | 16 ±1 | design/prototipo.png (634→651 px) |
| all | "Selecionar" | height | fixed | 48–54 | design/prototipo.png (652–703 px; 50–52 ±2) |
| all | "Selecionar" | width | relative | fills available width with margin 16 | design/prototipo.png |
| all | "Selecionar" | forma | fixed | cápsula | design/prototipo.png |
| vidro | "Selecionar" | color | fixed | (13, 166, 84) ±4 | ticket, critério 2.1; sob `.glassProminent` |
| compatibilidade | "Selecionar" | color | fixed | (13, 166, 84) ±1 | ticket, critério 2.1 |
| all | "Selecionar" | space to "Limpar Seleção" | fixed | 16 ±1 | design/prototipo.png (703→719 px) |
| all | "Limpar Seleção" | height | relative | equal to "Selecionar" | design/prototipo.png |
| all | "Limpar Seleção" | width | relative | fills available width with margin 16 | design/prototipo.png |
| all | "Limpar Seleção" | text | fixed | preto `Color.primary`, semibold | design/prototipo.png |

- variants: mode: vidro, compatibilidade; system: iOS 27.2, iOS 26.5
## Expectations
- E1: Calibration.
## Out of scope
## Design
-
## Ontology
-
## Knowledge
-
## Files
- Sources/
## Decisions and gaps
- design trigger: none
