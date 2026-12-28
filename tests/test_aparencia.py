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

CONTRATO = """# Contract X r1
## Context
| mode | element | property | class | value | source |
| --- | --- | --- | --- | --- | --- |
{linhas}

- variants: {variantes}
## Expectations
- E1: x
## Decisions and gaps
- design trigger: none
{lacunas}
"""


def contrato(linhas: list[str], variantes: str = "-", lacunas: str = "") -> str:
    return CONTRATO.format(linhas="\n".join(linhas), variantes=variantes, lacunas=lacunas)


def com_vista(texto: str) -> str:
    """Põe a coluna `view` na frente do cabeçalho da tabela; as linhas passam a trazer a vista na 1ª célula."""
    return texto.replace("| mode |", "| view | mode |", 1).replace("| --- |", "| --- | --- |", 1)


def medidas(**extra) -> dict:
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

    def gravar(self, nome: str, dados: dict) -> Path:
        caminho = self.dir / nome
        caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        return caminho

    def avaliar(self, linhas: list[str], dados: dict | list[dict] | None = None, variantes: str = "-",
                commit: str | None = COMMIT) -> list[str]:
        lista = dados if isinstance(dados, list) else [dados or medidas()]
        arquivos = [self.gravar(f"m{i}.json", d) for i, d in enumerate(lista)]
        return appearance.avaliar(contrato(linhas, variantes), arquivos, commit)


class Calibracao(Base):
    """O validador reprova a sobra inferior nas rodadas 01 e 02, aprova o que o QA aprovou e não reprova nada
    pela diferença de largura entre o protótipo (370 pt) e o simulador (402 pt)."""

    def test_contrato_reescrito_passa_na_conferencia(self):
        problemas, captura = appearance.conferir_contrato((CALIBRACAO / "contrato.md").read_text(encoding="utf-8"),
                                                         "ios-simulator")
        self.assertEqual(problemas, [])
        self.assertEqual(len(captura), 7)

    def test_rodadas_reprovam_so_a_sobra_inferior(self):
        texto = (CALIBRACAO / "contrato.md").read_text(encoding="utf-8")
        for rodada, medido in (("r01", {"compatibilidade": "110.3", "vidro": "105.9"}),
                               ("r02", {"compatibilidade": "68.3", "vidro": "65.6"})):
            with self.subTest(rodada=rodada):
                problemas = appearance.avaliar(texto, sorted(CALIBRACAO.glob(f"{rodada}-measurements-*.json")))
                self.assertEqual(len(problemas), 2, problemas)
                for modo, valor in medido.items():
                    self.assertTrue(any(f"{rodada}-measurements-{modo}.json" in p and "Limpar Seleção | bottom margin"
                                        in p and f"medido {valor}" in p for p in problemas), problemas)

    def test_sobra_corrigida_aprova(self):
        texto = (CALIBRACAO / "contrato.md").read_text(encoding="utf-8")
        arquivos = []
        for arquivo in sorted(CALIBRACAO.glob("r02-measurements-*.json")):
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            sheet = dados["elements"]["container"]["frame"]
            limpar = dados["elements"]["Limpar Seleção"]["frame"]
            folga = sheet[1] + sheet[3] - (limpar[1] + limpar[3]) - 45
            for chave, elemento in dados["elements"].items():
                if chave != "container":
                    elemento["frame"][1] += folga
            arquivos.append(self.gravar(arquivo.name, dados))
        self.assertEqual(appearance.avaliar(texto, arquivos), [])


class CalibracaoVistas(Base):
    """PROJ-202 (4 sheets, iOS; `~/.fire-out/PROJ-202/20261128T123450Z`): a tabela `Appearance` do contract-r5 e
    do contract-r14, recortada com a coluna `view` pelo bloco de cada sheet, e as medidas das rodadas 01 e 05, com
    `view` pelo sufixo do nome do arquivo. Sem `view`, cada linha era cobrada nos arquivos das outras sheets:
    203 "sem medida" dos 216 problemas da r01 e 180 dos 182 da r05."""

    SEM_MEDIDA = re.compile(r"^(?P<arquivo>\S+)\.json: linha \d+ \([^|]+ \| (?P<element>[^|]+) \| [^)]*\): sem medida")

    def avaliar_rodada(self, contrato: str, rodada: str) -> list[str]:
        texto = (VISTAS / contrato).read_text(encoding="utf-8")
        return appearance.avaliar(texto, sorted(VISTAS.glob(f"{rodada}-measurements-*.json")))

    def cruzados(self, contrato: str, problemas: list[str]) -> list[str]:
        """Problemas "sem medida" num arquivo de vista diferente da vista da linha."""
        vista_do_elemento: dict[str, str] = {}
        for linha in (VISTAS / contrato).read_text(encoding="utf-8").splitlines()[5:]:
            if linha.startswith("|"):
                partes = [c.strip() for c in linha.strip("|").split("|")]
                vista_do_elemento.setdefault(partes[2].strip('"'), partes[0])
        return [p for p in problemas if (casou := self.SEM_MEDIDA.match(p))
                and casou["arquivo"].rsplit("-", 1)[1] != vista_do_elemento[casou["element"]]]

    def test_r01_reprova_a_sobra_e_a_escala_sem_sem_medida_cruzado(self):
        problemas = self.avaliar_rodada("contrato-r5.md", "r01")
        for arquivo in ("r01-measurements-vidro-ios27-iphone17-en-prioridade.json",
                        "r01-measurements-vidro-ios27-iphone17-ptbr-prioridade.json"):
            self.assertTrue(any(p.startswith(f"{arquivo}: linha ") and p.endswith(
                "(vidro | Limpar seleção | bottom margin): medido 68.5, esperado 46.0 ±6.0") for p in problemas),
                problemas)
        for elemento in ("Urgente", "Alta", "Normal", "Baixa"):
            self.assertTrue(any(f"(all | {elemento} | height): medido 51." in p and "esperado 54.0 ±2.0" in p
                                for p in problemas), elemento)
        self.assertTrue(any("(all | anel de progresso | width): medido 30.7, esperado 32.0 ±1.0" in p
                            for p in problemas), problemas)
        self.assertEqual(self.cruzados("contrato-r5.md", problemas), [])

    def test_r05_sem_alvo_de_toque_e_com_a_tipografia_medida(self):
        """Com a E19 como `minimum target` 42 no vidro, o alvo de 42,2 pt de "Pesquisar" e "Endereço" passa. A
        `typography`, que o contract-r6 pôs no lugar de `font`, volta a ser medida: duas linhas com valor ilegível
        e duas sem medida nos 4 arquivos da Prioridade, porque o QA não gravou fonte."""
        problemas = self.avaliar_rodada("contrato-r14.md", "r05")
        tipos = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                        "ilegível" if "valor ilegível" in p else "sem medida" if "sem medida" in p else p)
                       for p in problemas)
        self.assertEqual(tipos, [("Limpar seleção", "ilegível"), ("Prioridade", "ilegível"),
                                 *[("Selecionar", "sem medida")] * 4, *[("Urgente", "sem medida")] * 4], problemas)
        self.assertEqual(self.cruzados("contrato-r14.md", problemas), [])

    def test_r02_a_r04_so_reprovam_alvo_de_toque_e_tipografia_sem_fonte(self):
        """Contrato vigente da rodada (r8 na r02, r11 na r03 e na r04; o QA não gravava `view` nem `source`: a `view`
        veio do sufixo do arquivo). Sem `minimum target` nesses contratos, o alvo de 42,2 pt de "Endereço" e "Pesquisar"
        reprova; a `typography`, lida como `font`, dá 2 valores ilegíveis e 8 sem medida. São 12 problemas por rodada,
        os mesmos nas três, sem nenhum "sem medida" cruzado entre sheets."""
        for contrato, rodada in (("contrato-r8.md", "r02"), ("contrato-r11.md", "r03"), ("contrato-r11.md", "r04")):
            problemas = self.avaliar_rodada(contrato, rodada)
            alvo = sorted(p.split(": integridade: ")[1].split(":")[0] for p in problemas if ": integridade: " in p)
            tipos = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                            "ilegível" if "valor ilegível" in p else "sem medida" if "sem medida" in p else p)
                           for p in problemas if "typography" in p)
            self.assertEqual(alvo, ["Endereço", "Pesquisar"], (rodada, problemas))
            self.assertEqual(tipos, [("Limpar seleção", "ilegível"), ("Prioridade", "ilegível"),
                                     *[("Selecionar", "sem medida")] * 4, *[("Urgente", "sem medida")] * 4],
                             (rodada, problemas))
            self.assertEqual(len(problemas), 12, (rodada, problemas))
            self.assertEqual(self.cruzados(contrato, problemas), [])


class ConferirContrato(unittest.TestCase):
    def conferir(self, linhas, variantes="-", lacunas="", plataforma=None):
        return appearance.conferir_contrato(contrato(linhas, variantes, lacunas), plataforma)[0]

    def test_sem_coluna_classe_e_uso(self):
        with self.assertRaises(appearance.Uso):
            appearance.tabela("## Context\n| mode | element | property | value | font |\n| - | - | - | - | - |\n")

    def test_classe_invalida(self):
        self.assertIn("classe 'medio'", self.conferir(["| all | A | height | medio | 50 | t |"])[0])

    def test_relativo_sem_relacao(self):
        problemas = self.conferir(["| all | A | bottom margin | relative | flexível | t |"])
        self.assertIn("relativo sem relação", problemas[0])

    def test_relacao_que_nao_vale_para_a_propriedade(self):
        problemas = self.conferir(["| all | A | height | relative | system margin + 16 | t |"])
        self.assertIn("não vale para 'height'", problemas[0])

    def test_livre_com_valor(self):
        self.assertIn("livre com valor", self.conferir(["| all | A | width | free | 300 | t |"])[0])

    def test_fixo_ilegivel(self):
        self.assertIn("valor fixo ilegível", self.conferir(["| all | A | height | fixed | alto | t |"])[0])

    def test_sem_fonte_exige_lacuna(self):
        linha = ["| all | A | height | fixed | no source | - |"]
        self.assertIn("valor sem fonte sem `open gap`", self.conferir(linha)[0])
        self.assertEqual(self.conferir(linha, lacunas="- open gap: altura de A sem fonte (decides: human)"), [])

    def test_variantes_ausente(self):
        texto = contrato(["| all | A | height | fixed | 50 | t |"]).replace("- variants: -\n", "")
        self.assertIn("sem a linha `- variants:`", appearance.conferir_contrato(texto)[0][0])

    def test_modo_da_tabela_fora_das_variantes(self):
        problemas = self.conferir(["| vidro | A | height | fixed | 50 | t |"], variantes="language: pt")
        self.assertIn("modo da tabela fora", problemas[0])

    def test_dimensao_fora_da_lista(self):
        self.assertIn("dimensão 'color'", self.conferir(["| all | A | height | fixed | 50 | t |"], "color: azul")[0])

    def test_variante_nao_reproduzivel_exige_lacuna(self):
        linha = ["| all | A | height | fixed | 50 | t |"]
        self.assertIn("mode não é reproduzível", self.conferir(linha, "mode: x", plataforma="jvm-gradle")[0])
        lacuna = "- open gap: variant not reproducible: mode (decides: human)"
        self.assertEqual(self.conferir(linha, "mode: x", lacuna, plataforma="jvm-gradle"), [])
        self.assertEqual(self.conferir(linha, "language: pt, es; font: 1.0, 1.3", plataforma="jvm-gradle"), [])

    def test_coluna_vista_e_aceita(self):
        problemas, _ = appearance.conferir_contrato(com_vista(contrato(["| a | all | A | height | fixed | 50 | t |"])))
        self.assertEqual(problemas, [])

    def test_alvo_minimo_so_fixo_com_numero(self):
        problemas, _ = appearance.conferir_contrato(contrato(["| all | painel | minimum target | fixed | 42 ±1 | t |",
                                                             '| all | painel | minimum target | relative | equal to "A" | t |']))
        self.assertEqual(len(problemas), 2, problemas)
        self.assertIn("valor fixo ilegível", problemas[0])
        self.assertIn("relação 'equal' não vale para 'minimum target'", problemas[1])

    def test_propriedade_nao_medida_vai_para_a_captura(self):
        problemas, captura = appearance.conferir_contrato(contrato(["| all | A | forma | fixed | cápsula | t |"]))
        self.assertEqual(problemas, [])
        self.assertIn("pela captura", captura[0])


class Avaliar(Base):
    def test_fixo_numero_faixa_cor_hex_fonte(self):
        linhas = ["| all | A | height | fixed | 50 | t |", "| all | A | width | fixed | 360–370 | t |",
                  "| all | A | color | fixed | (13, 166, 84, 1) | t |", "| all | A | color | fixed | #0DA654 | t |",
                  "| all | A | font | fixed | 16 semibold | t |"]
        self.assertEqual(self.avaliar(linhas), [])
        reprovadas = self.avaliar(["| all | A | height | fixed | 54 ±2 | t |",
                                   "| all | A | color | fixed | (0, 0, 0) | t |",
                                   "| all | A | font | fixed | 17 regular | t |"])
        self.assertEqual(len(reprovadas), 3, reprovadas)
        self.assertIn("medido 50.0, esperado 54.0 ±2.0", reprovadas[0])

    def test_relativos(self):
        linhas = ["| all | B | height | relative | equal to A | t |",
                  "| all | A | width | relative | fills available width with margin 16 | t |",
                  "| all | B | bottom margin | relative | system margin + 194 ±1 | t |",
                  "| all | A | position | relative | between título and B | t |",
                  "| all | título | position | relative | centered in painel | t |",
                  "| all | B | position | relative | aligned to A by left | t |",
                  "| all | group | position | relative | vertical order: título, A, B | t |",
                  "| all | A | space to B | fixed | 16 | t |"]
        self.assertEqual(self.avaliar(linhas), [])

    def test_espaco_ate_pelo_eixo_sem_sobreposicao(self):
        """PROJ-307 r08: atualizar de 44 pt no canto, acima do campo de busca da largura da tela, a 11 pt dele."""
        dados = medidas()
        dados["elements"]["atualizar"] = {"frame": [342, 62, 44, 44], "role": "control"}
        dados["elements"]["campo"] = {"frame": [16, 117, 370, 44], "role": "control"}
        self.assertEqual(self.avaliar(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], dados), [])
        dados["elements"]["campo"]["frame"] = [16, 107, 370, 44]  # encostado, como nos prints do ajuste
        self.assertIn("medido 1.0, esperado 11.0",
                      self.avaliar(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], dados)[0])

    def test_relativos_reprovados(self):
        linhas = ["| all | B | bottom margin | relative | system margin + 16 | t |",
                  "| all | group | position | relative | vertical order: B, A | t |",
                  "| all | título | position | relative | between A and B | t |"]
        self.assertEqual(len(self.avaliar(linhas)), 3)

    def test_area_segura_declarada_no_conteiner(self):
        dados = medidas()
        dados["elements"]["painel"]["safe_area"] = {"bottom": 34}
        linha = ["| all | B | bottom margin | relative | system margin + 190 ±1 | t |"]
        self.assertEqual(self.avaliar(linha, dados), [])

    def test_cabe_sem_rolar(self):
        dados = medidas()
        dados["elements"]["painel"]["content"] = [400, 420]
        problemas = self.avaliar(["| all | painel | content | relative | fits without scrolling | t |"], dados)
        self.assertIn("não cabe", problemas[0])

    def test_sem_medida(self):
        self.assertIn("sem medida", self.avaliar(["| all | C | height | fixed | 50 | t |"])[0])

    def test_livre_e_captura_nao_sao_julgadas(self):
        self.assertEqual(self.avaliar(["| all | A | width | free | - | t |",
                                       "| all | A | forma | fixed | cápsula | t |"]), [])

    def test_integridade(self):
        dados = medidas()
        elementos = dados["elements"]
        elementos["título"]["truncated"] = True
        elementos["B"]["frame"] = [16, 500, 368, 30]  # sobre A e alvo menor que 44
        elementos["C"] = {"frame": [16, 780, 100, 10], "role": "image", "parent": "painel"}  # na área insegura
        elementos["grabber"] = {"frame": [180, 402, 40, 5], "role": "system"}
        problemas = self.avaliar([ESCOPO], dados)
        self.assertEqual(len(problemas), 4, problemas)
        texto = "\n".join(problemas)
        for trecho in ("título: texto truncado", "A sobreposto a B", "C: fora da área segura", "B: alvo de toque"):
            self.assertIn(trecho, texto)

    def test_area_de_toque_ampliada_nao_e_sobreposicao(self):
        """Sonda Android: o rótulo acima de uma linha clicável do Compose cruza 3,8 dp da área de toque de 48 dp."""
        dados = medidas()
        dados["elements"]["título"]["frame"] = [16, 420, 100, 43.8]  # até 463,8; A começa em 460
        self.assertEqual(self.avaliar([ESCOPO], dados), [])
        dados["elements"]["título"]["frame"] = [16, 420, 100, 45]  # 5 de profundidade
        self.assertIn("título sobreposto a A", self.avaliar([ESCOPO], dados)[0])

    def test_texto_sem_truncado(self):
        dados = medidas()
        del dados["elements"]["título"]["truncated"]
        self.assertIn("sem a medida truncado", self.avaliar([ESCOPO], dados)[0])

    def test_filho_nao_conta_como_sobreposto(self):
        dados = medidas()
        dados["elements"]["ícone"] = {"frame": [20, 470, 20, 20], "role": "image", "parent": "A"}
        self.assertEqual(self.avaliar([], dados), [])

    def test_commit_e_variantes(self):
        vidro = medidas(variant={"mode": "vidro"})
        outro = medidas(commit="b" * 40, variant={"mode": "none"})
        problemas = self.avaliar(["| vidro | A | height | fixed | 50 | t |"], [vidro, outro],
                                 variantes="mode: vidro, compatibilidade")
        texto = "\n".join(problemas)
        self.assertIn("commit 'bbbb", texto)
        self.assertIn("mode='none'", texto)
        self.assertIn("variante sem medida: mode=compatibilidade", texto)

    def test_linha_de_modo_sem_arquivo(self):
        problemas = self.avaliar(["| compatibilidade | A | height | fixed | 50 | t |"],
                                 medidas(variant={"mode": "vidro"}), variantes="mode: vidro, compatibilidade")
        self.assertIn("sem medida em nenhuma variante", "\n".join(problemas))

    def test_alvo_minimo_declarado_no_conteiner(self):
        dados = medidas()
        dados["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        self.assertIn("B: alvo de toque 368.0×42.2, mínimo 44.0", self.avaliar([ESCOPO], dados)[0])
        declarado = ["| all | painel | minimum target | fixed | 42 | t |"]
        self.assertEqual(self.avaliar(declarado, dados), [])
        dados["elements"]["B"]["frame"] = [16, 526, 368, 40]
        self.assertIn("B: alvo de toque 368.0×40.0, mínimo 42.0", self.avaliar(declarado, dados)[0])

    def test_alvo_minimo_so_vale_no_modo_da_linha(self):
        vidro, compatibilidade = medidas(variant={"mode": "vidro"}), medidas(variant={"mode": "compatibilidade"})
        for dados in (vidro, compatibilidade):
            dados["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        problemas = self.avaliar(["| vidro | painel | minimum target | fixed | 42 | t |", ESCOPO],
                                 [vidro, compatibilidade], variantes="mode: vidro, compatibilidade")
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("m1.json: ") and "mínimo 44.0" in problemas[0], problemas)

    def test_integridade_so_no_escopo_da_tabela(self):
        """PROJ-308: rótulo truncado da navegação inferior, fora do que o ticket muda, não reprova."""
        dados = medidas()
        dados["elements"]["aba"] = {"frame": [0, 740, 100, 20], "role": "text", "truncated": True}
        dados["elements"]["botão pequeno"] = {"frame": [300, 60, 24, 24], "role": "control"}
        self.assertEqual(self.avaliar(["| all | A | height | fixed | 50 | t |"], dados), [])
        self.assertEqual(self.avaliar([], dados), [])
        dados["elements"]["aba"]["frame"] = [16, 470, 100, 20]  # agora sobre A, que está no escopo
        self.assertIn("A sobreposto a aba", self.avaliar(["| all | A | height | fixed | 50 | t |"], dados)[0])

    def test_nome_e_variante_sem_acento_nem_caixa(self):
        """PROJ-307: o contrato declara `padrão` e o QA grava `padrao`."""
        dados = medidas(variant={"font": "padrao", "mode": "Vidro"})
        self.assertEqual(self.avaliar(["| vidro | titulo | height | fixed | 20 | t |"], dados,
                                      variantes="mode: vidro; font: padrão"), [])

    def test_linha_de_grupo_vale_para_cada_membro(self):
        """PROJ-307: a tabela escreve `botão de ícone` para todos os botões de ícone da barra."""
        dados = medidas()
        dados["elements"]["A"]["group"] = dados["elements"]["B"]["group"] = "botão de ícone"
        dados["elements"]["B"]["frame"] = [16, 526, 368, 40]
        problemas = self.avaliar(["| all | botão de ícone | height | fixed | 50 | t |"], dados)
        self.assertEqual(len(problemas), 2, problemas)
        self.assertIn("B: alvo de toque", problemas[0])
        self.assertIn("(all | B | height): medido 40.0", problemas[1])

    def test_tipografia_e_medida_como_fonte(self):
        problemas = self.avaliar(["| all | A | typography | fixed | 17 semibold | t |"])
        self.assertEqual(len(problemas), 1, problemas)
        self.assertIn("medido 16 semibold, esperado 17.0 semibold", problemas[0])

    def avaliar_vistas(self, linhas: list[str], dados: list[dict], vista: bool = True) -> list[str]:
        texto = contrato(linhas)
        arquivos = [self.gravar(f"m{d.get('view', i)}.json", d) for i, d in enumerate(dados)]
        return appearance.avaliar(com_vista(texto) if vista else texto, arquivos, COMMIT)

    def sem_a(self, vista: str) -> dict:
        dados = medidas(view=vista)
        del dados["elements"]["A"]
        return dados

    def test_linha_so_vale_para_os_arquivos_da_sua_vista(self):
        arquivos = [medidas(view="a"), self.sem_a("b")]
        self.assertEqual(self.avaliar_vistas(["| a | all | A | height | fixed | 50 | t |",
                                              "| b | all | B | height | fixed | 50 | t |"], arquivos), [])
        problemas = self.avaliar_vistas(["| b | all | A | height | fixed | 50 | t |",
                                         "| a | all | B | height | fixed | 50 | t |"], arquivos)
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_vista_todos_vale_para_todas(self):
        arquivos = [medidas(view="a"), self.sem_a("b")]
        for vista in ("all", "-"):
            with self.subTest(vista=vista):
                problemas = self.avaliar_vistas([f"| {vista} | all | A | height | fixed | 50 | t |",
                                                 "| a | all | B | height | fixed | 50 | t |",
                                                 "| b | all | B | height | fixed | 50 | t |"], arquivos)
                self.assertEqual(len(problemas), 1, problemas)
                self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_arquivo_sem_vista_ou_com_vista_fora_da_tabela(self):
        problemas = self.avaliar_vistas(["| a | all | A | height | fixed | 50 | t |"],
                                        [medidas(view="a"), medidas(), medidas(view="c")])
        texto = "\n".join(problemas)
        self.assertIn("m1.json: sem `view`, a tabela declara a", texto)
        self.assertIn("mc.json: vista 'c' fora da coluna vista da tabela (a)", texto)
        self.assertEqual(len(problemas), 2, problemas)

    def test_tabela_sem_vista_vale_para_todo_arquivo(self):
        """Compatibilidade: contrato de uma tela só, sem a coluna `view`, cobra a linha em todo arquivo do modo."""
        problemas = self.avaliar_vistas(["| all | A | height | fixed | 50 | t |"],
                                        [medidas(view="a"), self.sem_a("b")], vista=False)
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_formato_errado_e_uso(self):
        with self.assertRaises(appearance.Uso):
            self.avaliar([], medidas(format="outro"))


class Cli(Base):
    def rodar(self, *args: str) -> tuple[int, str]:
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(io.StringIO()):
            codigo = appearance.main(list(args))
        return codigo, saida.getvalue()

    def test_medidas_aprovado_e_reprovado(self):
        arquivo = self.dir / "c.md"
        arquivo.write_text(contrato(["| all | A | height | fixed | 50 | t |"]), encoding="utf-8")
        ok = self.gravar("m.json", medidas())
        self.assertEqual(self.rodar("measurements", str(arquivo), str(ok), "--commit", COMMIT),
                         (0, "ok\nresult: approved\n"))
        codigo, saida = self.rodar("measurements", str(arquivo), str(ok), "--commit", "c" * 40)
        self.assertEqual(codigo, 1)
        self.assertTrue(saida.endswith("result: failed\n"))

    def test_uso_errado(self):
        self.assertEqual(self.rodar("outro")[0], 2)
        arquivo = self.dir / "c.md"
        arquivo.write_text("## Context\nnada\n", encoding="utf-8")
        self.assertEqual(self.rodar("contract", str(arquivo))[0], 2)


if __name__ == "__main__":
    unittest.main()
