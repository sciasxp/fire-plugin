"""Aceite visual (`scripts/appearance.py`): conferência do contrato, medidas e calibração com o PROJ-201 e o
PROJ-202."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import appearance  # noqa: E402

CALIBRACAO = Path(__file__).resolve().parent / "fixtures/aparencia/proj-201"
VISTAS = Path(__file__).resolve().parent / "fixtures/aparencia/proj-202"
COMMIT = "a" * 40
# Linha `free` que põe o painel, e com ele os descendentes, no escopo das checagens de integridade.
ESCOPO = "| all | painel | width | free | - | t |"

CONTRACT = """# Contract X r1
## Context
| mode | element | property | class | value | source |
| --- | --- | --- | --- | --- | --- |
{lines}

- variants: {variants}
## Expectations
- E1: x
## Decisions and gaps
- design trigger: none
{gaps}
"""


def contract(lines: list[str], variants: str = "-", gaps: str = "") -> str:
    return CONTRACT.format(lines="\n".join(lines), variants=variants, gaps=gaps)


def com_vista(text: str) -> str:
    """Põe a coluna `view` na frente do cabeçalho da tabela; as linhas passam a trazer a vista na 1ª célula."""
    return text.replace("| mode |", "| view | mode |", 1).replace("| --- |", "| --- | --- |", 1)


def measurements(**extra) -> dict:
    base = {"format": "fire-measurements/1", "commit": COMMIT, "platform": "ios", "variant": {},
            "screen": {"width": 400, "height": 800},
            "safe_area": {"top": 50, "bottom": 30, "left": 0, "right": 0},
            "elements": {
                "painel": {"frame": [0, 400, 400, 400], "role": "container"},
                "título": {"frame": [150, 420, 100, 20], "role": "text", "parent": "painel", "truncated": False},
                "A": {"frame": [16, 460, 368, 50], "role": "control", "parent": "painel", "color": [13, 166, 84],
                      "font": {"size": 16, "weight": "semibold"}},
                "B": {"frame": [16, 526, 368, 50], "role": "control", "parent": "painel"},
            }}
    base.update(extra)
    return base


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def write_decision(self, name: str, data: dict) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def evaluate(self, lines: list[str], data: dict | list[dict] | None = None, variants: str = "-",
                commit: str | None = COMMIT) -> list[str]:
        listing = data if isinstance(data, list) else [data or measurements()]
        files = [self.write_decision(f"m{i}.json", d) for i, d in enumerate(listing)]
        return appearance.evaluate(contract(lines, variants), files, commit)


class Calibracao(Base):
    """O validador reprova a sobra inferior nas rodadas 01 e 02, aprova o que o QA aprovou e não reprova nada
    pela diferença de largura entre o protótipo (370 pt) e o simulador (402 pt)."""

    def test_contrato_reescrito_passa_na_conferencia(self):
        problems, capture = appearance.check_contract((CALIBRACAO / "contrato.md").read_text(encoding="utf-8"),
                                                         "ios-simulator")
        self.assertEqual(problems, [])
        self.assertEqual(len(capture), 7)

    def test_rodadas_reprovam_so_a_sobra_inferior(self):
        text = (CALIBRACAO / "contrato.md").read_text(encoding="utf-8")
        for round_nn, measured in (("r01", {"compatibilidade": "110.3", "vidro": "105.9"}),
                               ("r02", {"compatibilidade": "68.3", "vidro": "65.6"})):
            with self.subTest(round_nn=round_nn):
                problems = appearance.evaluate(text, sorted(CALIBRACAO.glob(f"{round_nn}-measurements-*.json")))
                self.assertEqual(len(problems), 2, problems)
                for mode, value in measured.items():
                    self.assertTrue(any(f"{round_nn}-measurements-{mode}.json" in p and "Limpar Seleção | bottom margin"
                                        in p and f"measured {value}" in p for p in problems), problems)

    def test_sobra_corrigida_aprova(self):
        text = (CALIBRACAO / "contrato.md").read_text(encoding="utf-8")
        files = []
        for file in sorted(CALIBRACAO.glob("r02-measurements-*.json")):
            data = json.loads(file.read_text(encoding="utf-8"))
            sheet = data["elements"]["container"]["frame"]
            clean = data["elements"]["Limpar Seleção"]["frame"]
            folga = sheet[1] + sheet[3] - (clean[1] + clean[3]) - 45
            for key, element in data["elements"].items():
                if key != "container":
                    element["frame"][1] += folga
            files.append(self.write_decision(file.name, data))
        self.assertEqual(appearance.evaluate(text, files), [])


class CalibracaoVistas(Base):
    """PROJ-202 (4 sheets, iOS; `~/.fire-out/PROJ-202/20261128T123450Z`): a tabela `Appearance` do contract-r5 e
    do contract-r14, recortada com a coluna `view` pelo bloco de cada sheet, e as medidas das rodadas 01 e 05, com
    `view` pelo sufixo do nome do arquivo. Sem `view`, cada linha era cobrada nos arquivos das outras sheets:
    203 "sem medida" dos 216 problemas da r01 e 180 dos 182 da r05."""

    SEM_MEDIDA = re.compile(r"^(?P<file>\S+)\.json: line \d+ \([^|]+ \| (?P<element>[^|]+) \| [^)]*\): not measured")

    def avaliar_rodada(self, contract: str, round_nn: str) -> list[str]:
        text = (VISTAS / contract).read_text(encoding="utf-8")
        return appearance.evaluate(text, sorted(VISTAS.glob(f"{round_nn}-measurements-*.json")))

    def cruzados(self, contract: str, problems: list[str]) -> list[str]:
        """Problemas "sem medida" num arquivo de vista diferente da vista da linha."""
        vista_do_elemento: dict[str, str] = {}
        for line in (VISTAS / contract).read_text(encoding="utf-8").splitlines()[5:]:
            if line.startswith("|"):
                parts = [c.strip() for c in line.strip("|").split("|")]
                vista_do_elemento.setdefault(parts[2].strip('"'), parts[0])
        return [p for p in problems if (match := self.SEM_MEDIDA.match(p))
                and match["file"].rsplit("-", 1)[1] != vista_do_elemento[match["element"]]]

    def test_r01_reprova_a_sobra_e_a_escala_sem_sem_medida_cruzado(self):
        problems = self.avaliar_rodada("contrato-r5.md", "r01")
        for file in ("r01-measurements-vidro-ios27-iphone17-en-prioridade.json",
                        "r01-measurements-vidro-ios27-iphone17-ptbr-prioridade.json"):
            self.assertTrue(any(p.startswith(f"{file}: line ") and p.endswith(
                "(vidro | Limpar seleção | bottom margin): measured 68.5, expected 46.0 ±6.0") for p in problems),
                problems)
        for element in ("Urgente", "Alta", "Normal", "Baixa"):
            self.assertTrue(any(f"(all | {element} | height): measured 51." in p and "expected 54.0 ±2.0" in p
                                for p in problems), element)
        self.assertTrue(any("(all | anel de progresso | width): measured 30.7, expected 32.0 ±1.0" in p
                            for p in problems), problems)
        self.assertEqual(self.cruzados("contrato-r5.md", problems), [])

    def test_r05_sem_alvo_de_toque_e_com_a_tipografia_medida(self):
        """Com a E19 como `minimum target` 42 no vidro, o alvo de 42,2 pt de "Pesquisar" e "Endereço" passa. A
        `typography`, que o contract-r6 pôs no lugar de `font`, volta a ser medida: duas linhas com valor ilegível
        e duas sem medida nos 4 arquivos da Prioridade, porque o QA não gravou fonte."""
        problems = self.avaliar_rodada("contrato-r14.md", "r05")
        kinds = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                        "unreadable" if "unreadable value" in p else "not measured" if "not measured" in p else p)
                       for p in problems)
        self.assertEqual(kinds, [("Limpar seleção", "unreadable"), ("Prioridade", "unreadable"),
                                 *[("Selecionar", "not measured")] * 4, *[("Urgente", "not measured")] * 4], problems)
        self.assertEqual(self.cruzados("contrato-r14.md", problems), [])

    def test_r02_a_r04_so_reprovam_alvo_de_toque_e_tipografia_sem_fonte(self):
        """Contrato vigente da rodada (r8 na r02, r11 na r03 e na r04; o QA não gravava `view` nem `source`: a `view`
        veio do sufixo do arquivo). Sem `minimum target` nesses contratos, o alvo de 42,2 pt de "Endereço" e "Pesquisar"
        reprova; a `typography`, lida como `font`, dá 2 valores ilegíveis e 8 sem medida. São 12 problemas por rodada,
        os mesmos nas três, sem nenhum "sem medida" cruzado entre sheets."""
        for contract, round_nn in (("contrato-r8.md", "r02"), ("contrato-r11.md", "r03"), ("contrato-r11.md", "r04")):
            problems = self.avaliar_rodada(contract, round_nn)
            target = sorted(p.split(": integrity: ")[1].split(":")[0] for p in problems if ": integrity: " in p)
            kinds = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                            "unreadable" if "unreadable value" in p else "not measured" if "not measured" in p else p)
                           for p in problems if "typography" in p)
            self.assertEqual(target, ["Endereço", "Pesquisar"], (round_nn, problems))
            self.assertEqual(kinds, [("Limpar seleção", "unreadable"), ("Prioridade", "unreadable"),
                                     *[("Selecionar", "not measured")] * 4, *[("Urgente", "not measured")] * 4],
                             (round_nn, problems))
            self.assertEqual(len(problems), 12, (round_nn, problems))
            self.assertEqual(self.cruzados(contract, problems), [])


class ConferirContrato(unittest.TestCase):
    def check(self, lines, variants="-", gaps="", platform=None):
        return appearance.check_contract(contract(lines, variants, gaps), platform)[0]

    def test_sem_coluna_classe_e_uso(self):
        with self.assertRaises(appearance.Usage):
            appearance.table("## Context\n| mode | element | property | value | font |\n| - | - | - | - | - |\n")

    def test_classe_invalida(self):
        self.assertIn("class 'medio'", self.check(["| all | A | height | medio | 50 | t |"])[0])

    def test_relativo_sem_relacao(self):
        problems = self.check(["| all | A | bottom margin | relative | flexível | t |"])
        self.assertIn("relative without a relation", problems[0])

    def test_relacao_que_nao_vale_para_a_propriedade(self):
        problems = self.check(["| all | A | height | relative | system margin + 16 | t |"])
        self.assertIn("does not apply to 'height'", problems[0])

    def test_livre_com_valor(self):
        self.assertIn("free with value", self.check(["| all | A | width | free | 300 | t |"])[0])

    def test_fixo_ilegivel(self):
        self.assertIn("unreadable fixed value", self.check(["| all | A | height | fixed | alto | t |"])[0])

    def test_sem_fonte_exige_lacuna(self):
        line = ["| all | A | height | fixed | no source | - |"]
        self.assertIn("no source value without an `open gap`", self.check(line)[0])
        self.assertEqual(self.check(line, gaps="- open gap: altura de A sem fonte (decides: human)"), [])

    def test_variantes_ausente(self):
        text = contract(["| all | A | height | fixed | 50 | t |"]).replace("- variants: -\n", "")
        self.assertIn("without the line `- variants:`", appearance.check_contract(text)[0][0])

    def test_modo_da_tabela_fora_das_variantes(self):
        problems = self.check(["| vidro | A | height | fixed | 50 | t |"], variants="language: pt")
        self.assertIn("table mode missing", problems[0])

    def test_dimensao_fora_da_lista(self):
        self.assertIn("dimension 'color'", self.check(["| all | A | height | fixed | 50 | t |"], "color: azul")[0])

    def test_variante_nao_reproduzivel_exige_lacuna(self):
        line = ["| all | A | height | fixed | 50 | t |"]
        self.assertIn("mode is not reproducible", self.check(line, "mode: x", platform="jvm-gradle")[0])
        lacuna = "- open gap: variant not reproducible: mode (decides: human)"
        self.assertEqual(self.check(line, "mode: x", lacuna, platform="jvm-gradle"), [])
        self.assertEqual(self.check(line, "language: pt, es; font: 1.0, 1.3", platform="jvm-gradle"), [])

    def test_coluna_vista_e_aceita(self):
        problems, _ = appearance.check_contract(com_vista(contract(["| a | all | A | height | fixed | 50 | t |"])))
        self.assertEqual(problems, [])

    def test_alvo_minimo_so_fixo_com_numero(self):
        problems, _ = appearance.check_contract(contract(["| all | painel | minimum target | fixed | 42 ±1 | t |",
                                                             '| all | painel | minimum target | relative | equal to "A" | t |']))
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("unreadable fixed value", problems[0])
        self.assertIn("relation 'equal' does not apply to 'minimum target'", problems[1])

    def test_propriedade_nao_medida_vai_para_a_captura(self):
        problems, capture = appearance.check_contract(contract(["| all | A | forma | fixed | cápsula | t |"]))
        self.assertEqual(problems, [])
        self.assertIn("from the capture", capture[0])


class Avaliar(Base):
    def test_fixo_numero_faixa_cor_hex_fonte(self):
        lines = ["| all | A | height | fixed | 50 | t |", "| all | A | width | fixed | 360–370 | t |",
                  "| all | A | color | fixed | (13, 166, 84, 1) | t |", "| all | A | color | fixed | #0DA654 | t |",
                  "| all | A | font | fixed | 16 semibold | t |"]
        self.assertEqual(self.evaluate(lines), [])
        reprovadas = self.evaluate(["| all | A | height | fixed | 54 ±2 | t |",
                                   "| all | A | color | fixed | (0, 0, 0) | t |",
                                   "| all | A | font | fixed | 17 regular | t |"])
        self.assertEqual(len(reprovadas), 3, reprovadas)
        self.assertIn("measured 50.0, expected 54.0 ±2.0", reprovadas[0])

    def test_relativos(self):
        lines = ["| all | B | height | relative | equal to A | t |",
                  "| all | A | width | relative | fills available width with margin 16 | t |",
                  "| all | B | bottom margin | relative | system margin + 194 ±1 | t |",
                  "| all | A | position | relative | between título and B | t |",
                  "| all | título | position | relative | centered in painel | t |",
                  "| all | B | position | relative | aligned to A by left | t |",
                  "| all | group | position | relative | vertical order: título, A, B | t |",
                  "| all | A | space to B | fixed | 16 | t |"]
        self.assertEqual(self.evaluate(lines), [])

    def test_espaco_ate_pelo_eixo_sem_sobreposicao(self):
        """PROJ-307 r08: atualizar de 44 pt no canto, acima do campo de busca da largura da tela, a 11 pt dele."""
        data = measurements()
        data["elements"]["atualizar"] = {"frame": [342, 62, 44, 44], "role": "control"}
        data["elements"]["campo"] = {"frame": [16, 117, 370, 44], "role": "control"}
        self.assertEqual(self.evaluate(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], data), [])
        data["elements"]["campo"]["frame"] = [16, 107, 370, 44]  # encostado, como nos prints do ajuste
        self.assertIn("measured 1.0, expected 11.0",
                      self.evaluate(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], data)[0])

    def test_relativos_reprovados(self):
        lines = ["| all | B | bottom margin | relative | system margin + 16 | t |",
                  "| all | group | position | relative | vertical order: B, A | t |",
                  "| all | título | position | relative | between A and B | t |"]
        self.assertEqual(len(self.evaluate(lines)), 3)

    def test_area_segura_declarada_no_conteiner(self):
        data = measurements()
        data["elements"]["painel"]["safe_area"] = {"bottom": 34}
        line = ["| all | B | bottom margin | relative | system margin + 190 ±1 | t |"]
        self.assertEqual(self.evaluate(line, data), [])

    def test_cabe_sem_rolar(self):
        data = measurements()
        data["elements"]["painel"]["content"] = [400, 420]
        problems = self.evaluate(["| all | painel | content | relative | fits without scrolling | t |"], data)
        self.assertIn("does not fit", problems[0])

    def test_sem_medida(self):
        self.assertIn("not measured", self.evaluate(["| all | C | height | fixed | 50 | t |"])[0])

    def test_livre_e_captura_nao_sao_julgadas(self):
        self.assertEqual(self.evaluate(["| all | A | width | free | - | t |",
                                       "| all | A | forma | fixed | cápsula | t |"]), [])

    def test_integridade(self):
        data = measurements()
        elements = data["elements"]
        elements["título"]["truncated"] = True
        elements["B"]["frame"] = [16, 500, 368, 30]  # sobre A e alvo menor que 44
        elements["C"] = {"frame": [16, 780, 100, 10], "role": "image", "parent": "painel"}  # na área insegura
        elements["grabber"] = {"frame": [180, 402, 40, 5], "role": "system"}
        problems = self.evaluate([ESCOPO], data)
        self.assertEqual(len(problems), 4, problems)
        text = "\n".join(problems)
        for excerpt in ("título: truncated text", "A overlaps B", "C: outside the safe area", "B: touch target"):
            self.assertIn(excerpt, text)

    def test_area_de_toque_ampliada_nao_e_sobreposicao(self):
        """Sonda Android: o rótulo acima de uma linha clicável do Compose cruza 3,8 dp da área de toque de 48 dp."""
        data = measurements()
        data["elements"]["título"]["frame"] = [16, 420, 100, 43.8]  # até 463,8; A começa em 460
        self.assertEqual(self.evaluate([ESCOPO], data), [])
        data["elements"]["título"]["frame"] = [16, 420, 100, 45]  # 5 de profundidade
        self.assertIn("título overlaps A", self.evaluate([ESCOPO], data)[0])

    def test_texto_sem_truncado(self):
        data = measurements()
        del data["elements"]["título"]["truncated"]
        self.assertIn("without the truncated measurement", self.evaluate([ESCOPO], data)[0])

    def test_filho_nao_conta_como_sobreposto(self):
        data = measurements()
        data["elements"]["ícone"] = {"frame": [20, 470, 20, 20], "role": "image", "parent": "A"}
        self.assertEqual(self.evaluate([], data), [])

    def test_commit_e_variantes(self):
        vidro = measurements(variant={"mode": "vidro"})
        other = measurements(commit="b" * 40, variant={"mode": "none"})
        problems = self.evaluate(["| vidro | A | height | fixed | 50 | t |"], [vidro, other],
                                 variants="mode: vidro, compatibilidade")
        text = "\n".join(problems)
        self.assertIn("commit 'bbbb", text)
        self.assertIn("mode='none'", text)
        self.assertIn("variant not measured: mode=compatibilidade", text)

    def test_linha_de_modo_sem_arquivo(self):
        problems = self.evaluate(["| compatibilidade | A | height | fixed | 50 | t |"],
                                 measurements(variant={"mode": "vidro"}), variants="mode: vidro, compatibilidade")
        self.assertIn("not measured in any variant", "\n".join(problems))

    def test_alvo_minimo_declarado_no_conteiner(self):
        data = measurements()
        data["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        self.assertIn("B: touch target 368.0×42.2, minimum 44.0", self.evaluate([ESCOPO], data)[0])
        declared_one = ["| all | painel | minimum target | fixed | 42 | t |"]
        self.assertEqual(self.evaluate(declared_one, data), [])
        data["elements"]["B"]["frame"] = [16, 526, 368, 40]
        self.assertIn("B: touch target 368.0×40.0, minimum 42.0", self.evaluate(declared_one, data)[0])

    def test_alvo_minimo_so_vale_no_modo_da_linha(self):
        vidro, compatibilidade = measurements(variant={"mode": "vidro"}), measurements(variant={"mode": "compatibilidade"})
        for data in (vidro, compatibilidade):
            data["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        problems = self.evaluate(["| vidro | painel | minimum target | fixed | 42 | t |", ESCOPO],
                                 [vidro, compatibilidade], variants="mode: vidro, compatibilidade")
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("m1.json: ") and "minimum 44.0" in problems[0], problems)

    def test_integridade_so_no_escopo_da_tabela(self):
        """PROJ-308: rótulo truncado da navegação inferior, fora do que o ticket muda, não reprova."""
        data = measurements()
        data["elements"]["aba"] = {"frame": [0, 740, 100, 20], "role": "text", "truncated": True}
        data["elements"]["botão pequeno"] = {"frame": [300, 60, 24, 24], "role": "control"}
        self.assertEqual(self.evaluate(["| all | A | height | fixed | 50 | t |"], data), [])
        self.assertEqual(self.evaluate([], data), [])
        data["elements"]["aba"]["frame"] = [16, 470, 100, 20]  # agora sobre A, que está no escopo
        self.assertIn("A overlaps aba", self.evaluate(["| all | A | height | fixed | 50 | t |"], data)[0])

    def test_nome_e_variante_sem_acento_nem_caixa(self):
        """PROJ-307: o contrato declara `padrão` e o QA grava `padrao`."""
        data = measurements(variant={"font": "padrao", "mode": "Vidro"})
        self.assertEqual(self.evaluate(["| vidro | titulo | height | fixed | 20 | t |"], data,
                                      variants="mode: vidro; font: padrão"), [])

    def test_linha_de_grupo_vale_para_cada_membro(self):
        """PROJ-307: a tabela escreve `botão de ícone` para todos os botões de ícone da barra."""
        data = measurements()
        data["elements"]["A"]["group"] = data["elements"]["B"]["group"] = "botão de ícone"
        data["elements"]["B"]["frame"] = [16, 526, 368, 40]
        problems = self.evaluate(["| all | botão de ícone | height | fixed | 50 | t |"], data)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("B: touch target", problems[0])
        self.assertIn("(all | B | height): measured 40.0", problems[1])

    def test_tipografia_e_medida_como_fonte(self):
        problems = self.evaluate(["| all | A | typography | fixed | 17 semibold | t |"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("measured 16 semibold, expected 17.0 semibold", problems[0])

    def avaliar_vistas(self, lines: list[str], data: list[dict], view: bool = True) -> list[str]:
        text = contract(lines)
        files = [self.write_decision(f"m{d.get('view', i)}.json", d) for i, d in enumerate(data)]
        return appearance.evaluate(com_vista(text) if view else text, files, COMMIT)

    def sem_a(self, view: str) -> dict:
        data = measurements(view=view)
        del data["elements"]["A"]
        return data

    def test_linha_so_vale_para_os_arquivos_da_sua_vista(self):
        files = [measurements(view="a"), self.sem_a("b")]
        self.assertEqual(self.avaliar_vistas(["| a | all | A | height | fixed | 50 | t |",
                                              "| b | all | B | height | fixed | 50 | t |"], files), [])
        problems = self.avaliar_vistas(["| b | all | A | height | fixed | 50 | t |",
                                         "| a | all | B | height | fixed | 50 | t |"], files)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_vista_todos_vale_para_todas(self):
        files = [measurements(view="a"), self.sem_a("b")]
        for view in ("all", "-"):
            with self.subTest(view=view):
                problems = self.avaliar_vistas([f"| {view} | all | A | height | fixed | 50 | t |",
                                                 "| a | all | B | height | fixed | 50 | t |",
                                                 "| b | all | B | height | fixed | 50 | t |"], files)
                self.assertEqual(len(problems), 1, problems)
                self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_arquivo_sem_vista_ou_com_vista_fora_da_tabela(self):
        problems = self.avaliar_vistas(["| a | all | A | height | fixed | 50 | t |"],
                                        [measurements(view="a"), measurements(), measurements(view="c")])
        text = "\n".join(problems)
        self.assertIn("m1.json: without `view`, the table declares a", text)
        self.assertIn("mc.json: view 'c' not in the table's view column (a)", text)
        self.assertEqual(len(problems), 2, problems)

    def test_tabela_sem_vista_vale_para_todo_arquivo(self):
        """Compatibilidade: contrato de uma tela só, sem a coluna `view`, cobra a linha em todo arquivo do modo."""
        problems = self.avaliar_vistas(["| all | A | height | fixed | 50 | t |"],
                                        [measurements(view="a"), self.sem_a("b")], view=False)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_formato_errado_e_uso(self):
        with self.assertRaises(appearance.Usage):
            self.evaluate([], measurements(format="outro"))


class Cli(Base):
    def rodar(self, *args: str) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = appearance.main(list(args))
        return code, output.getvalue()

    def test_medidas_aprovado_e_reprovado(self):
        file = self.dir / "c.md"
        file.write_text(contract(["| all | A | height | fixed | 50 | t |"]), encoding="utf-8")
        ok = self.write_decision("m.json", measurements())
        self.assertEqual(self.rodar("measurements", str(file), str(ok), "--commit", COMMIT),
                         (0, "ok\nresult: approved\n"))
        code, output = self.rodar("measurements", str(file), str(ok), "--commit", "c" * 40)
        self.assertEqual(code, 1)
        self.assertTrue(output.endswith("result: failed\n"))

    def test_uso_errado(self):
        self.assertEqual(self.rodar("outro")[0], 2)
        file = self.dir / "c.md"
        file.write_text("## Context\nnada\n", encoding="utf-8")
        self.assertEqual(self.rodar("contract", str(file))[0], 2)


if __name__ == "__main__":
    unittest.main()
