#!/usr/bin/env python3
"""Aceite visual do Fire: confere a tabela `Appearance` do contrato e a calcula sobre as medidas da tela real.

Uso: python3 appearance.py contract <contract.md> [--platform <id>]
     python3 appearance.py measurements <contract.md> <medidas.json>... [--commit <SHA>]

`contract`, no gate de contrato de ticket visual: a tabela `Appearance` de `## Context` tem as colunas
`| mode | element | property | class | value | source |`, com `| view |` na frente quando o ticket tem mais de
uma tela (sheet, diálogo); toda linha tem classe `fixed`, `relative` ou `free`;
`fixed` de propriedade medida tem valor legível; `relative` tem uma relação da lista fechada; `free` tem valor `-`;
valor `no source` tem `open gap`; `minimum target` é `fixed` com um número; `typography` vale como `font`. A linha `- variants:` de `## Context` existe, usa só dimensões da lista e
cobre cada modo da tabela. Com `--platform`, cada dimensão declarada é reproduzível pela plataforma (linha
`- reproducible variants:` de `## Visual validation` em `plataformas/<id>.md`) ou tem a linha
`- open gap: variant not reproducible: <dimensão> ...`. Imprime as linhas que o QA julga pela captura
(propriedade fora da lista medida) como `pela captura: ...`, sem reprovar.

`medidas`, sobre os arquivos `fire-measurements/1` que o QA grava por variante: calcula cada linha `fixed` e
`relative` em cada arquivo da variante a que ela se aplica (`mode` igual ao da variante, ou `all`; com a coluna
`view`, só nos arquivos da vista da linha, e `all` ou `-` valem para todas), as
checagens de integridade (texto truncado, sobreposição de mais de 4 pt/dp, fora da área segura, alvo de toque abaixo do
mínimo da plataforma ou do `minimum target` que a tabela declara no container) e a cobertura das
variantes declaradas. A integridade só julga o escopo do ticket: os elementos que as linhas do arquivo citam, com
os descendentes; sobreposição conta quando um dos dois está no escopo, e defeito anterior fora dele não reprova
. Elemento, modo, vista e valor de variante são comparados sem acento nem caixa (`padrão` = `padrao`).
O elemento da linha é a chave do arquivo ou, sem ela, um `group`: a linha vale para cada membro. Com `--commit`, cada arquivo precisa ter esse `commit`.

Saída: uma linha por problema, ou `ok`, e por último `result: approved|failed`. Sai com 0 (aprovado),
1 (reprovado) ou 2 (uso errado, arquivo ilegível ou contrato sem a coluna `class`). Não grava nada.

Formato `fire-measurements/1` (JSON; medidas em pt no iOS e dp no Android, coordenadas da janela, origem no topo
à esquerda; cores sRGB 0–255):

    {"format": "fire-measurements/1", "commit": "<SHA>", "platform": "ios|android",
     "variant": {"mode": "vidro", "system": "iOS 27.2"}, "view": "<tela>", "capture": "evidence/rNN-<nome>.png",
     "screen": {"width": 402, "height": 874},
     "safe_area": {"top": 62, "bottom": 34, "left": 0, "right": 0},
     "elements": {"<nome>": {"frame": [x, y, largura, altura], "role": "container|control|text|image|system",
                              "parent": "<nome>", "color": [r, g, b], "text_color": [r, g, b], "radius": 25,
                              "font": {"size": 16, "weight": "semibold"}, "truncated": false,
                              "content": [largura, altura], "group": "<categoria>"}}}

`view` é a tela medida no arquivo, com o nome que ela tem na coluna `view` da tabela; quando a tabela tem a
coluna, todo arquivo precisa de uma vista dela. Sem a coluna, a tabela é de uma tela só e o campo é opcional.
`parent` é o container do elemento (sem ele, a tela). O container pode trazer `safe_area` própria, o inset que o
sistema informa à view (`safeAreaInsets`, `WindowInsets`); sem ela, vale a parte do container fora da área segura
da tela. `role: system` (grabber, barra de status) fica fora das
checagens. Elemento `text` precisa de `truncated`; `content` é o tamanho do conteúdo rolável. `group`, opcional, é
a categoria que a tabela usa como elemento (`botão de ícone`, `cápsula de ação`)."""
from __future__ import annotations

import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

PLATAFORMAS = Path(__file__).resolve().parents[1] / "plataformas"
FORMATO = "fire-measurements/1"
CLASSES = ("fixed", "relative", "free")
DIMENSOES = ("mode", "system", "screen", "font", "language", "theme")
COLUNAS = ["mode", "element", "property", "class", "value", "source"]
PAPEIS = ("container", "control", "text", "image", "system")
ALVO_MINIMO = {"ios": 44.0, "android": 48.0}
TOL_GEOMETRIA, TOL_COR, TOL_FONTE, FOLGA = 1.0, 2.0, 0.5, 0.5
# Profundidade mínima de sobreposição: a área de toque ampliada até o mínimo da plataforma (Compose, 48 dp) e a
# caixa de linha do texto passam até 4 dp por cima do vizinho sem sobreposição visível (sonda Android, 27/11/2026).
SOBREPOSICAO = 4.0
LADOS = ("top", "bottom", "left", "right")
TODOS = ("all", "-")

NOME = r'(?:"[^"]+"|“[^”]+”|`[^`]+`|[^"“`]+?)'
TOL = r"(?:\s*±\s*(?P<tol>\d+(?:[.,]\d+)?))?"
NUM = r"\d+(?:[.,]\d+)?"
VALOR_NUMERO = re.compile(rf"≈?\s*(?P<v>{NUM})\s*(?:pt|dp|px)?{TOL}")
VALOR_FAIXA = re.compile(rf"≈?\s*(?P<a>{NUM})\s*[–-]\s*(?P<b>{NUM})\s*(?:pt|dp|px)?")
VALOR_COR = re.compile(rf"(?:rgb|sRGB)?\s*\(\s*(?P<r>\d+)\s*,\s*(?P<g>\d+)\s*,\s*(?P<b>\d+)\s*(?:,\s*[\d.]+\s*)?\){TOL}"
                       rf"|#(?P<hex>[0-9A-Fa-f]{{6}}){TOL.replace('tol', 'tolh')}")
VALOR_FONTE = re.compile(rf"(?P<v>{NUM})\s*(?:pt|sp|dp)?\s+(?P<weight>[a-z]+)")
RELACOES = (
    ("equal", re.compile(rf"equal to (?P<b>{NOME}){TOL}")),
    ("system", re.compile(rf"system margin(?:\s*\+\s*(?P<n>{NUM}))?{TOL}")),
    ("entre", re.compile(rf"between (?P<a>{NOME}) and (?P<b>{NOME})")),
    ("alinhado", re.compile(rf"aligned to (?P<b>{NOME}) by (?P<side>left|right|top|bottom){TOL}")),
    ("centralizado", re.compile(rf"centered in (?P<b>{NOME})(?P<vertical> vertically)?{TOL}")),
    ("ordem", re.compile(r"(?P<axis>vertical|horizontal) order: (?P<list>.+)")),
    ("width", re.compile(rf"fills available width(?: with margin (?P<n>{NUM}))?{TOL}")),
    ("cabe", re.compile(r"fits without scrolling")),
)
# propriedade -> relações aceitas
PROPRIEDADES = {
    "width": ("equal", "width"), "height": ("equal",),
    **{f"{lado} margin": ("equal", "system") for lado in LADOS},
    "space to": ("equal",), "color": ("equal",), "text color": ("equal",), "radius": ("equal",),
    "font": ("equal",), "position": ("entre", "alinhado", "centralizado", "ordem"), "content": ("cabe",),
    "minimum target": (),
}
# `typography` é a mesma propriedade que `font`: renomeada, a linha escapava da medida .
APELIDOS = {"typography": "font"}
LACUNA_VARIANTE = re.compile(r"^- open gap: variant not reproducible: (\w+)", re.M)
LACUNA = re.compile(r"^- open gap: (.+)$", re.M)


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
    """`space to "B"` -> (`space to`, `B`); demais -> (prop, None)."""
    if casou := re.fullmatch(rf"space to (?P<b>{NOME})", prop, re.I):
        return "space to", nome(casou["b"])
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
    """Linhas da tabela `Appearance` com a coluna `class`; levanta `Uso` sem ela."""
    contexto = secao(contrato, "Context")
    linhas = contexto.splitlines()
    for i, linha in enumerate(linhas):
        cabecalho = [c.lower() for c in celulas(linha)]
        if linha.strip().startswith("|") and cabecalho in (COLUNAS, ["view", *COLUNAS]):
            achadas: list[Linha] = []
            for j, outra in enumerate(linhas[i + 1:], start=i + 2):
                if not outra.strip().startswith("|"):
                    break
                partes = celulas(outra)
                if all(set(p) <= set("-: ") for p in partes):
                    continue
                if len(partes) != len(cabecalho):
                    raise Uso(f"tabela Appearance: linha {j} com {len(partes)} colunas, esperado {len(cabecalho)}")
                achadas.append(Linha(j, partes))
            return achadas
    raise Uso("contrato sem a tabela Appearance com a coluna class (| " + " | ".join(COLUNAS) + " |)")


def variantes(contrato: str) -> dict[str, list[str]] | None:
    """`- variants: mode: a, b; language: pt, es` -> {dimensão: valores}; `-` -> {}; ausente -> None."""
    casou = re.search(r"^- variants:\s*(.+?)\s*$", secao(contrato, "Context"), re.M)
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
    """Valor esperado de `fixed`: ("num", alvo, tol) | ("faixa", a, b) | ("cor", rgb, tol) | ("fonte", tam, peso)."""
    texto = linha.valor.strip()
    if linha.base in ("color", "text color"):
        if casou := VALOR_COR.fullmatch(texto):
            if casou["hex"]:
                rgb = [int(casou["hex"][i:i + 2], 16) for i in (0, 2, 4)]
                return "color", rgb, numero(casou["tolh"]) if casou["tolh"] else TOL_COR
            return "color", [int(casou[c]) for c in "rgb"], numero(casou["tol"]) if casou["tol"] else TOL_COR
        return None
    if linha.base == "font":
        if casou := VALOR_FONTE.fullmatch(texto):
            return "font", numero(casou["v"]), casou["weight"]
        return None
    if linha.base in ("position", "content"):
        return None
    if linha.base == "minimum target":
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
    lacunas = "\n".join(LACUNA.findall(secao(contrato, "Decisions and gaps")))
    linhas = tabela(contrato)
    if not linhas:
        problemas.append("tabela Appearance sem linhas")
    for linha in linhas:
        if linha.classe not in CLASSES:
            problemas.append(f"{linha}: classe {linha.classe!r}, esperado fixo, relativo ou livre")
            continue
        if linha.valor.strip().lower() == "no source":
            if linha.elemento not in lacunas and linha.propriedade not in lacunas:
                problemas.append(f"{linha}: valor sem fonte sem `open gap` que cite o elemento ou a propriedade")
            continue
        if linha.classe == "free":
            if linha.valor.strip() != "-":
                problemas.append(f"{linha}: livre com valor {linha.valor!r}, esperado -")
            continue
        if not linha.medida():
            if linha.classe == "relative":
                problemas.append(f"{linha}: relativo em propriedade fora da lista medida "
                                 f"({', '.join(PROPRIEDADES)}, space to <B>)")
            else:
                captura.append(f"pela captura: {linha}")
            continue
        if linha.classe == "fixed":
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
        problemas.append("## Context sem a linha `- variants:` (use `- variants: -` sem variante)")
        declaradas = {}
    for dimensao, valores in declaradas.items():
        if dimensao not in DIMENSOES:
            problemas.append(f"variants: dimensão {dimensao!r} fora da lista ({', '.join(DIMENSOES)})")
        elif not valores:
            problemas.append(f"variants: {dimensao} sem valor")
    modos = sorted({l.modo for l in linhas if l.modo.lower() not in TODOS})
    if fora := [m for m in modos if m not in declaradas.get("mode", [])]:
        problemas.append(f"variants: modo da tabela fora de `- variants: mode: ...`: {', '.join(fora)}")
    if plataforma:
        reproduz = reproduziveis(plataforma, plataformas)
        com_lacuna = set(LACUNA_VARIANTE.findall(secao(contrato, "Decisions and gaps")))
        for dimensao in declaradas:
            if dimensao in DIMENSOES and dimensao not in reproduz and dimensao not in com_lacuna:
                problemas.append(f"variants: {dimensao} não é reproduzível em {plataforma} e não tem "
                                 f"`- open gap: variant not reproducible: {dimensao} (decides: human)`")
    return problemas, captura


def reproduziveis(plataforma: str, plataformas: Path = PLATAFORMAS) -> set[str]:
    if not re.fullmatch(r"[a-z0-9-]+", plataforma):
        raise Uso(f"plataforma ilegível: {plataforma!r}")
    arquivo = plataformas / f"{plataforma}.md"
    if not arquivo.is_file():
        raise Uso(f"plataforma sem perfil: {arquivo}")
    casou = re.search(r"^- reproducible variants:\s*(.+?)\s*$", secao(arquivo.read_text(encoding="utf-8"),
                                                                         "Visual validation"), re.M)
    return {d.strip() for d in casou[1].split(";")} if casou else set()


# --- medidas -------------------------------------------------------------------------------------------------


class Medidas:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
            raise Uso(f"{caminho}: ilegível ({erro})") from erro
        if not isinstance(dados, dict) or dados.get("format") != FORMATO:
            raise Uso(f"{caminho}: formato diferente de {FORMATO}")
        self.dados = dados
        self.variante: dict[str, str] = {k: str(v) for k, v in (dados.get("variant") or {}).items()}
        self.plataforma = dados.get("platform")
        self.vista = None if dados.get("view") is None else str(dados["view"])
        tela, segura = dados.get("screen") or {}, dados.get("safe_area") or {}
        try:
            self.largura, self.altura = float(tela["width"]), float(tela["height"])
            self.segura = {lado: float(segura.get(lado, 0)) for lado in ("top", "bottom", "left", "right")}
        except (KeyError, TypeError, ValueError) as erro:
            raise Uso(f"{caminho}: tela ou area_segura ilegível ({erro})") from erro
        self.elementos: dict[str, dict] = {}
        self.indice: dict[str, str] = {}
        self.grupos: dict[str, list[str]] = {}
        for chave, elemento in (dados.get("elements") or {}).items():
            frame = elemento.get("frame") if isinstance(elemento, dict) else None
            if not (isinstance(frame, list) and len(frame) == 4 and all(isinstance(v, (int, float)) for v in frame)):
                raise Uso(f"{caminho}: elemento {chave!r} sem frame [x, y, largura, altura]")
            self.elementos[nome(chave)] = elemento
            self.indice.setdefault(normal(chave), nome(chave))
            if isinstance(elemento.get("group"), str) and elemento["group"].strip():
                self.grupos.setdefault(normal(elemento["group"]), []).append(nome(chave))

    def __str__(self) -> str:
        return self.caminho.name

    def achar(self, chave: str | None) -> str | None:
        """A chave do elemento com esse nome, comparado sem acento nem caixa, ou None."""
        return chave if chave in self.elementos else self.indice.get(normal(chave))

    def membros(self, chave: str) -> list[str]:
        """O elemento com esse nome ou, sem ele, os elementos do `group` com esse nome."""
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
        pai = self.elementos.get(self.achar(chave) or "", {}).get("parent")
        return self.frame(nome(pai)) if pai and nome(pai) in self.elementos else (0, 0, self.largura, self.altura)

    def inset_do_sistema(self, chave: str, lado: str) -> float:
        """Inset da área segura no pai do elemento, no lado pedido: o `safe_area` que o pai declara (o que o
        sistema informa à view, como `safeAreaInsets`) ou, sem ele, a parte do pai fora da área segura da tela."""
        pai = self.achar(self.elementos.get(self.achar(chave) or "", {}).get("parent")) or ""
        declarada = self.elementos.get(pai, {}).get("safe_area")
        if isinstance(declarada, dict) and isinstance(declarada.get(lado), (int, float)):
            return float(declarada[lado])
        e, t, d, b = self.pai(chave)
        s = self.segura
        return max(0.0, {"top": s["top"] - t, "bottom": b - (self.altura - s["bottom"]),
                         "left": s["left"] - e, "right": d - (self.largura - s["right"])}[lado])

    def ancestrais(self, chave: str) -> set[str]:
        vistos: set[str] = set()
        while (pai := self.elementos.get(chave, {}).get("parent")) and nome(pai) not in vistos:
            chave = nome(pai)
            vistos.add(chave)
        return vistos


def margem(m: Medidas, chave: str, lado: str) -> float | None:
    f = m.frame(chave)
    if f is None:
        return None
    e, t, d, b = m.pai(chave)
    return {"top": f[1] - t, "bottom": b - f[3], "left": f[0] - e, "right": d - f[2]}[lado]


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
    if base == "width":
        return f[2] - f[0]
    if base == "height":
        return f[3] - f[1]
    if base.endswith(" margin"):
        return margem(m, chave, base.split(" ", 1)[0])
    if base == "space to":
        return espaco(m, chave, alvo) if alvo else None
    campo = {"color": "color", "text color": "text_color", "radius": "radius", "font": "font"}.get(base)
    return elemento.get(campo) if campo else None


def fmt(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.1f}"
    if isinstance(v, dict):
        return f"{v.get('size')} {v.get('weight')}"
    return str(v)


def comparar(medido, esperado, tol: float, base: str) -> bool:
    if base in ("color", "text color"):
        return (isinstance(medido, list) and len(medido) >= 3
                and all(abs(float(a) - float(b)) <= tol for a, b in zip(medido[:3], esperado)))
    if base == "font":
        return (isinstance(medido, dict) and abs(float(medido.get("size", -99)) - esperado[0]) <= TOL_FONTE
                and str(medido.get("weight", "")).lower() == esperado[1])
    return isinstance(medido, (int, float)) and abs(float(medido) - float(esperado)) <= tol + 1e-9


def avaliar_linha(m: Medidas, linha: Linha) -> str | None:
    """`None` quando a linha passa; senão o problema."""
    base = linha.base
    if linha.classe == "fixed":
        esperado = valor_fixo(linha)
        medido = medir(m, linha.elemento, base, linha.alvo)
        if medido is None:
            return f"{m}: {linha}: sem medida"
        tipo = esperado[0]
        if tipo == "faixa":
            ok = isinstance(medido, (int, float)) and esperado[1] - FOLGA <= medido <= esperado[2] + FOLGA
            alvo_txt = f"{fmt(esperado[1])}–{fmt(esperado[2])}"
        elif tipo == "font":
            ok = comparar(medido, esperado[1:], 0, base)
            alvo_txt = f"{fmt(esperado[1])} {esperado[2]}"
        else:
            ok = comparar(medido, esperado[1], esperado[2], base)
            alvo_txt = f"{fmt(esperado[1])} ±{fmt(esperado[2])}"
        return None if ok else f"{m}: {linha}: medido {fmt(medido)}, esperado {alvo_txt}"
    tipo, casou = relacao(linha.valor)
    tol = numero(casou["tol"]) if "tol" in casou.re.groupindex and casou["tol"] else (
        TOL_COR if base in ("color", "text color") else TOL_GEOMETRIA)
    if tipo == "equal":
        outro = nome(casou["b"])
        medido, referencia = medir(m, linha.elemento, base, linha.alvo), medir(m, outro, base, linha.alvo)
        if medido is None or referencia is None:
            return f"{m}: {linha}: sem medida ({linha.elemento if medido is None else outro})"
        return None if comparar(medido, referencia if base != "font" else
                                (float(referencia.get("size", -99)), str(referencia.get("weight", "")).lower()),
                                tol, base) else \
            f"{m}: {linha}: medido {fmt(medido)}, esperado equal to {outro} ({fmt(referencia)}) ±{fmt(tol)}"
    if tipo == "system":
        lado = base.split(" ", 1)[0]
        medido = margem(m, linha.elemento, lado)
        if medido is None:
            return f"{m}: {linha}: sem medida"
        esperado = m.inset_do_sistema(linha.elemento, lado) + (numero(casou["n"]) if casou["n"] else 0.0)
        return None if abs(medido - esperado) <= tol else \
            f"{m}: {linha}: medido {fmt(medido)}, esperado system margin " \
            f"({fmt(m.inset_do_sistema(linha.elemento, lado))}) + {casou['n'] or 0} = {fmt(esperado)} ±{fmt(tol)}"
    if tipo == "width":
        e, d = margem(m, linha.elemento, "left"), margem(m, linha.elemento, "right")
        if e is None:
            return f"{m}: {linha}: sem medida"
        if abs(e - d) > tol or (casou["n"] and abs(e - numero(casou["n"])) > tol):
            return f"{m}: {linha}: margens esquerda {fmt(e)} e direita {fmt(d)}, esperado iguais" + \
                (f" a {casou['n']}" if casou["n"] else "") + f" ±{fmt(tol)}"
        return None
    if tipo == "cabe":
        f, conteudo = m.frame(linha.elemento), m.elementos.get(linha.elemento, {}).get("content")
        if f is None or not (isinstance(conteudo, list) and len(conteudo) == 2):
            return f"{m}: {linha}: sem medida (conteudo)"
        if conteudo[1] > f[3] - f[1] + FOLGA or conteudo[0] > f[2] - f[0] + FOLGA:
            return f"{m}: {linha}: conteúdo {fmt(float(conteudo[0]))}×{fmt(float(conteudo[1]))} não cabe em " \
                   f"{fmt(f[2] - f[0])}×{fmt(f[3] - f[1])}"
        return None
    if tipo == "ordem":
        nomes = [nome(n) for n in re.split(r",\s*", casou["list"])]
        frames = [m.frame(n) for n in nomes]
        if None in frames:
            return f"{m}: {linha}: sem medida ({', '.join(n for n, f in zip(nomes, frames) if f is None)})"
        i = 1 if casou["axis"] == "vertical" else 0
        centros = [(f[i] + f[i + 2]) / 2 for f in frames]
        return None if all(a < b for a, b in zip(centros, centros[1:])) else \
            f"{m}: {linha}: ordem {casou['axis']} medida {', '.join(n for _, n in sorted(zip(centros, nomes)))}"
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
        i = {"left": 0, "top": 1, "right": 2, "bottom": 3}[casou["side"]]
        return None if abs(f[i] - g[i]) <= tol else \
            f"{m}: {linha}: borda {casou['side']} {fmt(float(f[i]))}, {outro} {fmt(float(g[i]))} ±{fmt(tol)}"
    i = 1 if casou["vertical"] else 0
    c1, c2 = (f[i] + f[i + 2]) / 2, (g[i] + g[i + 2]) / 2
    return None if abs(c1 - c2) <= tol else f"{m}: {linha}: centro {fmt(c1)}, {outro} {fmt(c2)} ±{fmt(tol)}"


def alvo_minimo(m: Medidas, chave: str, declarados: dict[str, float], padrao: float | None) -> float | None:
    """O `minimum target` que o contrato declara no container mais próximo do elemento, ou o da plataforma."""
    vistos: set[str] = set()
    while chave and chave not in vistos:
        if chave in declarados:
            return declarados[chave]
        vistos.add(chave)
        chave = nome(m.elementos.get(chave, {}).get("parent") or "")
    return padrao


def integridade(m: Medidas, declarados: dict[str, float] | None = None,
                escopo: set[str] | None = None) -> list[str]:
    """Checagens de integridade dos elementos do `scope` e dos seus descendentes (None: a tela inteira);
    sobreposição conta quando um dos dois está no escopo."""
    problemas: list[str] = []
    s = m.segura
    seguro = (s["left"], s["top"], m.largura - s["right"], m.altura - s["bottom"])
    minimo = ALVO_MINIMO.get(m.plataforma or "")
    if minimo is None:
        problemas.append(f"{m}: plataforma {m.plataforma!r}, esperado ios ou android")
    julgados = [k for k, e in m.elementos.items() if e.get("role") not in ("container", "system")]
    no_escopo = {k for k in julgados if escopo is None or k in escopo or m.ancestrais(k) & escopo}
    for chave, elemento in m.elementos.items():
        if elemento.get("role") not in PAPEIS:
            problemas.append(f"{m}: {chave}: papel {elemento.get('role')!r}, esperado {', '.join(PAPEIS)}")
    for chave in (k for k in julgados if k in no_escopo):
        elemento, f = m.elementos[chave], m.frame(chave)
        if elemento.get("role") == "text" and "truncated" not in elemento:
            problemas.append(f"{m}: integridade: {chave}: texto sem a medida truncado")
        if elemento.get("truncated"):
            problemas.append(f"{m}: integridade: {chave}: texto truncado")
        if (f[0] < seguro[0] - FOLGA or f[1] < seguro[1] - FOLGA or f[2] > seguro[2] + FOLGA
                or f[3] > seguro[3] + FOLGA):
            problemas.append(f"{m}: integridade: {chave}: fora da área segura")
        alvo = alvo_minimo(m, chave, declarados or {}, minimo)
        if elemento.get("role") == "control" and alvo and min(f[2] - f[0], f[3] - f[1]) < alvo - FOLGA:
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
    alvos = [(l, v[1]) for l in linhas if l.base == "minimum target" and l.classe == "fixed" and (v := valor_fixo(l))]
    problemas: list[str] = []
    for m in medidas:
        if vistas and m.vista is None:
            problemas.append(f"{m}: sem `view`, a tabela declara {', '.join(vistas)}")
        elif vistas and m.vista not in vistas:
            problemas.append(f"{m}: vista {m.vista!r} fora da coluna vista da tabela ({', '.join(vistas)})")
        if commit and m.dados.get("commit") != commit:
            problemas.append(f"{m}: commit {m.dados.get('commit')!r}, esperado {commit}")
        for dimensao, valor in m.variante.items():
            if dimensao not in declaradas:
                problemas.append(f"{m}: variante {dimensao}={valor} fora de `- variants:` do contrato")
            elif normal(valor) not in {normal(v) for v in declaradas[dimensao]}:
                problemas.append(f"{m}: variante {dimensao}={valor!r}, o contrato declara "
                                 f"{', '.join(declaradas[dimensao])}")
        aplicaveis = [l for l in linhas if l.aplica(m.variante.get("mode"), m.vista)]
        escopo = {k for l in aplicaveis for k in m.membros(l.elemento)}
        problemas.extend(integridade(m, {k: valor for l, valor in alvos if l in aplicaveis
                                         for k in m.membros(l.elemento)}, escopo))
    for dimensao, valores in declaradas.items():
        for valor in valores:
            if not any(normal(m.variante.get(dimensao)) == normal(valor) for m in medidas):
                problemas.append(f"variante sem medida: {dimensao}={valor}")
    for linha in linhas:
        if linha.classe not in ("fixed", "relative") or not linha.medida() or linha.valor.lower() == "no source":
            continue
        if linha.classe == "fixed" and valor_fixo(linha) is None or linha.classe == "relative" and (
                relacao(linha.valor) is None):
            problemas.append(f"{linha}: valor ilegível {linha.valor!r} (confira com `appearance.py contract`)")
            continue
        aplicaveis = [m for m in medidas if linha.aplica(m.variante.get("mode"), m.vista)]
        if not aplicaveis:
            problemas.append(f"{linha}: sem medida em nenhuma variante")
        if linha.base == "minimum target":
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
    print(f"result: {'failed' if problemas else 'approved'}")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
