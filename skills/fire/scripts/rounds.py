#!/usr/bin/env python3
"""Contabilidade mecânica da rodada do Fire (etapas 4 e 5): as conferências que não dependem de julgamento.

Uso: python3 rounds.py antes <run_dir>
     python3 rounds.py build <run_dir> [--relatorio round-NN-build-retry.md]
     python3 rounds.py qa <run_dir> [--relatorio round-NN-qa-reask.md]
     python3 rounds.py revisao <run_dir> [--relatorio review-NN-retry.md]
    python3 rounds.py envio <run_dir>
     python3 rounds.py obstaculos <run_dir> <Programador|QA>
     python3 rounds.py sensiveis <run_dir>

`sensiveis`, antes do gate `contrato` (etapa 2): imprime, um por linha como `- <caminho>`, os arquivos de `## Arquivos`
do contrato vigente que casam um glob de `caminhos_sensíveis` do perfil (`*` casa também `/`); sem nenhum, `-`.
Diretório declarado conta pelos arquivos que ele tem na base e por ele mesmo. Sai com 0, ou 2 em uso errado, `run.md`
ilegível ou base inacessível; não grava nada.

`antes`, antes do pedido ao Programador da rodada vigente (`rodada:` de `run.md`): grava em `<run_dir>`
`testes-antes-rNN.txt` (testes do HEAD da worktree, por `testes_padrão` e `testes_caminhos` do perfil) e
`checkout-antes-rNN.txt` (HEAD da worktree, HEAD do checkout principal, SHA local de `<base_padrão>` e
`git status --porcelain` do checkout principal). Arquivo existente não é sobrescrito: sai 1 e diz qual.

`build`, depois do `FIRE-DONE`: move o relatório de `<insumos>` para `<run_dir>` e confere a entrega
(etapa 4 passo 3): `execução`, `rodada` e `contrato` do relatório; `commit` existente, igual ao HEAD da
worktree e novo; worktree limpa; diff `<base>..HEAD` só em `## Arquivos` (fora os arquivos das
correções rápidas de rodadas anteriores) e com todo caminho de `## Conhecimento`; checkout principal como antes. Com placeholder na plataforma, o comando de
`## Verificações` que é o do `teste_alvo` ou do `gate_canônico` (leva o parâmetro do placeholder, como
`SIM_DESTINATION=`, ou tem o mesmo programa e alvo, como `make verify`) traz o destino da execução: o RUN_ID ou
o UDID registrado em `ambiente.md`. Um problema que começa por `checkout principal alterado` não
tem retry (`aguardando-decisao`); os demais abrem o retry.
Ele também confere `## Vermelho` (função `vermelho`): rodada que altera código fora de
`testes_caminhos` precisa de um commit só de teste, anterior ao primeiro commit de código, com o comando que falhou
(`<comando> → <código ≠ 0>; commit: <sha>; <teste>`); `vermelho: dispensado — <motivo>` vai para `não conferido:`.
Com `vermelho: verificar` no perfil, o comando precisa ser o do `teste_alvo` (com o destino da execução, havendo
placeholder) e o script o roda com a worktree no commit só de teste, que volta à ref de antes no fim: saída 0
reprova, timeout vai para `não conferido:`; a evidência fica em `<relatório>-vermelho.txt`.
Vão para `não conferido:`: `make ontology-diff` (com `ontologia: sim` no perfil e sem a nota `ontologia: indisponível na base`),
os testes da lista de antes sem correspondente (com as contagens) e as demais linhas de `## Verificações`.

`qa`, depois do relatório do QA: aplica as condições formais do passo 2 da etapa 5, sem rodar o gate, e
imprime `resultado: PASS formal|FAIL|BLOCKED|defeito formal`. Em `FAIL`, imprime a impressão digital de cada
linha de `## Sintoma` e marca a que já apareceu em `FAIL` de rodada anterior. A célula de evidência pode listar
vários arquivos (todos `evidence/rNN-`). O gate canônico não entra aqui: ele roda na revisão.
QA reduzido: a célula de evidência `herdada rMM` herda o `PASS` da rodada MM e só vale com a nota
`qa reduzido rNN: <SHA anterior>..<SHA>` em `## Notas`, em que `<SHA>` é o HEAD, `<SHA anterior>` é o `commit` de um
relatório `PASS` anterior com o mesmo contrato e o diff entre os dois toca só `testes_caminhos`. Exige
`evidence/rNN-discrimina.txt` (contraprova) não vazio e ao menos uma expectativa com evidência da própria rodada.
QA proporcional: com a nota `qa proporcional rNN: <SHA anterior>..<SHA> (review-MM)`, o diff pode tocar código de
produto; vale só com a decisão `ajuste review-MM` sem bloqueante, sem `FAIL` de QA depois do `PASS` herdado e com
`- E<n>: <motivo>` em `## Herança` para cada herdada; a contraprova só é exigida quando o diff toca `testes_caminhos`.
Aceite visual, informativo: com a coluna `classe` na tabela `Aparência` do contrato, o `qa` imprime ainda as linhas
`aparência: ...` de `appearance.py medidas` sobre `evidence/rNN-medidas-*.json` (commit igual ao HEAD), a linha
`aparência: validador aprovado|reprovado; QA <veredito> (informativo)` e, com `PASS` do QA e o validador reprovado,
`aparência: divergência: ...`. Elas não mudam o resultado nem o código de saída e ficam gravadas também em
`<run_dir>/round-NN-qa[-reask]-aparencia.txt`, o registro do informativo por rodada.

`revisao`, depois do relatório do Revisor (`modos/revisao.md`, etapa 4): lê `review-NN.md` (ou o `-retry`), com `NN`
da `próxima ação` de `run.md`, e confere que o `Local` de cada achado cita `caminho:linha` (ou `caminho:linha-linha`,
vários separados por `,` ou `;`), que o caminho existe no `último commit validado` e que a linha cabe no arquivo.
Achado sem citação verificável sai como problema (abre o único novo pedido ao Revisor); o que o Revisor não consegue
localizar vai em `## Observações` como `- inferido: ...`, nunca na tabela. Não julga o conteúdo do achado.

`envio`, antes do handoff (etapa 6): o handoff só vale com a nota `gate rNN: 0` em `## Notas`,
`evidence/rNN-gate-orquestrador.txt` não vazio, que começa por `commit: <HEAD>` e `$ <gate_canônico da execução, com o
destino dela>` (a contagem de testes do log fica com o Revisor), o `último commit validado` e o `commit` da última
`review-NN.md` (o `-retry` vale mais) iguais ao `HEAD`, e a worktree limpa. O problema do gate sai com prefixo `gate do
Orquestrador`.

`obstaculos`, antes do pedido da rodada vigente: imprime, uma por linha como `- <texto>`, as linhas de `## Obstáculos`
das rodadas anteriores do mesmo papel (relatórios de build para o Programador, de QA para o QA; vale o `-retry` ou
`-reask`), sem vazias, `-` e `nenhum`, sem duplicata exata, a mais recente primeiro, até 10; sem linha, imprime `-`.
Descarta a linha que o `request.py` recusaria no pedido (outro contrato, placeholder, caminho de outra execução) e,
ao Programador, a que cita ID de `## Expectations` ou o `<run_dir>`; se houve descarte, imprime ao fim
`descartados: <n>`. Relatório anterior fora de UTF-8 sai com 2. Sai com 0 ao ler e 2 em uso errado ou `run.md` ilegível; não grava nada. As linhas são
dados escritos por outro worker, copiados sem interpretação.
Saída (`antes`, `build`, `qa`): uma linha por problema, ou `ok`, e por último `não conferido: <itens separados por ; >` (ou `-`):
o que o script não confere de forma determinística e o Orquestrador ainda faz. No `qa`, `ok` só com
`PASS formal`; os demais resultados saem com 1. O script nunca grava `run.md`, nunca altera a worktree nem o
checkout principal e nunca roda build ou teste do produto.
Sai com 0 (aceito), 1 (com problemas) ou 2 (uso errado, `run.md`, perfil ou contrato ilegível)."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import appearance  # noqa: E402
import final  # noqa: E402
import request  # noqa: E402
import project  # noqa: E402
from inputs import split_contract  # noqa: E402

SHA = re.compile(r"[0-9a-f]{40}")
BASE = re.compile(r".* @ ([0-9a-f]{40})")
RODADA = re.compile(r"(?!00)[0-9]{2}")
VERMELHO = re.compile(r"(?P<comando>.+?) → (?P<codigo>\d+); commit: (?P<sha>[0-9a-f]{40}); (?P<teste>\S.*)")
DISPENSA = re.compile(r"vermelho: dispensado — (?P<motivo>\S.*)")
VERMELHO_TIMEOUT = 1200  # segundos; espera no envoltório, build incremental e o teste direcionado
SEM_VAGA = 75
LINHA_TABELA = re.compile(r"E\d+")
NOTA_ONTOLOGIA = re.compile(r"^- \S+ ontologia: indisponível na base\s*$", re.M)
CONHECIMENTO = re.compile(r"-\s*(?:adr|decisao-ddd|documento):\s*(\S+)")
ONTOLOGIA = re.compile(r"-\s*(cria|muda|aposenta|termos):\s*(.+?)\s*$")
RELATORIO_QA = re.compile(r"round-(\d+)-qa(-reask)?\.md")
ZERO_TESTES = re.compile(r"(?<![\w.,])(?:0|zero)\s+(?:testes?|tests?)\b(?!\s+(?:que\s+)?(?:falh|quebr|fail|broken))",
                         re.I)
# O `swift test` de pacote só com XCTest termina com o "0 tests" do runner Swift Testing; o QA comenta a linha. Ela
# não é defeito quando `## Comandos` cita uma contagem positiva de testes executados.
SWIFT_TESTING = re.compile(r"swift[- ]?testing", re.I)
TESTES_POSITIVOS = re.compile(r"(?<![\w.,])[1-9]\d*\s+(?:testes?|tests?)\b", re.I)
UUID = re.compile(r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")
NOTA_GATE = re.compile(r"^- \S+ gate_canônico efetivo: (.+?)\s*$", re.M)
NOTA_REDUZIDO = re.compile(r"^- \S+ qa reduzido r(\d{2}): ([0-9a-f]{40})\.\.([0-9a-f]{40})\s*$", re.M)
NOTA_PROPORCIONAL = re.compile(
    r"^- \S+ qa proporcional r(\d{2}): ([0-9a-f]{40})\.\.([0-9a-f]{40}) \(review-(\d{2})\)\s*$", re.M)
HERDADA = re.compile(r"herdada r(\d{2})")
SEM_ALVO = "não conferido: -"
LOCAL_CITADO = re.compile(r"`?([^\s:`]+):(\d+)(?:-(\d+))?`?")


def revisao(ex: Execucao, relatorio: str | None) -> tuple[list[str], list[str]]:
    """Etapa 4 de `modos/revisao.md`: cada achado de `review-NN.md` cita `caminho:linha` existente no commit validado."""
    pedida = request.REVISAO_PEDIDA.search(ex.run.get("próxima ação", ""))
    commit = ex.run.get("último commit validado", "")
    if not pedida or not SHA.fullmatch(commit):
        raise request.Uso("run.md precisa de último commit validado e da próxima ação aguardar Revisor review-NN")
    validos = [f"review-{pedida[1]}.md", f"review-{pedida[1]}-retry.md"]
    if relatorio is not None and relatorio not in validos:
        raise request.Uso(f"--relatorio {relatorio!r}, esperado {' ou '.join(validos)}")
    texto = (ex.run_dir / (relatorio or validos[0])).read_text(encoding="utf-8")
    problemas: list[str] = []
    for ident, _, local in final.achados_da_revisao(texto):
        for trecho in (t.strip() for t in re.split(r"[;,]", local) if t.strip()):
            if not (casou := LOCAL_CITADO.fullmatch(trecho)):
                problemas.append(f"{ident}: Local sem caminho:linha: {trecho!r}")
                continue
            caminho, inicio, fim = casou[1], int(casou[2]), int(casou[3] or casou[2])
            feito = git(ex.worktree, "show", f"{commit}:{caminho}")
            if feito.returncode != 0:
                problemas.append(f"{ident}: {caminho} não existe em {commit[:9]}")
            elif not 1 <= inicio <= fim <= len(feito.stdout.splitlines()):
                problemas.append(f"{ident}: {trecho} fora do arquivo ({len(feito.stdout.splitlines())} linhas)")
    return problemas, ["conteúdo dos achados (julgamento do Orquestrador)"]


def limpar(valor: str) -> str:
    """Valor sem a crase ou o negrito que apenas o envolvem."""
    return valor.strip().strip("`*").strip()


def normalizar(comando: str) -> str:
    return " ".join(comando.replace("`", "").split())


def git(repo: str | Path, *args: str) -> subprocess.CompletedProcess:
    ambiente = {k: v for k, v in os.environ.items() if k not in project.GIT_DO_AMBIENTE}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ambiente)


def head(repo: str | Path) -> str | None:
    feito = git(repo, "rev-parse", "HEAD")
    return feito.stdout.strip() if feito.returncode == 0 else None


class Execucao:
    """`run.md` e perfil da execução; levanta `pedido.Uso` quando falta o que a rodada precisa."""

    def __init__(self, run_dir: Path, *exigidos: str, aceita_00: bool = False):
        """`aceita_00`: a sonda da etapa 3 roda antes da primeira rodada, com `rodada: 00`."""
        self.run_dir = run_dir
        self.run, self.texto = request.ler_run(run_dir)
        for campo in ("execução", "rodada", "contrato", "worktree", "repositório", "base"):
            if not self.run.get(campo):
                raise request.Uso(f"run.md sem o campo {campo}")
        self.nn = self.run["rodada"]
        if not (RODADA.fullmatch(self.nn) or aceita_00 and self.nn == "00"):
            raise request.Uso(f"rodada vigente ilegível em run.md: {self.nn!r}")
        projeto = run_dir / "projeto.md"
        if not projeto.is_file():
            raise request.Uso(f"projeto.md ausente: {projeto}")
        self.perfil = project.carregar(projeto)
        for campo in exigidos:
            if not self.perfil.get(campo):
                raise request.Uso(f"projeto.md sem o campo {campo}")
        self.worktree, self.repositorio = self.run["worktree"], self.run["repositório"]
        self.id = self.run["execução"]

    @property
    def insumos(self) -> Path:
        return request.pasta_insumos(self.run, self.texto)

    @property
    def placeholder(self) -> str:
        nome = self.perfil.get("plataforma")
        if not nome:
            return "-"
        if not project.SLUG.fullmatch(nome):
            raise request.Uso(f"plataforma ilegível no perfil: {nome!r}")
        return project.carregar(project.arquivo_da_plataforma(nome)).get("placeholder", "-")

    def contrato(self) -> str:
        return (self.run_dir / self.run["contrato"]).read_text(encoding="utf-8")

    @property
    def destinos(self) -> set[str]:
        """Identificadores criados para a execução nos campos de recurso de `ambiente.md` (entre `worktree` e
        `teardown`): a palavra em forma de UUID (o UDID do simulador). Runtime, tipo de dispositivo e caminho são
        compartilhados e não identificam a execução; o token com o RUN_ID já vale por `ex.id`."""
        arquivo = self.run_dir / "ambiente.md"
        valores: set[str] = set()
        if not arquivo.is_file():
            return valores
        dentro = False
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if not (casou := request.CAMPO_RUN.fullmatch(linha.strip())):
                continue
            nome, valor = casou[1].strip(), casou[2].strip()
            if nome == "teardown":
                break
            if dentro:
                valores.update(p for p in valor.split() if UUID.fullmatch(p))
            dentro = dentro or nome == "worktree"
        return valores


def testes(ex: Execucao) -> list[str] | None:
    """Lista de testes do HEAD da worktree, pelo comando da etapa 4 passo 2; `None` se o git falha."""
    feito = git(ex.worktree, "grep", "-h", "-o", "-E", "-e", ex.perfil["testes_padrão"],
                "--", ex.perfil["testes_caminhos"])
    if feito.returncode == 1:
        return []
    return feito.stdout.splitlines() if feito.returncode == 0 else None


def foto(ex: Execucao) -> dict[str, str | None]:
    base = git(ex.repositorio, "rev-parse", "--verify", "-q", f"refs/heads/{ex.perfil['base_padrão']}")
    status = git(ex.repositorio, "status", "--porcelain")
    return {"worktree": head(ex.worktree), "checkout": head(ex.repositorio),
            "base": base.stdout.strip() if base.returncode == 0 else "-",
            "status": status.stdout.rstrip("\n") if status.returncode == 0 else None}


def formatar_foto(dados: dict[str, str | None]) -> str:
    return (f"- worktree: {dados['worktree']}\n- checkout: {dados['checkout']}\n- base: {dados['base']}\n"
            f"## status\n{dados['status']}\n")


def ler_foto(caminho: Path) -> dict[str, str | None]:
    texto = caminho.read_text(encoding="utf-8")
    return {**final.campos(texto), "status": texto.split("\n## status\n", 1)[-1].rstrip("\n")}


def antes(ex: Execucao) -> tuple[list[str], list[str]]:
    destinos = [ex.run_dir / f"testes-antes-r{ex.nn}.txt", ex.run_dir / f"checkout-antes-r{ex.nn}.txt"]
    problemas = [f"{d.name}: já existe em {ex.run_dir}; não sobrescrito" for d in destinos if d.exists()]
    lista, dados = testes(ex), foto(ex)
    if lista is None:
        problemas.append(f"lista de testes: git grep falhou em {ex.worktree}")
    if None in dados.values():
        problemas.append(f"HEAD ou status ilegível: {dados}")
    if not problemas:
        for destino, conteudo in zip(destinos, ("".join(f"{t}\n" for t in lista), formatar_foto(dados))):
            with destino.open("x", encoding="utf-8") as saida:
                saida.write(conteudo)
    return problemas, []


def secao_lista(texto: str, titulo: str) -> list[str]:
    return [limpar(l.strip()[2:]) for l in final.secao(texto, titulo).splitlines() if l.strip().startswith("- ")]


def caminhos_declarados(contrato: str) -> list[str]:
    """Caminhos de `## Arquivos`, sem o comentário que o contrato às vezes põe depois: item que começa por crase vale
    pelo conteúdo da 1ª crase; senão, pelo texto antes de ` (`, ` — `, ` – `, ` - ` ou ` #` (o caminho pode ter
    espaço). Recorrência a3f8536e → 11e42d73."""
    caminhos = []
    for item in final.secao(contrato, "Arquivos").splitlines():
        item = item.strip()
        if not item.startswith("- "):
            continue
        item = item[2:].strip()
        crase = re.match(r"`([^`]+)`", item)
        caminhos.append(crase[1].strip() if crase else limpar(re.split(r"\s+(?:\(|[—–#]|-\s)", item, maxsplit=1)[0]))
    return caminhos


def sensiveis(ex: Execucao) -> list[str]:
    """Arquivos do contrato em `caminhos_sensíveis` do perfil; o campo é opcional e `-` é lista vazia."""
    globs = ex.perfil.get("caminhos_sensíveis", "-")
    if globs == "-":
        return []
    if not (base := BASE.fullmatch(ex.run["base"])):
        raise request.Uso(f"base de run.md sem SHA completo: {ex.run['base']!r}")
    candidatos: set[str] = set()
    for declarado in caminhos_declarados(ex.contrato()):
        na_base = git(ex.repositorio, "ls-tree", "-r", "-z", "--name-only", base[1], "--", declarado.rstrip("/"))
        if na_base.returncode != 0:
            raise request.Uso(f"git ls-tree falhou na base {base[1]}: {na_base.stderr.strip()}")
        candidatos.update([declarado, *filter(None, na_base.stdout.split("\0"))])
    return sorted(c for c in candidatos if any(fnmatchcase(c, g) for g in globs.split(";")))


def arquivos_das_correcoes(ex: Execucao) -> set[str]:
    """Arquivos dos commits de correção rápida das rodadas anteriores (`modos/revisao.md`), que não se prendem a
    `## Arquivos`: do `commit` do build aceito da rodada até o HEAD de `checkout-antes` da rodada seguinte."""
    arquivos: set[str] = set()
    for n in range(1, int(ex.nn)):
        builds = [p for s in ("-retry", "") if (p := ex.run_dir / f"round-{n:02d}-build{s}.md").is_file()]
        fim = ex.run_dir / f"checkout-antes-r{n + 1:02d}.txt"
        if not (ex.run_dir / "pedidos" / f"programador-r{n:02d}-gate-1.md").is_file() or not builds or not fim.is_file():
            continue
        inicio = limpar(final.campos(builds[0].read_text(encoding="utf-8")).get("commit", ""))
        arquivos.update(git(ex.worktree, "diff", "--name-only", f"{inicio}..{ler_foto(fim)['worktree']}")
                        .stdout.splitlines())
    return arquivos


def conferir_ontologia(ex: Execucao, contrato: str, base: str) -> list[str]:
    """`make ontology-diff` roda o Makefile do produto: o script só diz o que o Orquestrador compara."""
    if ex.perfil.get("ontologia") != "sim" or NOTA_ONTOLOGIA.search(ex.texto):
        return []
    declarado = secao_lista(contrato, "Ontologia")
    conjuntos: dict[str, list[str]] = {"cria": [], "muda": [], "aposenta": [], "termos": []}
    for linha in declarado:
        if casou := ONTOLOGIA.fullmatch(f"- {linha}"):
            conjuntos[casou[1]] += [("term_" if casou[1] == "termos" else "") + i for i in re.split(r"[,\s]+", casou[2])]
    esperado = " ".join(f"{chave}={','.join(ids) or '-'}" for chave, ids in conjuntos.items())
    return [f"`make -s ontology-diff BASE={base}` na worktree, saída 0 e created=cria, changed=muda, "
            f"retired=aposenta, terms_changed=termos ({esperado}), e `fingerprints_in_base: false` dispensa"]


def fatiar(comando: str) -> list[str]:
    try:
        return shlex.split(comando)
    except ValueError:
        return comando.split()


def comando_do_perfil(ex: Execucao, comando: str) -> bool:
    """Se `comando` é o do `teste_alvo` ou do `gate_canônico`: leva o parâmetro que recebe o placeholder
    (`SIM_DESTINATION=`) ou tem o mesmo programa e o mesmo alvo literal do perfil (`make verify`)."""
    palavras = fatiar(comando)
    for chave in ("teste_alvo", "gate_canônico"):
        ref = fatiar(ex.perfil.get(chave, ""))
        for palavra in ref:
            if ex.placeholder in palavra and (parametro := re.match(r"\w+=", palavra)) and parametro[0] in comando:
                return True
        if len(ref) > 1 and not re.match(r"-|.*<", ref[1]):
            for i, palavra in enumerate(palavras):
                seguintes = [p for p in palavras[i + 1:] if not p.startswith("-")]
                if palavra == ref[0] and seguintes[:1] == [ref[1]]:
                    return True
    return False


def conferir_verificacoes(ex: Execucao, linhas: list[str]) -> tuple[list[str], list[str]]:
    """Com placeholder na plataforma, o comando do perfil traz o destino da execução (o RUN_ID ou o
    UDID registrado em `ambiente.md`); as demais linhas, e a linha fora do modelo `<comando> → <código>` (prosa
    como "`make verify` não rodado"), ficam para o Orquestrador."""
    if ex.placeholder == "-":
        return [], []
    problemas, soltos = [], []
    for linha in linhas:
        comando = normalizar(linha.partition(" → ")[0])
        if " → " not in linha or not comando_do_perfil(ex, comando):
            soltos.append(comando)
        elif ex.id not in comando and not any(d in comando for d in ex.destinos):
            problemas.append(f"Verificações: {comando!r} sem o destino desta execução "
                             f"({ex.id} ou UDID registrado em ambiente.md)")
    pendentes = ["comandos de `## Verificações` sem conferência de destino (veja se usam recurso de outra "
                 "execução): " + ", ".join(f"`{c}`" for c in soltos)] if soltos else []
    return problemas, pendentes


def arquivos_do_commit(wt: str | Path, sha: str, *caminhos: str) -> set[str]:
    feito = git(wt, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, *(["--", *caminhos] if caminhos else []))
    return set(feito.stdout.splitlines()) if feito.returncode == 0 else set()


def comando_do_teste_alvo(ex: Execucao, comando: str) -> bool:
    """Se `comando` contém, na ordem, as palavras do `teste_alvo` do perfil; `<...>` e `{PLACEHOLDER}` casam qualquer
    trecho. Impede que `## Vermelho` cite um comando que falha à toa (`false`)."""
    palavras = fatiar(comando)
    restante = iter(palavras)
    for ref in fatiar(ex.perfil.get("teste_alvo", "")):
        padrao = re.compile(".+".join(re.escape(p) for p in re.split(r"<[^>]*>|(?<!\$)\{[A-Z_]+\}", ref)) or ".+")
        if not any(padrao.fullmatch(p) for p in restante):
            return False
    return True


def envolver(comando: list[str], envoltorio: str) -> list[str]:
    """`comando` pelo `envoltorio` do perfil (uma fila de builds, por exemplo); com `-`, o próprio comando."""
    return comando if envoltorio == "-" else [os.path.expanduser(p) for p in shlex.split(envoltorio)] + comando


def sem_vaga(codigo: int | None, saida: str) -> bool:
    """O envoltório desistiu sem rodar o comando (`SEM_VAGA` também pode ser o código do próprio comando)."""
    return codigo == SEM_VAGA and re.search(r"(?m)^\S+: sem vaga .*nada rodou$", saida) is not None


def rodar_vermelho(ex: Execucao, sha: str, comando: str, evidencia: Path) -> tuple[list[str], list[str]]:
    """Perfil com `vermelho: verificar`: põe a worktree no commit só de teste, roda `comando` e a devolve à ref de antes.
    Saída 0 é teste que não falha sem o código (problema); timeout ou checkout que falha vão para `não conferido:`.
    Grava comando, commit, código e o fim da saída em `evidencia`."""
    wt = ex.worktree
    if not comando_do_teste_alvo(ex, comando):
        return [f"Vermelho: {comando!r} não é o teste_alvo do perfil ({ex.perfil['teste_alvo']}); "
                "com vermelho: verificar, o script roda o comando declarado"], []
    if ex.placeholder != "-" and ex.id not in comando and not any(d in comando for d in ex.destinos):
        return [f"Vermelho: {comando!r} sem o destino desta execução ({ex.id} ou UDID registrado em ambiente.md)"], []
    ramo = git(wt, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    voltar = ramo or head(wt)
    if git(wt, "checkout", "-q", "--detach", sha).returncode != 0:
        return [], [f"vermelho não verificado: git checkout {sha[:12]} falhou em {wt}"]
    try:
        ambiente = {k: v for k, v in os.environ.items() if k not in project.GIT_DO_AMBIENTE}
        try:
            feito = subprocess.run(envolver(["/bin/bash", "-c", comando], ex.perfil.get("envoltorio", "-")), cwd=wt, capture_output=True, text=True,
                                   env=ambiente, timeout=VERMELHO_TIMEOUT)
            codigo, saida = feito.returncode, (feito.stdout + feito.stderr)
        except subprocess.TimeoutExpired:
            codigo, saida = None, ""
    finally:
        voltou = git(wt, "checkout", "-q", voltar).returncode == 0
    linhas = saida.splitlines()[-40:]
    evidencia.write_text(f"- comando: {comando}\n- commit: {sha}\n- código: {codigo if codigo is not None else 'timeout'}\n"
                         "## Fim da saída\n" + "".join(f"{l}\n" for l in linhas), encoding="utf-8")
    problemas, pendentes = [], []
    if not voltou:
        problemas.append(f"Vermelho: a worktree não voltou para {voltar} depois da verificação; está em {sha[:12]}")
    if codigo is None:
        pendentes.append(f"vermelho não verificado: {comando!r} passou de {VERMELHO_TIMEOUT} s (veja {evidencia.name})")
    elif sem_vaga(codigo, saida):
        pendentes.append(f"vermelho não verificado: sem vaga no envoltório para {comando!r} (veja {evidencia.name})")
    elif codigo == 0:
        problemas.append(f"Vermelho: {comando!r} sai com 0 no commit {sha[:12]}, sem o código: o teste não falha sem a "
                         f"mudança (veja {evidencia.name})")
    return problemas, pendentes


def vermelho(ex: Execucao, texto: str, inicio: str, evidencia: Path | None = None) -> tuple[list[str], list[str]]:
    """Teste vermelho antes do código (etapa 4 passo 3): quando a rodada (`inicio..HEAD`) altera código fora de
    `testes_caminhos`, `## Vermelho` traz `<comando> → <código ≠ 0>; commit: <sha>; <teste que falhou>` com um commit da
    rodada que toca só `testes_caminhos` e vem antes de qualquer commit de código; ou `vermelho: dispensado — <motivo>`,
    que vai para `não conferido:`. Rodada que só altera teste não exige a seção. Confere a ordem e o que o Programador
    declarou; com `vermelho: verificar` no perfil e `evidencia`, também roda o comando no commit só de teste
    (`rodar_vermelho`)."""
    wt, testes_pathspec = ex.worktree, ex.perfil["testes_caminhos"]
    listados = git(wt, "rev-list", "--reverse", f"{inicio}..HEAD")
    if listados.returncode != 0:
        return [f"vermelho: git rev-list {inicio[:12]}..HEAD falhou em {wt}"], []
    commits = listados.stdout.split()
    codigo_por_commit = {c: arquivos_do_commit(wt, c) - arquivos_do_commit(wt, c, testes_pathspec) for c in commits}
    primeiro_codigo = next((i for i, c in enumerate(commits) if codigo_por_commit[c]), None)
    if primeiro_codigo is None:
        return [], []
    linhas = secao_lista(texto, "Vermelho")
    if not linhas:
        return ["## Vermelho ausente ou vazio: a rodada altera código fora de testes_caminhos "
                f"({', '.join(sorted(codigo_por_commit[commits[primeiro_codigo]])[:3])}); informe o commit só de teste "
                "com o comando que falhou, ou `vermelho: dispensado — <motivo>`"], []
    problemas, pendentes, valido = [], [], None
    for linha in linhas:
        if dispensa := DISPENSA.fullmatch(linha):
            pendentes.append(f"vermelho dispensado pelo Programador: {dispensa['motivo']} (confira se o motivo vale)")
        elif not (casou := VERMELHO.fullmatch(linha)):
            problemas.append(f"Vermelho: linha fora do modelo `<comando> → <código>; commit: <sha>; <teste>`: {linha!r}")
        elif int(casou["codigo"]) == 0:
            problemas.append(f"Vermelho: {normalizar(casou['comando'])!r} saiu com 0; vermelho é código de saída diferente de 0")
        elif casou["sha"] not in commits:
            problemas.append(f"Vermelho: commit {casou['sha'][:12]} não está em {inicio[:12]}..HEAD")
        else:
            posicao = commits.index(casou["sha"])
            if not arquivos_do_commit(wt, casou["sha"]) or codigo_por_commit[casou["sha"]]:
                problemas.append(f"Vermelho: commit {casou['sha'][:12]} toca código fora de testes_caminhos: "
                                 f"{', '.join(sorted(codigo_por_commit[casou['sha']])[:3])}")
            elif posicao > primeiro_codigo:
                problemas.append(f"Vermelho: commit {casou['sha'][:12]} vem depois do primeiro commit de código "
                                 f"({commits[primeiro_codigo][:12]})")
            elif valido is None:
                valido = casou
    if not valido and not pendentes and not problemas:
        problemas.append("Vermelho: nenhuma linha válida")
    if valido and not problemas and evidencia and ex.perfil.get("vermelho") == "verificar":
        erros, soltos = rodar_vermelho(ex, valido["sha"], normalizar(valido["comando"]), evidencia)
        problemas += erros
        pendentes += soltos
    return problemas, pendentes


def build(ex: Execucao, relatorio: str) -> tuple[list[str], list[str]]:
    problemas: list[str] = []
    pendentes: list[str] = []
    wt, nn = ex.worktree, ex.nn
    em_insumos, no_run = ex.insumos / relatorio, ex.run_dir / relatorio
    if em_insumos.is_file():
        if no_run.exists():
            problemas.append(f"{relatorio}: existe em {ex.insumos} e na execução; não movido")
        else:
            shutil.move(str(em_insumos), str(no_run))

    wt_head = head(wt)
    if wt_head is None:
        problemas.append(f"HEAD ilegível em {wt}")
    if no_run.is_file():
        campos = final.campos(no_run.read_text(encoding="utf-8"))
        for campo, esperado in (("execução", ex.id), ("rodada", nn), ("contrato", ex.run["contrato"])):
            if limpar(campos.get(campo, "")) != esperado:
                problemas.append(f"{campo}: {limpar(campos.get(campo, ''))!r}, run.md tem {esperado!r}")
        commit = limpar(campos.get("commit", ""))
        if not SHA.fullmatch(commit):
            problemas.append(f"commit: {commit!r} não é um SHA completo")
        else:
            tipo = git(wt, "cat-file", "-t", commit).stdout.strip()
            if tipo != "commit":
                problemas.append(f"commit: {commit} não existe na worktree (cat-file -t: {tipo!r})")
            if wt_head and commit != wt_head:
                problemas.append(f"commit: {commit}, HEAD da worktree é {wt_head}")
        verificacoes = secao_lista(no_run.read_text(encoding="utf-8"), "Verificações")
    else:
        problemas.append(f"relatório ausente: {relatorio}")
        verificacoes = []

    sujo = git(wt, "status", "--porcelain").stdout.splitlines()
    if sujo:
        problemas.append(f"git status --porcelain da worktree não está vazio: {'; '.join(sujo[:5])}")

    arquivo_antes = ex.run_dir / f"checkout-antes-r{nn}.txt"
    if arquivo_antes.is_file():
        anterior, agora = ler_foto(arquivo_antes), foto(ex)
        if wt_head and wt_head == anterior.get("worktree"):
            problemas.append(f"HEAD da worktree {wt_head} não é novo: é o de antes da rodada")
        for chave, rotulo in (("checkout", "HEAD do checkout principal"), ("base", f"{ex.perfil['base_padrão']} local"),
                              ("status", "git status --porcelain do checkout principal")):
            if agora[chave] != anterior.get(chave):
                problemas.append(f"checkout principal alterado: {rotulo} era {anterior.get(chave)!r}, agora {agora[chave]!r}")
    else:
        problemas.append(f"{arquivo_antes.name}: ausente; rode `rounds.py antes` antes do pedido")

    contrato = ex.contrato()
    base = BASE.fullmatch(ex.run["base"])
    if base is None:
        raise request.Uso(f"base de run.md sem SHA completo: {ex.run['base']!r}")
    diff = git(wt, "diff", "--name-only", f"{base[1]}..HEAD")
    if diff.returncode != 0:
        problemas.append(f"git diff --name-only {base[1]}..HEAD falhou em {wt}")
    else:
        nomes = diff.stdout.splitlines()
        permitidos = [p.rstrip("/") for p in caminhos_declarados(contrato)]
        livres = arquivos_das_correcoes(ex)
        if fora := [n for n in nomes if n not in livres
                    and not any(n == p or n.startswith(f"{p}/") for p in permitidos)]:
            problemas.append(f"diff {base[1][:12]}..HEAD fora de ## Arquivos: {', '.join(fora)}")
        declarados = [casou[1].strip("`") for l in secao_lista(contrato, "Conhecimento")
                      if (casou := CONHECIMENTO.fullmatch(f"- {l}"))]
        if faltam := [d for d in declarados if d not in nomes]:
            problemas.append(f"## Conhecimento declara e o diff não traz: {', '.join(faltam)}")
    pendentes += conferir_ontologia(ex, contrato, base[1])

    arquivo_testes = ex.run_dir / f"testes-antes-r{nn}.txt"
    if not arquivo_testes.is_file():
        problemas.append(f"{arquivo_testes.name}: ausente; rode `rounds.py antes` antes do pedido")
    else:
        antigos, atuais = arquivo_testes.read_text(encoding="utf-8").splitlines(), testes(ex)
        if atuais is None:
            problemas.append(f"lista de testes: git grep falhou em {wt}")
        else:
            sumiram = sorted((Counter(antigos) - Counter(atuais)).elements())
            if sumiram:
                pendentes.append(f"testes da lista de antes sem correspondente depois ({len(antigos)} antes, "
                                 f"{len(atuais)} agora; renomear vale, remover só se o contrato muda o comportamento "
                                 f"dele): {', '.join(sumiram)}")

    if no_run.is_file() and wt_head:
        inicio = (ler_foto(arquivo_antes).get("worktree") if arquivo_antes.is_file() else None) or base[1]
        erros_v, soltos_v = vermelho(ex, no_run.read_text(encoding="utf-8"), inicio,
                                     ex.run_dir / f"{Path(relatorio).stem}-vermelho.txt")
        problemas += erros_v
        pendentes += soltos_v

    erros, soltos = conferir_verificacoes(ex, verificacoes)
    return problemas + erros, pendentes + soltos


def trocar_base(comando: str, ex: Execucao) -> str:
    """`{BASE_SHA}` pelo SHA da base de `run.md`; levanta `pedido.Uso` se o gate o usa e a base não tem SHA."""
    if project.BASE_SHA not in comando:
        return comando
    if not (base := BASE.fullmatch(ex.run.get("base", ""))):
        raise request.Uso(f"base de run.md sem SHA completo: {ex.run.get('base')!r}")
    return comando.replace(project.BASE_SHA, base[1])


def gate_esperado(ex: Execucao) -> re.Pattern[str]:
    """O `gate_canônico` da execução (ou o da nota `gate_canônico efetivo:`); o placeholder casa um destino e
    `{WORKTREE}` casa o caminho da worktree (citado por `perfil.trocar_worktree`)."""
    if efetivo := NOTA_GATE.findall(ex.texto):
        return re.compile(re.escape(normalizar(efetivo[-1])))
    gate = normalizar(project.trocar_worktree(trocar_base(ex.perfil["gate_canônico"], ex), ex.worktree))
    marca = ex.placeholder
    partes = gate.split(marca) if marca != "-" else [gate]
    return re.compile(r"([^\s'\"{}]+)".join(re.escape(p) for p in partes))


def comando_do_gate(ex: Execucao) -> str:
    """O comando que o Orquestrador roda como gate, o que `gate_esperado` casa. Com a nota `gate_canônico efetivo:`,
    o da última, sem troca; senão o `gate_canônico` do perfil, com o placeholder da plataforma trocado por
    `fire-<execução>` (só com placeholder, como em `gate_esperado`) e `{WORKTREE}` pelo caminho da worktree, citado por `perfil.trocar_worktree`.
    Placeholder que sobra levanta `pedido.Uso`."""
    if efetivo := NOTA_GATE.findall(ex.texto):
        return efetivo[-1]
    comando, marca = trocar_base(ex.perfil["gate_canônico"], ex), ex.placeholder
    if marca != "-":
        comando = comando.replace(marca, f"fire-{ex.id}")
    if sobra := project.PLACEHOLDER.search(comando.replace(project.WORKTREE, "")):
        raise request.Uso(f"gate_canônico com placeholder sem valor: {sobra[0]}")
    return project.trocar_worktree(comando, ex.worktree)


def problemas_gate(ex: Execucao, wt_head: str | None) -> list[str]:
    """O gate que o Orquestrador roda na revisão (`step.py gate`): a nota `gate rNN: <código>` de
    `## Notas` com código 0 e
    `evidence/rNN-gate-orquestrador.txt` existente e não vazio, que começa por `commit: <SHA>` (igual ao HEAD) e
    `$ <comando>` (o `gate_canônico` da execução, com o destino dela). A contagem de testes do log fica com o
    Revisor. Todo problema começa por `gate do Orquestrador`."""
    nn, problemas = ex.nn, []
    notas = re.findall(rf"^- \S+ gate r{nn}: (\S+)\s*$", ex.texto, re.M)
    if not notas:
        problemas.append(f"gate do Orquestrador sem a nota `gate r{nn}: <código>` em ## Notas")
    elif notas[-1] != "0":
        problemas.append(f"gate do Orquestrador → código {notas[-1]}, esperado 0")
    evidencia = ex.run_dir / "evidence" / f"r{nn}-gate-orquestrador.txt"
    if not evidencia.is_file() or evidencia.stat().st_size == 0:
        return [*problemas, f"gate do Orquestrador sem {evidencia} (ausente ou vazio)"]
    texto = evidencia.read_text(encoding="utf-8", errors="replace")
    linhas = texto.splitlines()
    commit = comando = None
    if linhas and (casou := re.fullmatch(r"commit: (\S+)\s*", linhas[0])):
        commit, linhas = casou[1], linhas[1:]
    if linhas and linhas[0].startswith("$ "):
        comando = linhas[0][2:]
    if commit is None:
        problemas.append("gate do Orquestrador sem a linha `commit: <SHA>` na evidência")
    elif commit != wt_head:
        problemas.append(f"gate do Orquestrador com commit {commit!r}, HEAD da worktree é {wt_head}")
    if comando is None:
        problemas.append("gate do Orquestrador sem a linha `$ <comando>` na evidência")
    else:
        padrao = gate_esperado(ex)
        if not (casou := padrao.fullmatch(normalizar(comando))):
            problemas.append(f"gate do Orquestrador com comando {comando!r}, esperado o gate_canônico da execução")
        elif outros := [d for d in casou.groups() if ex.id not in d and d not in ex.destinos]:
            problemas.append(f"gate do Orquestrador com destino {outros[0]!r}, que não é desta execução "
                             f"({ex.id} ou UDID registrado em ambiente.md)")
    return problemas


def envio(ex: Execucao) -> tuple[list[str], list[str]]:
    """Etapa 6: o gate em 0 e a última revisão, os dois no `HEAD` limpo e validado, antes de mostrar o handoff."""
    atual = head(ex.worktree)
    problemas = problemas_gate(ex, atual)
    validado = ex.run.get("último commit validado", "")
    if validado != atual:
        problemas.append(f"último commit validado {validado!r}, HEAD da worktree é {atual}")
    if revisoes := final.mais_recente(ex.run_dir, "review", final.REVIEW):
        ultima = revisoes[max(revisoes, key=int)]
        commit = limpar(final.campos(ultima.read_text(encoding="utf-8")).get("commit", ""))
        if commit != atual:
            problemas.append(f"{ultima.name} é do commit {commit!r}, HEAD da worktree é {atual}")
    else:
        problemas.append("nenhum review-NN.md: o envio exige revisão")
    if sujo := git(ex.worktree, "status", "--porcelain").stdout.splitlines():
        problemas.append(f"git status --porcelain da worktree não está vazio: {'; '.join(sujo)}")
    return problemas, []


def impressoes(texto: str) -> list[str]:
    """A linha de `## Sintoma` até o segundo `: `."""
    return [": ".join(linha.split(": ", 2)[:2]) for linha in secao_lista(texto, "Sintoma")]


def anteriores_em_fail(ex: Execucao) -> dict[str, str]:
    """Impressão digital -> primeira rodada anterior desta execução em que apareceu num `FAIL`."""
    vistas: dict[str, str] = {}
    for numero, arquivo in sorted(final.mais_recente(ex.run_dir, "round", RELATORIO_QA).items()):
        texto = arquivo.read_text(encoding="utf-8")
        if int(numero) < int(ex.nn) and limpar(final.campos(texto).get("veredito", "")) == "FAIL":
            for digital in impressoes(texto):
                vistas.setdefault(digital, numero)
    return vistas


def linhas_da_tabela(texto: str) -> dict[str, list[list[str]]]:
    """Linhas `| En | resultado | evidência |` do relatório do QA, por identificador."""
    achadas: dict[str, list[list[str]]] = {}
    for linha in texto.splitlines():
        if linha.strip().startswith("|"):
            celulas = [limpar(c) for c in linha.strip().strip("|").split("|")]
            if len(celulas) == 3 and LINHA_TABELA.fullmatch(celulas[0]):
                achadas.setdefault(celulas[0], []).append(celulas)
    return achadas


def qa_reduzido(ex: Execucao, wt_head: str | None, relatorio: str) -> tuple[str | None, set[str], list[str]]:
    """QA reduzido ou proporcional (etapa 5): ajuste sobre um commit com `PASS` formal. Devolve a rodada do `PASS`
    herdado, as expectativas com `PASS` nela e os problemas; as condições vêm do git e de `run.md`, não do relatório.
    `relatorio` é o texto do relatório do QA vigente, de onde o proporcional lê `## Herança`."""
    proporcionais = [n for n in NOTA_PROPORCIONAL.findall(ex.texto) if n[0] == ex.nn]
    notas = [n[:3] for n in proporcionais] or [n for n in NOTA_REDUZIDO.findall(ex.texto) if n[0] == ex.nn]
    if not notas:
        return None, set(), [f"qa reduzido: sem a nota `qa reduzido r{ex.nn}: <SHA anterior>..<SHA>` em ## Notas"]
    rotulo = "qa proporcional" if proporcionais else "qa reduzido"
    _, inicio, fim = notas[-1]
    problemas: list[str] = []
    if fim != wt_head:
        problemas.append(f"{rotulo}: a nota termina em {fim}, HEAD da worktree é {wt_head}")
    relatorios = sorted(final.mais_recente(ex.run_dir, "round", RELATORIO_QA).items())
    anterior: tuple[str, str] | None = None
    for numero, arquivo in relatorios:
        texto = arquivo.read_text(encoding="utf-8")
        campos = final.campos(texto)
        if (int(numero) < int(ex.nn) and limpar(campos.get("commit", "")) == inicio
                and limpar(campos.get("veredito", "")) == "PASS"):
            anterior = (numero, texto)
    if anterior is None:
        return None, set(), [*problemas, f"{rotulo}: nenhum relatório PASS de rodada anterior com commit {inicio}"]
    numero, texto = anterior
    if limpar(final.campos(texto).get("contrato", "")) != ex.run["contrato"]:
        problemas.append(f"{rotulo}: o contrato mudou desde o PASS herdado")
    if git(ex.worktree, "merge-base", "--is-ancestor", inicio, fim).returncode != 0:
        problemas.append(f"{rotulo}: {inicio} não é ancestral de {fim}")
    todos = set(git(ex.worktree, "diff", "--name-only", inicio, fim).stdout.splitlines())
    so_testes = set(git(ex.worktree, "diff", "--name-only", inicio, fim, "--",
                        ex.perfil["testes_caminhos"]).stdout.splitlines())
    if not todos:
        problemas.append(f"{rotulo}: {inicio}..{fim} não muda arquivo")
    elif todos != so_testes and not proporcionais:
        problemas.append("qa reduzido: o diff toca fora de testes_caminhos: " + ", ".join(sorted(todos - so_testes)[:5]))
    contraprova = ex.run_dir / f"evidence/r{ex.nn}-discrimina.txt"
    if (so_testes or not proporcionais) and (
            not contraprova.is_file() or not contraprova.read_text(encoding="utf-8").strip()):
        problemas.append(f"{rotulo}: contraprova ausente ou vazia: {contraprova}")
    if proporcionais:
        problemas.extend(elegivel_proporcional(ex, proporcionais[-1][3], numero, relatorios, relatorio))
    herdadas = {i for i, linhas in linhas_da_tabela(texto).items() if any(l[1] == "PASS" for l in linhas)}
    return numero, herdadas, problemas


def elegivel_proporcional(ex: Execucao, review: str, herdado: str, relatorios: list[tuple[str, Path]],
                          relatorio: str) -> list[str]:
    """QA proporcional (etapa 5, passo 7): rodada aberta por `ajuste review-MM` sem achado bloqueante, sem `FAIL`
    de QA depois do `PASS` herdado, e com motivo em `## Herança` para cada expectativa herdada."""
    problemas: list[str] = []
    arquivo, resposta, selecionados = final.selecao_da_revisao(ex.run_dir, ex.texto, review)
    if resposta is None:
        problemas.append(f"qa proporcional: sem a decisão `ajuste review-{review}` em ## Decisões")
    elif arquivo is None:
        problemas.append(f"qa proporcional: review-{review}.md ausente")
    elif any(a[2] == "bloqueante" for a in selecionados):
        problemas.append(f"qa proporcional: a seleção de review-{review} inclui bloqueante")
    elif not selecionados:
        problemas.append(f"qa proporcional: a seleção de review-{review} não chega a achado")
    ajustes = re.findall(r"^- \S+ ajuste ([^\s:]+)", final.secao(ex.texto, "Decisões"), re.M)
    if resposta is not None and ajustes[-1] != f"review-{review}":
        problemas.append(f"qa proporcional: a última decisão de ajuste é `ajuste {ajustes[-1]}`, não `ajuste review-{review}`")
    for numero, caminho in relatorios:
        if (int(herdado) < int(numero) < int(ex.nn)
                and limpar(final.campos(caminho.read_text(encoding="utf-8")).get("veredito", "")) == "FAIL"):
            problemas.append(f"qa proporcional: FAIL na r{numero} depois do PASS herdado da r{herdado}")
    motivos = {}
    for linha in final.secao(relatorio, "Herança").splitlines():
        if casou := re.fullmatch(r"-\s*[`*]*(E\d+)[`*]*\s*:\s*(.*?)\s*", linha.strip()):
            motivos[casou[1]] = casou[2]
    for ident, linhas in sorted(linhas_da_tabela(relatorio).items(), key=lambda i: int(i[0][1:])):
        if any(HERDADA.fullmatch(c[2].strip("`*")) for c in linhas) and not motivos.get(ident):
            problemas.append(f"qa proporcional: {ident} herdada sem motivo em ## Herança")
    return problemas


def qa(ex: Execucao, relatorio: str) -> tuple[list[str], list[str]]:
    caminho = ex.run_dir / relatorio
    if not caminho.is_file():
        return [f"relatório ausente: {caminho}", "resultado: defeito formal"], []
    texto = caminho.read_text(encoding="utf-8")
    campos = final.campos(texto)
    veredito = limpar(campos.get("veredito", ""))
    nn, wt = ex.nn, ex.worktree

    comuns: list[str] = []
    for campo, esperado in (("execução", ex.id), ("rodada", nn), ("contrato", ex.run["contrato"])):
        if limpar(campos.get(campo, "")) != esperado:
            comuns.append(f"{campo}: {limpar(campos.get(campo, ''))!r}, run.md tem {esperado!r}")
    wt_head, commit = head(wt), limpar(campos.get("commit", ""))
    if wt_head is None:
        comuns.append(f"HEAD ilegível em {wt}")
    elif commit != wt_head:
        comuns.append(f"commit: {commit!r}, HEAD da worktree é {wt_head}")
    if sujo := git(wt, "status", "--porcelain").stdout.splitlines():
        comuns.append(f"git status --porcelain da worktree não está vazio: {'; '.join(sujo[:5])}")

    if veredito in ("FAIL", "BLOCKED"):
        vistas = anteriores_em_fail(ex) if veredito == "FAIL" else {}
        digitais = impressoes(texto) if veredito == "FAIL" else []
        linhas = [f"impressão digital: {d}" + (f"; já apareceu em FAIL da rodada {vistas[d]}" if d in vistas else "")
                  for d in digitais]
        pendentes = ["equivalência do sintoma com o de FAIL de rodada anterior"] if veredito == "FAIL" and vistas else []
        if veredito == "FAIL" and not digitais:
            linhas = ["impressão digital: -"]
        return [*comuns, f"resultado: {veredito}", *linhas], pendentes

    problemas = list(comuns)
    if veredito != "PASS":
        problemas.append(f"veredito: {veredito!r}, esperado PASS, FAIL ou BLOCKED em maiúsculas")
    else:
        linhas_tabela = linhas_da_tabela(texto)
        herdada = any(HERDADA.fullmatch(c[2].strip("`*")) for ls in linhas_tabela.values() for c in ls)
        origem, herdadas, reduzido = qa_reduzido(ex, wt_head, texto) if herdada else (None, set(), [])
        problemas.extend(reduzido)
        proprias = 0
        for ident in sorted(split_contract(ex.contrato())[1], key=lambda i: int(i[1:])):
            if ident not in linhas_tabela:
                problemas.append(f"{ident}: sem linha na tabela do relatório")
            for _, resultado, evidencia in linhas_tabela.get(ident, []):
                if resultado != "PASS":
                    problemas.append(f"{ident}: resultado {resultado!r}, esperado 'PASS'")
                if casou := HERDADA.fullmatch(evidencia.strip("`*")):
                    if origem is not None and (int(casou[1]) != int(origem) or ident not in herdadas):
                        problemas.append(f"{ident}: herdada de r{casou[1]}, mas o PASS herdado é o da r{origem}"
                                         if int(casou[1]) != int(origem) else f"{ident}: sem PASS na r{origem}")
                    continue
                proprias += 1
                for arquivo in [a.strip("`*") for a in re.split(r"[,\s]+", evidencia)] or [""]:
                    if not arquivo.startswith(f"evidence/r{nn}-") or ".." in arquivo.split("/"):
                        problemas.append(f"{ident}: evidência {arquivo!r}, esperado evidence/r{nn}-<arquivo>")
                    elif not (ex.run_dir / arquivo).is_file():
                        problemas.append(f"{ident}: evidência ausente: {ex.run_dir / arquivo}")
        if herdada and not proprias:
            rotulo = "qa proporcional" if any(n[0] == nn for n in NOTA_PROPORCIONAL.findall(ex.texto)) else "qa reduzido"
            problemas.append(f"{rotulo}: nenhuma expectativa com evidência da própria rodada")
        contagem = TESTES_POSITIVOS.search(final.secao(texto, "Comandos")) is not None
        for linha in texto.splitlines():
            if ZERO_TESTES.search(linha) and not (contagem and SWIFT_TESTING.search(linha)):
                problemas.append(f"menção a zero testes: {linha.strip()!r}")
    if problemas:
        return [*problemas, "resultado: defeito formal"], []
    return ["resultado: PASS formal"], []


def informe_aparencia(ex: Execucao, relatorio: str) -> list[str]:
    """Aceite visual em modo informativo: só com a coluna `classe` na tabela `Aparência` do contrato, calcula as
    linhas e as checagens de integridade sobre `evidence/rNN-medidas-*.json` e compara com o veredito do QA.
    Não muda o resultado do `qa`."""
    contrato = ex.contrato()
    try:
        appearance.tabela(contrato)
    except appearance.Uso:
        return []
    caminho = ex.run_dir / relatorio
    veredito = limpar(final.campos(caminho.read_text(encoding="utf-8")).get("veredito", "")) if caminho.is_file() else ""
    arquivos = sorted(ex.run_dir.glob(f"evidence/r{ex.nn}-medidas-*.json"))
    try:
        problemas = appearance.avaliar(contrato, arquivos, head(ex.worktree))
    except appearance.Uso as erro:
        problemas = [f"medidas ilegíveis: {erro}"]
    linhas = [f"aparência: {p}" for p in problemas[:20]]
    if len(problemas) > 20:
        linhas.append(f"aparência: mais {len(problemas) - 20} problemas (appearance.py medidas)")
    linhas.append(f"aparência: validador {'reprovado' if problemas else 'aprovado'}; QA {veredito or '-'} "
                  "(informativo)")
    if veredito == "PASS" and problemas:
        linhas.append("aparência: divergência: PASS do QA com linha reprovada ou sem medida")
    return linhas


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else ""
    if sub == "obstaculos":
        if len(argv) != 3 or argv[2] not in request.PAPEIS:
            print(__doc__, file=sys.stderr)
            return 2
        try:
            run_dir = Path(argv[1])
            linhas, descartadas = request.obstaculos(run_dir, argv[2], request.ler_run(run_dir)[0])
        except (request.Uso, OSError, ValueError) as erro:
            print(erro, file=sys.stderr)
            return 2
        print("\n".join(f"- {linha}" for linha in linhas) or "-")
        if descartadas:
            print(f"descartados: {descartadas}")
        return 0
    if sub == "sensiveis" and len(argv) == 2:
        try:
            linhas = sensiveis(Execucao(Path(argv[1]), aceita_00=True))
        except (request.Uso, OSError, ValueError) as erro:
            print(erro, file=sys.stderr)
            return 2
        print("\n".join(f"- {linha}" for linha in linhas) or "-")
        return 0
    relatorio = None
    if sub in ("build", "qa", "revisao") and len(argv) == 4 and argv[2] == "--relatorio":
        relatorio, argv = argv[3], argv[:2]
    if sub not in ("antes", "build", "qa", "revisao", "envio") or len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        ex = Execucao(Path(argv[1]), *{"antes": ("testes_padrão", "testes_caminhos", "base_padrão"),
                                       "build": ("testes_padrão", "testes_caminhos", "base_padrão"),
                                       "qa": (), "revisao": (), "envio": ("gate_canônico",)}[sub])
        tipos = {"build": ("build", "retry"), "qa": ("qa", "reask")}
        if sub in tipos:
            nome, sufixo = tipos[sub]
            validos = [f"round-{ex.nn}-{nome}.md", f"round-{ex.nn}-{nome}-{sufixo}.md"]
            if relatorio is not None and relatorio not in validos:
                raise request.Uso(f"--relatorio {relatorio!r}, esperado {' ou '.join(validos)}")
            relatorio = relatorio or validos[0]
        linhas, pendentes = {"antes": lambda: antes(ex), "build": lambda: build(ex, relatorio),
                             "qa": lambda: qa(ex, relatorio), "revisao": lambda: revisao(ex, relatorio),
                             "envio": lambda: envio(ex)}[sub]()
    except (request.Uso, OSError, ValueError) as erro:
        print(erro, file=sys.stderr)
        return 2
    aceito = not linhas if sub != "qa" else linhas == ["resultado: PASS formal"]
    if sub != "qa" and not linhas:
        linhas = ["ok"]
    elif aceito:
        linhas = ["ok", *linhas]
    if sub == "qa":
        try:
            informe = informe_aparencia(ex, relatorio)
        except (OSError, ValueError) as erro:
            informe = [f"aparência: não calculada: {erro}"]
        if informe:  # registro por rodada, para medir a divergência com o QA sem replay (item 7 do aceite visual)
            (ex.run_dir / f"{Path(relatorio).stem}-aparencia.txt").write_text("\n".join(informe) + "\n",
                                                                             encoding="utf-8")
        linhas.extend(informe)
    print("\n".join(linhas))
    if sub != "envio":  # o envio confere tudo o que promete
        print("não conferido: " + ("; ".join(pendentes) if pendentes else "-"))
    return 0 if aceito else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
