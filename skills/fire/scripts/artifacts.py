"""Artefatos do gate do Orchestrator, copiados pelo `step.py gate` para `<run_dir>/evidence/rNN-gate-*`.

Hoje só há o resumo dos `.xcresult`: com a linha `- deriveddata: WorkspacePath=<caminho>` em `environment.md` (a chave
de posse que a plataforma declara), cada `.xcresult` em `Logs/Test` do DerivedData de `WorkspacePath` igual,
criado depois do início do gate, vira `rNN-gate-xcresult-<n>.json` pelo `xcresulttool`. Sem a linha, não há cópia.
A cópia nunca levanta: devolve a linha `artifacts: ...` que o `step.py` imprime.
"""
from __future__ import annotations

import os
import plistlib
import re
import subprocess
from pathlib import Path

DERIVED_DATA: Path | None = None  # None: ~/Library/Developer/Xcode/DerivedData, lido na hora
XCRUN = "xcrun"
DERIVEDDATA = re.compile(r"^- deriveddata: `?WorkspacePath=(.+?)`?\s*$", re.M)


def _workspace(run_dir: Path) -> str | None:
    try:
        casou = DERIVEDDATA.search((run_dir / "environment.md").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    return casou[1].rstrip("/") if casou else None


def _xcresults(workspace: str, inicio: float) -> list[Path]:
    raiz = DERIVED_DATA or Path.home() / "Library/Developer/Xcode/DerivedData"
    achados: list[tuple[float, Path]] = []
    for plist in raiz.glob("*/info.plist"):
        try:
            with plist.open("rb") as entrada:
                info = plistlib.load(entrada)
        except Exception:  # plist de outro projeto ilegível (XML truncado levanta ExpatError): só não é o nosso
            continue
        if not isinstance(info, dict) or info.get("WorkspacePath") != workspace:
            continue
        for xcresult in (plist.parent / "Logs" / "Test").glob("*.xcresult"):
            try:
                mtime = xcresult.stat().st_mtime
            except OSError:
                continue
            if mtime >= inicio:
                achados.append((mtime, xcresult))
    return [caminho for _, caminho in sorted(achados)]


def copiar(run_dir: Path, evidencia: Path, nn: str, inicio: float) -> str | None:
    """Copia os artefatos do gate da rodada `nn`; `None` quando `environment.md` não indica artefato."""
    workspace = _workspace(run_dir)
    if workspace is None:
        return None
    gravados: list[Path] = []
    try:
        for n, xcresult in enumerate(_xcresults(workspace, inicio), start=1):
            feito = subprocess.run([XCRUN, "xcresulttool", "get", "test-results", "summary", "--path", str(xcresult)],
                                   capture_output=True, text=True, timeout=120)
            if feito.returncode != 0:
                raise RuntimeError(f"xcresulttool {feito.returncode} em {xcresult}: {feito.stderr.strip()[:200]}")
            destino = evidencia / f"r{nn}-gate-xcresult-{n}.json"
            temporario = destino.with_name(destino.name + ".tmp")
            temporario.write_text(feito.stdout, encoding="utf-8")
            os.replace(temporario, destino)
            gravados.append(destino)
    except Exception as erro:  # a cópia nunca muda o código de saída do step.py gate
        for caminho in (*gravados, *evidencia.glob(f"r{nn}-gate-xcresult-*.tmp")):
            caminho.unlink(missing_ok=True)
        return f"artifacts: falhou: {' '.join(str(erro).split())}"
    return f"artifacts: {' '.join(str(p) for p in gravados)}" if gravados else "artifacts: none"


def limpar(evidencia: Path, nn: str) -> None:
    """Apaga os artefatos de um gate anterior da rodada `nn`, menos o log do gate (e o temporário dele)."""
    log = f"r{nn}-gate-orchestrator.txt"
    for caminho in evidencia.glob(f"r{nn}-gate-*"):
        if caminho.name not in (log, log + ".tmp") and caminho.is_file():
            caminho.unlink()
