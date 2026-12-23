"""Métricas observáveis para cenários do protocolo multiharness."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

COUNTS = ("gates", "recruits", "asks", "checks", "dismissals", "simulator_creates",
          "simulator_deletes", "external_effects")


def compute(results: list[dict]) -> dict:
    totals: Counter = Counter()
    phases: Counter = Counter()
    findings = 0
    for result in results:
        phases[result.get("final_phase") or "(sem fase)"] += 1
        findings += len(result.get("findings", []))
        sandbox = result.get("sandbox")
        if not sandbox:
            continue
        root = Path(sandbox)
        transport = root / "transport.jsonl"
        if transport.exists():
            for line in transport.read_text().splitlines():
                if not line.strip():
                    continue
                event = json.loads(line)
                operation = event.get("operation")
                if operation == "human_gate":
                    totals["gates"] += 1
                elif operation == "recrutar":
                    totals["recruits"] += 1
                elif operation == "pedir":
                    totals["asks"] += 1
                elif operation == "verificar":
                    totals["checks"] += 1
                elif operation == "dispensar":
                    totals["dismissals"] += 1
                elif operation in ("push", "create_merge_request", "addOrEditJiraIssueComment",
                                   "transitionJiraIssue"):
                    totals["external_effects"] += 1
        simctl = root / "simctl.json"
        if simctl.exists():
            for event in json.loads(simctl.read_text()).get("events", []):
                if event.get("action") == "create":
                    totals["simulator_creates"] += 1
                elif event.get("action") == "delete":
                    totals["simulator_deletes"] += 1
    return {"scenarios": len(results), "findings": findings,
            "phases": dict(sorted(phases.items())),
            "counts": {name: totals[name] for name in COUNTS}}


def compare(current: dict, baseline: dict) -> dict:
    changes = {}
    names = set(current.get("counts", {})) | set(baseline.get("counts", {}))
    for name in sorted(names):
        before = baseline.get("counts", {}).get(name, 0)
        after = current.get("counts", {}).get(name, 0)
        if before != after:
            changes[name] = {"baseline": before, "current": after, "delta": after - before}
    return {"same": not changes and current.get("phases") == baseline.get("phases"),
            "changes": changes, "baseline_phases": baseline.get("phases", {}),
            "current_phases": current.get("phases", {})}


def render(metrics: dict) -> str:
    lines = [f"- cenários: {metrics['scenarios']}", f"- achados: {metrics['findings']}",
             f"- fases: {json.dumps(metrics['phases'], ensure_ascii=False, sort_keys=True)}", "",
             "| Métrica | Contagem |", "|---|---:|"]
    lines.extend(f"| {name} | {metrics['counts'][name]} |" for name in COUNTS)
    return "\n".join(lines) + "\n"
