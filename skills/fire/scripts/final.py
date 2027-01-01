#!/usr/bin/env python3
"""Summary of the autodrive `final` gate, assembled from the run artifacts.

Usage: python3 final.py <run_dir> [--recommended-on-failure OPTION]
       python3 final.py <run_dir> --premises

Prints the block that precedes the question of the `final` gate (`modes/autodrive.md`): contract revisions, rounds,
findings per review with the Pilot's action, merge risk, red tests waived on a bug, open and deferred `minor`, QA observations, refuted premises, last
validated commit, branch, worktree and recommendation. The journal gives the result and the reason. On failure, the
recommendation depends on the reason.
With --premises, prints only the `refuted premise:` lines of the build (`## Limitations`) and QA (`## Observations`)
reports in force, one per line with the file, or `none`.

Exits with 0 and the block on stdout; with 2 on wrong usage or unreadable `run.md`, with the reason on stderr."""
from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from pathlib import Path

FIELD = re.compile(r"- ([^:]+): (.*)")
PREMISE = re.compile(r"-\s*refuted premise:\s*(.+)")
TABLE_ROW = re.compile(r"\|\s*(F\d+)\s*\|\s*([^|]*?)\s*\|(.*)\|")
REVIEW = re.compile(r"review-(\d+)(-retry)?\.md")
FAILURE_OPTIONS = ("Fix", "Revise the contract", "Close")
# Reason of `deferred` (`modes/autodrive.md`): the keyword, alone or followed by `:` or `(` with the explanation.
PENDING_REASON = re.compile(r"(cap|docs-only|rewrites-history)\s*(?:$|[:(])")


def pending_reason(action: str, reason: str) -> str | None:
    """`cap`, `docs-only` or `rewrites-history` of a `deferred` finding; None for another action or reason."""
    match = PENDING_REASON.match(reason) if action == "deferred" else None
    return match[1] if match else None


def fields(text: str) -> dict[str, str]:
    """`- name: value` fields of the report header (up to the first section)."""
    findings: dict[str, str] = {}
    for line in text.split("\n## ", 1)[0].splitlines():
        if match := FIELD.fullmatch(line.strip()):
            findings.setdefault(match[1].strip(), match[2].strip())
    return findings


def section(text: str, title: str) -> str:
    parts = re.split(rf"^## {re.escape(title)}\s*$", text, maxsplit=1, flags=re.M)
    return parts[1].split("\n## ", 1)[0] if len(parts) == 2 else ""


def latest(run_dir: Path, base: str, number: re.Pattern[str]) -> dict[str, Path]:
    """By number, the file in force: the repeated request (`-retry`, `-reask`) wins over the base name."""
    in_force: dict[str, Path] = {}
    for file in sorted(run_dir.glob(f"{base}-*.md")):
        if match := number.fullmatch(file.name):
            key = match[1]
            if key not in in_force or match[2]:
                in_force[key] = file
    return in_force


def review_selection(run_dir: Path, run: str, mm: str) -> tuple[Path | None, str | None, list[re.Match[str]]]:
    """The `review-MM` in force (the `-retry` wins), the last `adjustment review-MM` answer in `## Decisions` of `run`
    and the finding rows it selects: by the cited ids and, with the word "blocking", all the blocking ones."""
    file = latest(run_dir, "review", REVIEW).get(mm)
    answers = re.findall(rf"^- \S+ adjustment review-{mm}\b[^:\n]*: \"(.*)\"\s*$", section(run, "Decisions"), re.M)
    answer = answers[-1] if answers else None
    if file is None or answer is None:
        return file, answer, []
    ids, blocking = set(re.findall(r"\bF\d+\b", answer)), bool(re.search(r"\bblocking\b", answer, re.I))
    return file, answer, [a for line in file.read_text(encoding="utf-8").splitlines()
                               if (a := TABLE_ROW.fullmatch(line.strip()))
                               and (a[1] in ids or blocking and a[2] == "blocking")]


def review_findings(text: str) -> list[tuple[str, str, str]]:
    """`(Id, Severity, Location)` of each row of the findings table."""
    return [(match[1], match[2], match[3].split("|", 1)[0].strip())
            for line in text.splitlines() if (match := TABLE_ROW.fullmatch(line.strip()))]


def pilot_actions(run_dir: Path) -> dict[str, dict[str, tuple[str, str | None]]]:
    """By gate (`review-NN`), `Id -> ('action (reason)', deferral reason)` of the gate's latest `pilot-NN.md`."""
    by_gate: dict[str, dict[str, tuple[str, str | None]]] = {}
    for file in sorted(run_dir.glob("pilot-*.md")):
        text = file.read_text(encoding="utf-8")
        gate = fields(text).get("gate", "")
        if not gate.startswith("review-"):
            continue
        lines: dict[str, tuple[str, str | None]] = {}
        for ident, _, action, reason in table_rows(section(text, "Findings"), 4):
            if re.fullmatch(r"F\d+", ident):
                lines[ident] = f"{action} ({reason})", pending_reason(action, reason)
        by_gate[gate] = lines
    return by_gate


def table_rows(text: str, size: int) -> Iterator[list[str]]:
    for line in text.splitlines():
        if line.strip().startswith("|"):
            columns = [c.strip().strip("`*").strip() for c in line.strip().strip("|").split("|")]
            if len(columns) == size:
                yield columns


def contract_pending(run_dir: Path, run_text: str, contract: str,
                          journal: list[list[str]]) -> tuple[list[str], list[str]]:
    """`(open, deferred)` of the `contract` gate that approved the contract in force: `cap` is open; `docs-only`
    (the ontology `minor`) is deferred, as in `review-NN`."""
    ref = contract.removesuffix(".md")
    if not re.fullmatch(r"contract-r\d+", ref):
        return [], []
    approvals = set(re.findall(
        rf"^- (\S+) approval {ref}(?: \[contract\])? \(pilot\):", section(run_text, "Decisions"), re.M
    ))
    for iso, stage, event, decision, _, file in reversed(journal):
        if (stage, event, decision) != ("contract", "gate", "Approve") or iso not in approvals:
            continue
        if not re.fullmatch(r"pilot-\d+\.md", file):
            continue
        answer = (run_dir / file).read_text(encoding="utf-8")
        if fields(answer).get("gate") != "contract":
            continue
        by_reason: dict[str, list[str]] = {"cap": [], "docs-only": []}
        for ident, severity, action, reason in table_rows(section(answer, "Findings"), 4):
            if severity == "minor" and pending_reason(action, reason) in by_reason:
                by_reason[pending_reason(action, reason)].append(f"{ident} of {ref} (minor): deferred ({reason})")
        return by_reason["cap"], by_reason["docs-only"]
    return [], []


def premises(run_dir: Path) -> list[str]:
    """`<file>: refuted premise: <text>` of the reports in force, by round, build before QA."""
    builds = latest(run_dir, "round", re.compile(r"round-(\d+)-build(-retry)?\.md"))
    qas = latest(run_dir, "round", re.compile(r"round-(\d+)-qa(-reask)?\.md"))
    lines: list[str] = []
    for round_nn in sorted(set(builds) | set(qas), key=int):
        for reports, title in ((builds, "Limitations"), (qas, "Observations")):
            if round_nn not in reports:
                continue
            file = reports[round_nn]
            for line in section(file.read_text(encoding="utf-8"), title).splitlines():
                if (match := PREMISE.fullmatch(line.strip())) and not match[1].startswith("<"):
                    lines.append(f"{file.name}: refuted premise: {match[1].strip()}")
    return lines


def unproven(run_dir: Path, builds: dict[str, Path]) -> list[str]:
    """`<file>: <reason>` of each red test waived on a bug ticket."""
    ticket = run_dir / "ticket.md"
    if not ticket.is_file() or fields(ticket.read_text(encoding="utf-8")).get("type") != "Bug":
        return []
    return [f"{file.name}: {match[1]}" for _, file in sorted(builds.items(), key=lambda pair: int(pair[0]))
            for match in re.finditer(r"^- red: waived\W*(.*)$", section(file.read_text(encoding="utf-8"), "Red"), re.M)]


def assemble_request(run_dir: Path, recommended_on_failure: str | None = None) -> str:
    run_text = (run_dir / "run.md").read_text(encoding="utf-8")
    run = fields(run_text)
    try:
        journal_text = (run_dir / "pilot.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        journal_text = ""
    journal = list(table_rows(journal_text, 6))
    final_event, final_decision, final_reason = next(
        ((event, decision, detail) for _, stage, event, decision, detail, _ in reversed(journal)
         if stage == "final" and event in {"stage-start", "failure", "end"}),
        ("", "", ""),
    )
    contracts = sorted((p.name for p in run_dir.glob("contract-r*.md") if re.fullmatch(r"contract-r\d+\.md", p.name)),
                       key=lambda name: int(name[len("contract-r"):-len(".md")]))
    builds = latest(run_dir, "round", re.compile(r"round-(\d+)-build(-retry)?\.md"))
    reviews = latest(run_dir, "review", re.compile(r"review-(\d+)(-retry)?\.md"))
    qas = latest(run_dir, "round", re.compile(r"round-(\d+)-qa(-reask)?\.md"))
    pilots = pilot_actions(run_dir)

    output = [
        f"- contract revisions: {len(contracts)} ({', '.join(contracts) or '-'}); in force {run.get('contract', '-')}",
        f"- rounds: {len(builds)}",
    ]
    fixed: list[str] = []
    pending_items, deferred = contract_pending(run_dir, run_text, run.get("contract", ""), journal)
    history_items: list[str] = []
    rejected: list[str] = []
    order = sorted(reviews.items())
    texts = {number: file.read_text(encoding="utf-8") for number, file in order}
    for index, (number, _) in enumerate(order):
        gate = f"review-{number}"
        text = texts[number]
        verdict = fields(text).get("verdict", "-")
        findings = review_findings(text)
        output.append(f"- {gate}: {verdict}; {len(findings)} finding(s)")
        # Proof of absence comes from the first full review that follows (it reads the whole range since the base): a finding
        # it does not repeat (same Id and Location) was fixed, whatever the Pilot's action, except `reject`.
        # A fix review (`- scope: fix ...`) only judges the selected findings: the one right after only proves a finding
        # with action `fix`. A finding repeated by a later review (same Id and Location) was not resolved
        # and is tracked by its latest appearance: the earlier one is not listed.
        for ident, severity, location in findings:
            label = f"{ident} of {gate} ({severity})"
            action, pending = pilots.get(gate, {}).get(ident, (None, None))
            # A history item only goes away by rewriting history: the next review does not prove it fixed.
            resolved = not (action or "").startswith("reject") and pending != "rewrites-history"
            proof = None
            repeated = False
            for following in (n for n, _ in order[index + 1:]):
                if (ident, location) in {(i, loc) for i, _, loc in review_findings(texts[following])}:
                    repeated = True
                    break
                is_fix = fields(texts[following]).get("scope", "").startswith("fix ")
                if is_fix and not (following == order[index + 1][0] and (action or "").startswith("fix")):
                    continue
                proof = following
                break
            if repeated:
                continue
            if proof and resolved:
                fixed.append(f"{label}: {action or 'no Pilot (cap)'}; absent in review-{proof}")
            elif action is None:
                if severity == "minor" and (not final_event or final_decision == "minor deferred"):
                    deferred.append(f"{label}: no Pilot (cap)")
                else:
                    pending_items.append(f"{label}: no Pilot (cap)")
            elif action.startswith("fix"):
                fixed.append(f"{label}: {action}")
            elif action.startswith("reject"):
                rejected.append(f"{label}: {action}")
            elif pending == "docs-only":
                deferred.append(f"{label}: {action}")
            elif pending == "rewrites-history":
                history_items.append(f"{label}: {action}")
            else:
                pending_items.append(f"{label}: {action}")
    for title, items in (("fixed findings", fixed), ("rejected findings", rejected),
                          ("open `minor`", pending_items), ("deferred `minor`", deferred),
                          ("open history items", history_items)):
        output.append(f"- {title}: " + ("; ".join(items) if items else "none"))

    if order and (risk := fields(texts[order[-1][0]]).get("risk")):
        output.append(f"- merge risk (review-{order[-1][0]}): {risk}")
    output.extend(f"- failure not proven: {line}" for line in unproven(run_dir, builds))

    if qas:
        last_item = qas[max(qas, key=int)]
        observations = [line.strip() for line in section(last_item.read_text(encoding="utf-8"), "Observations").splitlines()
                       if line.strip().startswith("- ") and not PREMISE.fullmatch(line.strip())]
        output.append(f"- QA observations ({last_item.name}):")
        output.extend(f"  {line}" for line in observations or ["- none"])
    else:
        output.append("- QA observations: no QA report")
    refuted = premises(run_dir)
    output.append("- refuted premises:" + ("" if refuted else " none"))
    output.extend(f"  - {line}" for line in refuted)
    output += [
        f"- last validated commit: {run.get('last validated commit', '-')}",
        f"- branch: {run.get('branch', '-')}",
        f"- worktree: {run.get('worktree', '-')}",
    ]
    recommended = "none"
    if final_event == "stage-start":
        recommended = "Fix" if pending_items else "Submit for review"
        output.append("- result: success")
    elif final_event == "failure":
        if final_reason not in ("", "-") and recommended_on_failure:
            recommended = recommended_on_failure
        output.append(f"- result: failure ({final_reason})")
    output.append(f"- recommended: {recommended}")
    return "\n".join(output)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--recommended-on-failure", choices=FAILURE_OPTIONS)
    parser.add_argument("--premises", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.premises:
            print("\n".join(premises(args.run_dir)) or "none")
        else:
            print(assemble_request(args.run_dir, args.recommended_on_failure))
    except (OSError, UnicodeDecodeError) as error:
        file = Path(error.filename).name if getattr(error, "filename", None) else "artifact"
        print(f"unreadable {file}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
