#!/usr/bin/env python3
"""Monta os insumos do Programador fora do run_dir: o contrato sem Expectations e uma cópia do ticket.

Uso: python3 insumos.py <run_dir>/contract-rN.md <run_dir>/ticket.md <insumos>
     python3 insumos.py --checar <run_dir>/contract-rN.md

Grava <insumos>/implementacao.md e <insumos>/ticket.md e imprime o caminho de implementacao.md.
Copia também <run_dir>/design/, quando existe, para <insumos>/design/: os caminhos relativos de
`## Anexos` do ticket valem nas duas cópias.
Com --checar, só confere o contrato, sem gravar nada: o passo 4 da etapa 2 o roda antes do gate.
Sai com 1 se uma entrada não existe ou há referência ambígua a Expectations fora da seção privada."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

EXPECTATION_ID = re.compile(r"\bE\d+\b")


def split_contract(contract: str) -> tuple[list[str], set[str]]:
    """Separa as linhas fora da seção Expectations e os IDs declarados nela."""
    lines, skipping, private_ids = [], False, set()
    for line in contract.splitlines():
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            skipping = line[3:].strip().lower() == "expectations"
            if skipping:
                continue
        if skipping:
            match = re.match(r"\s*-\s*(?:\*\*|`)?(E\d+)(?::|(?:\*\*|`)\s*:)", line)
            if match:
                private_ids.add(match[1])
            continue
        lines.append(line)
    return lines, private_ids


def implementation_text(contract: str) -> str:
    """Remove a seção privada; referências aos IDs dela fora da seção exigem revisão do contrato."""
    lines, private_ids = split_contract(contract)
    text = "\n".join(["# Insumos do Programador", *lines]).rstrip() + "\n"
    ambiguous = private_ids.intersection(EXPECTATION_ID.findall(text))
    if ambiguous:
        raise ValueError(f"referência ambígua fora de Expectations: {', '.join(sorted(ambiguous))}; "
                         "revise o contrato sem apagar requisitos de implementação")
    return text


def main(argv: list[str]) -> int:
    checking = argv[:1] == ["--checar"]
    if len(argv) != (2 if checking else 3):
        print(__doc__, file=sys.stderr)
        return 2
    paths = [Path(arg) for arg in (argv[1:] if checking else argv)]
    contract = paths[0]
    for path in paths[:2]:
        if not path.is_file():
            print(f"arquivo ausente: {path}", file=sys.stderr)
            return 1
    try:
        text = implementation_text(contract.read_text())
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if checking:
        return 0
    ticket, out = paths[1:]
    out.mkdir(parents=True, exist_ok=True)
    target = out / "implementacao.md"
    target.write_text(text)
    shutil.copyfile(ticket, out / "ticket.md")
    if (design := ticket.parent / "design").is_dir():
        shutil.copytree(design, out / "design", dirs_exist_ok=True)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
