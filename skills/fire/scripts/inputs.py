#!/usr/bin/env python3
"""Assembles the Developer inputs outside run_dir: the contract without Expectations and a copy of the ticket.

Usage: python3 inputs.py <run_dir>/contract-rN.md <run_dir>/ticket.md <inputs>
       python3 inputs.py --check <run_dir>/contract-rN.md

Writes <inputs>/implementation.md and <inputs>/ticket.md and prints the path of implementation.md.
Also copies <run_dir>/design/, when it exists, to <inputs>/design/: the relative paths in the ticket's
`## Attachments` hold in both copies.
With --check, only checks the contract (also the destination of each `- AC<n>` line) and writes nothing: step 4 of stage 2 runs it before the gate.
Exits with 1 if an input is missing or there is an ambiguous reference to Expectations outside the private section."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

EXPECTATION_ID = re.compile(r"\bE\d+\b")
CRITERION = re.compile(r"^\s*-\s*(AC\d+)\b(.*)$", re.M)
DESTINATION = re.compile(r":\s*(E\d+(?:\s*,\s*E\d+)*|out of scope\b.*|open gap\b.*)\s*$")


def split_contract(contract: str) -> tuple[list[str], set[str]]:
    """Splits off the lines outside the Expectations section and the IDs it declares."""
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
    """Removes the private section; references to its IDs outside it require a contract revision."""
    lines, private_ids = split_contract(contract)
    text = "\n".join(["# Developer inputs", *lines]).rstrip() + "\n"
    ambiguous = private_ids.intersection(EXPECTATION_ID.findall(text))
    if ambiguous:
        raise ValueError(f"ambiguous reference outside Expectations: {', '.join(sorted(ambiguous))}; "
                         "revise the contract without deleting implementation requirements")
    return text


def check_coverage(contract: str) -> None:
    """Each `- AC<n>` line ends in declared expectations, `out of scope` or `open gap`."""
    private_ids = split_contract(contract)[1]
    for criterion, rest in CRITERION.findall(contract):
        match = DESTINATION.search(rest)
        if not match or not match[1].startswith(("out", "open")) and set(EXPECTATION_ID.findall(match[1])) - private_ids:
            raise ValueError(f"{criterion}: expected declared expectations, `out of scope` or `open gap` after the last `:`")


def main(argv: list[str]) -> int:
    checking = argv[:1] == ["--check"]
    if len(argv) != (2 if checking else 3):
        print(__doc__, file=sys.stderr)
        return 2
    paths = [Path(arg) for arg in (argv[1:] if checking else argv)]
    contract = paths[0]
    for path in paths[:2]:
        if not path.is_file():
            print(f"missing file: {path}", file=sys.stderr)
            return 1
    try:
        text = implementation_text(contract.read_text())
        if checking:
            check_coverage(contract.read_text())
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if checking:
        return 0
    ticket, out = paths[1:]
    out.mkdir(parents=True, exist_ok=True)
    target = out / "implementation.md"
    target.write_text(text)
    shutil.copyfile(ticket, out / "ticket.md")
    if (design := ticket.parent / "design").is_dir():
        shutil.copytree(design, out / "design", dirs_exist_ok=True)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
