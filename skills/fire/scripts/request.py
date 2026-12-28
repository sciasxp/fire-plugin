#!/usr/bin/env python3
"""Monta e confere o pedido a um worker contra o `run.md` vigente, antes do envio.

Uso: python3 request.py assemble <run_dir> <Papel> [--gate <gate>] [--variant retry|reask|gate] [--note -|<arquivo>]
     python3 request.py <run_dir> <arquivo do pedido>

`assemble` grava o pedido inteiro a partir do modelo em `skills/fire/pedidos/` e dos arquivos da execução
(`assemble.py`), com o texto da `--note` (entrada padrão com `-`) numa seção própria, e o confere como abaixo.
O Pilot exige `--gate contract|limit|decision|review-NN`, o gate aberto.
Sai com 0 (`ok` e `send:`), com 1 (o que corrigir, com o arquivo gravado e sem nota) ou com 2 (uso errado).

A segunda forma só confere um pedido já escrito.

O arquivo precisa estar em `<run_dir>/requests/<papel em minúsculas>-rNN.md`, com NN a rodada de `run.md`
(`critic-rN.md`, com o N do contrato; `reviewer-NN.md`, com o NN de `await Reviewer review-NN` na `next action`;
`pilot-NN.md`, com o NN do próximo `pilot-NN.md` livre); o arquivo leva `-retry` (Developer, Critic e Reviewer)
ou `-reask` (QA) antes de `.md` se e somente se a `output:` é o novo pedido (`round-NN-build-retry.md`,
`round-NN-qa-reask.md`, `contract-rN-critique-retry.md`, `review-NN-retry.md`).

Um `criteria:` com `<saída>` literal é conferido com o valor da `output:` no lugar, e os parágrafos literais que
faltarem (`Trabalhe só em` e, com `execution_authorization: contract`, a autorização do papel) são acrescentados ao
fim; o arquivo só é regravado com essas trocas quando o pedido passa, e então a saída começa com
`regravado com <trocas>: envie o texto do arquivo como está agora`, para o host que envia o texto do pedido. A
autorização literal de outro papel no pedido é recusada.

Sai com 0 e imprime `ok` quando o pedido bate com a execução, seguido de `send: <caminho>`, o arquivo que o
worker lê: no Developer, a cópia que o script grava em `<insumos>/request-<nome do arquivo>` (ele nunca recebe
caminho de `<run_dir>`); no QA, o próprio arquivo. Com 0, grava também `- <ISO> pedido <arquivo sem .md>:
request.py 0` em `## Notes` de `run.md`, uma vez só por arquivo. Com 1, uma linha por problema, sem cópia nem nota;
com 2, uso errado, `run.md` ilegível ou papel fora de Planner, Probe, Developer, QA, Critic, Reviewer e Pilot."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inputs import EXPECTATION_ID, split_contract  # noqa: E402
import final  # noqa: E402
import project  # noqa: E402
import record  # noqa: E402
from retro import itens  # noqa: E402

PAPEIS = ("Planner", "Probe", "Developer", "QA", "Critic", "Reviewer", "Pilot")
COM_WORKTREE = ("Developer", "QA")  # recebem `Trabalhe só em`, autorização e obstáculos
NO_RUN_DIR = ("Planner", "Critic", "Pilot")  # `directory:` é o run_dir; os outros trabalham na worktree
COM_COMMIT = ("QA", "Reviewer")
OBRIGATORIOS = ("role", "run", "phase", "round", "contract", "directory", "output", "criteria")
TRABALHE_SO = (
    "Trabalhe só em `directory:`: entre nele antes de qualquer comando e use `git -C <diretório>`. "
    "Edite e crie arquivos só por caminho absoluto dentro de `directory:`; ferramenta de edição pode "
    "resolver caminho relativo fora dele. O checkout principal (`repository` do `run.md`) é somente "
    "leitura: não edite, não faça stage nem commit nele."
)
AUTORIZACAO = {
    "Developer": "O humano autorizou nesta execução build, testes e commits locais nesta worktree; "
                   "isso vale sobre a proibição do `AGENTS.md` só para este pedido.",
    "QA": "O humano autorizou nesta execução build e testes nesta worktree; "
          "isso vale sobre a proibição do `AGENTS.md` só para este pedido.",
}
CAMPO_RUN = re.compile(r"- ([^:]+): (.*)")
CAMPO_PEDIDO = re.compile(r"([^:\s][^:]*): (.*)")
CONTRATO = re.compile(r"\bcontract-r\d+\.md\b")
RUN_ID_EM_CAMINHO = re.compile(r"(?:\.fire-inputs-|/)(\d{8}T\d{6}Z)\b")
PLACEHOLDER = re.compile(r"(?<!\$)\{[A-Z][A-Z0-9_]*\}|<[^<>\n]* do perfil>")
RAIZES = re.compile(r"roots: .*FIRE_WORKTREE_ROOT=(\S+)")
REVISAO_PEDIDA = re.compile(r"await Reviewer review-(\d+)(?: \((?:full|fix review-(\d+))\))?")
RELATORIOS = {"Developer": re.compile(r"round-(\d+)-build(-retry)?\.md"),
              "QA": re.compile(r"round-(\d+)-qa(-reask)?\.md")}
MAX_OBSTACULOS = 10


class Uso(Exception):
    pass


def ler_run(run_dir: Path) -> tuple[dict[str, str], str]:
    caminho = run_dir / "run.md"
    if not caminho.is_file():
        raise Uso(f"run.md ausente: {caminho}")
    texto = caminho.read_text(encoding="utf-8")
    campos: dict[str, str] = {}
    for linha in texto.split("\n## ", 1)[0].splitlines():
        if casou := CAMPO_RUN.fullmatch(linha.strip()):
            campos.setdefault(casou[1].strip(), casou[2].strip())
    return campos, texto


def ler_pedido(texto: str) -> tuple[dict[str, str], list[str]]:
    campos: dict[str, str] = {}
    problemas: list[str] = []
    for linha in texto.split("\n\n", 1)[0].splitlines():
        casou = CAMPO_PEDIDO.fullmatch(linha.strip())
        if casou is None:
            problemas.append(f"linha de campo não reconhecida: {linha!r}")
            continue
        nome, valor = casou[1].strip(), casou[2].strip()
        if nome in campos and campos[nome] != valor:
            problemas.append(f"{nome}: valores conflitantes ({campos[nome]!r} e {valor!r})")
        campos.setdefault(nome, valor)
    return campos, problemas


def proximo_piloto(run_dir: Path) -> str:
    """`NN` do próximo `pilot-NN.md` livre em `run_dir`, desde `01`."""
    numeros = [int(c[1]) for p in run_dir.glob("pilot-*.md") if (c := re.fullmatch(r"pilot-(\d+)\.md", p.name))]
    return f"{max(numeros, default=0) + 1:02d}"


def pasta_insumos(run: dict[str, str], run_texto: str) -> Path:
    """`<insumos>`: `<FIRE_WORKTREE_ROOT>/.fire-inputs-<RUN_ID>`, com a raiz da nota `roots:` de `run.md`."""
    raiz = RAIZES.search(run_texto)
    return Path(raiz[1] if raiz else Path(run.get("worktree", "")).parent) / f".fire-inputs-{run.get('run', '')}"


def obstaculos(run_dir: Path, papel: str, run: dict[str, str]) -> tuple[list[str], int]:
    """Obstáculos das rodadas anteriores à vigente, do mesmo papel: (linhas, descartadas).
    Fica de fora, contada, a linha que `conferir` recusaria no pedido (outro contrato, placeholder, caminho de outra
    execução) e, para o Developer, a que cita ID de `## Expectations` ou o `run_dir`."""
    rodada = run.get("round", "")
    if not rodada.isdigit():
        raise Uso(f"rodada vigente ilegível em run.md: {rodada!r}")
    contrato = run_dir / run.get("contract", "")
    privados = split_contract(contrato.read_text(encoding="utf-8"))[1] if contrato.is_file() else set()
    vistas: list[str] = []
    for numero, arquivo in sorted(final.mais_recente(run_dir, "round", RELATORIOS[papel]).items(),
                                  key=lambda par: -int(par[0])):
        if int(numero) < int(rodada):
            try:
                texto = arquivo.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Uso(f"relatório ilegível (fora de UTF-8): {arquivo}") from None
            for item in itens(final.secao(texto, "Obstacles")):
                if not (item.lower().startswith("none") and "→" not in item) and item not in vistas:
                    vistas.append(item)

    def recusada(item: str) -> bool:
        return bool(set(CONTRATO.findall(item)) - {run.get("contract")} or PLACEHOLDER.search(item)
                    or set(RUN_ID_EM_CAMINHO.findall(item)) - {run.get("run")}
                    or papel == "Developer" and (str(run_dir) in item
                                                   or privados.intersection(EXPECTATION_ID.findall(item))))
    ficam = [i for i in vistas if not recusada(i)]
    return ficam[:MAX_OBSTACULOS], len(vistas) - len(ficam)


def conferir(run_dir: Path, texto: str, arquivo: Path | None = None) -> list[str]:
    run, run_texto = ler_run(run_dir)
    pedido, problemas = ler_pedido(texto)
    papel = pedido.get("role")
    if papel not in PAPEIS:
        raise Uso(f"papel fora do escopo: {papel!r} (só {', '.join(PAPEIS)})")

    for campo in OBRIGATORIOS + (("commit",) if papel in COM_COMMIT else ()):
        if campo not in pedido:
            problemas.append(f"{campo}: ausente")
    if papel == "Developer" and "commit" in pedido:
        problemas.append("commit: só o pedido ao QA e ao Reviewer leva commit")

    for campo, no_run in (("run", "run"), ("phase", "phase"), ("round", "round"),
                          ("contract", "contract")) + ((("directory", "worktree"),) if papel not in NO_RUN_DIR else ()):
        if campo in pedido and pedido[campo] != run.get(no_run):
            problemas.append(f"{campo}: {pedido[campo]!r}, run.md tem {no_run} {run.get(no_run)!r}")
    if papel in NO_RUN_DIR and pedido.get("directory", str(run_dir)) != str(run_dir):
        problemas.append(f"directory: {pedido['directory']!r}, o {papel} trabalha em {str(run_dir)!r}")

    execucao, rodada, worktree = run.get("run", ""), run.get("round", ""), run.get("worktree", "")
    if papel == "Developer":
        insumos = pasta_insumos(run, run_texto)
        esperadas = [insumos / f"round-{rodada}-build{s}.md" for s in ("", "-retry")]
        esperadas += [insumos / f"gate-r{rodada}-fix-{k}.md" for k in (1, 2)]
    elif papel == "QA":
        esperadas = [run_dir / f"round-{rodada}-qa{s}.md" for s in ("", "-reask")]
    elif papel == "Planner":
        esperadas = [run_dir / run.get("contract", "")]
    elif papel == "Critic":
        esperadas = [run_dir / f"{Path(run.get('contract', '')).stem}-critique{s}.md" for s in ("", "-retry")]
    elif papel == "Reviewer":
        pedida = REVISAO_PEDIDA.search(run.get("next action", ""))
        esperadas = [run_dir / f"review-{pedida[1] if pedida else 'NN'}{s}.md" for s in ("", "-retry")]
    elif papel == "Pilot":
        esperadas = [run_dir / f"pilot-{proximo_piloto(run_dir)}.md"]
    else:
        esperadas = [run_dir / "probe.md"]
    saida = pedido.get("output")
    if saida is not None and saida not in map(str, esperadas):
        problemas.append(f"output: {saida!r}, esperado {' ou '.join(map(str, esperadas))}")
    if saida and "criteria" in pedido and f"FIRE-DONE {saida}" not in pedido["criteria"]:
        problemas.append("criteria: não cita FIRE-DONE com a saída")

    if papel in COM_WORKTREE:
        sufixo = {"Developer": "-retry", "QA": "-reask"}[papel]
        refeito = saida is not None and Path(saida).name == f"round-{rodada}-{'build' if papel == 'Developer' else 'qa'}{sufixo}.md"
        nome = f"{papel.lower()}-r{rodada}{sufixo if refeito else ''}.md"
        if correcao := re.fullmatch(rf"gate-r{rodada}-fix-(\d)\.md", Path(saida or "").name):
            refeito, nome = True, f"developer-r{rodada}-gate-{correcao[1]}.md"  # sem os obstáculos de rodada
    elif papel == "Planner":
        refeito = arquivo is not None and arquivo.stem.endswith("-retry")
        numero = re.fullmatch(r"contract-r(\d+)\.md", run.get("contract", ""))
        nome = f"planner-r{numero[1] if numero else '?'}{'-retry' if refeito else ''}.md"
    elif papel in ("Critic", "Reviewer"):
        refeito = saida == str(esperadas[1])
        numero = re.search(r"-r?(\d+)(?:-critique)?\.md$", esperadas[0].name)
        nome = f"{'critic-r' if papel == 'Critic' else 'reviewer-'}{numero[1] if numero else '?'}{'-retry' if refeito else ''}.md"
    elif papel == "Pilot":
        refeito, nome = False, esperadas[0].name
    else:
        refeito, nome = False, "probe.md"
    if arquivo is not None:
        esperado = run_dir / "requests" / nome
        if arquivo.resolve() != esperado.resolve():
            problemas.append(f"file: {str(arquivo)!r}, esperado {str(esperado)!r} (output: {saida!r})")

    if papel in COM_COMMIT and "commit" in pedido and worktree:
        head = subprocess.run(["git", "-C", worktree, "rev-parse", "HEAD"],
                              capture_output=True, text=True)
        if head.returncode != 0:
            problemas.append(f"commit: HEAD ilegível em {worktree}")
        elif pedido["commit"] != head.stdout.strip():
            problemas.append(f"commit: {pedido['commit']!r}, HEAD da worktree é {head.stdout.strip()!r}")

    permitidos = {run.get("contract")}
    if papel in ("Planner", "Pilot") and (numero := re.fullmatch(r"contract-r(\d+)\.md", run.get("contract", ""))) \
            and int(numero[1]) > 1:
        permitidos.update(f"contract-r{k}.md" for k in range(1, int(numero[1])))
    for citado in sorted(set(CONTRATO.findall(texto)) - permitidos):
        problemas.append(f"contrato citado não é o vigente: {citado}")
    for citado in sorted(set(RUN_ID_EM_CAMINHO.findall(texto)) - {execucao}):
        problemas.append(f"caminho de outra execução: {citado}")
    if papel == "Developer" and str(run_dir) in texto:
        problemas.append("o pedido ao Developer cita o run_dir")
    contrato = run_dir / run.get("contract", "")
    if papel == "Developer" and contrato.is_file():
        _, privados = split_contract(contrato.read_text(encoding="utf-8"))
        if citados := sorted(privados.intersection(EXPECTATION_ID.findall(texto)),
                             key=lambda i: int(i[1:])):
            problemas.append(f"o pedido ao Developer cita ID de Expectations: {', '.join(citados)}")
    if papel in COM_WORKTREE and not refeito:  # o retry e o reask vão ao worker que já recebeu os obstáculos
        for linha in obstaculos(run_dir, papel, run)[0]:
            if linha not in texto:
                problemas.append(f"falta o obstáculo de rodada anterior: {linha}")
    for marca in sorted(set(PLACEHOLDER.findall(texto))):
        problemas.append(f"placeholder sem troca: {marca}")

    projeto = run_dir / "project.md"
    if papel in COM_WORKTREE and TRABALHE_SO not in texto:
        problemas.append("falta o parágrafo literal 'Trabalhe só em `directory:`'")
    if papel in COM_WORKTREE and projeto.is_file() \
            and project.carregar(projeto).get("execution_authorization") == "contract" and AUTORIZACAO[papel] not in texto:
        problemas.append("falta a autorização literal de execução do papel")
    for outro in COM_WORKTREE:
        if outro != papel and AUTORIZACAO[outro] in texto:
            problemas.append(f"autorização literal de outro papel: {outro}")
    return problemas


def gravar_atomico(caminho: Path, dados: bytes) -> None:
    """Grava `dados` num temporário ao lado de `caminho` e o troca por `os.replace`: queda no meio não deixa pedido
    truncado."""
    temporario = caminho.with_name(caminho.name + ".tmp")
    with temporario.open("wb") as saida:
        saida.write(dados)
        saida.flush()
        os.fsync(saida.fileno())
    os.replace(temporario, caminho)


def enviar(run_dir: Path, arquivo: Path) -> Path:
    """O arquivo que o worker lê. O do Developer vai para `<insumos>`, fora do `run_dir`; o do QA fica onde está."""
    if not arquivo.name.startswith("developer-"):
        return arquivo.resolve()
    run, run_texto = ler_run(run_dir)
    copia = pasta_insumos(run, run_texto) / f"request-{arquivo.name}"
    copia.parent.mkdir(parents=True, exist_ok=True)
    gravar_atomico(copia, arquivo.read_bytes())
    return copia


def completar_saida(texto: str) -> str:
    """Troca cada `<saída>` da linha `criteria:` do cabeçalho pelo valor de `output:`; sem `output:`, nada muda."""
    cabecalho, separador, corpo = texto.partition("\n\n")
    linhas = cabecalho.split("\n")
    campos = [CAMPO_PEDIDO.fullmatch(linha.strip()) for linha in linhas]
    saida = next((c[2].strip() for c in campos if c and c[1].strip() == "output"), "")
    if not saida:
        return texto
    linhas = [linha.replace("<saída>", saida) if c and c[1].strip() == "criteria" else linha
              for linha, c in zip(linhas, campos)]
    return "\n".join(linhas) + separador + corpo


def completar_literais(run_dir: Path, texto: str) -> str:
    """Acrescenta ao fim os parágrafos literais que faltam ao pedido de Developer ou QA; o resto fica igual."""
    papel = ler_pedido(texto)[0].get("role")
    if papel not in COM_WORKTREE:
        return texto
    faltam = [] if TRABALHE_SO in texto else [TRABALHE_SO]
    projeto = run_dir / "project.md"
    if projeto.is_file() and project.carregar(projeto).get("execution_authorization") == "contract" \
            and AUTORIZACAO[papel] not in texto:
        faltam.append(AUTORIZACAO[papel])
    if not faltam:
        return texto
    return texto.rstrip("\n") + "".join(f"\n\n{literal}" for literal in faltam) + "\n"


def _cli_montar(argv: list[str]) -> int:
    import argparse
    import assemble
    usos = (Uso, assemble.request.Uso)  # como script, este módulo é `__main__` e o montagem importa outro `pedido`
    leitor = argparse.ArgumentParser(prog="request.py assemble")
    leitor.add_argument("run_dir", type=Path)
    leitor.add_argument("role")
    leitor.add_argument("--gate")
    leitor.add_argument("--variant", choices=("retry", "reask", "gate"))
    leitor.add_argument("--note")
    args = leitor.parse_args(argv)
    try:
        nota = None if args.note is None else (sys.stdin.read() if args.note == "-"
                                               else Path(args.note).read_text(encoding="utf-8"))
        arquivo = assemble.montar(args.run_dir, args.role, args.variant, nota, args.gate)
        problemas = conferir(args.run_dir, arquivo.read_text(encoding="utf-8"), arquivo)
        envio = None if problemas else enviar(args.run_dir, arquivo)
        if envio:
            record.anotar(args.run_dir, f"pedido {arquivo.stem}: request.py 0", unica=True)
    except assemble.Falta as falta:
        print(falta)
        return 1
    except (*usos, OSError, ValueError, project.PerfilInvalido) as erro:
        print(erro, file=sys.stderr)
        return 2
    for problema in problemas:
        print(problema)
    if envio:
        print(f"ok\nsend: {envio}")
    return 1 if problemas else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["assemble"]:
        return _cli_montar(argv[1:])
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    run_dir, arquivo = Path(argv[0]), Path(argv[1])
    try:
        texto = arquivo.read_text(encoding="utf-8")
        com_saida = completar_saida(texto)
        novo = completar_literais(run_dir, com_saida)
        problemas = conferir(run_dir, novo, arquivo)
        regravado = (["<saída> no critério"] if com_saida != texto else []) + [
            nome for nome, literal in [("parágrafo Trabalhe só em", TRABALHE_SO)]
            + [(f"autorização do {papel}", AUTORIZACAO[papel]) for papel in COM_WORKTREE]
            if literal in novo and literal not in texto]
        if not problemas and novo != texto:
            gravar_atomico(arquivo, novo.encode("utf-8"))
        envio = None if problemas else enviar(run_dir, arquivo)
        if envio:
            record.anotar(run_dir, f"pedido {arquivo.stem}: request.py 0", unica=True)
    except (Uso, OSError, ValueError, project.PerfilInvalido) as erro:
        print(erro, file=sys.stderr)
        return 2
    for problema in problemas:
        print(problema)
    if envio and regravado:
        print(f"regravado com {', '.join(regravado)}: envie o texto do arquivo como está agora")
    if envio:
        print(f"ok\nsend: {envio}")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
