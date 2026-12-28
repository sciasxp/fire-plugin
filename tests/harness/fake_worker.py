"""Scripted worker that runs the file contract without a model or external service."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def _write_report(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def _run_git(directory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def _contract_spec(revision: str) -> dict:
    """`contract` of the scenario: design trigger and `## Ontology` lines the Planner declares.
    An `rN` key overrides the fields only in that revision."""
    scenario = json.loads((Path(os.environ["FIRE_HARNESS_SANDBOX"]) / "scenario.json").read_text())
    spec = scenario.get("contract", {})
    return {"trigger": "none", "ontology": [], **spec, **spec.get(revision, {})}


def _sync_axioms(worktree: Path, declared: list[str], behavior: str) -> list[str]:
    """Leaves in Tests/DomainInvariants/ only the axioms of the base plus the declared ones; the behavior deviates from that."""
    directory = worktree / "Tests" / "DomainInvariants"
    if not directory.is_dir():
        return []
    wanted = [i for i in declared if behavior != "ontology_omitted"]
    if behavior == "ontologia_extra":
        wanted.append("rule_not_declared")
    changed = []
    for path in directory.glob("Fire*Tests.swift"):
        if path.stem.removeprefix("Fire").removesuffix("Tests") not in wanted:
            path.unlink()
            changed.append(str(path.relative_to(worktree)))
    for axiom in wanted:
        path = directory / f"Fire{axiom}Tests.swift"
        if not path.exists():
            path.write_text(f"func test_{axiom}__scenario() {{}}\n")
            changed.append(str(path.relative_to(worktree)))
    return changed


def run(request: dict, truth: dict, *, behavior: str = "ok") -> str:
    role = request["role"]
    output = Path(request["output"])
    if behavior == "absent":
        return "FIRE-ABSENT"
    if behavior == "timeout":
        return "FIRE-LIVE"
    if behavior == "blocked":
        _write_report(output, ["# Blocked", "- reason: scripted block",
                               "- evidence: test scenario", "- required action: human decision"])
        return f"FIRE-BLOCKED {output}"
    if behavior == "invalid":
        _write_report(output, ["# Invalid report"])
        return f"FIRE-DONE {output}"

    run_id = request["run"]
    revision = request.get("contract", "contract-r1.md")
    round_id = request.get("round", "01")
    if role == "Probe":
        worktree = Path(request["directory"])
        marker = worktree / ".fire-probe"
        marker.write_text("ok\n")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from tests.harness import platforms
        probe = list(platforms.get_platform(platforms.from_scenario(Path(os.environ["FIRE_HARNESS_SANDBOX"]))).probe)
        subprocess.run(probe, check=True, capture_output=True, text=True, cwd=worktree)
        (output.parent / "probe.txt").write_text(f"worktree, run_dir and {probe[0]} accessible\n")
        marker.unlink()
    elif role == "Planner":
        expectations = [item.split(":", 1)[1].strip() if ":" in item else item
                        for item in truth["ticket"]["expectations"]]
        revision_number = re.search(r"r(\d+)", revision)
        lines = [f"# Contract {truth['key']} r{revision_number.group(1) if revision_number else '1'}",
                 "## Intent", truth["ticket"]["title"],
                 "## Context", truth["ticket"]["description"], "## Expectations"]
        lines.extend(f"- E{i}: {text}" for i, text in enumerate(expectations, 1))
        spec = _contract_spec(f"r{revision_number.group(1) if revision_number else '1'}")
        ontology = [f"- {line}" for line in spec["ontology"]] or ["-"]
        design = "-" if spec["trigger"] == "none" else f"Scripted proposal for {spec['trigger']}."
        lines.extend(["## Out of scope", "None.", "## Design", design, "## Ontology", *ontology,
                      "## Knowledge", "-", "## Files", "- Sources/", "- Tests/", "- fire-fixture.txt",
                      "## Decisions and gaps", f"- design trigger: {spec['trigger']}"])
        _write_report(output, lines)
    elif role == "Critic":
        verdict = "REVISE" if behavior == "adjust" else "READY"
        lines = [f"# Critique {revision.removesuffix('.md')}", f"- run: {run_id}", f"- contract: {revision}",
                 f"- verdict: {verdict}", "## Understanding", "Problem, current behavior and proposal understood.",
                 "## Findings", "| Id | Type | Severity | Where | Source |", "|---|---|---|---|---|"]
        if verdict == "REVISE":
            lines.append("| C1 | hidden-requirement | blocking | Expectations | ticket.md |")
        lines.extend(["## Readiness", "-" if verdict == "READY" else "C1 prevents verifying."])
        _write_report(output, lines)
    elif role == "Developer":
        worktree = Path(request["directory"])
        red_line = "- red: waived — scripted fixture"
        changed = ["fire-fixture.txt"]
        (worktree / changed[0]).write_text(f"{truth['key']} {run_id} round {round_id}\n")
        declared = re.findall(r"^- (?:creates|changes): (\S+)$", request.get("prompt", ""), re.M)
        changed += _sync_axioms(worktree, declared, behavior)
        _run_git(worktree, "add", "-A", "--", *changed)
        _run_git(worktree, "commit", "-m", f"test: implement {truth['key']} round {round_id}")
        commit = _run_git(worktree, "rev-parse", "HEAD")
        changes, check_line = ["- fire-fixture.txt"], "- python3 -m unittest → 0; 1 test"
        # only a platform with a `deriveddata` resource (iOS) gets the Xcode build directory, in the profile's workspace
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from tests.harness import platforms, projects
        from env_fake import add_deriveddata
        root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
        # the Developer does not see `run_dir`: the profile comes from the scenario's project, of which `project.md` is a copy
        platform = platforms.get_platform(platforms.from_scenario(root),
                                       projects.load(projects.from_scenario(root)))
        if workspace := platform.fields(worktree).get("deriveddata"):
            add_deriveddata(root, workspace.removeprefix("WorkspacePath="), name=worktree.name)
        _write_report(output, [f"# Build round {round_id}", f"- run: {run_id}",
                               f"- round: {round_id}", f"- contract: {revision}", f"- commit: {commit}",
                               "## Plan", "Scripted implementation.", "## Changes",
                               *changes, "## Red",
                               red_line, "## Checks", check_line,
                               "## Limitations", "None."])
    elif role == "QA":
        contract = Path(request["contract_path"]).read_text()
        expectations = [line.split(":", 1)[0][2:] for line in contract.splitlines()
                        if line.startswith("- E")]
        verdict = "FAIL" if behavior.startswith("fail:") else \
            "BLOCKED" if behavior in ("baseline_fail", "env_blocked") else "PASS"
        if behavior == "zero_tests":
            verdict = "PASS"
        report = [f"# QA round {round_id}", f"- run: {run_id}", f"- round: {round_id}",
                  f"- contract: {revision}", f"- commit: {request['commit']}", f"- verdict: {verdict}", "",
                  "| Exp | Result | Evidence |", "|---|---|---|"]
        evidence_dir = output.parent / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        tests = 0 if behavior == "zero_tests" else 1
        command = f"- python3 -m unittest → 0; {tests} tests run"
        for expectation in expectations:
            name = f"r{round_id}-{expectation.lower()}.txt"
            (evidence_dir / name).write_text(f"{expectation} validated at {request['commit']}\n")
            row_verdict = "FAIL" if verdict == "FAIL" and expectation == expectations[0] else \
                "BLOCKED" if verdict == "BLOCKED" else "PASS"
            report.append(f"| {expectation} | {row_verdict} | evidence/{name} |")
        # the canonical gate belongs to the review: QA records only what it ran itself
        report.extend(["", "## Commands", command,
                       "## Symptom", f"- {behavior[5:]}" if behavior.startswith("fail:") else "-"])
        if verdict == "BLOCKED":
            report[-1] = "- scripted environment failure"
        _write_report(output, report)
    else:
        raise ValueError(f"unsupported role: {role}")
    if behavior == "decorated":
        text = re.sub(r"(?m)^- (run|round|contract|commit|verdict): (.+)$",
                      r"- **\1:** `\2`", output.read_text())
        text = re.sub(r"(?m)^\| (E\d+) \| (PASS|FAIL|BLOCKED) \| ([^|]+?) \|$",
                      r"| **\1** | `\2` | `\3` |", text)
        output.write_text(text)
    return f"FIRE-DONE {output}"


def main() -> int:
    try:
        request = json.load(sys.stdin)
        root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
        truth = json.loads((root / "truth.json").read_text())
        print(json.dumps({"marker": run(request, truth, behavior=request.get("behavior", "ok"))}))
        return 0
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(json.dumps({"error": f"{type(error).__name__}: {error}"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
