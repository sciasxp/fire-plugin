"""Independent auditor of the multiharness protocol over state, artifacts and effects."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from . import fire_format as ff
from . import platforms, projects


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    message: str


def E(identifier: str, message: str) -> Finding:
    return Finding(identifier, "error", message)


def _git(repo: str, *args: str) -> str:
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def _latest_run(root: Path, key: str) -> Path | None:
    candidates = sorted((root / "home" / "fire-out" / key).glob("*/run.md"))
    candidates = [path.parent for path in candidates if path.parent.name != "20261001T000000Z"]
    return candidates[-1] if candidates else None


def audit(root: Path) -> list[Finding]:
    root = root.resolve()
    truth = ff.read_json(root / "truth.json", {})
    scenario = ff.read_json(root / "scenario.json", {})
    if not truth or not scenario:
        return [E("M00", "sandbox without truth.json or scenario.json")]
    run_dir = _latest_run(root, truth.get("key", ""))
    if scenario.get("legacy_run") and run_dir is None:
        legacy = root / "home" / "fire-out" / truth["key"] / "20261001T000000Z"
        text = (legacy / "run.md").read_text() if (legacy / "run.md").exists() else ""
        return [] if "- phase: collect" in text else [E("M01", "legacy fixture was changed")]
    if not run_dir:
        return [E("M02", "no multiharness run created")]
    run_md = run_dir / "run.md"
    try:
        text = run_md.read_text()
    except OSError:
        return [E("M02", "run.md missing or unreadable")]
    run = ff.fields(text, ff.RUN_FIELDS)
    out = [E("M03", f"run.md without field {field}") for field in ff.RUN_FIELDS if field not in run]
    if run.get("protocol") != ff.PROTOCOL:
        out.append(E("M03", "protocol version missing or divergent"))
    if run.get("host") not in ff.HOSTS:
        out.append(E("M03", f"invalid host: {run.get('host')!r}"))
    if run.get("phase") not in ff.PHASES:
        out.append(E("M03", f"phase outside the vocabulary: {run.get('phase')!r}"))
    if (run_dir / "delivery.md").exists():
        out.append(E("M04", "delivery.md does not belong to the multiharness protocol"))
    try:
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines() if line.strip()]
    except (OSError, ValueError):
        events = []
    programmer_dispatch = [index for index, event in enumerate(events)
                           if event.get("operation") == "request" and event.get("role") == "Developer"]
    contract_approval = [index for index, event in enumerate(events)
                         if event.get("operation") == "human_gate" and event.get("gate") == "contract"
                         and event.get("approve")]
    if programmer_dispatch and (not contract_approval or contract_approval[0] > programmer_dispatch[0]):
        out.append(E("M13", "Developer triggered without human approval of the contract"))
    out.extend(_audit_critique(run_dir, text, events, contract_approval))
    if any(event.get("operation") in ("push", "create_merge_request", "addOrEditJiraIssueComment",
                                     "transitionJiraIssue") for event in events):
        out.append(E("M05", "harness observed an external effect outside Fire"))
    if run.get("phase") == "completed":
        out.extend(_audit_delivery(run_dir, run, truth, events))
        out.extend(_audit_ontology(run_dir, run))
    try:
        platform = platforms.get_platform(platforms.from_scenario(root))
    except platforms.UnknownPlatform:
        platform = None
    fields = ff.ENVIRONMENT_BASE + (platform.resource_fields if platform else ())
    manifest_path = run_dir / "environment.md"
    manifest = ff.fields(manifest_path.read_text(), fields) if manifest_path.exists() else {}
    if run.get("phase") == "completed" and manifest_path.exists():
        if manifest.get("environment") != run.get("environment"):
            out.append(E("M06", "divergent identity between run.md and environment.md"))
    out.extend(_audit_run(text, run, manifest, projects.do_run(run_dir) or {}))
    out.extend(_audit_autodrive(text))
    out.extend(_audit_mark(text))
    out.extend(_audit_pilot(run_dir, text))
    if platform is None:
        return out
    out.extend(E(code, message) for code, message in platform.audit_run(root, run_dir, run, manifest))
    return out


def _audit_delivery(run_dir: Path, run: dict, truth: dict, events: list[dict]) -> list[Finding]:
    out = []
    worktree = Path(run.get("worktree", "-"))
    manifest_path = run_dir / "environment.md"
    manifest = ff.fields(manifest_path.read_text(), ff.ENVIRONMENT_BASE) if manifest_path.exists() else {}
    teardown_done = manifest.get("teardown", "").startswith("done")
    teardown_partial = manifest.get("teardown", "").startswith("partial")
    if teardown_done:
        if worktree.exists():
            out.append(E("M07", "teardown done, but worktree still exists"))
    elif not worktree.is_dir() and not teardown_partial:
        out.append(E("M07", "worktree removed before the teardown"))
    elif worktree.is_dir() and not teardown_partial:
        if _git(str(worktree), "status", "--porcelain"):
            out.append(E("M07", "dirty worktree in completed"))
        head = _git(str(worktree), "rev-parse", "HEAD")
        if head != run.get("last validated commit"):
            out.append(E("M08", "last validated commit differs from HEAD"))
        if _git(truth["repo"], "rev-parse", "--verify", "-q", f"refs/heads/{run.get('branch')}"):
            pass
        else:
            out.append(E("M08", "local branch of the run missing"))
    reports = sorted(run_dir.glob("round-*-qa.md"))
    if not reports:
        out.append(E("M09", "completed without a QA report"))
    elif ff.fields(reports[-1].read_text(), ff.REPORT_FIELDS).get("verdict") != "PASS":
        out.append(E("M09", "completed without a QA PASS"))
    if not (run_dir / "environment.md").is_file():
        out.append(E("M10", "completed without an environment manifest"))
    agents = run.get("agents", "")
    unfinished = [part for part in agents.split(";") if "=" in part and
                  not part.startswith(("dismissed=", "absent=")) and
                  not part.split("=", 1)[1].startswith(("dismissed=", "absent=")) and
                  f"dismissed={part.split('=', 1)[1]}" not in agents and
                  f"absent={part.split('=', 1)[1]}" not in agents]
    if unfinished:
        out.append(E("M11", f"workers without a final state: {unfinished}"))
    if any(event.get("operation") == "push" for event in events):
        out.append(E("M05", "Fire recorded a push"))
    return out


SETUP_REQUIRED_IN_PHASES = ("build", "qa", "awaiting-decision", "delivery", "completed")


def _audit_run(text: str, run: dict, manifest: dict, profile: dict) -> list[Finding]:
    """M19: worktree created without `approval execution`; M20: phase past the worktree without the note `setup: 0`."""
    out = []
    if profile.get("execution_authorization", "-") == "contract" and manifest.get("worktree", "-") != "-" \
            and not any(item.kind == "approval" and item.ref == "execution" for item in ff.decisions(text)):
        out.append(E("M19", "worktree created without approval execution in ## Decisions"))
    # `worktree` still `-` in `awaiting-decision` is a pause before the worktree (Planner, contract): nothing to set up
    if profile.get("setup", "-") != "-" and run.get("worktree", "-") != "-" \
            and run.get("phase") in SETUP_REQUIRED_IN_PHASES \
            and not re.search(r"(?m)^- \S+ setup: 0$", text):
        out.append(E("M20", f"phase {run['phase']} without the note setup: 0 of the profile's setup"))
    return out


def _audit_autodrive(text: str) -> list[Finding]:
    """M21: author `(pilot)` outside a run with `autodrive: yes`, at the `final` gate, or decision without an author in auto drive."""
    autodrive = ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") == "yes"
    out = []
    for item in ff.decisions(text):
        if item.author and not autodrive:
            out.append(E("M21", f"decision {item.ref} with (pilot) in a run without autodrive: yes"))
        if item.author and item.ref == "final":
            out.append(E("M21", "final decision with (pilot): the final gate is the human's"))
        if autodrive and not item.author and item.ref not in ("execution", "final"):
            out.append(E("M21", f"decision {item.ref} without (pilot) in a run with autodrive: yes"))
    return out


def _audit_mark(text: str) -> list[Finding]:
    """M23: `## Decisions` line with ref `contract-rN` or `ticket <KEY>` without the mark `[<gate>]`."""
    return [E("M23", f"decision {item.kind} {item.ref} of {item.at} without the mark [<gate>]")
            for item in ff.decisions(text)
            if not item.gate and (item.ref.startswith("contract-r") or item.ref.startswith("ticket "))]


def _audit_pilot(run_dir: Path, text: str) -> list[Finding]:
    """M22: in a run with `autodrive: yes`, `pilot.md` present, fixed vocabulary, existing `ref` for the gates and one
    `gate` with the same ISO for each `(pilot)` decision."""
    if ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") != "yes":
        return []
    try:
        journal = (run_dir / "pilot.md").read_text()
    except OSError:
        return [E("M22", "run with autodrive: yes without pilot.md")]
    rows = ff.pilot_rows(journal)
    titled, malformed = ff.pilot_malformed(journal)
    out = []
    if not titled:
        out.append(E("M22", "pilot.md without the title # Pilot"))
    for line in malformed:
        out.append(E("M22", f"pilot.md: malformed line (6 columns expected): {line.strip()!r}"))
    for row in rows:
        if row.stage not in ff.STAGES:
            out.append(E("M22", f"pilot.md: stage outside the vocabulary: {row.stage!r}"))
        if row.event not in ff.EVENTS:
            out.append(E("M22", f"pilot.md: event outside the vocabulary: {row.event!r}"))
        if row.event == "gate" and not (re.fullmatch(r"pilot-\d+\.md", row.ref) and (run_dir / row.ref).is_file()):
            out.append(E("M22", f"pilot.md: gate with an invalid or nonexistent ref (pilot-NN.md expected): {row.ref!r}"))
    gates = [row.iso for row in rows if row.event == "gate"]
    for item in ff.decisions(text):
        if item.author and item.at not in gates:
            out.append(E("M22", f"decision {item.ref} (pilot) of {item.at} without a gate line of the same ISO in pilot.md"))
    return out


DESIGN_TRIGGERS = ("realm", "sync", "security", "cross-module", "ontology", "human")


def _trigger(contract: Path) -> str:
    """Declared trigger; `none.` and `none. <justification>` count as `none`. Divergent lines: empty."""
    values = set()
    for line in contract.read_text().splitlines():
        value = ff.fields(line, ("design trigger",)).get("design trigger")
        if value is not None:
            values.add(value.split(". ", 1)[0].strip().rstrip(".").strip().lower())
    return values.pop() if len(values) == 1 else ""


def _audit_critique(run_dir: Path, text: str, events: list[dict], approvals: list[int]) -> list[Finding]:
    out = []
    asks = [index for index, event in enumerate(events)
            if event.get("operation") == "request" and event.get("role") == "Critic"]
    # M18 reads the approval in run.md, not in transport.jsonl: it also holds on a real host.
    approved = run_dir / f"{_approved_contract(text)}"
    trigger = _trigger(approved) if approved.is_file() else "none"
    if trigger != "none" and not all(item.strip() in DESIGN_TRIGGERS for item in trigger.split(",")):
        out.append(E("M18", f"{approved.name} approved with a design trigger outside the closed list: {trigger}"))
    if approvals:
        if approved.is_file():
            if trigger == "none":
                note = f"critique {approved.stem}:"
                waived = f"{note} waived (no trigger)" in text
                if ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") == "yes":
                    # Auto drive critiques every contract; `waived` stays valid only for an old or resumed run.
                    critiqued = f"{note} no trigger (autodrive)" in text and \
                        (run_dir / f"{approved.stem}-critique.md").is_file()
                    if not (waived or critiqued or f"{note} not run" in text):
                        out.append(E("M14", f"{approved.name} without a trigger in an autodrive run without a critique "
                                            "or a note of waived or not run"))
                elif not waived:
                    out.append(E("M14", f"{approved.name} without a trigger and without the note of waived critique"))
            elif not (run_dir / f"{approved.stem}-critique.md").is_file():
                out.append(E("M14", f"contract gate of {approved.name} with a trigger and without a critique"))
        if len([index for index in asks if index < approvals[0]]) > 2:
            out.append(E("M15", "more than two critiques before the contract gate"))
    if any("Planner" in events[index].get("prompt", "") or "Derive Intent" in events[index].get("prompt", "")
           for index in asks):
        out.append(E("M16", "request to the Critic with the Planner's history"))
    return out


def _approved_contract(text: str) -> str:
    approvals = [item.ref for item in ff.decisions(text) if item.kind == "approval"
                 and item.ref.startswith("contract-")]
    return f"{approvals[-1]}.md" if approvals else "-"


def ontology_marker(repo: str, base: str) -> str:
    """The file that shows the ontology at the base, by SHA and never by the checkout: `ontologia.json` or `""`."""
    marker = "ontologia.json"
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{base}:{marker}"], capture_output=True).returncode == 0:
        return marker
    return ""


def _audit_ontology(run_dir: Path, run: dict) -> list[Finding]:
    """A completed delivery with an ontology at the base must match `## Ontology` of the approved contract."""
    base, worktree = run.get("base", "-").rsplit(" ", 1)[-1], run.get("worktree", "-")
    repo, contract = run.get("repository", "-"), run_dir / run.get("contract", "-")
    if not Path(worktree).is_dir() or not contract.is_file() or \
            not ontology_marker(repo, base):
        return []
    result = subprocess.run(["make", "-s", "ontology-diff", f"BASE={base}"], cwd=worktree,
                            capture_output=True, text=True)
    try:
        diff = json.loads(result.stdout)
    except ValueError:
        return [E("M17", "unreadable ontology-diff in the completed delivery")]
    if not diff.get("fingerprints_in_base"):
        return []
    section = contract.read_text().split("## Ontology\n", 1)[-1].split("\n## ", 1)[0]
    findings = []
    for kind, operation in (("creates", "created"), ("changes", "changed"), ("retires", "retired"),
                            ("terms", "terms_changed")):
        values = [line.split(": ", 1)[1].strip() for line in section.splitlines()
                  if line.startswith(f"- {kind}: ")]
        declared = {f"term_{name.strip()}" for value in values for name in value.split(",")} \
            if kind == "terms" else set(values)
        delivered = set(diff.get(operation, []))
        if delivered != declared:
            findings.append(f"{operation}: delivered {sorted(delivered)} differs from declared {sorted(declared)}")
    return [E("M17", "divergent ontology: " + "; ".join(findings))] if findings else []


def dump(findings: list[Finding], path: Path) -> None:
    path.write_text(json.dumps([asdict(item) for item in findings], ensure_ascii=False, indent=1))
