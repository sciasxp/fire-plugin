#!/usr/bin/env python3
"""Aceite visual do Fire: confere a tabela `Aparência` do contrato e a calcula sobre as medidas da tela real.

Uso: python3 appearance.py contract <contract.md> [--platform <id>]
     python3 appearance.py measurements <contract.md> <medidas.json>... [--commit <SHA>]

`contrato`, no gate de contrato de ticket visual: a tabela `Aparência` de `## Context` tem as colunas
`| modo | elemento | propriedade | classe | valor | fonte |`, com `| vista |` na frente quando o ticket tem mais de
uma tela (sheet, diálogo); toda linha tem classe `fixo`, `relativo` ou `livre`;
`fixo` de propriedade medida tem valor legível; `relativo` tem uma relação da lista fechada; `livre` tem valor `-`;
valor `sem fonte` tem `lacuna aberta`; `alvo mínimo` é `fixo` com um número; `tipografia` vale como `fonte`. A linha `- variantes:` de `## Context` existe, usa só dimensões da lista e
cobre cada modo da tabela. Com `--platform`, cada dimensão declarada é reproduzível pela plataforma (linha
`- variantes reproduzíveis:` de `## Validação visual` em `plataformas/<id>.md`) ou tem a linha
`- lacuna aberta: variante não reproduzível: <dimensão> ...`. Imprime as linhas que o QA julga pela captura
(propriedade fora da lista medida) como `pela captura: ...`, sem reprovar.

`medidas`, sobre os arquivos `fire-medidas/1` que o QA grava por variante: calcula cada linha `fixo` e
`relativo` em cada arquivo da variante a que ela se aplica (`modo` igual ao da variante, ou `todos`; com a coluna
`vista`, só nos arquivos da vista da linha, e `todos` ou `-` valem para todas), as
checagens de integridade (texto truncado, sobreposição de mais de 4 pt/dp, fora da área segura, alvo de toque abaixo do
mínimo da plataforma ou do `alvo mínimo` que a tabela declara no contêiner) e a cobertura das
variantes declaradas. A integridade só julga o escopo do ticket: os elementos que as linhas do arquivo citam, com
os descendentes; sobreposição conta quando um dos dois está no escopo, e defeito anterior fora dele não reprova
. Elemento, modo, vista e valor de variante são comparados sem acento nem caixa (`padrão` = `padrao`).
O elemento da linha é a chave do arquivo ou, sem ela, um `grupo`: a linha vale para cada membro. Com `--commit`, cada arquivo precisa ter esse `commit`.

Saída: uma linha por problema, ou `ok`, e por último `resultado: aprovado|reprovado`. Sai com 0 (aprovado),
1 (reprovado) ou 2 (uso errado, arquivo ilegível ou contrato sem a coluna `classe`). Não grava nada.

Formato `fire-medidas/1` (JSON; medidas em pt no iOS e dp no Android, coordenadas da janela, origem no topo
à esquerda; cores sRGB 0–255):

    {"formato": "fire-medidas/1", "commit": "<SHA>", "plataforma": "ios|android",
     "variante": {"modo": "vidro", "sistema": "iOS 27.2"}, "vista": "<tela>", "captura": "evidence/rNN-<nome>.png",
     "tela": {"largura": 402, "altura": 874},
     "area_segura": {"topo": 62, "base": 34, "esquerda": 0, "direita": 0},
     "elementos": {"<nome>": {"frame": [x, y, largura, altura], "papel": "contêiner|controle|texto|imagem|sistema",
                              "pai": "<nome>", "cor": [r, g, b], "cor_texto": [r, g, b], "raio": 25,
                              "fonte": {"tamanho": 16, "peso": "semibold"}, "truncado": false,
                              "conteudo": [largura, altura], "grupo": "<categoria>"}}}

`vista` é a tela medida no arquivo, com o nome que ela tem na coluna `vista` da tabela; quando a tabela tem a
coluna, todo arquivo precisa de uma vista dela. Sem a coluna, a tabela é de uma tela só e o campo é opcional.
`pai` é o contêiner do elemento (sem ele, a tela). O contêiner pode trazer `area_segura` própria, o inset que o
sistema informa à view (`safeAreaInsets`, `WindowInsets`); sem ela, vale a parte do contêiner fora da área segura
da tela. `papel: sistema` (grabber, barra de status) fica fora das
checagens. Elemento `texto` precisa de `truncado`; `conteudo` é o tamanho do conteúdo rolável. `grupo`, opcional, é
a categoria que a tabela usa como elemento (`botão de ícone`, `cápsula de ação`)."""
from __future__ import annotations

import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

PLATAFORMAS = Path(__file__).resolve().parents[1] / "plataformas"
FORMATO = "fire-medidas/1"
CLASSES = ("fixo", "relativo", "livre")
DIMENSOES = ("modo", "sistema", "tela", "fonte", "idioma", "tema")
COLUNAS = ["modo", "elemento", "propriedade", "classe", "valor", "fonte"]
PAPEIS = ("contêiner", "controle", "texto", "imagem", "sistema")
ALVO_MINIMO = {"ios": 44.0, "android": 48.0}
TOL_GEOMETRIA, TOL_COR, TOL_FONTE, FOLGA = 1.0, 2.0, 0.5, 0.5
# Profundidade mínima de sobreposição: a área de toque ampliada até o mínimo da plataforma (Compose, 48 dp) e a
# caixa de linha do texto passam até 4 dp por cima do vizinho sem sobreposição visível (sonda Android, 27/11/2026).
SOBREPOSICAO = 4.0
LADOS = {"superior": "topo", "inferior": "base", "esquerda": "esquerda", "direita": "direita"}
TODOS = ("todos", "-")

NOME = r'(?:"[^"]+"|“[^”]+”|`[^`]+`|[^"“`]+?)'
TOL = r"(?:\s*±\s*(?P<tol>\d+(?:[.,]\d+)?))?"
NUM = r"\d+(?:[.,]\d+)?"
VALOR_NUMERO = re.compile(rf"≈?\s*(?P<v>{NUM})\s*(?:pt|dp|px)?{TOL}")
VALOR_FAIXA = re.compile(rf"≈?\s*(?P<a>{NUM})\s*[–-]\s*(?P<b>{NUM})\s*(?:pt|dp|px)?")
VALOR_COR = re.compile(rf"(?:rgb|sRGB)?\s*\(\s*(?P<r>\d+)\s*,\s*(?P<g>\d+)\s*,\s*(?P<b>\d+)\s*(?:,\s*[\d.]+\s*)?\){TOL}"
                       rf"|#(?P<hex>[0-9A-Fa-f]{{6}}){TOL.replace('tol', 'tolh')}")
VALOR_FONTE = re.compile(rf"(?P<v>{NUM})\s*(?:pt|sp|dp)?\s+(?P<peso>[a-z]+)")
RELACOES = (
    ("igual", re.compile(rf"igual a (?P<b>{NOME}){TOL}")),
    ("sistema", re.compile(rf"margem do sistema(?:\s*\+\s*(?P<n>{NUM}))?{TOL}")),
    ("entre", re.compile(rf"entre (?P<a>{NOME}) e (?P<b>{NOME})")),
    ("alinhado", re.compile(rf"alinhado a (?P<b>{NOME}) pel[ao] (?P<lado>esquerda|direita|topo|base){TOL}")),
    ("centralizado", re.compile(rf"centralizado em (?P<b>{NOME})(?P<vertical> na vertical)?{TOL}")),
    ("ordem", re.compile(r"ordem (?P<eixo>vertical|horizontal): (?P<lista>.+)")),
    ("largura", re.compile(rf"ocupa a largura disponível(?: com margem (?P<n>{NUM}))?{TOL}")),
    ("cabe", re.compile(r"cabe sem rolar")),
)
# propriedade -> relações aceitas
PROPRIEDADES = {
    "largura": ("igual", "largura"), "altura": ("igual",),
    **{f"margem {lado}": ("igual", "sistema") for lado in LADOS},
    "espaço até": ("igual",), "cor": ("igual",), "cor do texto": ("igual",), "raio": ("igual",),
    "fonte": ("igual",), "posição": ("entre", "alinhado", "centralizado", "ordem"), "conteúdo": ("cabe",),
    "alvo mínimo": (),
}
# `tipografia` é a mesma propriedade que `fonte`: renomeada, a linha escapava da medida .
APELIDOS = {"tipografia": "fonte"}
LACUNA_VARIANTE = re.compile(r"^- lacuna aberta: variante não reproduzível: (\w+)", re.M)
LACUNA = re.compile(r"^- lacuna aberta: (.+)$", re.M)


class Uso(Exception):
    pass


def numero(texto: str) -> float:
    return float(texto.replace(",", "."))


def nome(texto: str) -> str:
    return texto.strip().strip('"“”`').strip()


def normal(texto: str | None) -> str:
    """Forma de comparação de nomes e valores: sem acento, sem caixa e com espaços simples (`padrão` = `padrao`)."""
    decomposto = unicodedata.normalize("NFKD", nome(texto or ""))
    return " ".join("".join(c for c in decomposto if not unicodedata.combining(c)).casefold().split())


def secao(texto: str, titulo: str) -> str:
    partes = re.split(rf"^## {re.escape(titulo)}\s*$", texto, maxsplit=1, flags=re.M)
    return partes[1].split("\n## ", 1)[0] if len(partes) == 2 else ""


def propriedade_base(prop: str) -> tuple[str, str | None]:
    """`espaço até "B"` -> (`espaço até`, `B`); demais -> (prop, None)."""
    if casou := re.fullmatch(rf"espaço até (?P<b>{NOME})", prop, re.I):
        return "espaço até", nome(casou["b"])
    return APELIDOS.get(prop.lower(), prop.lower()), None


class Linha:
    def __init__(self, numero_linha: int, celulas: list[str]):
        self.n = numero_linha
        self.vista = celulas[0] if len(celulas) > len(COLUNAS) else None
        self.modo, self.elemento, self.propriedade, self.classe, self.valor, self.fonte = celulas[-len(COLUNAS):]
        self.elemento = nome(self.elemento)
        self.base, self.alvo = propriedade_base(self.propriedade)

    def __str__(self) -> str:
        return f"linha {self.n} ({self.modo} | {self.elemento} | {self.propriedade})"

    def aplica(self, modo: str | None, vista: str | None = None) -> bool:
        return (normal(self.modo) in TODOS or normal(self.modo) == normal(modo)) and (
            self.vista is None or normal(self.vista) in TODOS or normal(self.vista) == normal(vista))

    def medida(self) -> bool:
        return self.base in PROPRIEDADES


def celulas(linha: str) -> list[str]:
    return [c.strip().strip("`").strip() if c.strip().startswith("`") and c.strip().endswith("`") else c.strip()
            for c in linha.strip().strip("|").split("|")]


def tabela(contrato: str) -> list[Linha]:
    """Linhas da tabela `Aparência` com a coluna `classe`; levanta `Uso` sem ela."""
    contexto = secao(contrato, "Context")
    linhas = contexto.splitlines()
    for i, linha in enumerate(linhas):
        cabecalho = [c.lower() for c in celulas(linha)]
        if linha.strip().startswith("|") and cabecalho in (COLUNAS, ["vista", *COLUNAS]):
            achadas: list[Linha] = []
            for j, outra in enumerate(linhas[i + 1:], start=i + 2):
                if not outra.strip().startswith("|"):
                    break
                partes = celulas(outra)
                if all(set(p) <= set("-: ") for p in partes):
                    continue
                if len(partes) != len(cabecalho):
                    raise Uso(f"tabela Aparência: linha {j} com {len(partes)} colunas, esperado {len(cabecalho)}")
                achadas.append(Linha(j, partes))
            return achadas
    raise Uso("contrato sem a tabela Aparência com a coluna classe (| " + " | ".join(COLUNAS) + " |)")


def variantes(contrato: str) -> dict[str, list[str]] | None:
    """`- variantes: modo: a, b; idioma: pt, es` -> {dimensão: valores}; `-` -> {}; ausente -> None."""
    casou = re.search(r"^- variantes:\s*(.+?)\s*$", secao(contrato, "Context"), re.M)
    if casou is None:
        return None
    if casou[1] == "-":
        return {}
    declaradas: dict[str, list[str]] = {}
    for parte in casou[1].split(";"):
        dimensao, _, valores = parte.partition(":")
        declaradas[dimensao.strip().lower()] = [v.strip() for v in valores.split(",") if v.strip()]
    return declaradas


def relacao(texto: str) -> tuple[str, re.Match[str]] | None:
    for tipo, padrao in RELACOES:
        if casou := padrao.fullmatch(texto.strip()):
            return tipo, casou
    return None


def valor_fixo(linha: Linha):
    """Valor esperado de `fixo`: ("num", alvo, tol) | ("faixa", a, b) | ("cor", rgb, tol) | ("fonte", tam, peso)."""
    texto = linha.valor.strip()
    if linha.base in ("cor", "cor do texto"):
        if casou := VALOR_COR.fullmatch(texto):
            if casou["hex"]:
                rgb = [int(casou["hex"][i:i + 2], 16) for i in (0, 2, 4)]
                return "cor", rgb, numero(casou["tolh"]) if casou["tolh"] else TOL_COR
            return "cor", [int(casou[c]) for c in "rgb"], numero(casou["tol"]) if casou["tol"] else TOL_COR
        return None
    if linha.base == "fonte":
        if casou := VALOR_FONTE.fullmatch(texto):
            return "fonte", numero(casou["v"]), casou["peso"]
        return None
    if linha.base in ("posição", "conteúdo"):
        return None
    if linha.base == "alvo mínimo":
        casou = VALOR_NUMERO.fullmatch(texto)
        return ("num", numero(casou["v"]), 0.0) if casou and not casou["tol"] else None
    if casou := VALOR_FAIXA.fullmatch(texto):
        return "faixa", numero(casou["a"]), numero(casou["b"])
    if casou := VALOR_NUMERO.fullmatch(texto):
        return "num", numero(casou["v"]), numero(casou["tol"]) if casou["tol"] else TOL_GEOMETRIA
    return None


def conferir_contrato(contrato: str, plataforma: str | None = None,
                      plataformas: Path = PLATAFORMAS) -> tuple[list[str], list[str]]:
    """(problemas, linhas julgadas pela captura)."""
    problemas: list[str] = []
    captura: list[str] = []
    lacunas = "\n".join(LACUNA.findall(secao(contrato, "Decisões e lacunas")))
    linhas = tabela(contrato)
    if not linhas:
        problemas.append("tabela Aparência sem linhas")
    for linha in linhas:
        if linha.classe not in CLASSES:
            problemas.append(f"{linha}: classe {linha.classe!r}, esperado fixo, relativo ou livre")
            continue
        if linha.valor.strip().lower() == "sem fonte":
            if linha.elemento not in lacunas and linha.propriedade not in lacunas:
                problemas.append(f"{linha}: valor sem fonte sem `lacuna aberta` que cite o elemento ou a propriedade")
            continue
        if linha.classe == "livre":
            if linha.valor.strip() != "-":
                problemas.append(f"{linha}: livre com valor {linha.valor!r}, esperado -")
            continue
        if not linha.medida():
            if linha.classe == "relativo":
                problemas.append(f"{linha}: relativo em propriedade fora da lista medida "
                                 f"({', '.join(PROPRIEDADES)}, espaço até <B>)")
            else:
                captura.append(f"pela captura: {linha}")
            continue
        if linha.classe == "fixo":
            if valor_fixo(linha) is None:
                problemas.append(f"{linha}: valor fixo ilegível {linha.valor!r}")
            continue
        achada = relacao(linha.valor)
        if achada is None:
            problemas.append(f"{linha}: relativo sem relação da lista fechada: {linha.valor!r}")
        elif achada[0] not in PROPRIEDADES[linha.base]:
            problemas.append(f"{linha}: relação {achada[0]!r} não vale para {linha.base!r}")
    declaradas = variantes(contrato)
    if declaradas is None:
        problemas.append("## Context sem a linha `- variantes:` (use `- variantes: -` sem variante)")
        declaradas = {}
    for dimensao, valores in declaradas.items():
        if dimensao not in DIMENSOES:
            problemas.append(f"variantes: dimensão {dimensao!r} fora da lista ({', '.join(DIMENSOES)})")
        elif not valores:
            problemas.append(f"variantes: {dimensao} sem valor")
    modos = sorted({l.modo for l in linhas if l.modo.lower() not in TODOS})
    if fora := [m for m in modos if m not in declaradas.get("modo", [])]:
        problemas.append(f"variantes: modo da tabela fora de `- variantes: modo: ...`: {', '.join(fora)}")
    if plataforma:
        reproduz = reproduziveis(plataforma, plataformas)
        com_lacuna = set(LACUNA_VARIANTE.findall(secao(contrato, "Decisões e lacunas")))
        for dimensao in declaradas:
            if dimensao in DIMENSOES and dimensao not in reproduz and dimensao not in com_lacuna:
                problemas.append(f"variantes: {dimensao} não é reproduzível em {plataforma} e não tem "
                                 f"`- lacuna aberta: variante não reproduzível: {dimensao} (decide: humano)`")
    return problemas, captura


def reproduziveis(plataforma: str, plataformas: Path = PLATAFORMAS) -> set[str]:
    if not re.fullmatch(r"[a-z0-9-]+", plataforma):
        raise Uso(f"plataforma ilegível: {plataforma!r}")
    arquivo = plataformas / f"{plataforma}.md"
    if not arquivo.is_file():
        raise Uso(f"plataforma sem perfil: {arquivo}")
    casou = re.search(r"^- variantes reproduzíveis:\s*(.+?)\s*$", secao(arquivo.read_text(encoding="utf-8"),
                                                                         "Validação visual"), re.M)
    return {d.strip() for d in casou[1].split(";")} if casou else set()


# --- medidas -------------------------------------------------------------------------------------------------


class Medidas:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
            raise Uso(f"{caminho}: ilegível ({erro})") from erro
        if not isinstance(dados, dict) or dados.get("formato") != FORMATO:
            raise Uso(f"{caminho}: formato diferente de {FORMATO}")
        self.dados = dados
        self.variante: dict[str, str] = {k: str(v) for k, v in (dados.get("variante") or {}).items()}
        self.plataforma = dados.get("plataforma")
        self.vista = None if dados.get("vista") is None else str(dados["vista"])
        tela, segura = dados.get("tela") or {}, dados.get("area_segura") or {}
        try:
            self.largura, self.altura = float(tela["largura"]), float(tela["altura"])
            self.segura = {lado: float(segura.get(lado, 0)) for lado in ("topo", "base", "esquerda", "direita")}
        except (KeyError, TypeError, ValueError) as erro:
            raise Uso(f"{caminho}: tela ou area_segura ilegível ({erro})") from erro
        self.elementos: dict[str, dict] = {}
        self.indice: dict[str, str] = {}
        self.grupos: dict[str, list[str]] = {}
        for chave, elemento in (dados.get("elementos") or {}).items():
            frame = elemento.get("frame") if isinstance(elemento, dict) else None
            if not (isinstance(frame, list) and len(frame) == 4 and all(isinstance(v, (int, float)) for v in frame)):
                raise Uso(f"{caminho}: elemento {chave!r} sem frame [x, y, largura, altura]")
            self.elementos[nome(chave)] = elemento
            self.indice.setdefault(normal(chave), nome(chave))
            if isinstance(elemento.get("grupo"), str) and elemento["grupo"].strip():
                self.grupos.setdefault(normal(elemento["grupo"]), []).append(nome(chave))

    def __str__(self) -> str:
        return self.caminho.name

    def achar(self, chave: str | None) -> str | None:
        """A chave do elemento com esse nome, comparado sem acento nem caixa, ou None."""
        return chave if chave in self.elementos else self.indice.get(normal(chave))

    def membros(self, chave: str) -> list[str]:
        """O elemento com esse nome ou, sem ele, os elementos do `grupo` com esse nome."""
        achada = self.achar(chave)
        return [achada] if achada else list(self.grupos.get(normal(chave), []))

    def frame(self, chave: str) -> tuple[float, float, float, float] | None:
        """(esquerda, topo, direita, base)."""
        chave = self.achar(chave)
        if chave is None:
            return None
        x, y, w, h = self.elementos[chave]["frame"]
        return x, y, x + w, y + h

    def pai(self, chave: str) -> tuple[float, float, float, float]:
        pai = self.elementos.get(self.achar(chave) or "", {}).get("pai")
        return self.frame(nome(pai)) if pai and nome(pai) in self.elementos else (0, 0, self.largura, self.altura)

    def inset_do_sistema(self, chave: str, lado: str) -> float:
        """Inset da área segura no pai do elemento, no lado pedido: o `area_segura` que o pai declara (o que o
        sistema informa à view, como `safeAreaInsets`) ou, sem ele, a parte do pai fora da área segura da tela."""
        pai = self.achar(self.elementos.get(self.achar(chave) or "", {}).get("pai")) or ""
        declarada = self.elementos.get(pai, {}).get("area_segura")
        if isinstance(declarada, dict) and isinstance(declarada.get(lado), (int, float)):
            return float(declarada[lado])
        e, t, d, b = self.pai(chave)
        s = self.segura
        return max(0.0, {"topo": s["topo"] - t, "base": b - (self.altura - s["base"]),
                         "esquerda": s["esquerda"] - e, "direita": d - (self.largura - s["direita"])}[lado])

    def ancestrais(self, chave: str) -> set[str]:
        vistos: set[str] = set()
        while (pai := self.elementos.get(chave, {}).get("pai")) and nome(pai) not in vistos:
            chave = nome(pai)
            vistos.add(chave)
        return vistos


def margem(m: Medidas, chave: str, lado: str) -> float | None:
    f = m.frame(chave)
    if f is None:
        return None
    e, t, d, b = m.pai(chave)
    return {"topo": f[1] - t, "base": b - f[3], "esquerda": f[0] - e, "direita": d - f[2]}[lado]


def espaco(m: Medidas, a: str, b: str) -> float | None:
    """Distância de A até B no eixo em que um está depois do outro: com as projeções sobrepostas num só eixo, a
    distância é a do outro eixo; senão, o eixo de maior distância entre os centros. Um botão de 44 pt acima de um
    campo da largura da tela tinha o eixo horizontal pelos centros e dava -44."""
    fa, fb = m.frame(a), m.frame(b)
    if fa is None or fb is None:
        return None
    dx = (fb[0] + fb[2]) / 2 - (fa[0] + fa[2]) / 2
    dy = (fb[1] + fb[3]) / 2 - (fa[1] + fa[3]) / 2
    sobre_x = min(fa[2], fb[2]) > max(fa[0], fb[0])
    sobre_y = min(fa[3], fb[3]) > max(fa[1], fb[1])
    if sobre_x if sobre_x != sobre_y else abs(dy) >= abs(dx):
        return fb[1] - fa[3] if dy >= 0 else fa[1] - fb[3]
    return fb[0] - fa[2] if dx >= 0 else fa[0] - fb[2]


def medir(m: Medidas, chave: str, base: str, alvo: str | None):
    """A medida da propriedade no elemento, ou None."""
    f, chave = m.frame(chave), m.achar(chave)
    if f is None:
        return None
    elemento = m.elementos[chave]
    if base == "largura":
        return f[2] - f[0]
    if base == "altura":
        return f[3] - f[1]
    if base.startswith("margem "):
        return margem(m, chave, LADOS[base.split(" ", 1)[1]])
    if base == "espaço até":
        return espaco(m, chave, alvo) if alvo else None
    campo = {"cor": "cor", "cor do texto": "cor_texto", "raio": "raio", "fonte": "fonte"}.get(base)
    return elemento.get(campo) if campo else None


def fmt(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.1f}"
    if isinstance(v, dict):
        return f"{v.get('tamanho')} {v.get('peso')}"
    return str(v)


def comparar(medido, esperado, tol: float, base: str) -> bool:
    if base in ("cor", "cor do texto"):
        return (isinstance(medido, list) and len(medido) >= 3
                and all(abs(float(a) - float(b)) <= tol for a, b in zip(medido[:3], esperado)))
    if base == "fonte":
        return (isinstance(medido, dict) and abs(float(medido.get("tamanho", -99)) - esperado[0]) <= TOL_FONTE
                and str(medido.get("peso", "")).lower() == esperado[1])
    return isinstance(medido, (int, float)) and abs(float(medido) - float(esperado)) <= tol + 1e-9


def avaliar_linha(m: Medidas, linha: Linha) -> str | None:
    """`None` quando a linha passa; senão o problema."""
    base = linha.base
    if linha.classe == "fixo":
        esperado = valor_fixo(linha)
        medido = medir(m, linha.elemento, base, linha.alvo)
        if medido is None:
            return f"{m}: {linha}: sem medida"
        tipo = esperado[0]
        if tipo == "faixa":
            ok = isinstance(medido, (int, float)) and esperado[1] - FOLGA <= medido <= esperado[2] + FOLGA
            alvo_txt = f"{fmt(esperado[1])}–{fmt(esperado[2])}"
        elif tipo == "fonte":
            ok = comparar(medido, esperado[1:], 0, base)
            alvo_txt = f"{fmt(esperado[1])} {esperado[2]}"
        else:
            ok = comparar(medido, esperado[1], esperado[2], base)
            alvo_txt = f"{fmt(esperado[1])} ±{fmt(esperado[2])}"
        return None if ok else f"{m}: {linha}: medido {fmt(medido)}, esperado {alvo_txt}"
    tipo, casou = relacao(linha.valor)
    tol = numero(casou["tol"]) if "tol" in casou.re.groupindex and casou["tol"] else (
        TOL_COR if base in ("cor", "cor do texto") else TOL_GEOMETRIA)
    if tipo == "igual":
        outro = nome(casou["b"])
        medido, referencia = medir(m, linha.elemento, base, linha.alvo), medir(m, outro, base, linha.alvo)
        if medido is None or referencia is None:
            return f"{m}: {linha}: sem medida ({linha.elemento if medido is None else outro})"
        return None if comparar(medido, referencia if base != "fonte" else
                                (float(referencia.get("tamanho", -99)), str(referencia.get("peso", "")).lower()),
                                tol, base) else \
            f"{m}: {linha}: medido {fmt(medido)}, esperado igual a {outro} ({fmt(referencia)}) ±{fmt(tol)}"
    if tipo == "sistema":
        lado = LADOS[base.split(" ", 1)[1]]
        medido = margem(m, linha.elemento, lado)
        if medido is None:
            return f"{m}: {linha}: sem medida"
        esperado = m.inset_do_sistema(linha.elemento, lado) + (numero(casou["n"]) if casou["n"] else 0.0)
        return None if abs(medido - esperado) <= tol else \
            f"{m}: {linha}: medido {fmt(medido)}, esperado margem do sistema " \
            f"({fmt(m.inset_do_sistema(linha.elemento, lado))}) + {casou['n'] or 0} = {fmt(esperado)} ±{fmt(tol)}"
    if tipo == "largura":
        e, d = margem(m, linha.elemento, "esquerda"), margem(m, linha.elemento, "direita")
        if e is None:
            return f"{m}: {linha}: sem medida"
        if abs(e - d) > tol or (casou["n"] and abs(e - numero(casou["n"])) > tol):
            return f"{m}: {linha}: margens esquerda {fmt(e)} e direita {fmt(d)}, esperado iguais" + \
                (f" a {casou['n']}" if casou["n"] else "") + f" ±{fmt(tol)}"
        return None
    if tipo == "cabe":
        f, conteudo = m.frame(linha.elemento), m.elementos.get(linha.elemento, {}).get("conteudo")
        if f is None or not (isinstance(conteudo, list) and len(conteudo) == 2):
            return f"{m}: {linha}: sem medida (conteudo)"
        if conteudo[1] > f[3] - f[1] + FOLGA or conteudo[0] > f[2] - f[0] + FOLGA:
            return f"{m}: {linha}: conteúdo {fmt(float(conteudo[0]))}×{fmt(float(conteudo[1]))} não cabe em " \
                   f"{fmt(f[2] - f[0])}×{fmt(f[3] - f[1])}"
        return None
    if tipo == "ordem":
        nomes = [nome(n) for n in re.split(r",\s*", casou["lista"])]
        frames = [m.frame(n) for n in nomes]
        if None in frames:
            return f"{m}: {linha}: sem medida ({', '.join(n for n, f in zip(nomes, frames) if f is None)})"
        i = 1 if casou["eixo"] == "vertical" else 0
        centros = [(f[i] + f[i + 2]) / 2 for f in frames]
        return None if all(a < b for a, b in zip(centros, centros[1:])) else \
            f"{m}: {linha}: ordem {casou['eixo']} medida {', '.join(n for _, n in sorted(zip(centros, nomes)))}"
    f = m.frame(linha.elemento)
    if f is None:
        return f"{m}: {linha}: sem medida"
    if tipo == "entre":
        a, b = nome(casou["a"]), nome(casou["b"])
        fa, fb = m.frame(a), m.frame(b)
        if fa is None or fb is None:
            return f"{m}: {linha}: sem medida ({a if fa is None else b})"
        vertical = abs((fb[1] + fb[3]) - (fa[1] + fa[3])) >= abs((fb[0] + fb[2]) - (fa[0] + fa[2]))
        i = 1 if vertical else 0
        menor, maior = (fa, fb) if fa[i] <= fb[i] else (fb, fa)
        ok = menor[i + 2] - FOLGA <= f[i] and f[i + 2] <= maior[i] + FOLGA
        return None if ok else f"{m}: {linha}: fora do intervalo entre {a} e {b}"
    outro = nome(casou["b"])
    g = m.frame(outro)
    if g is None:
        return f"{m}: {linha}: sem medida ({outro})"
    if tipo == "alinhado":
        i = {"esquerda": 0, "topo": 1, "direita": 2, "base": 3}[casou["lado"]]
        return None if abs(f[i] - g[i]) <= tol else \
            f"{m}: {linha}: borda {casou['lado']} {fmt(float(f[i]))}, {outro} {fmt(float(g[i]))} ±{fmt(tol)}"
    i = 1 if casou["vertical"] else 0
    c1, c2 = (f[i] + f[i + 2]) / 2, (g[i] + g[i + 2]) / 2
    return None if abs(c1 - c2) <= tol else f"{m}: {linha}: centro {fmt(c1)}, {outro} {fmt(c2)} ±{fmt(tol)}"


def alvo_minimo(m: Medidas, chave: str, declarados: dict[str, float], padrao: float | None) -> float | None:
    """O `alvo mínimo` que o contrato declara no contêiner mais próximo do elemento, ou o da plataforma."""
    vistos: set[str] = set()
    while chave and chave not in vistos:
        if chave in declarados:
            return declarados[chave]
        vistos.add(chave)
        chave = nome(m.elementos.get(chave, {}).get("pai") or "")
    return padrao


def integridade(m: Medidas, declarados: dict[str, float] | None = None,
                escopo: set[str] | None = None) -> list[str]:
    """Checagens de integridade dos elementos do `escopo` e dos seus descendentes (None: a tela inteira);
    sobreposição conta quando um dos dois está no escopo."""
    problemas: list[str] = []
    s = m.segura
    seguro = (s["esquerda"], s["topo"], m.largura - s["direita"], m.altura - s["base"])
    minimo = ALVO_MINIMO.get(m.plataforma or "")
    if minimo is None:
        problemas.append(f"{m}: plataforma {m.plataforma!r}, esperado ios ou android")
    julgados = [k for k, e in m.elementos.items() if e.get("papel") not in ("contêiner", "sistema")]
    no_escopo = {k for k in julgados if escopo is None or k in escopo or m.ancestrais(k) & escopo}
    for chave, elemento in m.elementos.items():
        if elemento.get("papel") not in PAPEIS:
            problemas.append(f"{m}: {chave}: papel {elemento.get('papel')!r}, esperado {', '.join(PAPEIS)}")
    for chave in (k for k in julgados if k in no_escopo):
        elemento, f = m.elementos[chave], m.frame(chave)
        if elemento.get("papel") == "texto" and "truncado" not in elemento:
            problemas.append(f"{m}: integridade: {chave}: texto sem a medida truncado")
        if elemento.get("truncado"):
            problemas.append(f"{m}: integridade: {chave}: texto truncado")
        if (f[0] < seguro[0] - FOLGA or f[1] < seguro[1] - FOLGA or f[2] > seguro[2] + FOLGA
                or f[3] > seguro[3] + FOLGA):
            problemas.append(f"{m}: integridade: {chave}: fora da área segura")
        alvo = alvo_minimo(m, chave, declarados or {}, minimo)
        if elemento.get("papel") == "controle" and alvo and min(f[2] - f[0], f[3] - f[1]) < alvo - FOLGA:
            problemas.append(f"{m}: integridade: {chave}: alvo de toque {fmt(f[2] - f[0])}×{fmt(f[3] - f[1])}, "
                             f"mínimo {fmt(alvo)}")
    for i, a in enumerate(julgados):
        for b in julgados[i + 1:]:
            if a not in no_escopo and b not in no_escopo or a in m.ancestrais(b) or b in m.ancestrais(a):
                continue
            fa, fb = m.frame(a), m.frame(b)
            if min(min(fa[2], fb[2]) - max(fa[0], fb[0]), min(fa[3], fb[3]) - max(fa[1], fb[1])) > SOBREPOSICAO:
                problemas.append(f"{m}: integridade: {a} sobreposto a {b}")
    return problemas


def avaliar(contrato: str, arquivos: list[Path], commit: str | None = None) -> list[str]:
    """Problemas das medidas contra o contrato; lista vazia quando aprovado."""
    linhas = tabela(contrato)
    declaradas = variantes(contrato) or {}
    if not arquivos:
        return ["nenhum arquivo de medidas"]
    medidas = [Medidas(a) for a in arquivos]
    vistas = sorted({l.vista for l in linhas if l.vista and l.vista.lower() not in TODOS})
    alvos = [(l, v[1]) for l in linhas if l.base == "alvo mínimo" and l.classe == "fixo" and (v := valor_fixo(l))]
    problemas: list[str] = []
    for m in medidas:
        if vistas and m.vista is None:
            problemas.append(f"{m}: sem `vista`, a tabela declara {', '.join(vistas)}")
        elif vistas and m.vista not in vistas:
            problemas.append(f"{m}: vista {m.vista!r} fora da coluna vista da tabela ({', '.join(vistas)})")
        if commit and m.dados.get("commit") != commit:
            problemas.append(f"{m}: commit {m.dados.get('commit')!r}, esperado {commit}")
        for dimensao, valor in m.variante.items():
            if dimensao not in declaradas:
                problemas.append(f"{m}: variante {dimensao}={valor} fora de `- variantes:` do contrato")
            elif normal(valor) not in {normal(v) for v in declaradas[dimensao]}:
                problemas.append(f"{m}: variante {dimensao}={valor!r}, o contrato declara "
                                 f"{', '.join(declaradas[dimensao])}")
        aplicaveis = [l for l in linhas if l.aplica(m.variante.get("modo"), m.vista)]
        escopo = {k for l in aplicaveis for k in m.membros(l.elemento)}
        problemas.extend(integridade(m, {k: valor for l, valor in alvos if l in aplicaveis
                                         for k in m.membros(l.elemento)}, escopo))
    for dimensao, valores in declaradas.items():
        for valor in valores:
            if not any(normal(m.variante.get(dimensao)) == normal(valor) for m in medidas):
                problemas.append(f"variante sem medida: {dimensao}={valor}")
    for linha in linhas:
        if linha.classe not in ("fixo", "relativo") or not linha.medida() or linha.valor.lower() == "sem fonte":
            continue
        if linha.classe == "fixo" and valor_fixo(linha) is None or linha.classe == "relativo" and (
                relacao(linha.valor) is None):
            problemas.append(f"{linha}: valor ilegível {linha.valor!r} (confira com `appearance.py contract`)")
            continue
        aplicaveis = [m for m in medidas if linha.aplica(m.variante.get("modo"), m.vista)]
        if not aplicaveis:
            problemas.append(f"{linha}: sem medida em nenhuma variante")
        if linha.base == "alvo mínimo":
            problemas.extend(f"{m}: {linha}: sem medida" for m in aplicaveis if not m.membros(linha.elemento))
            continue
        for m in aplicaveis:
            for membro in m.membros(linha.elemento) or [linha.elemento]:
                avaliada = linha if membro == linha.elemento else copy.copy(linha)
                avaliada.elemento = membro
                if p := avaliar_linha(m, avaliada):
                    problemas.append(p)
    return problemas


def main(argv: list[str]) -> int:
    try:
        if len(argv) >= 2 and argv[0] == "contract":
            plataforma = None
            if len(argv) == 4 and argv[2] == "--platform":
                plataforma = argv[3]
            elif len(argv) != 2:
                raise Uso(__doc__)
            problemas, captura = conferir_contrato(Path(argv[1]).read_text(encoding="utf-8"), plataforma)
            print("\n".join([*(problemas or ["ok"]), *captura]))
        elif len(argv) >= 3 and argv[0] == "measurements":
            resto, commit = argv[2:], None
            if "--commit" in resto:
                i = resto.index("--commit")
                if i + 1 >= len(resto):
                    raise Uso(__doc__)
                commit, resto = resto[i + 1], resto[:i] + resto[i + 2:]
            problemas = avaliar(Path(argv[1]).read_text(encoding="utf-8"), [Path(a) for a in resto], commit)
            print("\n".join(problemas or ["ok"]))
        else:
            raise Uso(__doc__)
    except (Uso, OSError, UnicodeDecodeError) as erro:
        print(erro, file=sys.stderr)
        return 2
    print(f"resultado: {'reprovado' if problemas else 'aprovado'}")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
