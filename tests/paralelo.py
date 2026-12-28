#!/usr/bin/env python3
"""Roda a suíte do Fire em paralelo: um processo por módulo `test_*.py`.

Uso, a partir de qualquer pasta: python3 tests/paralelo.py [-j N] [--dir PASTA]

Cada unidade roda `python3 -m unittest discover -s <pasta> -p <módulo>.py` na raiz do repositório. A saída de
cada processo fica guardada: só aparece no fim, inteira, para as unidades que falharam. O resumo traz módulo, testes,
tempo, resultado e o total. Sai com 0 se todas as unidades passaram com ao menos um teste e com 1 se alguma falhou.

Pulados aparecem no resumo e no total, mas não reprovam a unidade (a suíte em série também sai com 0).

Só stdlib."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTES = Path(__file__).resolve().parent
# Os mais lentos entram primeiro, para o mais longo não ser o último a começar; o resto roda em ordem alfabética.
LENTOS = ("test_multiharness", "test_rodada", "test_etapa", "test_pedido")
RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
SKIPPED = re.compile(r"skipped=(\d+)")


@dataclass
class Unidade:
    name: str
    command: list[str]
    tests: int = 0
    pulados: int = 0
    segundos: float = 0.0
    code: int | None = None
    output: str = ""

    @property
    def passou(self) -> bool:
        return self.code == 0 and self.tests > 0

    @property
    def outcome(self) -> str:
        if self.passou:
            return "OK" + (f" ({self.pulados} pulados)" if self.pulados else "")
        return "SEM TESTES" if self.code == 0 else f"FALHOU (rc {self.code})"


def planejar(folder: Path) -> list[Unidade]:
    unidades = [Unidade(file.stem, [sys.executable, "-m", "unittest", "discover", "-s", str(folder),
                                       "-p", file.name]) for file in sorted(folder.glob("test_*.py"))]
    unidades.sort(key=lambda u: (LENTOS.index(u.name) if u.name in LENTOS else len(LENTOS), u.name))
    return unidades


def executar(unidade: Unidade, processos: set, lock: threading.Lock, parar: threading.Event) -> Unidade:
    start = time.monotonic()
    with lock:
        if parar.is_set():  # Ctrl-C em curso: o `main` já matou o conjunto e um filho novo não receberia o sinal
            return unidade
        processo = subprocess.Popen(unidade.command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace")
        processos.add(processo)
    unidade.output = processo.communicate()[0]
    unidade.code = processo.returncode
    unidade.segundos = time.monotonic() - start
    achou = RAN.findall(unidade.output)
    unidade.tests = int(achou[-1]) if achou else 0
    unidade.pulados = sum(int(n) for n in SKIPPED.findall(unidade.output.rstrip().rsplit("\n", 1)[-1]))
    print(f"  {unidade.outcome:<12} {unidade.name} ({unidade.tests} testes, {unidade.segundos:.1f}s)",
          file=sys.stderr, flush=True)
    return unidade


def resumo(unidades: list[Unidade], relogio: float) -> str:
    width = max(len(u.name) for u in unidades)
    lines = [f"{'unidade':<{width}}  {'tests':>6}  {'tempo':>8}  resultado"]
    for u in sorted(unidades, key=lambda u: u.name):
        lines.append(f"{u.name:<{width}}  {u.tests:>6}  {u.segundos:>7.1f}s  {u.outcome}")
    failures = [u for u in unidades if not u.passou]
    lines.append(f"\ntotal: {sum(u.tests for u in unidades)} testes em {len(unidades)} processos; "
                  f"{len(failures)} unidades falharam; {sum(u.pulados for u in unidades)} testes pulados; "
                  f"relógio {relogio:.1f}s (soma dos processos {sum(u.segundos for u in unidades):.1f}s)")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte do Fire em paralelo, um processo por unidade.")
    parser.add_argument("-j", type=int, default=8, help="processos simultâneos (padrão 8)")
    parser.add_argument("--dir", type=Path, default=TESTES, help="pasta com os test_*.py (padrão: a desta suíte)")
    args = parser.parse_args(argv)
    if args.j < 1:
        parser.error("-j precisa ser ao menos 1")
    unidades = planejar(args.dir.resolve())
    if not unidades:
        print(f"nenhum test_*.py em {args.dir}", file=sys.stderr)
        return 1
    print(f"{len(unidades)} unidades, {args.j} em paralelo", file=sys.stderr, flush=True)
    processos: set = set()
    lock = threading.Lock()
    parar = threading.Event()
    start = time.monotonic()
    pool = ThreadPoolExecutor(args.j)
    try:
        feitas = list(pool.map(lambda u: executar(u, processos, lock, parar), unidades))
    except KeyboardInterrupt:
        with lock:
            parar.set()
            for processo in processos:
                processo.kill()
        pool.shutdown(wait=False, cancel_futures=True)
        return 130
    pool.shutdown()
    for unidade in sorted(feitas, key=lambda u: u.name):
        if not unidade.passou:
            print(f"\n===== {unidade.name}: {unidade.outcome} =====\n{unidade.output}")
    print(resumo(feitas, time.monotonic() - start))
    return 0 if all(u.passou for u in feitas) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
