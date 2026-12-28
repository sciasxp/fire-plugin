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
# Linha `livre` que põe o painel, e com ele os descendentes, no escopo das checagens de integridade.
ESCOPO = "| todos | painel | largura | livre | - | t |"

CONTRATO = """# Contrato X r1
## Context
| modo | elemento | propriedade | classe | valor | fonte |
| --- | --- | --- | --- | --- | --- |
{linhas}

- variantes: {variantes}
## Expectations
- E1: x
## Decisões e lacunas
- gatilho de design: nenhum
{lacunas}
"""


def contrato(linhas: list[str], variantes: str = "-", lacunas: str = "") -> str:
    return CONTRATO.format(linhas="\n".join(linhas), variantes=variantes, lacunas=lacunas)


def com_vista(texto: str) -> str:
    """Põe a coluna `vista` na frente do cabeçalho da tabela; as linhas passam a trazer a vista na 1ª célula."""
    return texto.replace("| modo |", "| vista | modo |", 1).replace("| --- |", "| --- | --- |", 1)


def medidas(**extra) -> dict:
    base = {"formato": "fire-medidas/1", "commit": COMMIT, "plataforma": "ios", "variante": {},
            "tela": {"largura": 400, "altura": 800},
            "area_segura": {"topo": 50, "base": 30, "esquerda": 0, "direita": 0},
            "elementos": {
                "painel": {"frame": [0, 400, 400, 400], "papel": "contêiner"},
                "título": {"frame": [150, 420, 100, 20], "papel": "texto", "pai": "painel", "truncado": False},
                "A": {"frame": [16, 460, 368, 50], "papel": "controle", "pai": "painel", "cor": [13, 166, 84],
                      "fonte": {"tamanho": 16, "peso": "semibold"}},
                "B": {"frame": [16, 526, 368, 50], "papel": "controle", "pai": "painel"},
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
                problemas = appearance.avaliar(texto, sorted(CALIBRACAO.glob(f"{rodada}-medidas-*.json")))
                self.assertEqual(len(problemas), 2, problemas)
                for modo, valor in medido.items():
                    self.assertTrue(any(f"{rodada}-medidas-{modo}.json" in p and "Limpar Seleção | margem inferior"
                                        in p and f"medido {valor}" in p for p in problemas), problemas)

    def test_sobra_corrigida_aprova(self):
        texto = (CALIBRACAO / "contrato.md").read_text(encoding="utf-8")
        arquivos = []
        for arquivo in sorted(CALIBRACAO.glob("r02-medidas-*.json")):
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            sheet = dados["elementos"]["contêiner"]["frame"]
            limpar = dados["elementos"]["Limpar Seleção"]["frame"]
            folga = sheet[1] + sheet[3] - (limpar[1] + limpar[3]) - 45
            for chave, elemento in dados["elementos"].items():
                if chave != "contêiner":
                    elemento["frame"][1] += folga
            arquivos.append(self.gravar(arquivo.name, dados))
        self.assertEqual(appearance.avaliar(texto, arquivos), [])


class CalibracaoVistas(Base):
    """PROJ-202 (4 sheets, iOS; `~/.fire-out/PROJ-202/20261128T123450Z`): a tabela `Aparência` do contract-r5 e
    do contract-r14, recortada com a coluna `vista` pelo bloco de cada sheet, e as medidas das rodadas 01 e 05, com
    `vista` pelo sufixo do nome do arquivo. Sem `vista`, cada linha era cobrada nos arquivos das outras sheets:
    203 "sem medida" dos 216 problemas da r01 e 180 dos 182 da r05."""

    SEM_MEDIDA = re.compile(r"^(?P<arquivo>\S+)\.json: linha \d+ \([^|]+ \| (?P<elemento>[^|]+) \| [^)]*\): sem medida")

    def avaliar_rodada(self, contrato: str, rodada: str) -> list[str]:
        texto = (VISTAS / contrato).read_text(encoding="utf-8")
        return appearance.avaliar(texto, sorted(VISTAS.glob(f"{rodada}-medidas-*.json")))

    def cruzados(self, contrato: str, problemas: list[str]) -> list[str]:
        """Problemas "sem medida" num arquivo de vista diferente da vista da linha."""
        vista_do_elemento: dict[str, str] = {}
        for linha in (VISTAS / contrato).read_text(encoding="utf-8").splitlines()[5:]:
            if linha.startswith("|"):
                partes = [c.strip() for c in linha.strip("|").split("|")]
                vista_do_elemento.setdefault(partes[2].strip('"'), partes[0])
        return [p for p in problemas if (casou := self.SEM_MEDIDA.match(p))
                and casou["arquivo"].rsplit("-", 1)[1] != vista_do_elemento[casou["elemento"]]]

    def test_r01_reprova_a_sobra_e_a_escala_sem_sem_medida_cruzado(self):
        problemas = self.avaliar_rodada("contrato-r5.md", "r01")
        for arquivo in ("r01-medidas-vidro-ios27-iphone17-en-prioridade.json",
                        "r01-medidas-vidro-ios27-iphone17-ptbr-prioridade.json"):
            self.assertTrue(any(p.startswith(f"{arquivo}: linha ") and p.endswith(
                "(vidro | Limpar seleção | margem inferior): medido 68.5, esperado 46.0 ±6.0") for p in problemas),
                problemas)
        for elemento in ("Urgente", "Alta", "Normal", "Baixa"):
            self.assertTrue(any(f"(todos | {elemento} | altura): medido 51." in p and "esperado 54.0 ±2.0" in p
                                for p in problemas), elemento)
        self.assertTrue(any("(todos | anel de progresso | largura): medido 30.7, esperado 32.0 ±1.0" in p
                            for p in problemas), problemas)
        self.assertEqual(self.cruzados("contrato-r5.md", problemas), [])

    def test_r05_sem_alvo_de_toque_e_com_a_tipografia_medida(self):
        """Com a E19 como `alvo mínimo` 42 no vidro, o alvo de 42,2 pt de "Pesquisar" e "Endereço" passa. A
        `tipografia`, que o contract-r6 pôs no lugar de `fonte`, volta a ser medida: duas linhas com valor ilegível
        e duas sem medida nos 4 arquivos da Prioridade, porque o QA não gravou fonte."""
        problemas = self.avaliar_rodada("contrato-r14.md", "r05")
        tipos = sorted((re.search(r"\| ([^|]+) \| tipografia\)", p)[1],
                        "ilegível" if "valor ilegível" in p else "sem medida" if "sem medida" in p else p)
                       for p in problemas)
        self.assertEqual(tipos, [("Limpar seleção", "ilegível"), ("Prioridade", "ilegível"),
                                 *[("Selecionar", "sem medida")] * 4, *[("Urgente", "sem medida")] * 4], problemas)
        self.assertEqual(self.cruzados("contrato-r14.md", problemas), [])

    def test_r02_a_r04_so_reprovam_alvo_de_toque_e_tipografia_sem_fonte(self):
        """Contrato vigente da rodada (r8 na r02, r11 na r03 e na r04; o QA não gravava `vista` nem `fonte`: a `vista`
        veio do sufixo do arquivo). Sem `alvo mínimo` nesses contratos, o alvo de 42,2 pt de "Endereço" e "Pesquisar"
        reprova; a `tipografia`, lida como `fonte`, dá 2 valores ilegíveis e 8 sem medida. São 12 problemas por rodada,
        os mesmos nas três, sem nenhum "sem medida" cruzado entre sheets."""
        for contrato, rodada in (("contrato-r8.md", "r02"), ("contrato-r11.md", "r03"), ("contrato-r11.md", "r04")):
            problemas = self.avaliar_rodada(contrato, rodada)
            alvo = sorted(p.split(": integridade: ")[1].split(":")[0] for p in problemas if ": integridade: " in p)
            tipos = sorted((re.search(r"\| ([^|]+) \| tipografia\)", p)[1],
                            "ilegível" if "valor ilegível" in p else "sem medida" if "sem medida" in p else p)
                           for p in problemas if "tipografia" in p)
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
            appearance.tabela("## Context\n| modo | elemento | propriedade | valor | fonte |\n| - | - | - | - | - |\n")

    def test_classe_invalida(self):
        self.assertIn("classe 'medio'", self.conferir(["| todos | A | altura | medio | 50 | t |"])[0])

    def test_relativo_sem_relacao(self):
        problemas = self.conferir(["| todos | A | margem inferior | relativo | flexível | t |"])
        self.assertIn("relativo sem relação", problemas[0])

    def test_relacao_que_nao_vale_para_a_propriedade(self):
        problemas = self.conferir(["| todos | A | altura | relativo | margem do sistema + 16 | t |"])
        self.assertIn("não vale para 'altura'", problemas[0])

    def test_livre_com_valor(self):
        self.assertIn("livre com valor", self.conferir(["| todos | A | largura | livre | 300 | t |"])[0])

    def test_fixo_ilegivel(self):
        self.assertIn("valor fixo ilegível", self.conferir(["| todos | A | altura | fixo | alto | t |"])[0])

    def test_sem_fonte_exige_lacuna(self):
        linha = ["| todos | A | altura | fixo | sem fonte | - |"]
        self.assertIn("sem fonte", self.conferir(linha)[0])
        self.assertEqual(self.conferir(linha, lacunas="- lacuna aberta: altura de A sem fonte (decide: humano)"), [])

    def test_variantes_ausente(self):
        texto = contrato(["| todos | A | altura | fixo | 50 | t |"]).replace("- variantes: -\n", "")
        self.assertIn("sem a linha `- variantes:`", appearance.conferir_contrato(texto)[0][0])

    def test_modo_da_tabela_fora_das_variantes(self):
        problemas = self.conferir(["| vidro | A | altura | fixo | 50 | t |"], variantes="idioma: pt")
        self.assertIn("modo da tabela fora", problemas[0])

    def test_dimensao_fora_da_lista(self):
        self.assertIn("dimensão 'cor'", self.conferir(["| todos | A | altura | fixo | 50 | t |"], "cor: azul")[0])

    def test_variante_nao_reproduzivel_exige_lacuna(self):
        linha = ["| todos | A | altura | fixo | 50 | t |"]
        self.assertIn("modo não é reproduzível", self.conferir(linha, "modo: x", plataforma="jvm-gradle")[0])
        lacuna = "- lacuna aberta: variante não reproduzível: modo (decide: humano)"
        self.assertEqual(self.conferir(linha, "modo: x", lacuna, plataforma="jvm-gradle"), [])
        self.assertEqual(self.conferir(linha, "idioma: pt, es; fonte: 1.0, 1.3", plataforma="jvm-gradle"), [])

    def test_coluna_vista_e_aceita(self):
        problemas, _ = appearance.conferir_contrato(com_vista(contrato(["| a | todos | A | altura | fixo | 50 | t |"])))
        self.assertEqual(problemas, [])

    def test_alvo_minimo_so_fixo_com_numero(self):
        problemas, _ = appearance.conferir_contrato(contrato(["| todos | painel | alvo mínimo | fixo | 42 ±1 | t |",
                                                             '| todos | painel | alvo mínimo | relativo | igual a "A" | t |']))
        self.assertEqual(len(problemas), 2, problemas)
        self.assertIn("valor fixo ilegível", problemas[0])
        self.assertIn("relação 'igual' não vale para 'alvo mínimo'", problemas[1])

    def test_propriedade_nao_medida_vai_para_a_captura(self):
        problemas, captura = appearance.conferir_contrato(contrato(["| todos | A | forma | fixo | cápsula | t |"]))
        self.assertEqual(problemas, [])
        self.assertIn("pela captura", captura[0])


class Avaliar(Base):
    def test_fixo_numero_faixa_cor_hex_fonte(self):
        linhas = ["| todos | A | altura | fixo | 50 | t |", "| todos | A | largura | fixo | 360–370 | t |",
                  "| todos | A | cor | fixo | (13, 166, 84, 1) | t |", "| todos | A | cor | fixo | #0DA654 | t |",
                  "| todos | A | fonte | fixo | 16 semibold | t |"]
        self.assertEqual(self.avaliar(linhas), [])
        reprovadas = self.avaliar(["| todos | A | altura | fixo | 54 ±2 | t |",
                                   "| todos | A | cor | fixo | (0, 0, 0) | t |",
                                   "| todos | A | fonte | fixo | 17 regular | t |"])
        self.assertEqual(len(reprovadas), 3, reprovadas)
        self.assertIn("medido 50.0, esperado 54.0 ±2.0", reprovadas[0])

    def test_relativos(self):
        linhas = ["| todos | B | altura | relativo | igual a A | t |",
                  "| todos | A | largura | relativo | ocupa a largura disponível com margem 16 | t |",
                  "| todos | B | margem inferior | relativo | margem do sistema + 194 ±1 | t |",
                  "| todos | A | posição | relativo | entre título e B | t |",
                  "| todos | título | posição | relativo | centralizado em painel | t |",
                  "| todos | B | posição | relativo | alinhado a A pela esquerda | t |",
                  "| todos | grupo | posição | relativo | ordem vertical: título, A, B | t |",
                  "| todos | A | espaço até B | fixo | 16 | t |"]
        self.assertEqual(self.avaliar(linhas), [])

    def test_espaco_ate_pelo_eixo_sem_sobreposicao(self):
        """PROJ-307 r08: atualizar de 44 pt no canto, acima do campo de busca da largura da tela, a 11 pt dele."""
        dados = medidas()
        dados["elementos"]["atualizar"] = {"frame": [342, 62, 44, 44], "papel": "controle"}
        dados["elementos"]["campo"] = {"frame": [16, 117, 370, 44], "papel": "controle"}
        self.assertEqual(self.avaliar(["| todos | atualizar | espaço até campo | fixo | 11 ±3 | t |"], dados), [])
        dados["elementos"]["campo"]["frame"] = [16, 107, 370, 44]  # encostado, como nos prints do ajuste
        self.assertIn("medido 1.0, esperado 11.0",
                      self.avaliar(["| todos | atualizar | espaço até campo | fixo | 11 ±3 | t |"], dados)[0])

    def test_relativos_reprovados(self):
        linhas = ["| todos | B | margem inferior | relativo | margem do sistema + 16 | t |",
                  "| todos | grupo | posição | relativo | ordem vertical: B, A | t |",
                  "| todos | título | posição | relativo | entre A e B | t |"]
        self.assertEqual(len(self.avaliar(linhas)), 3)

    def test_area_segura_declarada_no_conteiner(self):
        dados = medidas()
        dados["elementos"]["painel"]["area_segura"] = {"base": 34}
        linha = ["| todos | B | margem inferior | relativo | margem do sistema + 190 ±1 | t |"]
        self.assertEqual(self.avaliar(linha, dados), [])

    def test_cabe_sem_rolar(self):
        dados = medidas()
        dados["elementos"]["painel"]["conteudo"] = [400, 420]
        problemas = self.avaliar(["| todos | painel | conteúdo | relativo | cabe sem rolar | t |"], dados)
        self.assertIn("não cabe", problemas[0])

    def test_sem_medida(self):
        self.assertIn("sem medida", self.avaliar(["| todos | C | altura | fixo | 50 | t |"])[0])

    def test_livre_e_captura_nao_sao_julgadas(self):
        self.assertEqual(self.avaliar(["| todos | A | largura | livre | - | t |",
                                       "| todos | A | forma | fixo | cápsula | t |"]), [])

    def test_integridade(self):
        dados = medidas()
        elementos = dados["elementos"]
        elementos["título"]["truncado"] = True
        elementos["B"]["frame"] = [16, 500, 368, 30]  # sobre A e alvo menor que 44
        elementos["C"] = {"frame": [16, 780, 100, 10], "papel": "imagem", "pai": "painel"}  # na área insegura
        elementos["grabber"] = {"frame": [180, 402, 40, 5], "papel": "sistema"}
        problemas = self.avaliar([ESCOPO], dados)
        self.assertEqual(len(problemas), 4, problemas)
        texto = "\n".join(problemas)
        for trecho in ("título: texto truncado", "A sobreposto a B", "C: fora da área segura", "B: alvo de toque"):
            self.assertIn(trecho, texto)

    def test_area_de_toque_ampliada_nao_e_sobreposicao(self):
        """Sonda Android: o rótulo acima de uma linha clicável do Compose cruza 3,8 dp da área de toque de 48 dp."""
        dados = medidas()
        dados["elementos"]["título"]["frame"] = [16, 420, 100, 43.8]  # até 463,8; A começa em 460
        self.assertEqual(self.avaliar([ESCOPO], dados), [])
        dados["elementos"]["título"]["frame"] = [16, 420, 100, 45]  # 5 de profundidade
        self.assertIn("título sobreposto a A", self.avaliar([ESCOPO], dados)[0])

    def test_texto_sem_truncado(self):
        dados = medidas()
        del dados["elementos"]["título"]["truncado"]
        self.assertIn("sem a medida truncado", self.avaliar([ESCOPO], dados)[0])

    def test_filho_nao_conta_como_sobreposto(self):
        dados = medidas()
        dados["elementos"]["ícone"] = {"frame": [20, 470, 20, 20], "papel": "imagem", "pai": "A"}
        self.assertEqual(self.avaliar([], dados), [])

    def test_commit_e_variantes(self):
        vidro = medidas(variante={"modo": "vidro"})
        outro = medidas(commit="b" * 40, variante={"modo": "nenhum"})
        problemas = self.avaliar(["| vidro | A | altura | fixo | 50 | t |"], [vidro, outro],
                                 variantes="modo: vidro, compatibilidade")
        texto = "\n".join(problemas)
        self.assertIn("commit 'bbbb", texto)
        self.assertIn("modo='nenhum'", texto)
        self.assertIn("variante sem medida: modo=compatibilidade", texto)

    def test_linha_de_modo_sem_arquivo(self):
        problemas = self.avaliar(["| compatibilidade | A | altura | fixo | 50 | t |"],
                                 medidas(variante={"modo": "vidro"}), variantes="modo: vidro, compatibilidade")
        self.assertIn("sem medida em nenhuma variante", "\n".join(problemas))

    def test_alvo_minimo_declarado_no_conteiner(self):
        dados = medidas()
        dados["elementos"]["B"]["frame"] = [16, 526, 368, 42.2]
        self.assertIn("B: alvo de toque 368.0×42.2, mínimo 44.0", self.avaliar([ESCOPO], dados)[0])
        declarado = ["| todos | painel | alvo mínimo | fixo | 42 | t |"]
        self.assertEqual(self.avaliar(declarado, dados), [])
        dados["elementos"]["B"]["frame"] = [16, 526, 368, 40]
        self.assertIn("B: alvo de toque 368.0×40.0, mínimo 42.0", self.avaliar(declarado, dados)[0])

    def test_alvo_minimo_so_vale_no_modo_da_linha(self):
        vidro, compatibilidade = medidas(variante={"modo": "vidro"}), medidas(variante={"modo": "compatibilidade"})
        for dados in (vidro, compatibilidade):
            dados["elementos"]["B"]["frame"] = [16, 526, 368, 42.2]
        problemas = self.avaliar(["| vidro | painel | alvo mínimo | fixo | 42 | t |", ESCOPO],
                                 [vidro, compatibilidade], variantes="modo: vidro, compatibilidade")
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("m1.json: ") and "mínimo 44.0" in problemas[0], problemas)

    def test_integridade_so_no_escopo_da_tabela(self):
        """PROJ-308: rótulo truncado da navegação inferior, fora do que o ticket muda, não reprova."""
        dados = medidas()
        dados["elementos"]["aba"] = {"frame": [0, 740, 100, 20], "papel": "texto", "truncado": True}
        dados["elementos"]["botão pequeno"] = {"frame": [300, 60, 24, 24], "papel": "controle"}
        self.assertEqual(self.avaliar(["| todos | A | altura | fixo | 50 | t |"], dados), [])
        self.assertEqual(self.avaliar([], dados), [])
        dados["elementos"]["aba"]["frame"] = [16, 470, 100, 20]  # agora sobre A, que está no escopo
        self.assertIn("A sobreposto a aba", self.avaliar(["| todos | A | altura | fixo | 50 | t |"], dados)[0])

    def test_nome_e_variante_sem_acento_nem_caixa(self):
        """PROJ-307: o contrato declara `padrão` e o QA grava `padrao`."""
        dados = medidas(variante={"fonte": "padrao", "modo": "Vidro"})
        self.assertEqual(self.avaliar(["| vidro | titulo | altura | fixo | 20 | t |"], dados,
                                      variantes="modo: vidro; fonte: padrão"), [])

    def test_linha_de_grupo_vale_para_cada_membro(self):
        """PROJ-307: a tabela escreve `botão de ícone` para todos os botões de ícone da barra."""
        dados = medidas()
        dados["elementos"]["A"]["grupo"] = dados["elementos"]["B"]["grupo"] = "botão de ícone"
        dados["elementos"]["B"]["frame"] = [16, 526, 368, 40]
        problemas = self.avaliar(["| todos | botão de ícone | altura | fixo | 50 | t |"], dados)
        self.assertEqual(len(problemas), 2, problemas)
        self.assertIn("B: alvo de toque", problemas[0])
        self.assertIn("(todos | B | altura): medido 40.0", problemas[1])

    def test_tipografia_e_medida_como_fonte(self):
        problemas = self.avaliar(["| todos | A | tipografia | fixo | 17 semibold | t |"])
        self.assertEqual(len(problemas), 1, problemas)
        self.assertIn("medido 16 semibold, esperado 17.0 semibold", problemas[0])

    def avaliar_vistas(self, linhas: list[str], dados: list[dict], vista: bool = True) -> list[str]:
        texto = contrato(linhas)
        arquivos = [self.gravar(f"m{d.get('vista', i)}.json", d) for i, d in enumerate(dados)]
        return appearance.avaliar(com_vista(texto) if vista else texto, arquivos, COMMIT)

    def sem_a(self, vista: str) -> dict:
        dados = medidas(vista=vista)
        del dados["elementos"]["A"]
        return dados

    def test_linha_so_vale_para_os_arquivos_da_sua_vista(self):
        arquivos = [medidas(vista="a"), self.sem_a("b")]
        self.assertEqual(self.avaliar_vistas(["| a | todos | A | altura | fixo | 50 | t |",
                                              "| b | todos | B | altura | fixo | 50 | t |"], arquivos), [])
        problemas = self.avaliar_vistas(["| b | todos | A | altura | fixo | 50 | t |",
                                         "| a | todos | B | altura | fixo | 50 | t |"], arquivos)
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_vista_todos_vale_para_todas(self):
        arquivos = [medidas(vista="a"), self.sem_a("b")]
        for vista in ("todos", "-"):
            with self.subTest(vista=vista):
                problemas = self.avaliar_vistas([f"| {vista} | todos | A | altura | fixo | 50 | t |",
                                                 "| a | todos | B | altura | fixo | 50 | t |",
                                                 "| b | todos | B | altura | fixo | 50 | t |"], arquivos)
                self.assertEqual(len(problemas), 1, problemas)
                self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_arquivo_sem_vista_ou_com_vista_fora_da_tabela(self):
        problemas = self.avaliar_vistas(["| a | todos | A | altura | fixo | 50 | t |"],
                                        [medidas(vista="a"), medidas(), medidas(vista="c")])
        texto = "\n".join(problemas)
        self.assertIn("m1.json: sem `vista`, a tabela declara a", texto)
        self.assertIn("mc.json: vista 'c' fora da coluna vista da tabela (a)", texto)
        self.assertEqual(len(problemas), 2, problemas)

    def test_tabela_sem_vista_vale_para_todo_arquivo(self):
        """Compatibilidade: contrato de uma tela só, sem a coluna `vista`, cobra a linha em todo arquivo do modo."""
        problemas = self.avaliar_vistas(["| todos | A | altura | fixo | 50 | t |"],
                                        [medidas(vista="a"), self.sem_a("b")], vista=False)
        self.assertEqual(len(problemas), 1, problemas)
        self.assertTrue(problemas[0].startswith("mb.json: ") and "sem medida" in problemas[0], problemas)

    def test_formato_errado_e_uso(self):
        with self.assertRaises(appearance.Uso):
            self.avaliar([], medidas(formato="outro"))


class Cli(Base):
    def rodar(self, *args: str) -> tuple[int, str]:
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(io.StringIO()):
            codigo = appearance.main(list(args))
        return codigo, saida.getvalue()

    def test_medidas_aprovado_e_reprovado(self):
        arquivo = self.dir / "c.md"
        arquivo.write_text(contrato(["| todos | A | altura | fixo | 50 | t |"]), encoding="utf-8")
        ok = self.gravar("m.json", medidas())
        self.assertEqual(self.rodar("measurements", str(arquivo), str(ok), "--commit", COMMIT),
                         (0, "ok\nresultado: aprovado\n"))
        codigo, saida = self.rodar("measurements", str(arquivo), str(ok), "--commit", "c" * 40)
        self.assertEqual(codigo, 1)
        self.assertTrue(saida.endswith("resultado: reprovado\n"))

    def test_uso_errado(self):
        self.assertEqual(self.rodar("outro")[0], 2)
        arquivo = self.dir / "c.md"
        arquivo.write_text("## Context\nnada\n", encoding="utf-8")
        self.assertEqual(self.rodar("contract", str(arquivo))[0], 2)


if __name__ == "__main__":
    unittest.main()
