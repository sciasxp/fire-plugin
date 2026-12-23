#!/usr/bin/env python3
"""Retrospectiva de uma execução Fire: o que os workers declararam e o que o transcript mostra que falhou.

Uso: python3 retro.py <run_dir>

Lê `run.md`, os relatórios da execução (`## Obstáculos` de build e QA, novos pedidos, sintomas de
`FAIL`) e os transcripts dos workers. Um transcript é de um worker desta execução quando a primeira
mensagem do usuário traz o Pedido (`papel: <Papel>` e `execução: <RUN_ID>`). Raiz procurada:
`FIRE_RETRO_CLAUDE_DIR` (padrão `~/.claude/projects`), só arquivos modificados depois do início da execução.

Sai com 0 e o `retro.md` no stdout; com 2, uso errado ou `run.md` ilegível, com o motivo no stderr."""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from final import campos, secao  # noqa: E402

LIMITE = 160
REPETICAO = 3
MAXIMO = 15
SHELL = {"Bash", "exec", "exec_command", "shell", "local_shell"}
SINTOMA = re.compile(r"-\s*(.+?: .+?): ")
RUIDO = re.compile(r"Exit code:? \d+|Script (failed|completed)|Wall time .*|Output:|Script error:|=+|-+|Shell cwd was reset to .*")
# Linha com forma de mensagem de erro, não código que cita "error": shell, `cmd: alvo: motivo`, `error:` de
# compilador ou ferramenta, exceção Python e recusa do harness.
ERRO = re.compile(
    r"^(?:\(eval\):|(?:zsh|bash|sh|fatal|error|erro|falha|Traceback)\b)"
    r"|^[\w./~-]+: .*(?:No such file|not found|Permission denied|cannot|can't|[Ii]nvalid|illegal|não encontrad)"
    r"|^[\w.]*(?:Error|Exception): |(?:^|: )error: |\bFAILED\b|classifier gave no verdict|\bdenied\b")


def curto(texto: str) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= LIMITE else texto[: LIMITE - 1] + "…"


def inicio(run_id: str) -> float:
    try:
        return datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def itens(texto: str) -> list[str]:
    return [linha.strip()[2:].strip() for linha in texto.splitlines()
            if linha.strip().startswith("- ") and linha.strip()[2:].strip() not in ("", "-")]


def texto_de(conteudo) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        return "\n".join(texto_de(b.get("text") or b.get("content") or "") for b in conteudo if isinstance(b, dict))
    return ""


def chamada(nome: str, entrada) -> str:
    if isinstance(entrada, str):
        try:
            entrada = json.loads(entrada)
        except ValueError:
            casou = re.search(r'cmd:\s*"((?:[^"\\]|\\.)*)"', entrada)
            return f"{nome}: {casou[1] if casou else entrada}"
    if isinstance(entrada, dict):
        for chave in ("command", "cmd", "file_path", "path", "pattern", "url"):
            if chave in entrada:
                valor = entrada[chave]
                return f"{nome}: {' '.join(valor) if isinstance(valor, list) else valor}"
    return nome


def erro_de(texto: str) -> tuple[str, bool]:
    """Linha que explica a falha e se ela é erro de fato (mensagem de erro ou recusa da ferramenta).

    Saída não zero sem mensagem de erro (como `grep` sem resultado) devolve a última linha e `False`."""
    if "<tool_use_error>" in texto:
        return (re.sub(r"</?tool_use_error>", "", texto).strip().splitlines() or ["(sem mensagem)"])[0], True
    linhas = [l.strip() for l in texto.splitlines() if l.strip() and not RUIDO.fullmatch(l.strip())]
    for linha in reversed(linhas):
        if ERRO.search(linha):
            return linha, True
    return (linhas[-1] if linhas else "(sem saída)"), False


class Worker:
    def __init__(self, papel: str, rodada: str, caminho: Path):
        self.rotulo = f"{papel} r{rodada}" if rodada else papel
        self.caminho = caminho
        self.chamadas: Counter[str] = Counter()
        self.erros: Counter[tuple[str, str]] = Counter()
        self.nao_zero: Counter[tuple[str, str]] = Counter()

    def falha(self, descricao: str, texto: str) -> None:
        mensagem, grave = erro_de(texto)
        (self.erros if grave else self.nao_zero)[(descricao, curto(mensagem))] += 1


def pedido(texto: str, run_id: str) -> tuple[str, str] | None:
    """Papel e rodada do worker desta execução: pela linha `execução:` ou, na 1ª mensagem que só
    aponta o arquivo, pelo caminho do pedido com o RUN_ID (`<run_dir>/pedidos/` ou `<insumos>/pedido-`)."""
    papel = re.search(r"^\s*(?:<[^>]*>)?papel:\s*(\S+)", texto, re.M)
    if not papel:
        return None
    if re.search(rf"^\s*(?:<[^>]*>)?execução:\s*{re.escape(run_id)}\s*$", texto, re.M):
        rodada = re.search(r"^\s*rodada:\s*(\d+)", texto, re.M)
        return papel[1], rodada[1] if rodada else ""
    # <run_dir>/pedidos/ ou, no Programador, a cópia <insumos>/pedido-; arquivo <papel>-rNN[-variante].md,
    # revisor-NN.md, piloto-NN.md ou sonda.md (sem rodada)
    run = re.escape(run_id)
    caminho = re.search(rf"Leia o arquivo \S*(?:/{run}/pedidos/|/\.fire-insumos-{run}/pedido-)[a-z]+(?:-r?(\d+))?[^/\s]*\.md",
                        texto)
    return (papel[1], caminho[1] or "") if caminho else None


def ler_claude(caminho: Path, run_id: str) -> Worker | None:
    worker: Worker | None = None
    pendentes: dict[str, str] = {}
    with caminho.open(encoding="utf-8", errors="replace") as fh:
        for linha in fh:
            try:
                evento = json.loads(linha)
            except ValueError:
                continue
            conteudo = (evento.get("message") or {}).get("content")
            if worker is None:
                if evento.get("type") != "user":
                    continue
                achado = pedido(texto_de(conteudo), run_id)
                if not achado:
                    return None
                worker = Worker(*achado, caminho)
                continue
            if not isinstance(conteudo, list):
                continue
            for bloco in conteudo:
                if not isinstance(bloco, dict):
                    continue
                if bloco.get("type") == "tool_use":
                    descricao = curto(chamada(bloco.get("name", "?"), bloco.get("input")))
                    pendentes[bloco.get("id", "")] = descricao
                    worker.chamadas[descricao] += 1
                elif bloco.get("type") == "tool_result" and bloco.get("is_error"):
                    worker.falha(pendentes.get(bloco.get("tool_use_id", ""), "?"), texto_de(bloco.get("content")))
    return worker


def transcripts(run_id: str) -> list[Worker]:
    desde = inicio(run_id)
    raiz = Path(os.environ.get("FIRE_RETRO_CLAUDE_DIR") or Path.home() / ".claude/projects")
    workers: list[Worker] = []
    if not raiz.is_dir():
        return workers
    for caminho in sorted(raiz.rglob("*.jsonl")):
        try:
            if caminho.stat().st_mtime < desde:
                continue
        except OSError:
            continue
        if worker := ler_claude(caminho, run_id):
            workers.append(worker)
    return workers


def relatorios(run_dir: Path) -> tuple[list[str], list[str], list[str]]:
    obstaculos: list[str] = []
    falhas: list[str] = []
    for arquivo in sorted(run_dir.glob("round-*.md")):
        texto = arquivo.read_text(encoding="utf-8", errors="replace")
        obstaculos += [f"{arquivo.stem}: {item}" for item in itens(secao(texto, "Obstáculos"))]
        if "-qa" in arquivo.name and campos(texto).get("veredito") == "FAIL":
            for linha in secao(texto, "Sintoma").splitlines():
                if casou := SINTOMA.match(linha.strip() + " "):
                    falhas.append(f"{arquivo.stem}: {curto(casou[1])}")
    novos = sorted(p.name for p in run_dir.glob("*.md") if re.search(r"-(retry|reask)\.md$", p.name))
    return obstaculos, falhas, novos


def marcadores(linhas: list[str]) -> list[str]:
    """Até `MAXIMO` itens; o resto vira uma linha de contagem."""
    saida = [f"- {linha}" for linha in linhas[:MAXIMO]]
    if len(linhas) > MAXIMO:
        saida.append(f"- (+{len(linhas) - MAXIMO} omitidos)")
    return saida or ["-"]


def agrupar(workers: list[Worker], campo: str) -> list[str]:
    """Uma linha por mensagem (números e réguas `===` normalizados), com total, workers e um exemplo."""
    total: Counter[str] = Counter()
    quem: dict[str, list[str]] = {}
    exemplo: dict[str, tuple[str, str]] = {}
    for worker in workers:
        for (descricao, mensagem), n in getattr(worker, campo).items():
            chave = re.sub(r"\d+", "N", re.sub(r"([=-])\1+", r"\1", mensagem))
            total[chave] += n
            quem.setdefault(chave, [])
            if worker.rotulo not in quem[chave]:
                quem[chave].append(worker.rotulo)
            exemplo.setdefault(chave, (mensagem, descricao))
    return [f"×{n} ({', '.join(quem[chave])}): {exemplo[chave][0]} ← `{exemplo[chave][1]}`"
            for chave, n in total.most_common()]


def montar(run_dir: Path) -> str:
    run = campos((run_dir / "run.md").read_text(encoding="utf-8"))
    run_id = run.get("execução") or run_dir.name
    obstaculos, falhas, novos = relatorios(run_dir)
    workers = transcripts(run_id)
    agentes = [a for a in run.get("agentes", "").split(";") if "=" in a]
    contratos = [p for p in run_dir.glob("contract-r*.md") if re.fullmatch(r"contract-r\d+\.md", p.name)]

    erros = agrupar(workers, "erros")
    nao_zero = agrupar(workers, "nao_zero")
    repeticoes = [f"{w.rotulo} ×{n}: `{desc}`" for w in workers for desc, n in w.chamadas.most_common()
                  if n >= REPETICAO and desc.split(":", 1)[0] in SHELL]
    vistos = [f"{w.rotulo}: {w.caminho} ({sum(w.chamadas.values())} chamadas, {sum(w.erros.values())} erros, "
              f"{sum(w.nao_zero.values())} saídas não zero)"
              for w in workers] or ["nenhum transcript encontrado: erros de ferramenta não verificados"]

    saida = [
        f"# Retro {run.get('ticket', '-')} {run_id}",
        f"- execução: {run_id}",
        f"- fase: {run.get('fase', '-')}",
        f"- rodadas: {run.get('rodada', '-')}",
        f"- revisões de contrato: {len(contratos)}",
        f"- novos pedidos: {len(novos)}",
        f"- transcripts: {len(workers)} (agentes no run.md: {len(agentes)})",
        f"- chamadas de ferramenta: {sum(sum(w.chamadas.values()) for w in workers)}",
        f"- erros de ferramenta: {sum(sum(w.erros.values()) for w in workers)}",
        f"- saídas não zero sem erro: {sum(sum(w.nao_zero.values()) for w in workers)}",
        f"- achados: {len(obstaculos) + len(erros)}",
        "",
        "## Obstáculos declarados",
        *marcadores(obstaculos),
        "",
        "## Erros de ferramenta",
        *marcadores(erros),
        "",
        "## Saídas não zero sem erro",
        *marcadores(nao_zero),
        "",
        "## Repetições",
        *marcadores(repeticoes),
        "",
        "## Novos pedidos e falhas",
        *marcadores([f"novo pedido: {n}" for n in novos] + [f"FAIL {f}" for f in falhas]),
        "",
        "## Transcripts",
        *marcadores(vistos),
    ]
    return "\n".join(saida) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("uso: retro.py <run_dir>", file=sys.stderr)
        return 2
    run_dir = Path(argv[1])
    try:
        texto = montar(run_dir)
    except (OSError, UnicodeDecodeError) as erro:
        print(f"run.md ilegível: {erro}", file=sys.stderr)
        return 2
    sys.stdout.write(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
