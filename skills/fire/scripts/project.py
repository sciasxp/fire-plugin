#!/usr/bin/env python3
"""Carrega, valida, aprova e congela o perfil de projeto do Fire (formato em `references/perfil.md`).

Uso:
  python3 project.py validate <arquivo>
  python3 project.py select --cwd <dir> [--name <projeto>] [--profiles <dir>]
  python3 project.py approve <arquivo> --hash <hash>
  python3 project.py freeze <arquivo> <run_dir>
  python3 project.py run <run_dir>

`validar` sai com 0 e sem texto se o perfil é válido; com 1 e um erro por linha em stderr se é
inválido, ilegível ou tem campos duplicados com valores diferentes. `validar` também exige que
`platform` nomeie um `plataformas/<id>.md` válido e confere placeholders, `xcodeproj` e os gates
contra o que essa plataforma declara (`placeholder`, `profile_fields`).

`select` imprime o caminho do perfil e sai com 0: vale `.fire/project.md` no checkout principal do repositório de
`--cwd` e, sem ele, o perfil de `--profiles` cujo `repository` é esse. Sem perfil único e válido, sai com 2 e imprime
em stdout `reason: <texto>` e `candidates: <a;b>`.
`--profiles` assume `$FIRE_PROJECTS` quando definido e não vazio, senão `<config>/projects`. `<config>` é `$FIRE_CONFIG`
ou `~/.config/fire`.

`aprovar` registra em `<config>/approved.json` que o humano aprovou os comandos de um `.fire/project.md`, que vêm do
repositório e podem ser de terceiros. `--hash` é o que o `step.py open` mostrou ao lado dos comandos: com o arquivo
mudado desde então, sai com 2 e não aprova.

`freeze` grava `<run_dir>/project.md`, o perfil com todos os campos (os omitidos com o valor padrão). Sai com 2, sem
gravar, se o perfil é inválido, se os comandos dele não foram aprovados ou se a cópia já existe.

`execution` resolve o projeto de uma execução existente: imprime `project: <nome>` e `profile: <caminho>` e sai com 0
quando `run.md` tem a nota `project:` e `project.md` é uma cópia válida; senão sai com 2 e imprime em stdout
`reason: <texto>`.

Erro de uso (argumento ausente ou inválido) sai com 1, com a mensagem em stderr e stdout vazio."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

CAMPOS = (
    "profile", "name", "repository", "worktree_prefix", "key", "bug_branch", "feature_branch",
    "base", "forbidden_bases", "platform", "xcodeproj", "test", "gate",
    "test_pattern", "test_paths", "database_trigger", "handoff", "teardown",
)
# ausência equivale a `-`
CAMPOS_OPCIONAIS = ("setup", "execution_authorization", "sensitive_paths", "red", "command_wrapper",
                    "knowledge", "knowledge_command", "ontology")
# valor do campo que o perfil omite; `worktree_prefix` vem do nome e o `repository` de `.fire/project.md`, da pasta dele
PADROES = {
    "key": "-", "bug_branch": "fix", "feature_branch": "feat", "forbidden_bases": "-", "platform": "generic",
    "xcodeproj": "-", "database_trigger": "database", "handoff": "-", "teardown": "-",
    **{campo: "-" for campo in CAMPOS_OPCIONAIS},
}
PILHA_PADRAO = ("3. A biblioteca padrão da linguagem, na versão que o projeto declara.\n"
                "4. A plataforma: o que o framework em uso já oferece.")
# o que o Fire ou um worker executa: mudar um destes num `.fire/project.md` pede nova aprovação
CAMPOS_DE_COMANDO = ("test", "gate", "setup", "teardown", "command_wrapper",
                     "knowledge_command")
NO_REPOSITORIO = Path(".fire") / "project.md"
PLATAFORMAS = Path(__file__).resolve().parent.parent / "plataformas"
CAMPOS_PLATAFORMA = ("platform", "id", "tools", "probe", "placeholder", "profile_fields")
# campos do perfil que a plataforma pode exigir preenchidos; nos demais perfis eles valem `-`
CAMPOS_DO_PERFIL_DE_PLATAFORMA = ("xcodeproj",)
SECOES_PLATAFORMA = ("## Preflight", "## Resources", "## Teardown")
SECAO_PLATAFORMA_OPCIONAL = "## Hosts"
SECAO_PLATAFORMA_VALIDACAO = "## Visual validation"
SECAO_PLATAFORMA_TESTES_NOVOS = "## New tests"
GATILHOS_FIXOS = ("sync", "security", "cross-module", "ontology", "human")
WORKTREE = "{WORKTREE}"
# SHA da base da execução (`run.md`, `base: <ref> @ <sha>`); só no `gate`, que compara com a base
BASE_SHA = "{BASE_SHA}"
# o `handoff` é texto para o humano, trocado pelo Orchestrator na etapa 6
DO_HANDOFF = ("{BRANCH}", "{BASE}", "{RUN_DIR}")
COM_VALOR_VAZIO = ("key", "forbidden_bases", "handoff", "teardown", "xcodeproj", *CAMPOS_OPCIONAIS)
# variáveis que fazem o git responder por outro repositório que não o de `-C`
GIT_DO_AMBIENTE = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

CAMPO = re.compile(r"^-\s+([^\s:]+):\s*(.*?)\s*$")
CRASE_ENVOLVENDO_TUDO = re.compile(r"`([^`]*)`")
# `${NOME}` é expansão de shell, não placeholder
PLACEHOLDER = re.compile(r"(?<!\$)\{[A-Z_]+\}")
NOTA_PROJETO = re.compile(r"^- \S+ project: (\S+)(?: from (.+?))?\s*$")
SLUG = re.compile(r"[a-z0-9-]+")
MINUSCULAS = re.compile(r"[a-z]+")
BASES = re.compile(r"-|[^\s;]+(;[^\s;]+)*")
FERRAMENTAS = re.compile(r"[a-z0-9._-]+(;[a-z0-9._-]+)*")
# o orquestrador cola a sonda sem aspas num comando: nada de metacaractere de shell
SONDA = re.compile(r"[A-Za-z0-9_./=-]+( [A-Za-z0-9_./=-]+)*")


class PerfilInvalido(ValueError):
    pass



def trocar_worktree(comando: str, worktree: str) -> str:
    """Troca `{WORKTREE}` pelo caminho citado conforme as aspas do perfil em volta dele: fora de aspas, por
    `shlex.quote`; dentro de aspas duplas, com `\\`, `"`, `$` e a crase escapados; dentro de aspas simples,
    fechando e reabrindo a aspa (`'\\''`). Caminho sem caractere especial sai como está nos dois últimos casos."""
    saida: list[str] = []
    estado, i = "", 0
    while i < len(comando):
        if comando.startswith(WORKTREE, i):
            if not estado:
                saida.append(shlex.quote(worktree))
            elif estado == '"':
                saida.append(re.sub(r'([\\"$`])', r"\\\1", worktree))
            else:
                saida.append(worktree.replace("'", "'\\''"))
            i += len(WORKTREE)
            continue
        c = comando[i]
        if c == "\\" and estado != "'" and i + 1 < len(comando):
            saida.append(comando[i:i + 2])
            i += 2
            continue
        if not estado and c in "'\"":
            estado = c
        elif estado and c == estado:
            estado = ""
        saida.append(c)
        i += 1
    return "".join(saida)

def _registrar(dados: dict[str, str], chave: str, valor: str) -> None:
    if chave in dados and dados[chave] != valor:
        raise PerfilInvalido(f"{chave}: valores conflitantes ({dados[chave]!r} e {valor!r})")
    dados[chave] = valor


def carregar(caminho: Path) -> dict[str, str]:
    """Campos `- campo: valor` antes do primeiro `## `; cada seção vira uma chave com as linhas não vazias.

    No cabeçalho, só linha em branco, título `# ...` e campo são aceitos; qualquer outra levanta `PerfilInvalido`.

    `## Stack` vira `pilha`; qualquer outra seção vira `## Título`, que `validar` rejeita e
    `validar_plataforma` aceita nas seções da plataforma."""
    cabecalho: list[str] = []
    secoes: list[tuple[str, list[str]]] = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if linha.startswith("## "):
            titulo = linha[3:].strip()
            secoes.append(("pilha" if titulo == "Stack" else f"## {titulo}", []))
        elif secoes:
            if linha.strip():
                secoes[-1][1].append(linha.strip())
        else:
            cabecalho.append(linha)

    dados: dict[str, str] = {}
    for linha in cabecalho:
        if not linha.strip() or linha.startswith("# "):
            continue
        campo = CAMPO.match(linha)
        if campo is None:
            raise PerfilInvalido(f"linha não reconhecida: {linha!r}")
        valor = campo[2]
        if envolvido := CRASE_ENVOLVENDO_TUDO.fullmatch(valor):
            valor = envolvido[1]
        _registrar(dados, campo[1], valor)
    for chave, linhas in secoes:
        _registrar(dados, chave, "\n".join(linhas))
    return dados


def pasta_de_config() -> Path:
    """`$FIRE_CONFIG` ou `~/.config/fire`: perfis, plataformas e aprovações de quem usa o Fire."""
    return Path(os.environ.get("FIRE_CONFIG") or Path.home() / ".config" / "fire")


def do_repositorio(caminho: Path) -> bool:
    """O perfil é o `.fire/project.md` versionado num repositório."""
    return caminho.parts[-2:] == NO_REPOSITORIO.parts


def carregar_perfil(caminho: Path) -> dict[str, str]:
    """O perfil com todos os campos: os omitidos entram com o padrão."""
    dados = carregar(caminho)
    if do_repositorio(caminho):
        if "repository" in dados:
            raise PerfilInvalido(f"repository: não se declara em {NO_REPOSITORIO}, vale a pasta do arquivo")
        dados["repository"] = os.path.abspath(caminho.parent.parent)
    if "name" in dados:
        dados.setdefault("worktree_prefix", f"{dados['name']}-fire")
    dados.setdefault("pilha", PILHA_PADRAO)
    return {**PADROES, **dados}


def nome_esperado(caminho: Path, dados: dict[str, str]) -> str:
    """O nome que `validar` exige: o do arquivo ou, em `.fire/project.md`, o que ele declara."""
    return dados.get("name", "") if do_repositorio(caminho) else caminho.stem


def comandos(dados: dict[str, str]) -> dict[str, str]:
    return {campo: dados[campo] for campo in CAMPOS_DE_COMANDO if dados.get(campo, "-") != "-"}


def impressao(dados: dict[str, str]) -> str:
    """Hash do repositório (caminho real) e dos comandos do perfil."""
    raiz = os.path.realpath(os.path.expanduser(dados["repository"]))
    return hashlib.sha256(json.dumps([raiz, comandos(dados)], sort_keys=True).encode()).hexdigest()


def _aprovados() -> list[str]:
    """Hashes aprovados; arquivo ausente ou ilegível não aprova nada."""
    try:
        lidos = json.loads((pasta_de_config() / "approved.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [h for h in lidos if isinstance(h, str)] if isinstance(lidos, list) else []


def aprovado(caminho: Path, dados: dict[str, str]) -> bool:
    """Perfil fora do repositório é de quem usa o Fire e dispensa aprovação."""
    return not do_repositorio(caminho) or impressao(dados) in _aprovados()


def aprovar(dados: dict[str, str]) -> None:
    pasta = pasta_de_config()
    pasta.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=pasta, prefix=".approved-", delete=False, encoding="utf-8") as saida:
        json.dump(sorted({*_aprovados(), impressao(dados)}), saida, indent=1)
    os.replace(saida.name, pasta / "approved.json")


def _chave_valida(valor: str) -> bool:
    if valor == "-":
        return True
    try:
        return re.compile(valor).search("") is None
    except (re.error, OverflowError, RecursionError):
        return False


def validar_plataforma(dados: dict[str, str], nome_arquivo: str) -> list[str]:
    """Erros da plataforma (`plataformas/<id>.md`, já passada por `carregar`); lista vazia quando válida."""
    erros: list[str] = []
    conhecidas = (*CAMPOS_PLATAFORMA, *SECOES_PLATAFORMA, SECAO_PLATAFORMA_OPCIONAL, SECAO_PLATAFORMA_VALIDACAO,
                  SECAO_PLATAFORMA_TESTES_NOVOS)
    erros.extend(f"{chave}: campo ou seção desconhecida" for chave in dados if chave not in conhecidas)

    def exige(campo: str, vale, regra: str) -> None:
        if campo not in dados:
            erros.append(f"{campo}: campo ausente")
        elif not vale(dados[campo]):
            erros.append(f"{campo}: {regra}")

    exige("platform", lambda v: v == "fire-platform/1", "deve ser fire-platform/1")
    exige("id", lambda v: SLUG.fullmatch(v) and v == nome_arquivo,
          f"deve ser [a-z0-9-]+ e igual ao nome do arquivo sem .md ({nome_arquivo})")
    exige("tools", FERRAMENTAS.fullmatch, "deve ser [a-z0-9._-]+ separados por ';', sem espaço")
    exige("probe", lambda v: SONDA.fullmatch(v) and (v.split(" ")[0] in dados.get("tools", "").split(";")
                                                      or (v.startswith("./") and ".." not in v.split(" ")[0].split("/"))),
          "deve ser palavras de [A-Za-z0-9_./=-] separadas por espaço, com a primeira em ferramentas ou começando por ./ (relativa à worktree, sem '..')")
    exige("placeholder", lambda v: v == "-" or (PLACEHOLDER.fullmatch(v) and v != WORKTREE),
          f"deve ser '-' ou um marcador {{NOME}} de [A-Z_] diferente de {WORKTREE}")
    exige("profile_fields", lambda v: v == "-" or all(c in CAMPOS_DO_PERFIL_DE_PLATAFORMA for c in v.split(";")),
          f"deve ser '-' ou nomes de {';'.join(CAMPOS_DO_PERFIL_DE_PLATAFORMA)} separados por ';', sem espaço")
    erros.extend(f"{secao}: seção ausente ou vazia" for secao in SECOES_PLATAFORMA if not dados.get(secao))
    return erros


def arquivo_da_plataforma(nome: str, plataformas: Path = PLATAFORMAS) -> Path:
    """`<id>.md` da skill ou, se ela não o tem, o de `<config>/platforms`."""
    da_skill, externo = plataformas / f"{nome}.md", pasta_de_config() / "platforms" / f"{nome}.md"
    return externo if not da_skill.exists() and externo.exists() else da_skill


def _plataforma(nome: str, plataformas: Path) -> tuple[dict[str, str] | None, str | None]:
    """`(dados, None)` se `name` é uma plataforma utilizável em `plataformas`; senão `(None, motivo)`."""
    if not SLUG.fullmatch(nome):
        return None, "deve ser [a-z0-9-]+, o nome de um plataformas/<id>.md"
    arquivo = arquivo_da_plataforma(nome, plataformas)
    if not arquivo.exists():
        return None, f"{arquivo} não existe"
    try:
        dados = carregar(arquivo)
        erros = validar_plataforma(dados, nome)
    except (OSError, UnicodeDecodeError, PerfilInvalido) as erro:
        erros = [str(erro)]
    if erros:
        return None, f"{arquivo} inválida ({'; '.join(erros)})"
    return dados, None


def validar(perfil: dict[str, str], nome_arquivo: str, plataformas: Path = PLATAFORMAS) -> list[str]:
    """Erros do perfil, um por item; lista vazia quando válido.

    `platform` precisa nomear um arquivo de `plataformas` que passe em `validar_plataforma`; com ele carregado,
    placeholders, `xcodeproj`, `test` e `gate` são conferidos contra o que a plataforma declara.
    Com a plataforma inválida só vale o erro `platform:`, e essas regras ficam de fora."""
    erros: list[str] = []
    dados_plataforma, erro_plataforma = (
        _plataforma(perfil["platform"], plataformas) if "platform" in perfil else (None, None))
    marcador = "-" if dados_plataforma is None else dados_plataforma["placeholder"]
    aceitos: tuple[str, ...] | None = None  # sem plataforma utilizável, placeholders não são julgados
    if dados_plataforma is not None:
        aceitos = (WORKTREE,) if marcador == "-" else (marcador, WORKTREE)
    com_valor_vazio = f"{', '.join(COM_VALOR_VAZIO[:-1])} e {COM_VALOR_VAZIO[-1]}"

    for chave in perfil:
        if chave.startswith("## "):
            erros.append(f"{chave}: seção desconhecida (só existe '## Stack')")
        elif chave != "pilha" and chave not in (*CAMPOS, *CAMPOS_OPCIONAIS):
            erros.append(f"{chave}: campo desconhecido")
        else:
            if chave in CAMPOS and chave not in COM_VALOR_VAZIO and perfil[chave] == "-":
                erros.append(f"{chave}: '-' só é aceito em {com_valor_vazio}")
            if aceitos is not None:
                # o preparo roda antes dos recursos da plataforma: só a worktree existe
                aceitos_no_campo = ((WORKTREE,) if chave == "setup"
                                    else (*aceitos, BASE_SHA) if chave == "gate"
                                    else DO_HANDOFF if chave == "handoff" else aceitos)
                for achado in PLACEHOLDER.findall(perfil[chave]):
                    if achado not in aceitos_no_campo:
                        erros.append(
                            f"{chave}: placeholder desconhecido {achado} (aceitos: {', '.join(aceitos_no_campo)})")

    def exige(campo: str, vale, regra: str) -> None:
        if campo not in perfil:
            erros.append(f"{campo}: campo ausente")
        elif not vale(perfil[campo]):
            erros.append(f"{campo}: {regra}")

    exige("profile", lambda v: v == "fire-project/1", "deve ser fire-project/1")
    exige("name", lambda v: SLUG.fullmatch(v) and v == nome_arquivo,
          f"deve ser [a-z0-9-]+ e igual ao nome do arquivo sem .md ({nome_arquivo})")
    exige("repository", lambda v: os.path.isabs(os.path.expanduser(v)), "deve ser caminho absoluto (aceita ~)")
    exige("worktree_prefix", SLUG.fullmatch, "deve ser [a-z0-9-]+")
    exige("key", _chave_valida, "deve ser '-' ou regex válida que não casa com texto vazio")
    exige("bug_branch", MINUSCULAS.fullmatch, "deve ser [a-z]+")
    exige("feature_branch", MINUSCULAS.fullmatch, "deve ser [a-z]+")
    exige("base", lambda v: v != "-" and v != "" and ".." not in v and not re.search(r"\s", v),
          "deve ser nome de branch sem espaço nem '..', não vazio e diferente de '-'")
    exige("forbidden_bases",
          lambda v: BASES.fullmatch(v) and perfil.get("base") not in v.split(";"),
          "deve ser '-' ou nomes separados por ';' sem espaço, sem incluir base")
    if "platform" not in perfil:
        erros.append("platform: campo ausente")
    elif erro_plataforma is not None:
        erros.append(f"platform: {erro_plataforma}")
    # sem plataforma utilizável só a presença é conferida: o erro `platform:` já barra o perfil
    vale_xcodeproj = vale_gate = lambda v: True
    regra_xcodeproj = regra_gate = ""
    if dados_plataforma is not None:
        if "xcodeproj" in dados_plataforma["profile_fields"].split(";"):
            vale_xcodeproj, regra_xcodeproj = (lambda v: v.endswith(".xcodeproj")), "deve terminar em .xcodeproj"
        else:
            vale_xcodeproj, regra_xcodeproj = (lambda v: v == "-"), f"deve ser '-' na plataforma {perfil['platform']}"
        if marcador == "-":
            vale_gate, regra_gate = bool, "não pode ser vazio"
        else:
            vale_gate, regra_gate = (lambda v: marcador in v), f"deve conter {marcador}"
    exige("xcodeproj", vale_xcodeproj, regra_xcodeproj)
    exige("test", vale_gate, regra_gate)
    exige("gate", vale_gate, regra_gate)
    exige("test_pattern", bool, "não pode ser vazio")
    exige("test_paths", bool, "não pode ser vazio")
    exige("database_trigger", lambda v: MINUSCULAS.fullmatch(v) and v not in GATILHOS_FIXOS,
          f"deve ser [a-z]+ e fora de {';'.join(GATILHOS_FIXOS)}")
    exige("handoff", bool, "deve ser '-' ou o texto que o Fire mostra ao humano no fim")
    exige("teardown", lambda v: v == "-" or WORKTREE in v, f"deve ser '-' ou conter {WORKTREE}")
    if "setup" in perfil:
        exige("setup", lambda v: v == "-" or WORKTREE in v, f"deve ser '-' ou conter {WORKTREE}")
    if "execution_authorization" in perfil:
        exige("execution_authorization", lambda v: v in ("-", "contract"), "deve ser '-' ou contract")
    if "sensitive_paths" in perfil:
        exige("sensitive_paths",
              lambda v: v == "-" or all(g and g == g.strip() and g != "-" and not g.startswith("/") for g in v.split(";")),
              "deve ser '-' ou globs relativos ao repositório separados por ';'")
    if "red" in perfil:
        # `verify`: o `rounds.py build` roda o comando de `## Red` no commit só de teste
        exige("red", lambda v: v in ("-", "verify"), "deve ser '-' ou verify")
    if "command_wrapper" in perfil:
        exige("command_wrapper", lambda v: v == "-" or bool(_palavras(v)), "deve ser '-' ou um comando simples")
    if "knowledge" in perfil:
        exige("knowledge", lambda v: v == "-" or all(g and g == g.strip() and not g.startswith("/")
                                                        for g in v.split(";")),
              "deve ser '-' ou caminhos relativos ao repositório separados por ';'")
    if "knowledge_command" in perfil:
        exige("knowledge_command", bool, "deve ser '-' ou um comando, que recebe o título da tarefa no fim")
    if "ontology" in perfil:
        exige("ontology", lambda v: v in ("-", "yes"), "deve ser '-' ou yes")

    if "pilha" not in perfil:
        erros.append("pilha: seção '## Stack' ausente")
    else:
        itens = perfil["pilha"].split("\n")
        if len(itens) != 2 or not itens[0].startswith("3. ") or not itens[1].startswith("4. "):
            erros.append("pilha: deve ter exatamente 2 linhas, a primeira começando por '3. ' e a segunda por '4. '")
    return erros


def _palavras(comando: str) -> list[str]:
    try:
        return shlex.split(comando)
    except ValueError:
        return []


class SelecaoIndefinida(Exception):
    """Nenhum perfil único e válido para o pedido; `candidates` são nomes de perfis válidos, ordenados."""

    def __init__(self, motivo: str, candidatos: list[str] | None = None):
        super().__init__(motivo)
        self.motivo = motivo
        self.candidatos = list(candidatos or [])


def _ler(caminho: Path, nome: str | None = None,
         plataformas: Path = PLATAFORMAS) -> tuple[dict[str, str] | None, list[str]]:
    """Campos do perfil e seus erros de validação; `(None, [erro])` se o arquivo nem carrega.

    `name` é o nome esperado do perfil; sem ele vale o do arquivo sem `.md`."""
    try:
        dados = carregar_perfil(caminho)
    except (OSError, UnicodeDecodeError, PerfilInvalido) as erro:
        return None, [str(erro)]
    return dados, validar(dados, nome_esperado(caminho, dados) if nome is None else nome, plataformas)


def _raiz_do_checkout(cwd: Path, candidatos: list[str]) -> Path:
    """Raiz do repositório de `cwd`; o pai do `--git-common-dir` leva a worktree vinculada ao checkout principal."""
    try:
        saida = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True,
            env={chave: valor for chave, valor in os.environ.items() if chave not in GIT_DO_AMBIENTE})
    except OSError as erro:
        raise SelecaoIndefinida(f"não foi possível executar o git: {erro}", candidatos) from erro
    if saida.returncode != 0:
        raise SelecaoIndefinida("fora de repositório git", candidatos)
    linhas = saida.stdout.splitlines()
    if len(linhas) != 1 or not os.path.isabs(linhas[0]):
        raise SelecaoIndefinida(f"saída inesperada do git: {saida.stdout!r}", candidatos)
    return Path(linhas[0]).parent


def _aponta_para(repositorio: str | None, raiz: Path) -> bool:
    """`repository` do perfil (aceita `~`) é o mesmo diretório que `raiz`, comparados pelo realpath."""
    if not repositorio:
        return False
    expandido = os.path.expanduser(repositorio)
    # relativo nunca casa: o realpath o resolveria contra o cwd do processo
    return os.path.isabs(expandido) and os.path.realpath(expandido) == os.path.realpath(raiz)


def _no_repositorio(cwd: Path) -> Path | None:
    try:
        caminho = _raiz_do_checkout(cwd, []) / NO_REPOSITORIO
    except SelecaoIndefinida:
        return None
    return caminho if caminho.exists() else None


def _valido_ou_indefinido(caminho: Path) -> Path:
    if erros := _ler(caminho)[1]:
        raise SelecaoIndefinida(f"{caminho} inválido: {'; '.join(erros)}")
    return Path(os.path.abspath(caminho))


def congelar(caminho: Path, run_dir: Path) -> Path:
    """Grava `<run_dir>/project.md` com todos os campos; perfil inválido ou não aprovado levanta `PerfilInvalido`."""
    dados, erros = _ler(caminho)
    if dados is None or erros:
        raise PerfilInvalido("; ".join(erros))
    if not aprovado(caminho, dados):
        raise PerfilInvalido(f"comandos de {caminho} sem aprovação do humano (hash {impressao(dados)})")
    destino = run_dir / "project.md"
    linhas = [f"- {campo}: {dados[campo]}" for campo in (*CAMPOS, *CAMPOS_OPCIONAIS)]
    with destino.open("x", encoding="utf-8") as saida:
        saida.write(f"# Project {dados['name']}\n" + "\n".join(linhas) + f"\n\n## Stack\n{dados['pilha']}\n")
    return destino


def selecionar(perfis: Path, cwd: Path, nome: str | None = None) -> Path:
    """Caminho absoluto do perfil de `name`; sem ele, o `.fire/project.md` do repositório git de `cwd` ou o único perfil
    de `perfis` cujo `repository` é esse repositório. Com `name`, o de `perfis` vence o do repositório.

    Falha fechado: perfil nomeado ou casado que seja inválido levanta `SelecaoIndefinida` e nunca cai em outro.
    Perfil que nem carrega não casa com nada e nunca é candidato."""
    arquivos = sorted((c for c in perfis.glob("*.md") if c.name != "README.md" and c.is_file()),
                      key=lambda c: c.stem)
    lidos = {arquivo: _ler(arquivo) for arquivo in arquivos}
    validos = [a.stem for a, (dados, erros) in lidos.items() if dados is not None and not erros]

    if nome is not None:
        # procura entre os arquivos listados, não por `perfis / f"{nome}.md"`: o nome não escapa da pasta
        escolhido = next((a for a in arquivos if a.stem == nome), None)
        if escolhido is None:
            if (do_cwd := _no_repositorio(cwd)) and (_ler(do_cwd)[0] or {}).get("name") == nome:
                return _valido_ou_indefinido(do_cwd)
            raise SelecaoIndefinida(f"não existe perfil {nome!r} em {perfis}", validos)
        erros = lidos[escolhido][1]
        if erros:
            raise SelecaoIndefinida(f"perfil {nome!r} inválido: {'; '.join(erros)}")
        return Path(os.path.abspath(escolhido))

    raiz = _raiz_do_checkout(cwd, validos)
    if (raiz / NO_REPOSITORIO).exists():
        return _valido_ou_indefinido(raiz / NO_REPOSITORIO)
    casados = [a for a, (dados, _) in lidos.items()
               if dados is not None and _aponta_para(dados.get("repository"), raiz)]
    if not casados:
        motivo = f"nenhum perfil para o repositório {raiz}"
        ilegiveis = [f"{a.stem} ({erros[0]})" for a, (dados, erros) in lidos.items() if dados is None]
        if ilegiveis:
            motivo += f"; perfis que não carregam: {', '.join(ilegiveis)}"
        raise SelecaoIndefinida(motivo, validos)
    if len(casados) > 1:
        raise SelecaoIndefinida(
            f"mais de um perfil para o repositório {raiz}: {';'.join(a.stem for a in casados)}",
            [a.stem for a in casados if not lidos[a][1]])
    erros = lidos[casados[0]][1]
    if erros:
        raise SelecaoIndefinida(f"perfil {casados[0].stem!r} casa com {raiz} mas é inválido: {'; '.join(erros)}")
    return Path(os.path.abspath(casados[0]))


class ExecucaoIndefinida(Exception):
    """Não há projeto único e válido para a execução; `reason` diz por quê."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def _perfil_valido_ou_falha(caminho: Path, nome: str, plataformas: Path, onde: str) -> Path:
    dados, erros = _ler(caminho, nome, plataformas)
    if dados is None:
        raise ExecucaoIndefinida(f"{onde} ilegível: {erros[0]}")
    if erros:
        raise ExecucaoIndefinida(f"{onde} inválido: {'; '.join(erros)}")
    return Path(os.path.abspath(caminho))


def perfil_da_execucao(run_dir: Path, plataformas: Path = PLATAFORMAS) -> tuple[str, Path]:
    """`(nome do projeto, caminho absoluto do perfil)` da execução em `run_dir`.

    Vale a cópia `run_dir/project.md` junto da nota `project:` de `run.md`; sem uma delas, ou com perfil inválido,
    levanta `ExecucaoIndefinida`."""
    run_md = run_dir / "run.md"
    try:
        linhas = run_md.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise ExecucaoIndefinida(f"{run_md} ausente") from None
    except (OSError, UnicodeDecodeError) as erro:
        raise ExecucaoIndefinida(f"{run_md} ilegível: {erro}") from erro
    nomes = sorted({nota[1] for linha in linhas if (nota := NOTA_PROJETO.match(linha))})
    if len(nomes) > 1:
        raise ExecucaoIndefinida(f"notas project: conflitantes ({';'.join(nomes)})")
    copia = run_dir / "project.md"
    if nomes and copia.exists():
        return nomes[0], _perfil_valido_ou_falha(copia, nomes[0], plataformas, str(copia))
    if copia.exists():
        raise ExecucaoIndefinida(f"{copia} sem nota project: em run.md")
    if nomes:
        raise ExecucaoIndefinida(f"nota project: {nomes[0]} sem {copia}")
    raise ExecucaoIndefinida(f"{run_md} sem nota project: e sem {copia}")


def _cli_execucao(run_dir: Path) -> int:
    try:
        nome, caminho = perfil_da_execucao(run_dir)
    except ExecucaoIndefinida as erro:
        print(f"reason: {erro.motivo}")
        return 2
    print(f"project: {nome}")
    print(f"profile: {caminho}")
    return 0


def _cli_validar(arquivo: Path) -> int:
    try:
        dados = carregar_perfil(arquivo)
        erros = validar(dados, nome_esperado(arquivo, dados))
    except (OSError, UnicodeDecodeError, PerfilInvalido) as erro:
        print(f"{arquivo}: {erro}", file=sys.stderr)
        return 1
    for erro in erros:
        print(erro, file=sys.stderr)
    return 1 if erros else 0


def _cli_aprovar(arquivo: Path, visto: str) -> int:
    dados, erros = _ler(arquivo)
    if dados is None or erros:
        print(f"reason: {arquivo} inválido: {'; '.join(erros)}")
        return 2
    if visto != impressao(dados):
        print(f"reason: os comandos de {arquivo} mudaram depois de mostrados; rode step.py open de novo")
        return 2
    aprovar(dados)
    print(f"aprovado: {visto}")
    return 0


def _cli_congelar(arquivo: Path, run_dir: Path) -> int:
    try:
        print(f"profile: {congelar(arquivo, run_dir)}")
    except (PerfilInvalido, OSError) as erro:
        print(f"reason: {erro}")
        return 2
    return 0


def _cli_selecionar(perfis: Path, cwd: Path, nome: str | None) -> int:
    try:
        escolhido = selecionar(perfis, cwd, nome)
    except SelecaoIndefinida as erro:
        print(f"reason: {erro.motivo}")
        print(f"candidates: {';'.join(erro.candidatos)}")
        return 2
    print(escolhido)
    return 0


def _pasta_de_perfis() -> Path:
    """`$FIRE_PROJECTS` quando definido e não vazio (uso do harness); senão `<config>/projects`."""
    return Path(os.environ.get("FIRE_PROJECTS") or pasta_de_config() / "projects")


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # erro de uso sai com 1: o 2 é de SelecaoIndefinida e ExecucaoIndefinida, que o chamador lê como "perfil indefinido"
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: erro: {message}\n")


def main(argv: list[str]) -> int:
    parser = _Parser(description="Perfil de projeto do Fire.")
    comandos = parser.add_subparsers(dest="comando", required=True)
    validar_parser = comandos.add_parser("validate", help="valida um perfil; saída 0 sem texto se válido")
    validar_parser.add_argument("arquivo", type=Path)
    selecionar_parser = comandos.add_parser(
        "select", help="imprime o perfil do repositório de --cwd ou do --name; saída 2 se indefinido")
    selecionar_parser.add_argument("--cwd", type=Path, required=True)
    selecionar_parser.add_argument("--name")
    selecionar_parser.add_argument("--profiles", type=Path, default=_pasta_de_perfis())
    execucao_parser = comandos.add_parser(
        "run", help="imprime o projeto e o perfil de uma execução; saída 2 se indefinido")
    execucao_parser.add_argument("run_dir", type=Path)
    aprovar_parser = comandos.add_parser("approve", help="registra a aprovação humana dos comandos de .fire/project.md")
    aprovar_parser.add_argument("arquivo", type=Path)
    aprovar_parser.add_argument("--hash", required=True)
    congelar_parser = comandos.add_parser("freeze", help="grava <run_dir>/project.md com todos os campos")
    congelar_parser.add_argument("arquivo", type=Path)
    congelar_parser.add_argument("run_dir", type=Path)
    args = parser.parse_args(argv)
    if args.comando == "run":
        return _cli_execucao(args.run_dir)
    if args.comando == "approve":
        return _cli_aprovar(args.arquivo, args.hash)
    if args.comando == "freeze":
        return _cli_congelar(args.arquivo, args.run_dir)
    if args.comando == "select":
        return _cli_selecionar(args.profiles, args.cwd, args.name)
    return _cli_validar(args.arquivo)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
