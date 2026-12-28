"""Transformações de formatação equivalentes para o audit multiharness."""
from __future__ import annotations

import json
from pathlib import Path

from . import audit


def reorder_header_fields(path: Path) -> bool:
    lines = path.read_text().splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("- ")), None)
    if start is None:
        return False
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("- ")), len(lines))
    fields = lines[start:end]
    if len(fields) < 2:
        return False
    lines[start:end] = reversed(fields)
    path.write_text("\n".join(lines) + "\n")
    return True


def check(root: Path) -> dict:
    root = root.resolve()
    before = audit.audit(root)
    key = json.loads((root / "truth.json").read_text())["key"]
    runs = sorted((root / "home" / "fire-out" / key).glob("*/run.md"))
    run_dir = runs[-1].parent if runs else None
    changed = []
    if run_dir:
        for name in ("run.md", "environment.md"):
            path = run_dir / name
            if path.is_file() and reorder_header_fields(path):
                changed.append(name)
    after = audit.audit(root)
    return {"changed": changed, "baseline": [item.id for item in before],
            "after": [item.id for item in after], "new_findings": sorted(
                {item.id for item in after} - {item.id for item in before})}
