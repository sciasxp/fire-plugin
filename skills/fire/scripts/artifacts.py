"""Artifacts of the Orchestrator gate, copied by `step.py gate` to `<run_dir>/evidence/rNN-gate-*`.

Today this covers only the `.xcresult` summary: with the line `- deriveddata: WorkspacePath=<path>` in
`environment.md` (the ownership key the platform declares), each `.xcresult` in `Logs/Test` of the DerivedData with the
same `WorkspacePath`, created after the gate started, becomes `rNN-gate-xcresult-<n>.json` through `xcresulttool`.
Without the line there is no copy. The copy never raises: it returns the `artifacts: ...` line that `step.py` prints.
"""
from __future__ import annotations

import os
import plistlib
import re
import subprocess
from pathlib import Path

DERIVED_DATA: Path | None = None  # None: ~/Library/Developer/Xcode/DerivedData, read at call time
XCRUN = "xcrun"
CLOCK_SLACK = 0.05  # seconds: a new file may be stamped a few ms before `time.time()` (kernel tick, on Linux)
DERIVEDDATA = re.compile(r"^- deriveddata: `?WorkspacePath=(.+?)`?\s*$", re.M)


def _workspace(run_dir: Path) -> str | None:
    try:
        match = DERIVEDDATA.search((run_dir / "environment.md").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    return match[1].rstrip("/") if match else None


def _xcresults(workspace: str, start: float) -> list[Path]:
    root = DERIVED_DATA or Path.home() / "Library/Developer/Xcode/DerivedData"
    findings: list[tuple[float, Path]] = []
    for plist in root.glob("*/info.plist"):
        try:
            with plist.open("rb") as entry:
                info = plistlib.load(entry)
        except Exception:  # unreadable plist of another project (truncated XML raises ExpatError): it just isn't ours
            continue
        if not isinstance(info, dict) or info.get("WorkspacePath") != workspace:
            continue
        for xcresult in (plist.parent / "Logs" / "Test").glob("*.xcresult"):
            try:
                mtime = xcresult.stat().st_mtime
            except OSError:
                continue
            if mtime >= start - CLOCK_SLACK:
                findings.append((mtime, xcresult))
    return [path for _, path in sorted(findings)]


def copy_artifacts(run_dir: Path, evidence: Path, nn: str, start: float) -> str | None:
    """Copies the gate artifacts of round `nn`; `None` when `environment.md` names no artifact."""
    workspace = _workspace(run_dir)
    if workspace is None:
        return None
    written: list[Path] = []
    try:
        for n, xcresult in enumerate(_xcresults(workspace, start), start=1):
            result = subprocess.run([XCRUN, "xcresulttool", "get", "test-results", "summary", "--path", str(xcresult)],
                                   capture_output=True, text=True, timeout=120)
            if result.returncode != 0:
                raise RuntimeError(f"xcresulttool {result.returncode} on {xcresult}: {result.stderr.strip()[:200]}")
            destination = evidence / f"r{nn}-gate-xcresult-{n}.json"
            temp = destination.with_name(destination.name + ".tmp")
            temp.write_text(result.stdout, encoding="utf-8")
            os.replace(temp, destination)
            written.append(destination)
    except Exception as error:  # the copy never changes the exit code of step.py gate
        for path in (*written, *evidence.glob(f"r{nn}-gate-xcresult-*.tmp")):
            path.unlink(missing_ok=True)
        return f"artifacts: failed: {' '.join(str(error).split())}"
    return f"artifacts: {' '.join(str(p) for p in written)}" if written else "artifacts: none"


def clean(evidence: Path, nn: str) -> None:
    """Deletes the artifacts of a previous gate of round `nn`, except the gate log (and its temporary file)."""
    log = f"r{nn}-gate-orchestrator.txt"
    for path in evidence.glob(f"r{nn}-gate-*"):
        if path.name not in (log, log + ".tmp") and path.is_file():
            path.unlink()
