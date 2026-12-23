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
    nome: str
    comando: list[str]
    testes: int = 0
    pulados: int = 0
    segundos: float = 0.0
    codigo: int | None = None
    saida: str = ""

    @property
    def passou(self) -> bool:
        return self.codigo == 0 and self.testes > 0

    @property
    def resultado(self) -> str:
        if self.passou:
            return "OK" + (f" ({self.pulados} pulados)" if self.pulados else "")
        return "SEM TESTES" if self.codigo == 0 else f"FALHOU (rc {self.codigo})"


def planejar(pasta: Path) -> list[Unidade]:
    unidades = [Unidade(arquivo.stem, [sys.executable, "-m", "unittest", "discover", "-s", str(pasta),
                                       "-p", arquivo.name]) for arquivo in sorted(pasta.glob("test_*.py"))]
    unidades.sort(key=lambda u: (LENTOS.index(u.nome) if u.nome in LENTOS else len(LENTOS), u.nome))
    return unidades


def executar(unidade: Unidade, processos: set, trava: threading.Lock, parar: threading.Event) -> Unidade:
    inicio = time.monotonic()
    with trava:
        if parar.is_set():  # Ctrl-C em curso: o `main` já matou o conjunto e um filho novo não receberia o sinal
            return unidade
        processo = subprocess.Popen(unidade.comando, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace")
        processos.add(processo)
    unidade.saida = processo.communicate()[0]
    unidade.codigo = processo.returncode
    unidade.segundos = time.monotonic() - inicio
    achou = RAN.findall(unidade.saida)
    unidade.testes = int(achou[-1]) if achou else 0
    unidade.pulados = sum(int(n) for n in SKIPPED.findall(unidade.saida.rstrip().rsplit("\n", 1)[-1]))
    print(f"  {unidade.resultado:<12} {unidade.nome} ({unidade.testes} testes, {unidade.segundos:.1f}s)",
          file=sys.stderr, flush=True)
    return unidade


def resumo(unidades: list[Unidade], relogio: float) -> str:
    largura = max(len(u.nome) for u in unidades)
    linhas = [f"{'unidade':<{largura}}  {'testes':>6}  {'tempo':>8}  resultado"]
    for u in sorted(unidades, key=lambda u: u.nome):
        linhas.append(f"{u.nome:<{largura}}  {u.testes:>6}  {u.segundos:>7.1f}s  {u.resultado}")
    falhas = [u for u in unidades if not u.passou]
    linhas.append(f"\ntotal: {sum(u.testes for u in unidades)} testes em {len(unidades)} processos; "
                  f"{len(falhas)} unidades falharam; {sum(u.pulados for u in unidades)} testes pulados; "
                  f"relógio {relogio:.1f}s (soma dos processos {sum(u.segundos for u in unidades):.1f}s)")
    return "\n".join(linhas)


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
    trava = threading.Lock()
    parar = threading.Event()
    inicio = time.monotonic()
    pool = ThreadPoolExecutor(args.j)
    try:
        feitas = list(pool.map(lambda u: executar(u, processos, trava, parar), unidades))
    except KeyboardInterrupt:
        with trava:
            parar.set()
            for processo in processos:
                processo.kill()
        pool.shutdown(wait=False, cancel_futures=True)
        return 130
    pool.shutdown()
    for unidade in sorted(feitas, key=lambda u: u.nome):
        if not unidade.passou:
            print(f"\n===== {unidade.nome}: {unidade.resultado} =====\n{unidade.saida}")
    print(resumo(feitas, time.monotonic() - inicio))
    return 0 if all(u.passou for u in feitas) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
