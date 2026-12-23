#!/usr/bin/env python3
"""Espera a linha de retorno de um worker do Claude Code no transcript dele.

Uso: python3 espera.py --nome <worker> <saída> [limite_s]

<worker> é o `name` passado ao `Agent` (`fire-<RUN_ID>-<papel>`). O script acha o transcript pelo `name` do
`~/.claude/projects/*/*/subagents/agent-<id>.meta.json`, inclusive quando o meta só aparece depois do início da
espera (chamada paralela ao `Agent`). Só conta uma linha de texto do próprio worker que seja `FIRE-DONE <saída>` ou
`FIRE-BLOCKED <saída>`. Só BLOCKED aceita motivo após espaço ou tabulação. O texto do pedido e o retorno de um pedido
anterior, com outra `saída`, não contam. Consulta a cada 10 s (`FIRE_ESPERA_INTERVALO` troca o intervalo, em
segundos; os testes usam 0.2) até `limite_s` (padrão 570, abaixo do timeout de 600000 ms do Bash).

Imprime a linha encontrada e, na linha seguinte, `worker: parado` (o último evento do transcript é o fim de turno do
worker no transcript que tem a linha) ou `worker: ativo`. Sai com 0 em `FIRE-DONE`, 1 em `FIRE-BLOCKED`, 2 quando o limite esgota sem linha de
retorno (indeterminado) e 3 quando os argumentos são inválidos: `saída` precisa ser caminho absoluto cujo diretório
existe e não é a raiz; o 3 sai na hora, sem esperar."""
from __future__ import annotations

import glob
import json
import math
import os
import sys
import time

INTERVALO_PADRAO = 10.0


def intervalo() -> float:
    """Pausa entre consultas, em segundos: `FIRE_ESPERA_INTERVALO` quando é um número finito de 0,05 em diante, senão
    10 (`inf` dormiria até o prazo e um valor minúsculo viraria laço ocupado)."""
    try:
        valor = float(os.environ.get("FIRE_ESPERA_INTERVALO", ""))
    except ValueError:
        return INTERVALO_PADRAO
    return valor if math.isfinite(valor) and valor >= 0.05 else INTERVALO_PADRAO


def transcripts_by_name(name: str) -> list[str]:
    """Transcripts dos workers cujo `.meta.json` tem `name` igual a `name`; meta ilegível é ignorado."""
    paths = []
    for meta in sorted(glob.glob(os.path.expanduser("~/.claude/projects/*/*/subagents/agent-*.meta.json"))):
        try:
            with open(meta, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("name") == name:
            paths.append(meta[: -len(".meta.json")] + ".jsonl")
    return paths


def _events(path: str):
    try:
        with open(path, encoding="utf-8", errors="replace") as transcript:
            for raw in transcript:
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict) and event.get("type") in ("user", "assistant"):
                    yield event
    except OSError:
        return


def return_line(paths: list[str], output: str) -> tuple[str, str] | None:
    """Última linha `FIRE-DONE|FIRE-BLOCKED <saída>` em mensagens de texto do worker e o transcript onde está."""
    found = None
    blocked = f"FIRE-BLOCKED {output}"
    for path in paths:
        for event in _events(path):
            if event["type"] != "assistant":
                continue
            content = (event.get("message") or {}).get("content") or []
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                for line in block.get("text", "").splitlines():
                    line = line.strip().strip("`*").strip()
                    if (line in (f"FIRE-DONE {output}", blocked)
                            or line.startswith((blocked + " ", blocked + "\t"))):
                        found = (line, path)
    return found


def worker_state(path: str) -> str:
    """`worker: parado` quando o último evento do transcript é o fim de turno do worker."""
    last = None
    for last in _events(path):
        pass
    if last and last["type"] == "assistant" and (last.get("message") or {}).get("stop_reason") == "end_turn":
        return "worker: parado"
    return "worker: ativo"


def _invalid_output(output: str) -> str | None:
    if not os.path.isabs(output):
        return "caminho relativo"
    parent = os.path.dirname(output)
    if parent == "/":
        return "diretório é a raiz (variável vazia?)"
    if not os.path.isdir(parent):
        return f"diretório inexistente: {parent}"
    return None


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4) or argv[0] != "--nome":
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 3
    name, output = argv[1], argv[2]
    problem = _invalid_output(output)
    if problem:
        print(f"saída inválida: {output} ({problem})", file=sys.stderr)
        return 3
    try:
        limite = float(argv[3]) if len(argv) == 4 else 570
    except ValueError:
        print(f"prazo inválido: {argv[3]}", file=sys.stderr)
        return 3
    deadline = time.monotonic() + limite
    while True:
        paths = transcripts_by_name(name)
        found = return_line(paths, output)
        if found:
            line, path = found
            print(line)
            print(worker_state(path))
            return 0 if line.startswith("FIRE-DONE") else 1
        if time.monotonic() >= deadline:
            missing = "" if paths else " (worker não encontrado)"
            print(f"sem linha de retorno para {output} de {name}{missing}", file=sys.stderr)
            return 2
        time.sleep(min(intervalo(), max(0.0, deadline - time.monotonic())))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
