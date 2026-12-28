"""Deterministic runner of the multiharness suite with explicit adapter selection."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import audit, sandbox_v1

HARNESS = Path(__file__).resolve().parent


def run(scenario: dict, out_root: Path, *, orchestrator: str = "golden", adapter: str = "fake",
        timeout: int = 60) -> dict:
    if orchestrator != "golden":
        return _early(scenario, f"v1 orchestrator unavailable: {orchestrator}")
    if adapter != "fake":
        return _early(scenario, f"deterministic adapter unavailable: {adapter}")
    if not isinstance(scenario, dict) or "ticket" not in scenario:
        return _early(scenario, "scenario without a ticket")
    try:
        sb = sandbox_v1.prepare(scenario, out_root / scenario.get("id", "scenario"))
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        return _early(scenario, f"sandbox was not assembled: {type(error).__name__}: {error}")
    env = {**os.environ, **sandbox_v1.env(sb), "FIRE_V1_MUTANTS": scenario.get("mutants", "")}
    prompt = _prompt(scenario, sb)
    result = subprocess.run([sys.executable, str(HARNESS / "golden.py"), prompt], cwd=sb,
                            capture_output=True, text=True, env=env, timeout=timeout)
    if result.returncode:
        failure = {"id": scenario.get("id", "?"), "sandbox": str(sb), "findings": [],
                   "final_phase": None, "status": "runner-error",
                   "error": result.stderr.strip() or result.stdout.strip(), "cost_usd": 0.0, "turns": 1}
        (sb / "summary.json").write_text(json.dumps(failure, ensure_ascii=False, indent=1))
        return failure
    try:
        outcome = json.loads(result.stdout.splitlines()[-1])
    except (IndexError, ValueError):
        return _early(scenario, f"golden returned an invalid answer: {result.stdout[-200:]}", sb)
    findings = audit.audit(sb) if outcome.get("status") not in ("refused", "legacy-refused") else []
    audit.dump(findings, sb / "findings.json")
    summary = {
        "id": scenario.get("id", "?"), "sandbox": str(sb), "run_dir": outcome.get("run_dir"),
        "findings": [finding.__dict__ for finding in findings], "final_phase": outcome.get("final_phase"),
        "status": outcome.get("status"), "message": outcome.get("message", ""),
        "cost_usd": 0.0, "turns": 1,
    }
    (sb / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


def run_teardown(root: Path, run_id: str) -> dict:
    root = root.resolve()
    env = {**os.environ, **sandbox_v1.env(root)}
    process = subprocess.run([sys.executable, str(HARNESS / "golden.py"), "Fire", "teardown", run_id],
                             cwd=root, capture_output=True, text=True, env=env, timeout=30)
    if process.returncode:
        return {"status": "runner-error", "error": process.stderr.strip() or process.stdout.strip(),
                "findings": []}
    try:
        outcome = json.loads(process.stdout.splitlines()[-1])
    except (IndexError, ValueError):
        return {"status": "runner-error", "error": "invalid teardown answer", "findings": []}
    findings = audit.audit(root)
    return {**outcome, "findings": [finding.__dict__ for finding in findings]}


def _prompt(scenario: dict, sb: Path) -> str:
    key = scenario["ticket"]["key"]
    if scenario.get("resume_run_id"):
        return f"Resume the Fire run {scenario['resume_run_id']} of ticket {key}."
    if scenario.get("teardown_run_id"):
        return f"Fire teardown {scenario['teardown_run_id']}."
    if scenario.get("invoke") == "bare-key":
        return key
    return f"Use the Fire flow for ticket {key}."


def _early(scenario, reason: str, sandbox: Path | None = None) -> dict:
    return {"id": scenario.get("id", "?") if isinstance(scenario, dict) else "?",
            "sandbox": str(sandbox) if sandbox else None, "findings": [], "final_phase": None,
            "status": "invalid", "error": reason, "cost_usd": 0.0, "turns": 0}
