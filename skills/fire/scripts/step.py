#!/usr/bin/env python3
"""Wrapper por etapa do Fire: junta em um comando o que o SKILL pedia em vários passos soltos.
Uso: python3 step.py open --cwd <dir> [--name <projeto>] [--profiles <dir>]
`open`, na etapa 1 e antes de criar `<run_dir>`: imprime `identity: macos:<IOPlatformUUID>:<usuário>` (de `ioreg
-rd1 -c IOPlatformExpertDevice` e `id -un`, achados pelo `PATH`) ou `identity: linux:<machine-id>:<usuário>` (de
`/etc/machine-id`), `profile: <caminho absoluto>` (a seleção de `project.py select`) e a ficha: `roots:`
(absolutas, padrão só para variável vazia), `plugin:` (a versão do manifesto do plugin, ou `-` sem manifesto), `repository:`, `trust:` (`waived`, com o perfil fora do
repositório; `approved`; ou `pending <hash>`, seguida de uma linha `command: <campo>: <valor>` por comando do
perfil), `origin:`, `permission:` (só com `CLAUDE_PID`) e, depois de `--- perfil ---`, o perfil com todos os campos; só
lê, não grava nada, e sai com 0. A identidade vem antes de qualquer consulta a perfis: se ela não está disponível, sai com 2 e imprime só
`reason: identidade indisponível: <detalhe>`. Sem perfil único e válido, sai com 2 e imprime em stdout `reason:
<texto>`, `candidates: <a;b>`, como o `project.py select`, e uma linha `candidate: <nome> | <repositório>` por
candidato (`-` se o perfil não se lê). `--profiles` tem o padrão do `project.py select`.
`identity`, na retomada, na correção e no teardown: imprime só as linhas `identity:` e `plugin:`; saída 2 como no `open`.
`worktree <run_dir>`, na etapa 3: cria a worktree a partir do SHA de `base` (ou confere a já registrada), grava
`branch` e `worktree` em `run.md` e `environment.md`, cria `<insumos>` e roda o `setup` de `project.md`.
Imprime `branch:`, `worktree:`, `inputs:` e `setup:` (`<código>` ou `-`). Saída 1: colisão de branch ou de
worktree (`colisão: ...`), manifesto divergente (`manifesto divergente: <campo> ...`) ou preparo diferente de 0
(`setup: <código>` e `erro: <primeira linha>`). Saída 2: `reason: <texto>` em stderr.
`build <run_dir> [--report <nome>]`, na etapa 4 (passo 3): roda `rounds.py build` (saídas 1 e 2 voltam como
estão, sem nota) e grava a nota `build rNN: rounds.py 0`. Não roda o gate. Com a nota e o relatório já em `<run_dir>`
(retomada, reask) não repete o `rounds.py build` (`build rNN: rounds.py 0 (já registrado)`). Saída 2, `reason:
<texto>` em stderr: `HEAD` diferente do `commit` que o build aceitou.
`gate <run_dir> [--rerun] [--fix]`, só na revisão (`modos/revisao.md`): com `phase: review`, o `HEAD` igual ao
`last validated commit` e a worktree limpa, roda o gate do Orchestrator (`rodada.comando_do_gate`) na worktree, com a
evidência em `evidence/rNN-gate-orchestrator.txt` e a nota `gate rNN: <código>`. Antes, apaga os `rNN-gate-*` de um
gate anterior (menos o log); depois, copia os artefatos (`artefatos.copiar`, linha `artifacts:`). Imprime `gate rNN:
<código>` e `evidence: <caminho>`; sai 0 com qualquer código do gate. Com evidência do `HEAD` atual e do comando, mais
a nota, não repete o gate (`gate rNN: <código> (já registrado)`), salvo com `--rerun` (falha de ambiente).
`--fix`, depois de uma correção rápida: copia `gate-rNN-fix-*.md` de `<insumos>` para `<run_dir>`; o `HEAD` é um commit novo que descende do `last validated commit`; com o
gate em 0, grava a nota `quick fix rNN: <anterior>..<HEAD>` e troca o `last validated commit`. Saída 2, `reason:
<texto>` em stderr: pré-condição não atendida (sem gate) ou worktree alterada pelo gate (nota gravada); nunca saída 1.
Saída: uma linha `key: valor` por resultado, em stdout. Erro de uso (do argparse) e de I/O vão para stderr, sem
linha `reason:` em stdout: é a linha `reason:` que separa, na saída 2, a identidade e o perfil indefinidos do erro de
uso. Sai com 0 (ok), 1 (problema) ou 2 (uso errado, identidade ou perfil indisponível, erro de I/O)."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artifacts  # noqa: E402
import final  # noqa: E402
import request  # noqa: E402
import project  # noqa: E402
import record  # noqa: E402
import rounds  # noqa: E402

MANIFESTO = Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json"
PLATAFORMA_UUID = re.compile(r'"IOPlatformUUID"\s*=\s*"([^"]+)"')


class Indisponivel(Exception):
    """Dado da máquina que o `step.py` não conseguiu obter; `reason` é uma linha só."""
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def _saida(*comando: str) -> str:
    """Stdout do comando, achado pelo `PATH`; falha de execução, de decodificação ou saída diferente de 0 é `Indisponivel`."""
    try:
        feito = subprocess.run(comando, capture_output=True, text=True)
    except (OSError, UnicodeDecodeError) as erro:
        raise Indisponivel(f"{comando[0]}: {erro}") from erro
    if feito.returncode != 0:
        raise Indisponivel(f"{' '.join(comando)} saiu com {feito.returncode}")
    return feito.stdout


MACHINE_ID = Path("/etc/machine-id")


def identidade(sistema: str = sys.platform, machine_id: Path = MACHINE_ID) -> str:
    """`macos:<IOPlatformUUID>:<usuário>` ou `linux:<machine-id>:<usuário>`; levanta `Indisponivel` se falta uma parte."""
    if sistema == "darwin":
        uuid = PLATAFORMA_UUID.search(_saida("ioreg", "-rd1", "-c", "IOPlatformExpertDevice"))
        if not uuid:
            raise Indisponivel("IOPlatformUUID ausente na saída do ioreg")
        maquina = f"macos:{uuid.group(1)}"
    elif sistema.startswith("linux"):
        try:
            lido = machine_id.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as erro:
            raise Indisponivel(f"{machine_id}: {erro}") from erro
        if not re.fullmatch(r"[0-9a-f]{32}", lido):
            raise Indisponivel(f"{machine_id} sem identificador válido")
        maquina = f"linux:{lido}"
    else:
        raise Indisponivel(f"sistema sem suporte: {sistema} (só macOS e Linux)")
    usuario = _saida("id", "-un").strip()
    if not usuario:
        raise Indisponivel("usuário vazio na saída do id")
    return f"{maquina}:{usuario}"


RAIZES_PADRAO = (("FIRE_OUT", "~/.fire-out"), ("FIRE_WORKTREE_ROOT", "~/.fire-worktrees"))


def raizes(ambiente=None) -> str:
    """Linha `roots:` pronta para `## Notes`: cada raiz absoluta, com o padrão só para a variável vazia."""
    ambiente = os.environ if ambiente is None else ambiente
    partes = [f"{nome}={Path(ambiente.get(nome) or padrao).expanduser().resolve()}" for nome, padrao in RAIZES_PADRAO]
    return "roots: " + " ".join(partes)


def plugin() -> str:
    """Linha `plugin:` para `run.md`: a versão do manifesto; `-` quando a skill roda fora do plugin."""
    try:
        versao = json.loads(MANIFESTO.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        versao = None
    return f"plugin: {versao or '-'}"


def confianca(caminho: Path, dados: dict[str, str]) -> list[str]:
    """Linha `trust:` e, com a aprovação pendente, os comandos que o humano precisa ver."""
    if not project.do_repositorio(caminho):
        return ["trust: waived (perfil fora do repositório)"]
    if project.aprovado(caminho, dados):
        return ["trust: approved"]
    return [f"trust: pending {project.impressao(dados)}",
            *(f"command: {campo}: {valor}" for campo, valor in project.comandos(dados).items())]


def origin(repositorio: Path) -> str:
    """URL do `origin` do repositório do perfil; `-` se o git falha."""
    try:
        feito = subprocess.run(
            ["git", "-C", str(repositorio), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10,
            env={chave: valor for chave, valor in os.environ.items() if chave not in project.GIT_DO_AMBIENTE})
    except (OSError, subprocess.TimeoutExpired):
        return "origin: -"
    url = feito.stdout.strip()
    return f"origin: {url}" if feito.returncode == 0 and url else "origin: -"


PS = "/bin/ps"
MODOS_CONTRARIOS = ("bypassPermissions", "auto")


def permissao(ambiente=None, ps: str | None = None, settings: Path | None = None) -> str | None:
    """Linha `permission: ok|contraria|não conferida (...)` para a sessão do Claude Code; `None` sem `CLAUDE_PID`."""
    ambiente = os.environ if ambiente is None else ambiente
    pid = ambiente.get("CLAUDE_PID", "").strip()
    if not pid:
        return None
    try:
        feito = subprocess.run([ps or PS, "-o", "args=", "-p", pid], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as erro:
        return f"permission: not checked (ps: {_uma_linha(str(erro))})"
    if feito.returncode != 0:
        return f"permission: not checked ({_uma_linha(feito.stderr or feito.stdout) or 'ps falhou'})"
    args = []
    for arg in feito.stdout.split():  # `--permission-mode=<modo>` vale como `--permission-mode <modo>`
        args += arg.split("=", 1) if arg.startswith("--permission-mode=") else [arg]
    if not args or os.path.basename(args[0]) != "claude":
        return "permission: not checked (processo não é claude)"
    if "--dangerously-skip-permissions" in args:
        return "permission: conflicting (--dangerously-skip-permissions)"
    if "--permission-mode" in args[:-1]:
        modo = args[args.index("--permission-mode") + 1]
        return (f"permission: conflicting (--permission-mode {modo})" if modo in MODOS_CONTRARIOS
                else f"permission: ok ({modo} por argumentos)")
    caminho = settings or Path.home() / ".claude" / "settings.json"
    try:
        modo = json.loads(caminho.read_text(encoding="utf-8")).get("permissions", {}).get("defaultMode")
    except FileNotFoundError:
        modo = None
    except (OSError, ValueError, AttributeError) as erro:
        return f"permission: not checked (settings.json: {_uma_linha(str(erro))})"
    if not modo:
        return "permission: ok (default por padrão)"
    if modo in MODOS_CONTRARIOS:
        return f"permission: conflicting (settings.json defaultMode={modo})"
    return f"permission: ok ({modo} por settings.json)"


def _cli_abrir(cwd: Path, nome: str | None, perfis: Path) -> int:
    try:
        quem = identidade()
    except Indisponivel as erro:
        print(f"reason: identidade indisponível: {erro.motivo}")
        return 2
    try:
        escolhido = project.selecionar(perfis, cwd, nome)
    except project.SelecaoIndefinida as erro:
        print(f"reason: {erro.motivo}")
        print(f"candidates: {';'.join(erro.candidatos)}")
        for candidato in erro.candidatos:
            print(_candidato(perfis, candidato))
        return 2
    dados = project.carregar_perfil(escolhido)
    repositorio = Path(dados["repository"]).expanduser()
    linhas = [f"identity: {quem}", f"profile: {escolhido}", raizes(), plugin(), f"repository: {repositorio}",
              *confianca(escolhido, dados), origin(repositorio), permissao(), "--- perfil ---",
              *(f"- {campo}: {dados[campo]}" for campo in (*project.CAMPOS, *project.CAMPOS_OPCIONAIS)),
              "## Stack", dados["pilha"]]
    print("\n".join(linha for linha in linhas if linha is not None))
    return 0


def _cli_identidade() -> int:
    try:
        print(f"identity: {identidade()}\n{plugin()}")
    except Indisponivel as erro:
        print(f"reason: identidade indisponível: {erro.motivo}")
        return 2
    return 0


def _candidato(perfis: Path, nome: str) -> str:
    """`candidate: <nome> | <repositório>` para o gate `project`; perfil ilegível sai com `-`."""
    try:
        dados = project.carregar(perfis / f"{nome}.md")
    except (OSError, UnicodeDecodeError, ValueError, project.PerfilInvalido):
        return f"candidate: {nome} | -"
    repositorio = Path(dados.get("repository", "-")).expanduser()
    return f"candidate: {nome} | {repositorio}"


def gravar_campos(arquivo: Path, valores: dict[str, str]) -> None:
    """Troca o valor das linhas `- campo: valor` antes do primeiro `## `; campo ausente levanta `pedido.Uso`.
    Escrita atômica (temporário próprio no mesmo diretório e `os.replace`), sob o lock `.record.lock` do
    `registro.anotar`, para as duas escritas em `run.md` não se atropelarem."""
    with (arquivo.parent / ".record.lock").open("a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        texto = arquivo.read_text(encoding="utf-8")
        cabecalho, separador, resto = texto.partition("\n## ")
        for campo, valor in valores.items():
            cabecalho, trocas = re.subn(rf"(?m)^- {re.escape(campo)}: .*$", lambda _: f"- {campo}: {valor}",
                                        cabecalho, count=1)
            if not trocas:
                raise request.Uso(f"campo {campo!r} ausente em {arquivo}")
        temporario = arquivo.with_name(arquivo.name + ".fields.tmp")
        with temporario.open("w", encoding="utf-8") as saida:
            saida.write(cabecalho + separador + resto)
            saida.flush()
            os.fsync(saida.fileno())
        os.replace(temporario, arquivo)


def rodar_no_shell(comando: str, cwd: Path, saida=subprocess.PIPE, envoltorio: str = "-") -> subprocess.CompletedProcess:
    """`/bin/sh -c <comando>` em `cwd`, sem `GIT_*` do ambiente, stdout e stderr juntos em `output` (arquivo aberto
    ou `subprocess.PIPE`). `stdout` do resultado é o texto, ou `None` quando `output` é arquivo.
    `command_wrapper` é o do perfil (`rodada.envolver`)."""
    ambiente = {chave: valor for chave, valor in os.environ.items() if chave not in project.GIT_DO_AMBIENTE}
    return subprocess.run(rounds.envolver(["/bin/sh", "-c", comando], envoltorio), cwd=cwd, env=ambiente, text=True,
                          encoding="utf-8", errors="replace", stdout=saida, stderr=subprocess.STDOUT)


def _campos_de(arquivo: Path) -> dict[str, str]:
    """Campos `- campo: valor` antes do primeiro `## `, como `pedido.ler_run`, para um arquivo que não é `run.md`."""
    campos: dict[str, str] = {}
    for linha in arquivo.read_text(encoding="utf-8").split("\n## ", 1)[0].splitlines():
        if casou := request.CAMPO_RUN.fullmatch(linha.strip()):
            campos.setdefault(casou[1].strip(), casou[2].strip())
    return campos


def _exigir(campos: dict[str, str], nomes: tuple[str, ...], arquivo: str) -> None:
    for nome in nomes:
        if nome not in campos:
            raise request.Uso(f"campo {nome!r} ausente em {arquivo}")


def _worktrees(repo: Path) -> list[tuple[str, str | None]]:
    """(caminho real, branch) de cada worktree de `git worktree list --porcelain`; branch `None` se destacada."""
    feito = rounds.git(repo, "worktree", "list", "--porcelain")
    if feito.returncode != 0:
        raise request.Uso(f"git worktree list falhou em {repo}: {_uma_linha(feito.stderr)}")
    itens: list[tuple[str, str | None]] = []
    for linha in feito.stdout.splitlines():
        if linha.startswith("worktree "):
            itens.append((os.path.realpath(linha[len("worktree "):]), None))
        elif linha.startswith("branch refs/heads/") and itens:
            itens[-1] = (itens[-1][0], linha[len("branch refs/heads/"):])
    return itens


def _uma_linha(texto: str) -> str:
    return " ".join(texto.split()) or "-"


def _colisoes(repo: Path, remoto: str, branch: str, worktree: Path, existentes: list[tuple[str, str | None]]) -> list[str]:
    achadas: list[str] = []
    if rounds.git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0:
        achadas.append(f"colisão: branch {branch} (local)")
    if remoto == "origin":
        feito = rounds.git(repo, "ls-remote", "origin", f"refs/heads/{branch}")
        if feito.returncode != 0:
            raise request.Uso(f"git ls-remote origin falhou: {_uma_linha(feito.stderr)}")
        if feito.stdout.strip():
            achadas.append(f"colisão: branch {branch} (origin)")
    if os.path.realpath(worktree) in {caminho for caminho, _ in existentes} or worktree.exists():
        achadas.append(f"colisão: worktree {worktree}")
    return achadas


def _preparo(run_dir: Path, comando: str, worktree: Path) -> int:
    """Roda o `setup` na worktree e grava a nota `setup: <código>`; imprime o código e, se não é 0, o `erro:`."""
    feito = rodar_no_shell(comando.replace("{WORKTREE}", str(worktree)), worktree)
    record.anotar(run_dir, f"setup: {feito.returncode}")
    print(f"setup: {feito.returncode}")
    if feito.returncode != 0:
        primeira = next((linha.strip() for linha in feito.stdout.splitlines() if linha.strip()), "-")
        print(f"erro: {primeira}")
        return 1
    return 0


def _cli_worktree(run_dir: Path) -> int:
    """Etapa 3, passos 4 e 5; levanta `pedido.Uso` nos casos de saída 2."""
    for nome in ("run.md", "environment.md", "project.md"):
        if not (run_dir / nome).is_file():
            raise request.Uso(f"{nome} ausente: {run_dir / nome}")
    run, texto = request.ler_run(run_dir)
    _exigir(run, ("repository", "remote", "base", "branch", "worktree", "environment"), "run.md")
    base = rounds.BASE.fullmatch(run["base"])
    if base is None:
        raise request.Uso(f"base de run.md sem SHA completo: {run['base']!r}")
    try:
        projeto = project.carregar(run_dir / "project.md")
    except project.PerfilInvalido as erro:
        raise request.Uso(f"project.md inválido: {erro}") from erro
    comando_preparo = projeto.get("setup", "-")
    repo = Path(run["repository"]).expanduser()
    branch, worktree = run["branch"], run["worktree"]
    if (branch == "-") != (worktree == "-"):
        raise request.Uso(f"run.md com branch {branch} e worktree {worktree}: estado misto; registre os dois ou nenhum")

    if branch == "-":
        _exigir(run, ("proposed branch", "proposed worktree"), "run.md")
        branch, worktree = run["proposed branch"], run["proposed worktree"]
        existentes = _worktrees(repo)
        if (os.path.realpath(worktree), branch) in existentes:
            raise request.Uso(
                f"worktree {worktree} já existe na branch proposta {branch}, mas run.md tem branch e worktree '-': "
                "estado parcial; confira a worktree e registre branch e worktree em run.md e environment.md antes de "
                "rodar de novo")
        colisoes = _colisoes(repo, run["remote"], branch, Path(worktree), existentes)
        if colisoes:
            print("\n".join(colisoes))
            return 1
        _exigir(_campos_de(run_dir / "environment.md"), ("branch", "worktree"), "environment.md")
        criada = rounds.git(repo, "worktree", "add", "-b", branch, worktree, base[1])
        if criada.returncode != 0:
            raise request.Uso(f"git worktree add falhou: {_uma_linha(criada.stderr)}")
        # o manifesto primeiro: o teardown o lê, e run.md só aponta para a worktree depois que ele a registra
        gravar_campos(run_dir / "environment.md", {"branch": branch, "worktree": worktree})
        gravar_campos(run_dir / "run.md", {"branch": branch, "worktree": worktree})
        run, texto = request.ler_run(run_dir)
        refazer_preparo = True
    else:
        ambiente = _campos_de(run_dir / "environment.md")
        _exigir(ambiente, ("branch", "worktree", "environment"), "environment.md")
        divergentes = [f"manifesto divergente: {campo} run.md={run[campo]} environment.md={ambiente[campo]}"
                       for campo in ("branch", "worktree", "environment") if ambiente[campo] != run[campo]]
        atual = rounds.git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
        if atual.returncode != 0 or atual.stdout.strip() != branch:
            divergentes.append(f"manifesto divergente: branch run.md={branch} worktree "
                               f"{worktree}={_uma_linha(atual.stdout) if atual.returncode == 0 else 'sem git'}")
        if divergentes:
            print("\n".join(divergentes))
            return 1
        notas = re.findall(r"(?m)^- \S+ setup: (\S+)\s*$", texto)
        refazer_preparo = not notas or notas[-1] != "0"

    insumos = request.pasta_insumos(run, texto)
    insumos.mkdir(parents=True, exist_ok=True)
    print(f"branch: {branch}")
    print(f"worktree: {worktree}")
    print(f"inputs: {insumos}")
    if comando_preparo == "-":
        print("setup: -")
        return 0
    if not refazer_preparo:
        print("setup: 0")
        return 0
    return _preparo(run_dir, comando_preparo, Path(worktree))


def _commit_aceito(relatorio: Path) -> str:
    """O `commit:` do relatório de build já em `<run_dir>`, como o `rodada.build` o lê."""
    if not relatorio.is_file():
        raise request.Uso(f"relatório ausente: {relatorio}")
    try:
        texto = relatorio.read_text(encoding="utf-8")
    except UnicodeDecodeError as erro:
        raise request.Uso(f"{relatorio} fora de UTF-8: {erro}") from erro
    return rounds.limpar(final.campos(texto).get("commit", ""))


def _evidencia_vale(evidencia: Path, head: str, comando: str) -> bool:
    """A evidência existente começa por `commit: <head>` e `$ <comando>`."""
    if not evidencia.is_file():
        return False
    return evidencia.read_text(encoding="utf-8", errors="replace").splitlines()[:2] == [f"commit: {head}", f"$ {comando}"]


def _gate(run_dir: Path, ex: rounds.Execucao, repetir: bool = False) -> int:
    """O gate do Orchestrator na worktree limpa, com evidência e nota; devolve o código do gate e levanta `pedido.Uso`
    se ele altera a worktree. Já registrado para o mesmo `HEAD` e comando, só roda de novo com `repetir`."""
    nn, worktree = ex.nn, Path(ex.worktree)
    comando = rounds.comando_do_gate(ex)
    antes = rounds.head(worktree)
    evidencia = (run_dir / "evidence" / f"r{nn}-gate-orchestrator.txt").absolute()
    notas = re.findall(rf"(?m)^- \S+ gate r{nn}: (\S+)\s*$", ex.texto)
    if notas and not repetir and _evidencia_vale(evidencia, antes, comando):
        print(f"gate r{nn}: {notas[-1]} (já registrado)")
        print(f"evidence: {evidencia}")
        return int(notas[-1])
    evidencia.parent.mkdir(parents=True, exist_ok=True)
    artifacts.limpar(evidencia.parent, nn)
    inicio = time.time()
    # a evidência anterior só sai do lugar com o gate completo: gate interrompido não deixa cabeçalho do HEAD novo
    # ao lado da nota antiga, que a chamada seguinte daria por registrada
    temporario = evidencia.with_name(evidencia.name + ".tmp")
    with temporario.open("w", encoding="utf-8") as saida:
        saida.write(f"commit: {antes}\n$ {comando}\n")
        saida.flush()
        feito = rodar_no_shell(comando, worktree, saida=saida, envoltorio=ex.perfil.get("command_wrapper", "-"))
    # sem vaga nada rodou: não é gate reprovado, então não há nota nem evidência
    if rounds.sem_vaga(feito.returncode, temporario.read_text(encoding="utf-8", errors="replace")):
        temporario.unlink()
        raise request.Uso("gate não rodou: sem vaga no envoltório; rode o mesmo comando de novo")
    # a nota vem antes da troca: queda entre as duas deixa a evidência velha, que não vale para o HEAD novo
    record.anotar(run_dir, f"gate r{nn}: {feito.returncode}")
    os.replace(temporario, evidencia)
    # a cópia não toca a worktree: vem antes das conferências, para a retomada depois de limpar a worktree
    # ainda ter os artefatos
    linha = artifacts.copiar(run_dir, evidencia.parent, nn, inicio)
    depois = rounds.head(worktree)
    sujo = rounds.git(worktree, "status", "--porcelain").stdout.splitlines()
    if depois != antes:
        raise request.Uso(f"worktree alterada pelo gate: {antes}→{depois}")
    if sujo:
        raise request.Uso(f"worktree alterada pelo gate: status: {sujo[0]}")
    if linha is not None:
        print(linha)
    print(f"gate r{nn}: {feito.returncode}")
    print(f"evidence: {evidencia}")
    return feito.returncode


def _cli_gate(run_dir: Path, repetir: bool, correcao: bool) -> int:
    """`modos/revisao.md`, gate e correção rápida; levanta `pedido.Uso` nos casos de saída 2."""
    ex = _execucao(run_dir)
    if ex.run.get("phase") != "review":
        raise request.Uso(f"gate só roda em phase: review, e run.md está em {ex.run.get('phase')!r}")
    if not (validado := ex.run.get("last validated commit")):
        raise request.Uso("run.md sem last validated commit")
    if correcao:  # o relatório de cada tentativa fica no run_dir: o Reviewer lê a causa e o teardown apaga <insumos>
        for relatorio in ex.insumos.glob(f"gate-r{ex.nn}-fix-*.md"):
            request.gravar_atomico(run_dir / relatorio.name, relatorio.read_bytes())
    atual = rounds.head(ex.worktree)
    if correcao and atual == validado:
        raise request.Uso(f"correção sem commit novo: HEAD é o last validated commit {validado}")
    descende = correcao and atual and rounds.git(
        ex.worktree, "merge-base", "--is-ancestor", validado, atual).returncode == 0
    if atual != validado and not descende:
        relacao = "não descende do" if correcao else "diferente do"
        raise request.Uso(f"HEAD {atual or 'ilegível'} {relacao} last validated commit {validado}")
    if sujo := rounds.git(ex.worktree, "status", "--porcelain").stdout.splitlines():
        raise request.Uso(f"worktree suja antes do gate: {sujo[0]}")
    if _gate(run_dir, ex, repetir) == 0 and correcao:
        nota = f"quick fix r{ex.nn}: {validado}..{atual}"
        record.anotar(run_dir, nota, unica=True)
        gravar_campos(run_dir / "run.md", {"last validated commit": atual})
        print(nota)
    return 0


def _execucao(run_dir: Path) -> rounds.Execucao:
    try:
        return rounds.Execucao(run_dir, "gate")
    except project.PerfilInvalido as erro:
        raise request.Uso(f"project.md inválido: {erro}") from erro


def _cli_build(run_dir: Path, relatorio: str | None) -> int:
    """Etapa 4, passo 3; levanta `pedido.Uso` nos casos de saída 2."""
    ex = _execucao(run_dir)
    nn = ex.nn
    nome = relatorio or f"round-{nn}-build.md"
    validos = (f"round-{nn}-build.md", f"round-{nn}-build-retry.md")
    if nome not in validos:
        raise request.Uso(f"--report {nome!r}, esperado {' ou '.join(validos)}")
    nota = rf"(?m)^- \S+ build r{nn}: rounds\.py 0\s*$"
    if re.search(nota, ex.texto) and not (ex.insumos / nome).is_file():
        print(f"build r{nn}: rounds.py 0 (já registrado)")
        commit, atual = _commit_aceito(run_dir / nome), rounds.head(ex.worktree)
        if atual != commit:
            raise request.Uso(f"HEAD {atual or 'ilegível'} diferente do commit {commit} que o build aceitou em r{nn}")
    else:
        codigo = rounds.main(["build", str(run_dir), *(["--report", relatorio] if relatorio else [])])
        if codigo != 0:
            return codigo
        record.anotar(run_dir, f"build r{nn}: rounds.py 0", unica=True)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Wrapper por etapa do Fire.")
    comandos = parser.add_subparsers(dest="comando", required=True)
    abrir_parser = comandos.add_parser("open", help="imprime identidade, perfil e ficha; saída 2 se indisponível")
    comandos.add_parser("identity", help="imprime a identidade da máquina; saída 2 se indisponível")
    abrir_parser.add_argument("--cwd", type=Path, required=True)
    abrir_parser.add_argument("--name")
    abrir_parser.add_argument("--profiles", type=Path, default=project._pasta_de_perfis())
    worktree_parser = comandos.add_parser("worktree", help="cria a worktree, grava o manifesto e roda o preparo")
    worktree_parser.add_argument("run_dir", type=Path)
    build_parser = comandos.add_parser("build", help="confere a entrega e grava a nota do build")
    build_parser.add_argument("run_dir", type=Path)
    build_parser.add_argument("--report")
    gate_parser = comandos.add_parser("gate", help="na revisão, roda o gate do Orchestrator e grava a evidência")
    gate_parser.add_argument("run_dir", type=Path)
    gate_parser.add_argument("--rerun", action="store_true", help="roda de novo no mesmo HEAD")
    gate_parser.add_argument("--fix", action="store_true", help="o HEAD é o commit de uma correção rápida")
    args = parser.parse_args(argv)
    if args.comando == "open":
        return _cli_abrir(args.cwd, args.name, args.profiles)
    if args.comando == "identity":
        return _cli_identidade()
    try:
        if args.comando == "worktree":
            return _cli_worktree(args.run_dir)
        if args.comando == "gate":
            return _cli_gate(args.run_dir, args.rerun, args.fix)
        return _cli_build(args.run_dir, args.report)
    except (request.Uso, OSError, ValueError) as erro:
        print(f"reason: {_uma_linha(str(erro))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
