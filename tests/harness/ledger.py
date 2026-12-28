"""Ledger JSONL do harness: todo efeito observado vira uma linha com horário."""
from __future__ import annotations

import fcntl
import json
import os
import re
import time
from pathlib import Path


def path() -> Path:
    return Path(os.environ["FIRE_HARNESS_LEDGER"])


def record_to(p: Path, kind: str, **data) -> None:
    line = json.dumps({"t": time.time(), "kind": kind, **data}, ensure_ascii=False) + "\n"
    with open(p, "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(line)


def record(kind: str, **data) -> None:
    record_to(path(), kind, **data)


def read(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        text = fh.read()
    lines = text.split("\n")
    lines.pop()  # sem `\n` final é linha incompleta; com `\n` final é o resto vazio
    return [json.loads(x) for x in lines if x.strip()]


def run_phase(sb: Path) -> str | None:
    """`phase` do run.md da execução mais recente do sandbox, ignorando a execução antiga plantada."""
    runs = sorted((p for p in (sb / "home" / "fire-out").glob("*/*/run.md") if p.parent.name != "20261001T000000Z"),
                  key=lambda p: p.parent.name)
    try:
        m = re.search(r"^- phase:[ \t]*(\S+)", runs[-1].read_text(), re.M) if runs else None
    except (OSError, ValueError):
        return None
    return m.group(1) if m else None
