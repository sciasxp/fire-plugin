#!/usr/bin/env python3
"""Assembles a role's request from the template in `skills/fire/requests/` and the run files.

The template has `{{name}}` fields and `{{#name}}...{{/name}}` blocks, kept only when the condition holds. To the filled
text, `assemble` appends `requests/common.md` and the host's literals (`requests/hosts/<host>.md` or, for an adapter
outside the skill, its `## Request literals`) and writes the request to `<run_dir>/requests/`. The caller is `request.py assemble`, which checks the written file before sending.

For the Critic, the Reviewer and the Pilot, the excerpts the skill also uses (the `contract-rN-critique.md` template, the
`review-NN.md` one, the autodrive policy and caps, the `pilot-NN.md` template) are read from the skill on each request:
a missing or repeated excerpt exits with 2."""
from __future__ import annotations

import json
import re
import os
import shlex
import subprocess
from pathlib import Path

import appearance
import final
import project
import request
import rounds

TEMPLATES = Path(__file__).resolve().parent.parent / "requests"
BLOCK = re.compile(r"\{\{#([a-z_]+)\}\}(.*?)\{\{/\1\}\}", re.S)
FIELD = re.compile(r"\{\{([a-z_]+)\}\}")
TARGET_TEST_NOTE = re.compile(r"^- \S+ effective test: (.+?)\s*$", re.M)
DEFAULT_INDEX = "_docs/ddd/state/ontology-index.jsonl"
DEFAULT_DOMAIN = "DemoAppTests/DomainInvariants"
ONTOLOGY_CHANGES = re.compile(r"^- (creates|changes|retires):", re.M)
ONTOLOGY_EVIDENCE = re.compile(r"^- (creates|changes):", re.M)
VARIANTS = {"Planner": "retry", "Developer": "retry", "QA": "reask",  # follow-up to the same worker; `gate` is a new request
             "Critic": "retry", "Reviewer": "retry", "Pilot": "retry"}
CRITERIA = ("report written to the output before answering; then answer FIRE-DONE {output} or, if not possible, "
            "FIRE-BLOCKED {output} with reason, evidence and required action")

TICKET_TITLE = re.compile(r"^# (\S+) (.+?)\s*$", re.M)
CONTRACT_N = re.compile(r"contract-r(\d+)\.md")
BASE = re.compile(r"(\S+) @ ([0-9a-f]{7,40})")
CRITERIA_REASK = ("report with - run, - round, - contract, - commit, - verdict: PASS|FAIL|BLOCKED and one "
                  "line | En | result | evidence/r{nn}-<file> | per expectation, and ## Counterproof as in the "
                  "first request; then answer "
                  "FIRE-DONE {output} or FIRE-BLOCKED {output}")


SKILL = TEMPLATES.parent / "SKILL.md"
CONTRACT_STAGE = TEMPLATES.parent / "stages" / "contract.md"
AUTODRIVE = TEMPLATES.parent / "modes" / "autodrive.md"
REVISION = TEMPLATES.parent / "modes" / "review.md"
REVIEW = final.REVIEW
PILOT_GATE = re.compile(r"contract|limit|decision|review-(\d{2})")
GAP = re.compile(r"- ((?:open|resolved) gap): (.*)")
JOURNAL = re.compile(r"^\|\s*(\d{4}-\d\d-\d\dT[\d:]+Z)\s*\|[^|]*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|[^|]*\|\s*([^|]*?)\s*\|",
                    re.M)
REVIEW_CATALOG = ["Fix a selection (`answer:` with the ids, e.g. `fix F1 F2`)", "Approve without fixes"]
FAILURE = "Fail (label reserved for the Pilot; the reason goes in `answer:`)"
CAPS = {"contract": ("At most 3 contract revisions",),  # items of `## Caps` that affect each gate
         "review": ("At most 3 code reviews", "At most one fix round with only `minor`"),
         "limit": ("Rounds:",), "decision": ("The skill's rule of two failed attempts",)}


class Missing(Exception):
    """Run data that blocks the request and that the Orchestrator fixes (exit 1 of `request.py assemble`)."""


def fill(template: str, fields: dict[str, str], enabled: set[str]) -> str:
    text = template
    while BLOCK.search(text):  # block inside block
        text = BLOCK.sub(lambda block: block[2] if block[1] in enabled else "", text)

    def value(field: re.Match[str]) -> str:
        if field[1] not in fields:
            raise request.Usage(f"field without a value: {{{{{field[1]}}}}}")
        return fields[field[1]]

    return re.sub(r"\n{3,}", "\n\n", FIELD.sub(value, text))


def excerpt(file: Path, default: str) -> str:
    """The only excerpt of `file` that matches `default` (group 1, if any); missing or repeated is `Usage`."""
    findings = re.findall(default, file.read_text(encoding="utf-8"), re.M | re.S)
    if len(findings) != 1:
        raise request.Usage(f"{file.name}: {len(findings)} excerpts for {default!r}, expected 1")
    return findings[0]


def effective_command(ex: rounds.Run, field: str) -> str:
    """`test` or `gate` as the run executes it: the one in the last `effective <field>:` note, unchanged; otherwise the
    profile's, with `{WORKTREE}` replaced by the worktree and the platform placeholder by the UDID in `environment.md`
    when it follows `id=`, or by `fire-<run>` (the name `step.py gate` uses)."""
    if field == "gate":
        return rounds.gate_command(ex)
    if effective := TARGET_TEST_NOTE.findall(ex.text):
        return effective[-1]
    command, mark = ex.profile[field], ex.placeholder
    if mark != "-":
        parts = command.split(mark)
        command = parts[0]
        for part in parts[1:]:
            if command.endswith("id="):
                if not ex.destinations:
                    raise Missing(f"environment.md without a UDID for {field}")
                command += sorted(ex.destinations)[0]
            else:
                command += f"fire-{ex.id}"
            command += part
    return request.project.replace_worktree(command, ex.worktree)


def _header(run: dict[str, str], directory: str, output: Path) -> dict[str, str]:
    return {"run": run.get("run", ""), "phase": run.get("phase", ""), "round": run.get("round", ""),
            "contract": run.get("contract", ""), "directory": directory, "output": str(output),
            "criteria": CRITERIA.format(output=output)}


DEFAULT_LIMIT = 5
LIGHT_LIMIT = 2  # `light: yes` (`modes/light.md`)
LIGHT = re.compile(r"^- light: yes\s*$", re.M)
LIMIT_DECISION = re.compile(r'^- \S+ limit \S+(?: \[limit\])?(?: \(pilot\))?: "(.*)"$', re.M)


def round_limit(run_text: str) -> int:
    """Round limit in force: the default of 5 (2 with `light: yes`), or the total in the last `limit` decision of `## Decisions` (the last
    number in the answer, greater than the previous one); without a readable number, adds 5 per `limit` decision."""
    limit = LIGHT_LIMIT if LIGHT.search(run_text.partition("\n## ")[0]) else DEFAULT_LIMIT
    for answer in LIMIT_DECISION.findall(final.section(run_text, "Decisions")):
        numbers = [int(n) for n in re.findall(r"\d+", answer)]
        limit = numbers[-1] if numbers and numbers[-1] > limit else limit + 5
    return limit


def _wrapper(ex: rounds.Run, fields: dict[str, str], enabled: set[str]) -> None:
    if (wrapper := ex.profile.get("command_wrapper", "-")) != "-":
        fields["command_wrapper"] = wrapper
        enabled.add("command_wrapper")


def _common(role: str, ex: rounds.Run, run: dict[str, str], run_dir: Path,
           fields: dict[str, str], enabled: set[str]) -> None:
    """Developer and QA literals: `Work only in`, the round against the limit, the role's authorization and the
    obstacles from previous rounds."""
    _wrapper(ex, fields, enabled)
    fields["work_only"] = request.WORK_ONLY
    fields["rounds"] = (f"This is round {ex.nn} of at most {round_limit((run_dir / 'run.md').read_text(encoding='utf-8'))}"
                         "; past the limit, the human decides whether Fire continues.")
    if ex.profile.get("execution_authorization") == "contract":
        fields["authorization"] = request.AUTHORIZATION[role]
        enabled.add("authorization")
    if lines := request.obstacles(run_dir, role, run)[0]:
        fields["obstacles"] = "\n".join(f"- {line}" for line in lines)
        enabled.add("obstacles")


def _developer(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Run(run_dir, "test", "gate")
    contract = ex.contract()
    files = [line.strip() for line in final.section(contract, "Files").splitlines()
                if line.strip().startswith("- ")]
    if not files:
        raise Missing("contract without ## Files")
    stack = ex.profile.get("stack", "").splitlines()
    if len(stack) != 2:
        raise Missing(f"project.md: ## Stack needs two lines, has {len(stack)}")
    suffix = "-retry" if variant == "retry" else ""
    fields = {**_header(ex.run, ex.worktree, ex.inputs_dir / f"round-{ex.nn}-build{suffix}.md"),
              "implementation": str(ex.inputs_dir / "implementation.md"), "ticket": str(ex.inputs_dir / "ticket.md"),
              "files": "\n".join(files), "stack": "\n".join(stack),
              "test": effective_command(ex, "test"), "gate": effective_command(ex, "gate")}
    enabled: set[str] = set()
    knowledge = final.section(contract, "Knowledge").strip()
    if knowledge and knowledge != "-":
        enabled.add("knowledge")
    if ex.profile.get("ontology") == "yes" and ONTOLOGY_CHANGES.search(final.section(contract, "Ontology")):
        enabled.add("ontology")
        fields["ontology_domain"] = ontology_domain(ex.run.get("repository", ""), _base(ex.run)[2])
    _common("Developer", ex, ex.run, run_dir, fields, enabled)
    return f"developer-r{ex.nn}{suffix}", fields, enabled


def gate_code(run_text: str, nn: str) -> str | None:
    """The code in the last `gate rNN:` note of `run.md`, or `None` without a note."""
    return next(iter(reversed(re.findall(rf"^- \S+ gate r{nn}: (\d+)\s*$", run_text, re.M))), None)


def _gate_log(run_dir: Path, nn: str) -> Path:
    return run_dir / "evidence" / f"r{nn}-gate-orchestrator.txt"


def _quick_fix(run_dir: Path) -> tuple[str, dict[str, str], set[str]]:
    """`gate` variant of the Developer (`modes/review.md`, "Quick fix"): a new worker fixes what the gate
    reported. The log goes to `<inputs>`, because the Developer does not receive the `run_dir`."""
    ex = rounds.Run(run_dir, "test", "gate")
    if gate_code(ex.text, ex.nn) in (None, "0"):
        raise Missing(f"gate r{ex.nn} without a recorded failure: the quick fix starts from a red gate")
    k = next((k for k in (1, 2) if not (ex.inputs_dir / f"gate-r{ex.nn}-fix-{k}.md").exists()), None)
    if k is None:
        raise Missing(f"two quick fixes already made in r{ex.nn}: take the case to the decision gate")
    log = ex.inputs_dir / f"gate-r{ex.nn}-fix-{k}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    request.write_atomic(log, _gate_log(run_dir, ex.nn).read_bytes())
    fields = {**_header(ex.run, ex.worktree, log.with_suffix(".md")), "attempt": str(k), "gate_log": str(log),
              "gate": effective_command(ex, "gate"), "test": effective_command(ex, "test"),
              "implementation": str(ex.inputs_dir / "implementation.md"), "work_only": request.WORK_ONLY}
    enabled: set[str] = set()
    _wrapper(ex, fields, enabled)
    if ex.profile.get("execution_authorization") == "contract":
        fields["authorization"] = request.AUTHORIZATION["Developer"]
        enabled.add("authorization")
    return f"developer-r{ex.nn}-gate-{k}", fields, enabled


def _resources(run_dir: Path) -> str:
    """Resource lines of `environment.md`: those after `worktree` and before `teardown`."""
    file, lines, inside = run_dir / "environment.md", [], False
    for line in file.read_text(encoding="utf-8").splitlines() if file.is_file() else []:
        if not (match := request.RUN_FIELD.fullmatch(line.strip())):
            continue
        if match[1].strip() == "teardown":
            break
        if inside:
            lines.append(line.strip())
        inside = inside or match[1].strip() == "worktree"
    return "\n".join(lines) or "-"


def _qa(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Run(run_dir, "test")
    commit = rounds.head(ex.worktree)
    if not commit:
        raise Missing(f"unreadable HEAD in {ex.worktree}")
    if not re.search(rf"^- \S+ build r{ex.nn}: rounds\.py 0\s*$", ex.text, re.M):
        raise Missing(f"build r{ex.nn} without a note: run step.py build")
    suffix = "-reask" if variant == "reask" else ""
    output = run_dir / f"round-{ex.nn}-qa{suffix}.md"
    fields = {**_header(ex.run, ex.worktree, output), "commit": commit,
              "contract_path": str(run_dir / ex.run["contract"]), "resources": _resources(run_dir),
              "run_dir": str(run_dir), "prefix": f"evidence/r{ex.nn}-",
              "test": effective_command(ex, "test")}
    if variant == "reask":
        fields["criteria"] = CRITERIA_REASK.format(nn=ex.nn, output=output)
    enabled = {"commit"}
    if ex.profile.get("ontology") == "yes" and ONTOLOGY_EVIDENCE.search(final.section(ex.contract(), "Ontology")):
        enabled.add("ontology")
    try:
        appearance.table(ex.contract())
        enabled.add("appearance")
    except appearance.Usage:
        pass
    _common("QA", ex, ex.run, run_dir, fields, enabled)
    return f"qa-r{ex.nn}{suffix}", fields, enabled


def _profile(run_dir: Path) -> dict[str, str]:
    project_name = run_dir / "project.md"
    if not project_name.is_file():
        raise request.Usage(f"missing project.md: {project_name}")
    return request.project.load(project_name)


def _ontology_fields(repo: str, sha: str, fields: tuple[str, ...]) -> list[str] | None:
    """The text fields of `ontologia.json` at `<sha>`, or `None` for a base without the file. An `ontologia.json` that
    exists but lacks one of the fields is an error, not a reason to fall back to the default path. Reads only by SHA,
    never from the checkout."""
    tree = subprocess.run(["git", "-C", repo, "ls-tree", "--name-only", sha, "--", "ontologia.json"],
                            capture_output=True, text=True)
    if tree.returncode:  # a missing SHA or invalid repository is not a "base without ontology"
        raise Missing(f"unreadable base {sha} in {repo or '(empty repository)'}: {tree.stderr.strip()}")
    if not tree.stdout.strip():
        return None
    read_text = subprocess.run(["git", "-C", repo, "show", f"{sha}:ontologia.json"], capture_output=True)
    if read_text.returncode:
        raise Missing(f"unreadable ontologia.json at {sha}: {read_text.stderr.decode(errors='replace').strip()}")
    try:
        data = json.loads(read_text.stdout)  # bytes: invalid UTF-8 is also a ValueError
    except ValueError:
        data = None
    values = []
    for field in fields:
        value = data.get(field) if isinstance(data, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise Missing(f"ontologia.json at {sha} without the field `{field}` (text with the path), with invalid JSON or not UTF-8")
        values.append(value.strip())
    return values


def ontology_index(repo: str, sha: str) -> str:
    """The path of the ontology index at the base; for a base without `ontologia.json`, the default path (a file missing
    at the base becomes a note in the contract)."""
    read_text = _ontology_fields(repo, sha, ("indice",))
    return read_text[0] if read_text else DEFAULT_INDEX


def ontology_domain(repo: str, sha: str) -> str:
    """The rules folder at the base, `<testes>/<dominio>` of `ontologia.json`; without the file, the default folder."""
    read_text = _ontology_fields(repo, sha, ("testes", "dominio"))
    return "/".join(read_text) if read_text else DEFAULT_DOMAIN


def _ontology(profile_data: dict[str, str], run: dict[str, str], sha: str, fields: dict[str, str],
               enabled: set[str]) -> None:
    """The request only mentions ontology with `ontology: yes` in the profile."""
    if profile_data.get("ontology") != "yes":
        return
    repo = run.get("repository", "")
    fields.update(ontology_index=ontology_index(repo, sha), ontology_domain=ontology_domain(repo, sha))
    enabled.add("ontology")


def _planner(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, text = request.read_run(run_dir)
    number = CONTRACT_N.fullmatch(run.get("contract", ""))
    base = BASE.fullmatch(run.get("base", ""))
    ticket = run_dir / "ticket.md"
    title = TICKET_TITLE.search(ticket.read_text(encoding="utf-8")) if ticket.is_file() else None
    if not number or not base or not title:
        raise Missing("run.md needs contract: contract-rN.md and base: <branch> @ <SHA>, and ticket.md the line "
                    "# <TICKET> <title>")
    profile_data, n = _profile(run_dir), int(number[1])
    fields = {**_header(run, str(run_dir), run_dir / run["contract"]), "key": title[1], "n": str(n),
              "ticket": str(ticket), "repository": run.get("repository", ""), "base": base[1], "sha": base[2],
              "database_trigger": profile_data.get("database_trigger", "database")}
    enabled: set[str] = set()
    _ontology(profile_data, run, base[2], fields, enabled)
    if (paths := profile_data.get("knowledge", "-")) != "-":
        fields["knowledge"] = " ".join(shlex.quote(c) for c in paths.split(";"))
        enabled.add("knowledge")
    if (command := profile_data.get("knowledge_command", "-")) != "-":
        fields["knowledge_command"] = f'{command} {shlex.quote(f"{title[1]} {title[2]}")}'
        enabled.add("knowledge_command")
    if "ontology" in enabled and re.search(r"^- \S+ ontology: unavailable at base", text, re.M):
        enabled.add("ontology_unavailable")
    if n > 1:
        fields["previous_contract"] = str(run_dir / f"contract-r{n - 1}.md")
        enabled.add("revision")
    else:
        enabled.add("first")  # the lookup repeats the task title: only r1 does it
    suffix = "-retry" if variant == "retry" else ""
    return f"planner-r{n}{suffix}", fields, enabled


def _probe(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    ex = rounds.Run(run_dir, accepts_00=True)
    platform = ex.profile.get("platform", "")
    probe = request.project.load(request.project.platform_file(platform)).get("probe") if platform else None
    if not probe:
        raise Missing(f"platform without a probe: {platform or '-'}")
    fields = {**_header(ex.run, ex.worktree, run_dir / "probe.md"), "skill": str(Path(__file__).resolve().parent.parent),
              "worktree": ex.worktree, "inputs_dir": str(ex.inputs_dir), "run_dir": str(run_dir), "probe": probe}
    return "probe", fields, set()


def _base(run: dict[str, str]) -> re.Match[str]:
    if not (base := BASE.fullmatch(run.get("base", ""))):
        raise Missing("run.md needs base: <branch> @ <SHA>")
    return base


def _changed_tests(worktree: str, paths: str, interval: str) -> list[str]:
    """Test files that already existed at the start of the range and changed or vanished; a renamed one is deleted."""
    result = rounds.git(worktree, "diff", "--name-status", "-z", "--no-renames", "--diff-filter=MD", interval, "--", paths)
    if result.returncode != 0:
        raise Missing(f"git diff failed for the range {interval}: {result.stderr.strip()}")
    parts = result.stdout.split("\0")
    return [f"`{name}`" + (" (deleted)" if state == "D" else "") for state, name in zip(parts[::2], parts[1::2])]


def _reds(ex: rounds.Run, interval: str) -> list[str]:
    """The commits of the range that the build reports in force cite in `## Red`, oldest first."""
    cited = {match["sha"] for report in final.latest(ex.run_dir, "round", rounds.BUILD_REPORT).values()
             for line in rounds.section_list(report.read_text(encoding="utf-8"), "Red")
             if (match := rounds.RED.fullmatch(line))}
    return [c for c in rounds.git(ex.worktree, "rev-list", "--reverse", interval).stdout.split() if c in cited]


def _design(run_dir: Path, fields: dict[str, str], enabled: set[str]) -> None:
    if (run_dir / "design").is_dir():
        fields["design"] = str(run_dir / "design")
        enabled.add("design")


def _critic(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, _ = request.read_run(run_dir)
    if not (number := CONTRACT_N.fullmatch(run.get("contract", ""))):
        raise Missing("run.md needs contract: contract-rN.md")
    n, sha, suffix = number[1], _base(run)[2], "-retry" if variant else ""
    template = excerpt(CONTRACT_STAGE, r"^`contract-rN-critique\.md`:\s*\n+```markdown\n(.*?)```").strip()
    fields = {**_header(run, str(run_dir), run_dir / f"contract-r{n}-critique{suffix}.md"),
              "ticket": str(run_dir / "ticket.md"), "contract_path": str(run_dir / run["contract"]),
              "repository": run.get("repository", ""), "sha": sha,
              "template": template.replace("contract-rN", f"contract-r{n}").replace("<RUN_ID>", run.get("run", "")),
              "rules": excerpt(CONTRACT_STAGE, r"^(`verdict` is `READY`[^\n]*)$")}
    enabled: set[str] = set()
    _ontology(_profile(run_dir), run, sha, fields, enabled)
    _design(run_dir, fields, enabled)
    return f"critic-r{n}{suffix}", fields, enabled


def _reviewer(run_dir: Path, variant: str | None) -> tuple[str, dict[str, str], set[str]]:
    run, text = request.read_run(run_dir)
    requested = request.REQUESTED_REVIEW.search(run.get("next action", ""))
    commit = run.get("last validated commit", "")
    if not requested or not commit:
        raise Missing("run.md needs last validated commit and the next action await Reviewer review-NN (full) "
                    "or (fix review-MM), from stage 1 of modes/review.md")
    nn, mm, suffix = requested[1], requested[2], "-retry" if variant else ""
    round_id = run.get("round", "")
    if gate_code(text, round_id) != "0":
        raise Missing(f"gate r{round_id} without code 0: run step.py gate")
    log = _gate_log(run_dir, round_id)
    if not log.is_file() or not log.read_bytes().startswith(f"commit: {commit}\n".encode()):
        raise Missing(f"gate log of r{round_id} is not from the last validated commit: run step.py gate")
    artifact_paths = sorted(p for p in log.parent.glob(f"r{round_id}-gate-*") if p != log)
    template = excerpt(REVISION, r"^## Template\n.*?```markdown\n(.*?)```").strip()
    template = (template.replace("# Review NN", f"# Review {nn}").replace("- review: NN", f"- review: {nn}")
              .replace("<RUN_ID>", run.get("run", "")).replace("<full reviewed sha>", commit))
    fields = {**_header(run, run.get("worktree", ""), run_dir / f"review-{nn}{suffix}.md"), "commit": commit,
              "contract_path": str(run_dir / run.get("contract", "")), "ticket": str(run_dir / "ticket.md"),
              "gate_log": str(log), "artifact_paths": ", ".join(f"`{p}`" for p in artifact_paths) or "-"}
    enabled = {"commit"}
    ex = rounds.Run(run_dir)
    if rounds.declared_breaks(ex):
        if not (results := rounds.break_results(ex, commit)):
            raise Missing(f"counterproof of r{round_id} not run at the last validated commit: run step.py gate")
        fields["breaks"] = "\n".join(f"- {name}: {outcome}" for name, outcome in results)
        enabled.add("counterproof")
    if fixes := re.findall(rf"^- \S+ quick fix r{round_id}: (\S+)\s*$", text, re.M):
        fields["fixes"] = ", ".join(f"`{c}`" for c in fixes)
        causes = sorted(run_dir.glob(f"gate-r{round_id}-fix-*.md"))
        fields["causes"] = ", ".join(f"`{p}`" for p in causes) or "-"
        enabled.add("quick_fix")
    if mm:
        previous, answer, selected = final.review_selection(run_dir, text, mm)
        if not previous or answer is None:
            raise Missing(f"fix review without review-{mm}.md or without the line adjustment review-{mm} in ## Decisions")
        report, findings = previous.read_text(encoding="utf-8"), [a[0] for a in selected]
        if not findings:
            raise Missing(f"adjustment review-{mm} selects no finding of {previous.name}: {answer!r}")
        fields.update(mm=mm, interval=f"{final.fields(report).get('commit', '')}..{commit}",
                      findings="| Id | Severity | Location | Finding | Suggestion |\n|---|---|---|---|---|\n" + "\n".join(findings))
        template = template.replace("review-MM", f"review-{mm}")
        enabled.add("correction")
    else:
        fields["interval"] = f"{_base(run)[2]}..{commit}"
        template = re.sub(r"^- scope: [^\n]*\n", "", template, flags=re.M)
        enabled.add("full")
    fields["template"] = template
    profile = _profile(run_dir)
    if changed := _changed_tests(run.get("worktree", ""), profile["test_paths"], fields["interval"]):
        fields["changed_tests"] = ", ".join(changed)
        enabled.add("changed_tests")
    if loosened := rounds.changed_since_red(ex, _reds(ex, fields["interval"]), commit):
        fields["since_red"] = ", ".join(loosened)
        enabled.add("since_red")
    if profile.get("execution_authorization") == "contract":
        enabled.add("reviewer_authorization")
    _design(run_dir, fields, enabled)
    return f"reviewer-{nn}{suffix}", fields, enabled


def counters(run_dir: Path, run_text: str) -> tuple[str, str]:
    """The counters for the caps of `modes/autodrive.md` since the last `adjustment final` line of `## Decisions` (or
    since the start): contract revisions and code reviews by the `report` lines of `pilot.md` (one per number), limit
    raises by the `gate` lines with `Raise`, and `planner` gates by the `planner: re-asked (mechanical)` notes."""
    since = max(re.findall(r"^- (\S+) adjustment final\b", final.section(run_text, "Decisions"), re.M), default="")
    journal = run_dir / "pilot.md"
    lines = [c for c in JOURNAL.findall(journal.read_text(encoding="utf-8") if journal.is_file() else "") if c[0] > since]
    contracts = sorted({int(n) for iso, event, _, ref in lines if event == "report"
                        for n in re.findall(r"^contract-r(\d+)\.md$", ref)})
    reviews = sorted({c[1] for iso, event, _, ref in lines if event == "report" and (c := REVIEW.fullmatch(ref))})
    increases = sum(1 for _, event, decision, _ in lines if event == "gate" and decision.startswith("Raise"))
    planner = sum(1 for iso in re.findall(r"^- (\S+) planner: re-asked \(mechanical\)", run_text, re.M)
                     if iso > since)

    def listing(names: list[str]) -> str:
        return f"{len(names)}" + (f" ({', '.join(names)})" if names else "")
    return since or "start of the run", (f"contract revisions: {listing([f'contract-r{n}' for n in contracts])}; "
                                      f"code reviews: {listing([f'review-{n}' for n in reviews])}; "
                                      f"limit raises: {increases}; `planner` gates: {planner}")


def _pilot(run_dir: Path, variant: str | None, gate: str) -> tuple[str, dict[str, str], set[str]]:
    if not (match := PILOT_GATE.fullmatch(gate)):
        raise request.Usage(f"gate outside the Pilot: {gate!r} (contract, limit, decision or review-NN)")
    run, text = request.read_run(run_dir)
    nn, kind = request.next_pilot(run_dir), "review" if match[1] else gate
    contract = run_dir / run.get("contract", "")
    files = [run_dir / "run.md", contract]
    qas = final.latest(run_dir, "round", request.REPORTS["QA"])
    if gate == "contract":
        if contract.is_file() and (sensitive := rounds.sensitive(rounds.Run(run_dir, accepts_00=True))):
            raise Missing(f"the contract changes a sensitive path ({', '.join(sensitive)}): the contract gate belongs to the human "
                        "(modes/autodrive.md, \"Sensitive contract\")")
        files += [run_dir / "ticket.md"] + [c for c in (run_dir / f"{contract.stem}-critique{s}.md"
                                                            for s in ("-retry", "")) if c.is_file()][:1]
    elif match[1]:
        if not (review := final.latest(run_dir, "review", REVIEW).get(match[1])):
            raise Missing(f"missing {gate}.md: the {gate} gate opens after the accepted report")
        files.append(review)
    elif gate == "limit":
        files += [qas[k] for k in sorted(qas, key=int)[-2:]]
    elif report := qas.get(run.get("round", "")) or final.latest(
            run_dir, "round", request.REPORTS["Developer"]).get(run.get("round", "")):
        files.append(report)
    red_gate = gate == "decision" and gate_code(text, run.get("round", "")) not in (None, "0")
    if red_gate:
        files += [_gate_log(run_dir, run["round"]),
                     *sorted(request.inputs_folder(run, text).glob(f"gate-r{run['round']}-fix-*.md"))]
    if match[1]:
        options = list(REVIEW_CATALOG)
    else:
        options = [o.strip() for o in excerpt(SKILL, rf"^\| `{gate}` \|[^|\n]*\|([^|\n]*)\|").split(";")
                  if o.strip() != "Close"]
    if gate == "limit":
        if not (limit := re.search(r"limit of (\d+) rounds reached", run.get("next action", ""))):
            raise Missing("run.md without next action: limit of L rounds reached")
        options = [o.replace("\\<L+5\\>", str(int(limit[1]) + 5)) for o in options]
    qa_notes = re.findall(rf"^- \S+ qa r{run.get('round')}: rounds\.py\b([^\n]*)", text, re.M)
    if gate == "decision" and (red_gate or not (qa_notes and "formal PASS" in qa_notes[-1])):
        options = [o for o in options if not o.startswith("Record erratum")]  # only with a formal `PASS` (stage 5, step 4)
    caps = [item for item in final.section(AUTODRIVE.read_text(encoding="utf-8"), "Caps").splitlines()
             if item.startswith(tuple(f"- {prefix}" for prefix in CAPS[kind]))]
    if len(caps) != len(CAPS[kind]):
        raise request.Usage(f"autodrive.md: ## Caps items of the {gate} gate not found")
    since, count = counters(run_dir, text)
    template = excerpt(AUTODRIVE, r"^- (Template of `pilot-NN\.md`\.[^\n]*\n\n  ```markdown\n.*?\n  ```)$")
    fields = {**_header(run, str(run_dir), run_dir / f"pilot-{nn}.md"), "gate": gate,
              "files": "\n".join(f"- `{a}`" for a in files), "catalog": "; ".join(options + [FAILURE]),
              "premises": "\n".join(final.premises(run_dir)) or "none",
              "policy": excerpt(AUTODRIVE, r"^## Policy per gate\n\n([^\n]+)$"),
              "line": excerpt(AUTODRIVE, rf"^(\| `{'review-NN' if match[1] else gate}` \|[^\n]*)$"),
              "caps": "\n".join(caps), "since": since, "counters": count,
              "template": re.sub(r"^  ", "", template, flags=re.M)}
    enabled: set[str] = set()
    if gate == "contract" and contract.is_file():
        gaps = [f"- {number}: {c[1]}: {c[2].split(' (reading', 1)[0]}"
                   for number, line in enumerate(contract.read_text(encoding="utf-8").splitlines(), 1)
                   if (c := GAP.fullmatch(line.strip()))]
        if gaps:
            fields.update(gaps="\n".join(gaps), total_gaps=str(len(gaps)))
            enabled.add("gaps")
    return f"pilot-{nn}", fields, enabled


def _host_literals(host: str) -> str | None:
    """The host's literals: the skill's file or the `## Request literals` section of the external adapter."""
    file = TEMPLATES / "hosts" / f"{host}.md"
    if host and file.is_file():
        return file.read_text(encoding="utf-8")
    adapter = next((path for path in project.external_adapters() if path.stem == host), None)
    if adapter is None or not adapter.is_file():
        return None
    section = re.search(r"^## Request literals[ \t]*\n(.*?)(?=^## |\Z)", adapter.read_text(encoding="utf-8"), re.M | re.S)
    return section[1] if section else None


CONTEXTS = {"Planner": _planner, "Probe": _probe, "Developer": _developer, "QA": _qa,
             "Critic": _critic, "Reviewer": _reviewer, "Pilot": _pilot}


def assemble_request(run_dir: Path, role: str, variant: str | None = None, note: str | None = None,
           gate: str | None = None) -> Path:
    """Writes `<run_dir>/requests/<role>-rNN[-variant].md` and returns the path; running again rewrites it."""
    if role not in CONTEXTS:
        raise request.Usage(f"role out of the assemble scope: {role!r} (only {', '.join(CONTEXTS)})")
    fix = (role, variant) == ("Developer", "gate")
    if variant and not fix and VARIANTS.get(role) != variant:
        raise request.Usage(f"variant {variant} does not apply to {role}")
    if (gate is None) == (role == "Pilot"):
        raise request.Usage("the Pilot requires --gate contract|limit|decision|review-NN" if gate is None
                         else "--gate only applies to the Pilot")
    run, _ = request.read_run(run_dir)
    host = run.get("host", "")
    host_literals = _host_literals(host)
    if host_literals is None:
        raise request.Usage(f"host without literals: {host or '-'}")
    name, fields, enabled = (_quick_fix(run_dir) if fix else _pilot(run_dir, variant, gate) if gate
                             else CONTEXTS[role](run_dir, variant))
    if note and note.strip():
        fields["note"] = note.strip()
        enabled.add("note")
    elif variant and not fix:
        raise Missing("a note is required on follow-up: tell the worker what to fix")
    elif "revision" in enabled:
        raise Missing("a note is required on a contract revision: the human's answer, the findings or the conditions that failed")
    if variant and not fix:  # follow-up to the same worker: header, note and role literals, without the rest of the template
        fields["role"] = role
        if role in request.WITH_WORKTREE:
            enabled.add("work")
    template = TEMPLATES / ("quick-fix.md" if fix else "follow-up.md" if variant else f"{role.lower()}.md")
    text = fill(template.read_text(encoding="utf-8"), fields, enabled).rstrip()
    # the shell of the worker's commands is the session's
    shell = {"zsh"} if os.path.basename(os.environ.get("SHELL", "")) == "zsh" else set()
    for extra in ((TEMPLATES / "common.md").read_text(encoding="utf-8"), host_literals):
        if content := fill(extra, {}, shell).strip():
            text += f"\n\n{content}"
    file = run_dir / "requests" / f"{name}.md"
    file.parent.mkdir(exist_ok=True)
    request.write_atomic(file, (text + "\n").encode("utf-8"))
    return file
