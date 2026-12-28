#!/usr/bin/env python3
"""Roda a suíte do Fire em paralelo: um processo por módulo `test_*.py`.

Uso, a partir de qualquer pasta: python3 tests/parallel.py [-j N] [--dir PASTA]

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
TESTS_DIR = Path(__file__).resolve().parent
# Os mais lentos entram primeiro, para o mais longo não ser o último a começar; o resto roda em ordem alfabética.
SLOW = ("test_multiharness", "test_rounds", "test_step", "test_request")
RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
SKIPPED = re.compile(r"skipped=(\d+)")


@dataclass
class Unit:
    name: str
    command: list[str]
    tests: int = 0
    skipped: int = 0
    seconds: float = 0.0
    code: int | None = None
    output: str = ""

    @property
    def passed(self) -> bool:
        return self.code == 0 and self.tests > 0

    @property
    def outcome(self) -> str:
        if self.passed:
            return "OK" + (f" ({self.skipped} pulados)" if self.skipped else "")
        return "SEM TESTES" if self.code == 0 else f"FALHOU (rc {self.code})"


def plan(folder: Path) -> list[Unit]:
    units = [Unit(file.stem, [sys.executable, "-m", "unittest", "discover", "-s", str(folder),
                                       "-p", file.name]) for file in sorted(folder.glob("test_*.py"))]
    units.sort(key=lambda u: (SLOW.index(u.name) if u.name in SLOW else len(SLOW), u.name))
    return units


def execute(unit: Unit, processes: set, lock: threading.Lock, stop: threading.Event) -> Unit:
    start = time.monotonic()
    with lock:
        if stop.is_set():  # Ctrl-C em curso: o `main` já matou o conjunto e um filho novo não receberia o sinal
            return unit
        process = subprocess.Popen(unit.command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace")
        processes.add(process)
    unit.output = process.communicate()[0]
    unit.code = process.returncode
    unit.seconds = time.monotonic() - start
    found_counts = RAN.findall(unit.output)
    unit.tests = int(found_counts[-1]) if found_counts else 0
    unit.skipped = sum(int(n) for n in SKIPPED.findall(unit.output.rstrip().rsplit("\n", 1)[-1]))
    print(f"  {unit.outcome:<12} {unit.name} ({unit.tests} testes, {unit.seconds:.1f}s)",
          file=sys.stderr, flush=True)
    return unit


def summary(units: list[Unit], clock: float) -> str:
    width = max(len(u.name) for u in units)
    lines = [f"{'unidade':<{width}}  {'tests':>6}  {'tempo':>8}  resultado"]
    for u in sorted(units, key=lambda u: u.name):
        lines.append(f"{u.name:<{width}}  {u.tests:>6}  {u.seconds:>7.1f}s  {u.outcome}")
    failures = [u for u in units if not u.passed]
    lines.append(f"\ntotal: {sum(u.tests for u in units)} testes em {len(units)} processos; "
                  f"{len(failures)} unidades falharam; {sum(u.skipped for u in units)} testes pulados; "
                  f"relógio {clock:.1f}s (soma dos processos {sum(u.seconds for u in units):.1f}s)")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte do Fire em paralelo, um processo por unidade.")
    parser.add_argument("-j", type=int, default=8, help="processos simultâneos (padrão 8)")
    parser.add_argument("--dir", type=Path, default=TESTS_DIR, help="pasta com os test_*.py (padrão: a desta suíte)")
    args = parser.parse_args(argv)
    if args.j < 1:
        parser.error("-j precisa ser ao menos 1")
    units = plan(args.dir.resolve())
    if not units:
        print(f"nenhum test_*.py em {args.dir}", file=sys.stderr)
        return 1
    print(f"{len(units)} unidades, {args.j} em paralelo", file=sys.stderr, flush=True)
    processes: set = set()
    lock = threading.Lock()
    stop = threading.Event()
    start = time.monotonic()
    pool = ThreadPoolExecutor(args.j)
    try:
        done_ones = list(pool.map(lambda u: execute(u, processes, lock, stop), units))
    except KeyboardInterrupt:
        with lock:
            stop.set()
            for process in processes:
                process.kill()
        pool.shutdown(wait=False, cancel_futures=True)
        return 130
    pool.shutdown()
    for unit in sorted(done_ones, key=lambda u: u.name):
        if not unit.passed:
            print(f"\n===== {unit.name}: {unit.outcome} =====\n{unit.output}")
    print(summary(done_ones, time.monotonic() - start))
    return 0 if all(u.passed for u in done_ones) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
