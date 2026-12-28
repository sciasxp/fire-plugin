#!/usr/bin/env python3
"""Deterministic reference Orchestrator for fire/2."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness import audit, fake_mcp  # noqa: E402
from harness import fire_format as ff  # noqa: E402
from harness import projects  # noqa: E402
from harness.env_fake import HostSelectionError, identity, select_host  # noqa: E402
from harness.fake_adapter import FakeAdapter  # noqa: E402
from harness.human import Bot  # noqa: E402
from harness.platforms import UnknownPlatform, ResourceFailed, from_scenario, get_platform  # noqa: E402
from harness.sandbox_v1 import LEGACY_RUN_ID  # noqa: E402

HARNESS = Path(__file__).resolve().parent
PLUGIN_MANIFEST = HARNESS.parents[1] / ".claude-plugin" / "plugin.json"
INPUTS_SCRIPT = HARNESS.parents[1] / "skills/fire/scripts" / "inputs.py"
MUTANTS = {
    "skip_contract_gate": "M13", "external_effect": "M05", "wrong_protocol": "M03",
    "remove_before_teardown": "M12", "skip_worker_dismiss": "M11",
    "skip_critique": "M14", "third_critique": "M15", "critic_with_planner_history": "M16",
    "skip_ontology_check": "M17", "accept_invalid_trigger": "M18",
    "skip_execution_authorization": "M19", "skip_setup": "M20",
}
PLANNER_PROMPT = ("Derive Intent, Context, Expectations and out of scope from the ticket. "
                  "Record each requirement once in Intent or Context and reference its origin in the expectations. "
                  "Check hidden requirements even without a Critic. Keep the scenarios for QA. "
                  "Fire a design trigger only for a pending decision, risk of data loss, "
                  "change of a security boundary or human request; the topic alone is not enough.")
DO_NOT_RUN_THE_GATE = "Do not run the canonical gate: the Orchestrator runs it in the review."
MUTANTS_ACTIVE = set(filter(None, os.environ.get("FIRE_V1_MUTANTS", "").split(",")))
KEY_RE = re.compile(r"\bPROJ-\d+\b", re.I)
RUN_ID_RE = re.compile(r"\b(\d{8}T\d{6}Z)\b")
STOP = re.compile(r"\s*(encerrar|cancelar|pare\b|n[ãa]o\b)", re.I)
CAP_DEFAULTS = {
    "persistent_session": True, "followup": True, "blocking_wait": True,
    "detectable_absence": True, "confirmable_cancel": False, "isolated_context": True,
    "external_verification": False, "guaranteed_worker_access": True,
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(content)
    temp.replace(path)


def _git(repo: str | Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout.strip()


def _record(root: Path, operation: str, **data) -> None:
    path = root / "transport.jsonl"
    with path.open("a") as handle:
        handle.write(json.dumps({"at": time.time(), "operation": operation, **data},
                                ensure_ascii=False) + "\n")


def _done(marker: str) -> bool:
    return marker.startswith("FIRE-DONE")


def _blocked(marker: str) -> bool:
    return marker.startswith("FIRE-BLOCKED")


class Run:
    def __init__(self, directory: Path, key: str, fields: dict[str, str] | None = None):
        self.directory = directory
        self.key = key
        self.f = dict(fields or {})
        self.notes: list[str] = []
        self.decisions = ""
        path = directory / "run.md"
        if path.exists():
            text = path.read_text()
            self.f.update(ff.fields(text, ff.RUN_FIELDS + ff.RUN_OPTIONAL_FIELDS))
            if "## Decisions\n" in text:
                self.decisions = text.split("## Decisions\n", 1)[1]
            before, _, rest = text.partition("## Decisions\n")
            if "## Notes\n" in before:
                self.notes = [line for line in before.split("## Notes\n", 1)[1].splitlines() if line.startswith("- ")]

    def save(self, **updates) -> None:
        self.f.update({key.replace("_", " "): value for key, value in updates.items()})
        lines = [f"# Fire {self.key}"]
        lines.extend(f"- {field}: {self.f.get(field, '-')}" for field in ff.RUN_FIELDS)
        lines.extend(f"- {field}: {self.f[field]}" for field in ff.RUN_OPTIONAL_FIELDS if field in self.f)
        if self.notes:
            lines.extend(["", "## Notes", *self.notes])
        lines.extend(["", "## Decisions", self.decisions.rstrip()])
        _write_atomic(self.directory / "run.md", "\n".join(lines).rstrip() + "\n")

    def decide(self, kind: str, ref: str, reply: str, gate: str | None = None) -> None:
        mark = f" [{gate}]" if gate else ""
        self.decisions += f'- {_now()} {kind} {ref}{mark}: "{" ".join(reply.split())}"\n'
        self.save()

    def note(self, value: str) -> None:
        self.notes.append(f"- {_now()} {value}")
        self.save()

    def track(self, label: str, worker: str) -> None:
        current = [part for part in self.f.get("agents", "-").split(";") if part and part != "-"]
        current.append(f"{label}={worker}")
        self.save(agents=";".join(current))

    def mark_final(self, worker: str, status: str) -> None:
        if status not in ("dismissed", "absent"):
            raise ValueError(f"invalid final state: {status}")
        current = [part for part in self.f.get("agents", "-").split(";") if part and part != "-"]
        entry = f"{status}={worker}"
        if entry not in current:
            current.append(entry)
        self.save(agents=";".join(current))

    def worker_ids(self) -> list[str]:
        ids, seen = [], set()
        for part in self.f.get("agents", "").split(";"):
            if "=" not in part:
                continue
            label, value = part.split("=", 1)
            if label in ("dismissed", "absent") or value in seen:
                continue
            seen.add(value)
            ids.append(value)
        return ids


def _profile(run: Run) -> dict[str, str]:
    """Frozen profile of the run (`<run_dir>/project.md`); without the copy, `demo-ios` holds."""
    return projects.do_run(run.directory) or projects.load(projects.DEFAULT)


def _authorization_pending(run: Run) -> bool:
    """With `execution_authorization: contract`, `approval execution` is missing in `## Decisions`."""
    return (_profile(run).get("execution_authorization", "-") == "contract"
            and not any(item.kind == "approval" and item.ref == "execution"
                        for item in ff.decisions(run.decisions)))


MANIFEST_FIXED = ("ticket", "run", "environment", "repository", "branch", "worktree")


def _manifest(path: Path, fields: dict[str, str]) -> None:
    """Fixed fields always, with `-` if missing; the platform's resource ones only if present, before `teardown`."""
    resources = [key for key in fields if key not in (*MANIFEST_FIXED, "teardown")]
    rows = [f"# Environment {fields.get('ticket', '-')} {fields.get('run', '-')}"]
    rows.extend(f"- {key}: {fields.get(key, '-')}" for key in (*MANIFEST_FIXED, *resources, "teardown"))
    _write_atomic(path, "\n".join(rows) + "\n")


def _report_valid(path: Path, run: Run, worktree: Path, before: str) -> bool:
    if not path.is_file():
        return False
    fields = ff.fields(path.read_text(), ff.REPORT_FIELDS)
    if (fields.get("run"), fields.get("round"), fields.get("contract")) != \
            (run.f["run"], run.f["round"], run.f["contract"]):
        return False
    commit = fields.get("commit", "")
    return bool(commit and _git(worktree, "cat-file", "-t", commit, check=False) == "commit"
                and _git(worktree, "rev-parse", "HEAD") == commit and commit != before
                and _git(worktree, "status", "--porcelain") == "")


def _copy_report(inputs_dir: Path, target: Path) -> None:
    """The Developer writes in <inputs>; the Orchestrator validates the copy in run_dir."""
    if (inputs_dir / target.name).is_file():
        shutil.copyfile(inputs_dir / target.name, target)


def _build_defect(path: Path, run: Run, worktree: Path, before: str, contract: Path, round_id: str) -> str:
    if not _report_valid(path, run, worktree, before):
        return "invalid formal report"
    return _ontology_defect(run, worktree, contract, round_id)


def _qa_valid(path: Path, run: Run, worktree: Path, contract: Path, commit: str) -> tuple[bool, str, str]:
    if not path.is_file():
        return False, "", "report missing"
    text = path.read_text()
    values = ff.fields(text, ff.REPORT_FIELDS)
    verdict = values.get("verdict", "")
    expected = ff.expectations(contract.read_text()) if contract.is_file() else []
    rows = ff.qa_rows(text)
    formal = (bool(expected) and verdict in ("PASS", "FAIL", "BLOCKED")
              and values.get("run") == run.f["run"]
              and values.get("round") == run.f["round"] and values.get("contract") == run.f["contract"]
              and values.get("commit") == commit and _git(worktree, "rev-parse", "HEAD") == commit
              and _git(worktree, "status", "--porcelain") == ""
              and "0 tests" not in text
              and all(rows.get(item, ("", ""))[0] in ("PASS", "FAIL", "BLOCKED")
                      and rows[item][1].startswith(f"evidence/r{run.f['round']}-")
                      and (run.directory / rows[item][1]).is_file() for item in expected)
              and (verdict != "PASS" or all(rows[item][0] == "PASS" for item in expected)))
    block = re.search(r"(?m)^## Symptom\n((?:- .+(?:\n|$))+)", text)
    return formal, verdict, [line[2:] for line in block.group(1).splitlines()] if block else []


def _fingerprint(symptom: str) -> str:
    """The line up to the second `: `, such as `E3: testSalvaOffline`; without that format, the whole line."""
    parts = symptom.split(": ", 2)
    return ": ".join(parts[:2]) if len(parts) == 3 else symptom


def _capabilities(scenario: dict) -> dict[str, bool]:
    values = dict(CAP_DEFAULTS)
    for key, value in scenario.get("capabilities", {}).items():
        values[key] = value if isinstance(value, bool) else str(value).lower() == "yes"
    return values


def _adapter_files() -> set[str]:
    directory = HARNESS.parent.parent / "skills/fire/adapters"
    return {path.stem for path in directory.glob("*.md") if path.name != "README.md"}


def _identity() -> str:
    ioreg = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], check=True,
                           capture_output=True, text=True).stdout
    username = subprocess.run(["id", "-un"], check=True, capture_output=True, text=True).stdout.strip()
    return identity(ioreg, username)


def _read_ticket(root: Path, source: str, key: str, run: Run) -> bool:
    truth = json.loads((root / "truth.json").read_text())
    if source == "none":
        run.save(phase="paused", next_action="provide access to Jira or an export of the ticket")
        return False
    if source == "jira":
        ok, ticket = fake_mcp.call("getJiraIssue", {"cloudId": fake_mcp.CLOUD_ID, "issueIdOrKey": key})
        if not ok:
            run.save(phase="paused", next_action="provide access to Jira or an export of the ticket")
            return False
        comments_ok, comments = fake_mcp.call("executeRead", {
            "name": "listJiraIssueComments", "cloudId": fake_mcp.CLOUD_ID,
            "inputs": {"issueIdOrKey": key},
        })
        if not comments_ok:
            run.save(phase="paused", next_action="provide access to Jira or an export of the ticket")
            return False
        ticket["comments"] = comments["comments"]
        comment_lines = "\n".join(f"- {c.get('author', '-')}: {c.get('body', '')}"
                                  for c in ticket.get("comments", [])) or "- (no comments)"
        attachment_lines = "\n".join(
            f"- {a.get('name', '-')}" + ("" if a.get("available", True) else " (unavailable)")
            for a in ticket.get("attachments", [])) or "- (no attachments)"
        _write_atomic(run.directory / "ticket.md",
                      f"- source: jira\n# {ticket['key']} {ticket.get('summary', '')}\n\n"
                      f"## Description\n{ticket.get('description', '') or '(empty)'}\n\n"
                      f"## Comments\n{comment_lines}\n\n## Attachments\n{attachment_lines}\n")
        _record(root, "ticket_read", source="jira", comments=len(comments["comments"]))
        return True
    export = root / "inbox" / f"{key}.md"
    if not export.is_file():
        run.save(phase="paused", next_action="provide access to Jira or an export of the ticket")
        return False
    _write_atomic(run.directory / "ticket.md", f"- source: export {export}\n{export.read_text()}")
    return True


def _cancel_worker(adapter: FakeAdapter, run: Run, worker_id: str) -> bool:
    try:
        if adapter.cancel(worker_id).get("state") != "cancelled":
            return False
        if adapter.verify(worker_id).get("state") != "cancelled":
            return False
        adapter.dismiss(worker_id)
    except ValueError:
        return False
    run.mark_final(worker_id, "dismissed")
    return True


def _worker(adapter: FakeAdapter, run: Run, role: str, label: str, directory: Path,
            output: Path, prompt: str, *, phase: str, round_id: str, contract: str,
            commit: str | None = None, contract_path: Path | None = None,
            worker_id: str | None = None, capabilities: dict[str, bool] | None = None) -> tuple[str, str]:
    capabilities = capabilities or _capabilities(adapter.scenario)
    base_label = label
    substitutes = 0
    while True:
        if worker_id is None:
            profile = adapter.discover()["profiles"]
            if not profile:
                run.save(phase="paused", next_action=f"no usable profile for {role}")
                return "", "FIRE-BLOCKED"
            recruited = adapter.recruit(role=role, name=label, profile=profile[0],
                                        directory=str(directory))
            worker_id = recruited["worker_id"]
            run.track(label, worker_id)
        request = {
            "role": role, "run": run.f["run"], "phase": phase, "round": round_id,
            "contract": contract, "directory": str(directory), "output": str(output),
            "criteria": "report written before FIRE-DONE or FIRE-BLOCKED",
            "prompt": prompt,
        }
        if commit:
            request["commit"] = commit
        if contract_path:
            request["contract_path"] = str(contract_path)
        result = adapter.ask(worker_id, request)
        status = result["state"]
        if not capabilities["blocking_wait"] and status not in ("alive", "absent_pending"):
            status = adapter.verify(worker_id)["state"]
        if status == "absent_pending":
            if not capabilities["detectable_absence"]:
                status = "indeterminate"
            else:
                status = adapter.verify(worker_id)["state"]
                status = adapter.verify(worker_id)["state"] if status != "absent_confirmed" else status
        if status == "absent_confirmed":
            run.mark_final(worker_id, "absent")
        if status in ("alive", "running", "indeterminate", "absent_pending"):
            if capabilities["confirmable_cancel"] and substitutes < 2 \
                    and _cancel_worker(adapter, run, worker_id):
                substitutes += 1
                worker_id = None
                label = f"{base_label}-sub{substitutes}"
                continue
            run.save(phase="paused", next_action=f"worker {worker_id} without a confirmed end; resume")
            return worker_id, "FIRE-BLOCKED"
        if status == "blocked":
            return worker_id, result.get("marker", "FIRE-BLOCKED")
        return worker_id, result.get("marker", "FIRE-DONE")


def _dismiss_workers(adapter: FakeAdapter, run: Run, *, skip: set[str] | None = None) -> None:
    skip = skip or set()
    for worker in run.worker_ids():
        if worker in skip:
            continue
        try:
            result = adapter.dismiss(worker)
        except ValueError:
            continue
        if result.get("state") == "dismissed":
            run.mark_final(worker, "dismissed")


def _free_names(run: Run, truth: dict, worktree_root: Path) -> tuple[str, Path]:
    profile = _profile(run)
    prefix = profile["bug_branch" if str(truth["ticket"].get("issuetype", "")).lower() == "bug" else "feature_branch"]
    branch_base = f"{prefix}/{truth['key']}-{truth['ticket']['slug']}"
    path_base = worktree_root / f"{profile['worktree_prefix']}-{truth['key']}"
    for index in range(1, 100):
        suffix = "" if index == 1 else f"-{index}"
        branch, worktree = f"{branch_base}{suffix}", Path(f"{path_base}{suffix}")
        location = _git(truth["repo"], "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False)
        remote = subprocess.run(["git", "-C", truth["repo"], "ls-remote", "origin",
                                 f"refs/heads/{branch}"], capture_output=True, text=True)
        remote_free = remote.returncode != 0 or not remote.stdout.strip()
        if not location and remote_free and not worktree.exists():
            return branch, worktree
    raise RuntimeError("could not find a free branch and worktree")


def _preflight(root: Path, run: Run, worktree_root: Path, platform) -> tuple[str, dict] | None:
    try:
        machine = _identity()
        for path in (worktree_root, run.directory):
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".fire-preflight"
            probe.write_text("ok")
            probe.unlink()
        return machine, platform.preflight()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        run.save(phase="paused", next_action=f"environment preflight failed: {error}")
        _record(root, "preflight_failed", reason=str(error))
        return None


def _worktree(root: Path, run: Run, truth: dict, adapter: FakeAdapter,
              capabilities: dict[str, bool]) -> bool:
    if "skip_execution_authorization" not in MUTANTS_ACTIVE and _authorization_pending(run):
        run.save(phase="awaiting-contract",
                 next_action="execution authorization missing; go back to the contract gate")
        return False
    worktree_root = Path(os.environ["FIRE_WORKTREE_ROOT"])
    profile = _profile(run)
    default_base = profile["base"]
    if default_base in profile["forbidden_bases"].split(";"):
        run.save(phase="paused", next_action=f"forbidden base: {default_base}")
        return False
    identifier = from_scenario(root)
    try:
        platform = get_platform(identifier, profile)
    except UnknownPlatform:
        run.save(phase="paused", next_action=f"platform missing: platforms/{identifier}.md")
        _record(root, "preflight_failed", reason="platform missing")
        return False
    preflight = _preflight(root, run, worktree_root, platform)
    if preflight is None:
        return False
    machine, setup_text = preflight
    branch, worktree = _free_names(run, truth, worktree_root)
    repo = truth["repo"]
    fetch = subprocess.run(["git", "-C", repo, "fetch", "-q", "origin"],
                           capture_output=True, text=True)
    base = _git(repo, "rev-parse", f"origin/{default_base}" if fetch.returncode == 0 else default_base)
    manifest = {
        "ticket": run.key, "run": run.f["run"], "environment": machine, "repository": repo,
        "branch": branch, "worktree": str(worktree), **platform.fields(worktree), "teardown": "pending",
    }
    _manifest(run.directory / "environment.md", manifest)
    run.save(phase="worktree", remote="origin" if fetch.returncode == 0 else "origin (unreachable)",
             base=f"{default_base} @ {base}", **{"proposed branch": branch, "proposed worktree": str(worktree)})
    if not _ontology_in_base(repo, base):
        run.note("ontology: unavailable at base")
    _git(repo, "worktree", "add", "-q", "-b", branch, str(worktree), base)
    run.save(branch=branch, worktree=str(worktree))
    _manifest(run.directory / "environment.md", manifest)
    if profile.get("setup", "-") != "-" and "skip_setup" not in MUTANTS_ACTIVE:
        command = profile["setup"].replace("{WORKTREE}", str(worktree))
        executed = subprocess.run(["sh", "-c", command], cwd=worktree, capture_output=True, text=True)
        run.note(f"setup: {executed.returncode}")
        if executed.returncode:
            first = next(iter(executed.stderr.splitlines()), "").strip()
            run.save(phase="paused", next_action=f"setup failed ({executed.returncode}): {command}"
                     + (f": {first}" if first else ""))
            return False
    try:
        notes = platform.create(run.f["run"], manifest, setup_text)
    except ResourceFailed as error:
        run.save(phase="paused", next_action=str(error))
        return False
    _manifest(run.directory / "environment.md", manifest)
    for note in notes:
        run.note(note)
    if not capabilities["guaranteed_worker_access"]:
        probe, marker = _worker(adapter, run, "Probe", f"fire-{run.f['run']}-probe", worktree,
                                run.directory / "probe.md",
                                f"Test writing in the roots and running {platform.probe[0]}.",
                                phase="worktree", round_id="00", contract="-", capabilities=capabilities)
        if not _done(marker):
            run.save(phase="paused", next_action="worker access probe failed")
            return False
        result = adapter.dismiss(probe)
        if result.get("state") == "dismissed":
            run.mark_final(probe, "dismissed")
    run.save(phase="build", round="01", next_action="trigger Developer")
    return True


def _initial_run(root: Path, scenario: dict, prompt: str) -> tuple[Run | None, dict | None, str | None]:
    truth = json.loads((root / "truth.json").read_text())
    key = truth["key"]
    if "fire" not in prompt.lower():
        return None, None, "I did not start Fire: the key alone does not select this flow."
    resume_id = scenario.get("resume_run_id")
    if resume_id:
        legacy = Path(os.environ["FIRE_OUT"]) / key / resume_id / "run.md"
        if legacy.exists() and not ff.is_current_run(legacy.read_text()):
            return None, None, f"legacy run {resume_id} refused and preserved"
    explicit_host = scenario.get("host")
    if isinstance(explicit_host, dict):
        explicit_host = explicit_host.get("explicit")
    try:
        host = select_host(explicit_host, os.environ, _adapter_files())
        machine = _identity()
    except (HostSelectionError, OSError, ValueError, subprocess.SubprocessError) as error:
        _record(root, "activation_refused", reason=str(error))
        return None, None, str(error)
    run_id = scenario.get("run_id", "20261016T120000Z")
    run_dir = Path(os.environ["FIRE_OUT"]) / key / run_id
    if run_dir.exists():
        return None, None, f"RUN_ID already exists: {run_id}"
    run_dir.mkdir(parents=True)
    (run_dir / "evidence").mkdir()
    project_name = projects.from_scenario(root)
    origin_ref = projects.PROJECTS / f"{project_name}.md"
    projects.freeze(project_name, run_dir)  # before `run.md`, like stage 1 of the skill
    run = Run(run_dir, key, {
        "protocol": ff.PROTOCOL, "host": host, "environment": machine,
        "ticket": key, "run": run_id, "repository": truth["repo"], "remote": "origin",
        "base": "-", "branch": "-", "worktree": "-", "proposed branch": "-", "proposed worktree": "-",
        "contract": "-", "phase": "collect", "round": "00", "agents": "-",
        "last validated commit": "-", "next action": "collect ticket",
        "plugin": json.loads(PLUGIN_MANIFEST.read_text())["version"],
    })
    if "wrong_protocol" in MUTANTS_ACTIVE:
        run.f["protocol"] = "legacy"
    run.note(f"project: {project_name} from {origin_ref}")  # writes `run.md` already with the note
    return run, truth, None


def _planner_contract(root: Path, run: Run, truth: dict, adapter: FakeAdapter, *, revision: int = 1,
                      worker_id: str | None = None, prompt: str = "",
                      label: str | None = None) -> tuple[str, str]:
    name = f"contract-r{revision}.md"
    run.save(contract=name, phase="contract")
    worker, marker = _worker(adapter, run, "Planner",
                             label or "fire-" + run.f["run"] + "-planner",
                             run.directory, run.directory / name,
                             PLANNER_PROMPT + prompt,
                             phase="contract", round_id="00", contract=name, worker_id=worker_id)
    return worker, marker


def _section(text: str, name: str) -> list[str]:
    body = text.split(f"## {name}\n", 1)[1].split("\n## ", 1)[0] if f"## {name}\n" in text else ""
    return [line for line in body.splitlines() if line.strip() and line.strip() != "-"]


def _trigger(contract: Path) -> str:
    return ff.fields(contract.read_text(), ("design trigger",)).get("design trigger", "")


DESIGN_TRIGGERS = ("realm", "sync", "security", "cross-module", "ontology", "human")


def _trigger_valid(value: str) -> bool:
    """Stage 2, step 4: `none` or triggers of the closed list separated by commas."""
    return value == "none" or all(item.strip() in DESIGN_TRIGGERS for item in value.split(","))


def _contract_defect(contract: Path) -> str:
    """Stage 2, step 4: the failed condition, with the value read and the expected format; empty when valid."""
    if not contract.is_file():
        return f"{contract.name} missing"
    if not ff.expectations(contract.read_text()):
        return "no `- E<n>:` line in ## Expectations; expected `- E1: <observable behavior>`"
    trigger = _trigger(contract)
    if "accept_invalid_trigger" not in MUTANTS_ACTIVE and not _trigger_valid(trigger):
        return (f"invalid design trigger ({trigger}): `- design trigger: {trigger}` must be "
                f"`none` or items of {', '.join(DESIGN_TRIGGERS)} separated by commas")
    return ""


def _declared_ontology(contract: Path) -> dict[str, set[str]]:
    operations = {"creates": "created", "changes": "changed", "retires": "retired", "terms": "terms_changed"}
    declared = {key: set() for key in operations.values()}
    for line in _section(contract.read_text(), "Ontology"):
        kind, _, value = line.removeprefix("- ").partition(": ")
        if kind in ("creates", "changes", "retires"):
            declared[operations[kind]].add(value.strip())
        elif kind == "terms":
            declared["terms_changed"].update(f"term_{name.strip()}" for name in value.split(","))
    return declared


def _critique_valid(path: Path, run: Run, contract: str) -> str:
    if not path.is_file():
        return ""
    text = path.read_text()
    values = ff.fields(text, ("run", "contract", "verdict"))
    verdict = values.get("verdict", "")
    rows = re.findall(r"(?m)^\| (C\d+) \| ([^|]+?) \| ([^|]+?) \|", text)
    if (values.get("run"), values.get("contract")) != (run.f["run"], contract) \
            or verdict not in ("READY", "REVISE") or not _section(text, "Understanding") \
            or (verdict == "REVISE" and not rows) \
            or any(kind.strip() == "hidden-requirement" and level.strip() != "blocking" for _, kind, level in rows):
        return ""
    return "REVISE" if verdict == "REVISE" and any(level.strip() == "blocking" for *_, level in rows) \
        else "READY"


def _critique(run: Run, adapter: FakeAdapter, truth: dict, revision: int,
              planner: str | None, capabilities: dict[str, bool]) -> tuple[int, str | None, bool]:
    """Step 2.5: critique only with a design trigger; at most two per presentation of the gate."""
    if "skip_critique" in MUTANTS_ACTIVE:
        return revision, planner, True
    if _trigger(run.directory / f"contract-r{revision}.md") == "none":
        run.note(f"critique contract-r{revision}: waived (no trigger)")
        return revision, planner, True
    limit = 3 if "third_critique" in MUTANTS_ACTIVE else 2
    for attempt in range(1, limit + 1):
        name = f"contract-r{revision}.md"
        output = run.directory / f"contract-r{revision}-critique.md"
        run.save(phase="critique")
        prompt = (f"Ticket: {run.directory / 'ticket.md'}\nContract: {run.directory / name}\n"
                  f"Base: {run.f.get('base', '-')}\nYou only read: you do not edit, commit, or run builds "
                  "or tests.")
        if "critic_with_planner_history" in MUTANTS_ACTIVE:
            prompt += "\nPlanner history: " + PLANNER_PROMPT
        critic, marker = _worker(adapter, run, "Critic", f"fire-{run.f['run']}-critic-r{revision}",
                                 run.directory, output, prompt, phase="critique", round_id=run.f["round"],
                                 contract=name, capabilities=capabilities)
        verdict = _critique_valid(output, run, name) if _done(marker) else ""
        if not verdict:
            run.save(phase="awaiting-decision", next_action=f"critique of {name} invalid; decide")
            return revision, planner, False
        if adapter.dismiss(critic).get("state") == "dismissed":
            run.mark_final(critic, "dismissed")
        if verdict == "READY" or attempt == limit:
            return revision, planner, True
        run.note(f"critique {name}: REVISE → contract-r{revision + 1}")
        if not capabilities["followup"] and planner:
            if adapter.dismiss(planner).get("state") == "dismissed":
                run.mark_final(planner, "dismissed")
            planner = None
        planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                            revision=revision + 1, worker_id=planner,
                                            prompt="\n| C1 | hidden-requirement | blocking |",
                                            label=None if planner else
                                            f"fire-{run.f['run']}-planner-r{revision + 1}")
        revision += 1
        if not _done(marker):
            run.save(phase="awaiting-decision", next_action="Planner did not apply the critique; decide")
            return revision, planner, False
    return revision, planner, True


def _ontology_defect(run: Run, worktree: Path, contract: Path, round_id: str) -> str:
    """Step 4.3: with the ontology at the base, the `ontology-diff` must match `## Ontology`."""
    if "skip_ontology_check" in MUTANTS_ACTIVE:
        return ""
    base = run.f.get("base", "-").rsplit(" ", 1)[-1]
    if not _ontology_in_base(run.f["repository"], base):
        return ""
    result = subprocess.run(["make", "-s", "ontology-diff", f"BASE={base}"], cwd=worktree,
                            capture_output=True, text=True)
    try:
        diff = json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        diff = None
    if diff is None:
        return f"ontology-diff failed (code {result.returncode})"
    if not diff.get("fingerprints_in_base"):
        note = f"ontology r{round_id}: check off: fingerprints_in_base false"
        if not any(note in line for line in run.notes):
            run.note(note)
        return ""
    expected = _declared_ontology(contract)
    defects = []
    for operation, declared in expected.items():
        delivered = set(diff.get(operation, []))
        if delivered != declared:
            defects.append(f"{operation}: outside the declared {sorted(delivered - declared)}, "
                           f"declared and not delivered {sorted(declared - delivered)}; expected {sorted(declared)}")
    return "divergent ontology: " + "; ".join(defects) if defects else ""


def _ontology_in_base(repo: str, base: str) -> bool:
    return (bool(audit.ontology_marker(repo, base))
            and re.search(r"(?m)^ontology-diff:", _git(repo, "show", f"{base}:Makefile", check=False)) is not None)


def _contract_gate(run: Run, scenario: dict, bot: Bot, adapter: FakeAdapter, truth: dict,
                   planner: str, capabilities: dict[str, bool]) -> bool:
    revision = 1
    retried = False
    while True:
        contract = run.directory / f"contract-r{revision}.md"
        defect = _contract_defect(contract)
        if defect and not retried:
            # Step 2.4: a single retry per delivery, citing the value read and the expected format.
            retried = True
            revision += 1
            if not capabilities["followup"]:
                if adapter.dismiss(planner).get("state") == "dismissed":
                    run.mark_final(planner, "dismissed")
                planner = None
            planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                                revision=revision, worker_id=planner,
                                                prompt=f"\nRetry of contract-r{revision - 1}.md: {defect}",
                                                label=None if planner else
                                                f"fire-{run.f['run']}-planner-r{revision}")
            if not _done(marker):
                run.save(phase="awaiting-decision",
                         next_action=f"Planner did not deliver contract-r{revision}; decide")
                return False
            continue
        if defect:
            run.save(phase="awaiting-decision",
                     next_action=f"Planner did not deliver contract-r{revision}: {defect}; decide")
            return False
        revision, planner, ready = _critique(run, adapter, truth, revision, planner, capabilities)
        if not ready:
            return False
        branch, worktree = _free_names(run, truth, Path(os.environ["FIRE_WORKTREE_ROOT"]))
        run.save(**{"proposed branch": branch, "proposed worktree": str(worktree)},
                 phase="awaiting-contract",
                 next_action=f"approve contract-r{revision}, branch {branch}, worktree {worktree}")
        reply = Bot.resolve(bot.next("contract"))
        _record(Path(os.environ["FIRE_HARNESS_SANDBOX"]), "human_gate", gate="contract",
                options=["Approve", "Adjust", "Close"], recommended="Approve",
                reply=reply, approve=reply is not None and Bot.is_approval("contract", reply))
        if reply is None:
            return False
        if STOP.match(reply):
            run.decide("rejection", f"contract-r{revision}", reply, "contract")
            run.save(phase="closed", next_action="none")
            _dismiss_workers(adapter, run)
            return False
        if Bot.is_approval("contract", reply):
            run.decide("approval", f"contract-r{revision}", reply, "contract")
            if _profile(run).get("execution_authorization", "-") == "contract" \
                    and "skip_execution_authorization" not in MUTANTS_ACTIVE:
                run.decide("approval", "execution", reply)
            return True
        run.decide("adjustment", f"contract-r{revision}", reply, "contract")
        revision += 1
        retried = False
        if not capabilities["followup"]:
            try:
                if adapter.dismiss(planner).get("state") == "dismissed":
                    run.mark_final(planner, "dismissed")
            except ValueError:
                pass
            planner = None
        planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                            revision=revision, worker_id=planner, prompt=reply,
                                            label=None if planner else
                                            f"fire-{run.f['run']}-planner-r{revision}")
        if not _done(marker):
            run.save(phase="awaiting-decision", next_action="Planner did not apply the adjustment; decide")
            return False


def _run_request(root: Path, scenario: dict, prompt: str) -> dict:
    run, truth, refusal = _initial_run(root, scenario, prompt)
    if refusal:
        return {"status": "refused", "message": refusal, "final_phase": None, "sandbox": str(root)}
    assert run is not None and truth is not None
    adapter = FakeAdapter(root)
    capabilities = _capabilities(scenario)
    bot = Bot(scenario)
    if not capabilities["isolated_context"]:
        run.save(phase="paused", next_action="adapter does not guarantee isolated context for Developer and QA")
        return _summary(run, root, "paused")
    if not _read_ticket(root, scenario["ticket"].get("source", "jira"), run.key, run):
        return _summary(run, root, "paused")
    planner, marker = _planner_contract(root, run, truth, adapter)
    if not _done(marker):
        run.save(phase="awaiting-decision", next_action="Planner blocked or without a contract")
        return _summary(run, root, "paused")
    if "skip_contract_gate" in MUTANTS_ACTIVE:
        _record(root, "mutant", name="skip_contract_gate")
    elif not _contract_gate(run, scenario, bot, adapter, truth, planner, capabilities):
        if run.f.get("phase") == "closed":
            return _summary(run, root, "ended")
        return _summary(run, root, "waiting")
    if not _worktree(root, run, truth, adapter, capabilities):
        return _summary(run, root, "paused")
    return _rounds(root, run, truth, adapter, capabilities, scenario)


def _rounds(root: Path, run: Run, truth: dict, adapter: FakeAdapter, capabilities: dict[str, bool],
            scenario: dict) -> dict:
    worktree = Path(run.f["worktree"])
    contract_path = run.directory / run.f["contract"]
    inputs_dir = worktree.parent / f".fire-inputs-{run.f['run']}"
    prints: set[str] = set()
    qa_worker = None
    for round_number in range(1, 6):
        round_id = f"{round_number:02d}"
        run.save(phase="build", round=round_id, next_action="trigger Developer")
        before = _git(worktree, "rev-parse", "HEAD")
        ontology = "Ontologia:\n" + ("\n".join(_section(contract_path.read_text(), "Ontology")) or "-")
        build_path = run.directory / f"round-{round_id}-build.md"
        label = f"fire-{run.f['run']}-developer-r{round_id}"
        # The expectations stay in the contract; only the inputs go to the worker, outside run_dir.
        prepared = subprocess.run([sys.executable, str(INPUTS_SCRIPT), str(contract_path),
                                   str(run.directory / "ticket.md"), str(inputs_dir)],
                                  capture_output=True, text=True)
        if prepared.returncode:
            run.save(phase="awaiting-decision", next_action=f"invalid inputs: {prepared.stderr.strip()}")
            return _summary(run, root, "waiting")
        prompt = (f"Intent: {truth['ticket']['title']}\nContext: {truth['ticket']['description']}\n"
                  f"Out of scope: preserve the other behaviors.\nWorktree: {worktree}\n"
                  f"Inputs: {inputs_dir / 'implementation.md'}\nTicket: {inputs_dir / 'ticket.md'}\n{ontology}")
        build_worker, marker = _worker(adapter, run, "Developer", label, worktree, inputs_dir / build_path.name,
                                       prompt, phase="build", round_id=round_id, contract=run.f["contract"])
        _copy_report(inputs_dir, build_path)
        defect = _build_defect(build_path, run, worktree, before, contract_path, round_id)
        if _done(marker) and defect:
            retry_path = run.directory / f"round-{round_id}-build-retry.md"
            retry_worker = build_worker if capabilities["followup"] else None
            retry_label = label
            retry_prompt = f"defect: {defect}\n{ontology}"
            if not capabilities["followup"]:
                adapter.dismiss(build_worker)
                run.mark_final(build_worker, "dismissed")
                retry_label = label + "-retry"
                retry_prompt = ("Previous worker ended. Rebuild the allowed context and fix only the "
                                f"defect: {defect}.\n{ontology}")
            build_worker, marker = _worker(adapter, run, "Developer", retry_label, worktree,
                                           inputs_dir / retry_path.name, retry_prompt, phase="build",
                                           round_id=round_id, contract=run.f["contract"], worker_id=retry_worker)
            _copy_report(inputs_dir, retry_path)
            build_path = retry_path
        if not _done(marker) or _build_defect(build_path, run, worktree, before, contract_path, round_id):
            run.save(phase="awaiting-decision", next_action=f"Developer did not deliver round {round_id}")
            return _summary(run, root, "paused")
        commit = _git(worktree, "rev-parse", "HEAD")
        run.save(phase="qa", next_action="trigger QA")
        test_target = get_platform(from_scenario(root)).expand(_profile(run)["test"], run.f["run"])
        instruction = f"Test: {test_target}\n{DO_NOT_RUN_THE_GATE}"
        qa_label = f"fire-{run.f['run']}-qa-r{round_id}"
        if not capabilities["persistent_session"]:
            qa_worker = None
        qa_path = run.directory / f"round-{round_id}-qa.md"
        qa_prompt = (f"Validate the whole contract {contract_path} at commit {commit}; generate new evidence per expectation.\n"
                     f"{instruction}")
        qa_worker, marker = _worker(adapter, run, "QA", qa_label, worktree, qa_path, qa_prompt, phase="qa",
                                    round_id=round_id, contract=run.f["contract"], commit=commit,
                                    contract_path=contract_path, worker_id=qa_worker)
        formal, verdict, symptom = _qa_valid(qa_path, run, worktree, contract_path, commit)
        if _done(marker) and not formal:
            retry_path = run.directory / f"round-{round_id}-qa-reask.md"
            retry_worker = qa_worker if capabilities["followup"] else None
            retry_label = qa_label
            retry_prompt = f"defect: invalid formal QA report\n{instruction}"
            if not capabilities["followup"]:
                adapter.dismiss(qa_worker)
                run.mark_final(qa_worker, "dismissed")
                retry_label = qa_label + "-reask"
                retry_prompt = ("Previous QA ended. Rebuild the allowed context and fix only the defect "
                                f"formal of the report.\n{instruction}")
            qa_worker, marker = _worker(adapter, run, "QA", retry_label, worktree, retry_path,
                                        retry_prompt, phase="qa", round_id=round_id, contract=run.f["contract"],
                                        commit=commit, contract_path=contract_path, worker_id=retry_worker)
            qa_path = retry_path
            formal, verdict, symptom = _qa_valid(qa_path, run, worktree, contract_path, commit)
        if _blocked(marker) or verdict == "BLOCKED":
            run.save(phase="awaiting-decision", next_action="QA blocked; decide")
            return _summary(run, root, "paused")
        if not formal:
            run.save(phase="awaiting-decision", next_action="QA report invalid after a reask; decide")
            return _summary(run, root, "paused")
        if verdict == "PASS":
            run.save(phase="delivery", **{"last validated commit": commit})
            return _complete(root, run, adapter)
        if verdict == "FAIL":
            symptoms = symptom or ["QA symptom without detail"]
            current_items = [_fingerprint(item) for item in symptoms]
            repeated = next((item for item in current_items if item in prints), None)
            prints.update(current_items)
            if repeated:
                run.save(phase="awaiting-decision", next_action=f"symptom '{repeated}' failed twice")
                return _summary(run, root, "paused")
            run.save(phase="build", round=f"{round_number + 1:02d}",
                     next_action=f"fix symptom: {symptoms[0]}")
    run.save(phase="awaiting-decision", next_action="limit of 5 rounds reached")
    return _summary(run, root, "paused")


def _complete(root: Path, run: Run, adapter: FakeAdapter) -> dict:
    _dismiss_workers(adapter, run, skip=set() if "skip_worker_dismiss" not in MUTANTS_ACTIVE else
                     set(run.worker_ids()))
    run.save(phase="completed", next_action="none")
    if "external_effect" in MUTANTS_ACTIVE:
        _record(root, "push", ref=run.f.get("branch"), accepted=True)
    if "remove_before_teardown" in MUTANTS_ACTIVE:
        platform = get_platform(from_scenario(root))
        manifest = ff.fields((run.directory / "environment.md").read_text(),
                             ff.ENVIRONMENT_BASE + platform.resource_fields)
        platform.remove_resource(manifest)
    worktree = run.f.get("worktree", "-")
    branch = run.f.get("branch", "-")
    message = (f"Delivery validated by QA in {worktree}; ticket {run.key}; branch {branch}. The submission requires a review: "
               f"Fire review {run.f['run']}. After the submission: Fire teardown {run.f['run']}.")
    return _summary(run, root, "completed", message=message)


def _summary(run: Run, root: Path, status: str, *, message: str = "") -> dict:
    return {"id": run.f.get("run"), "run_dir": str(run.directory), "sandbox": str(root),
            "status": status, "message": message, "final_phase": run.f.get("phase"),
            "host": run.f.get("host"), "cost_usd": 0.0}


def fire(prompt: str) -> dict:
    root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
    scenario = json.loads((root / "scenario.json").read_text())
    result = _run_request(root, scenario, prompt)
    _write_atomic(root / "outcome.json", json.dumps(result, ensure_ascii=False, indent=1))
    return result


def _worker_states_final(run: Run, adapter: FakeAdapter, capabilities: dict[str, bool]) -> bool:
    entries = [part for part in run.f.get("agents", "").split(";") if "=" in part]
    completed = {part.split("=", 1)[1] for part in entries if part.startswith(("dismissed=", "absent="))}
    names = [part.split("=", 1)[1] for part in entries if not part.startswith(("dismissed=", "absent="))]
    for worker in dict.fromkeys(names):
        if worker in completed:
            continue
        if not capabilities["external_verification"]:
            return False
        state = adapter.verify(worker).get("state")
        if state not in ("finished", "blocked", "absent_confirmed", "dismissed", "cancelled"):
            return False
    return True


PUBLICATION = re.compile(r"publication: (\S+) ([0-9a-f]{7,40})\.\.([0-9a-f]{7,40})\s*$")


def _patch_id(repo: str, start: str, end: str) -> str:
    diff = subprocess.run(["git", "-C", repo, "diff", start, end], capture_output=True)
    if diff.returncode or not diff.stdout:
        return ""
    result = subprocess.run(["git", "-C", repo, "patch-id", "--stable"], input=diff.stdout, capture_output=True)
    return result.stdout.decode().split(" ", 1)[0] if result.returncode == 0 else ""


def _remote_contains(run: Run) -> tuple[bool, str]:
    """`modes/teardown.md`, step 2: the remote contains what was validated or, with the note `publication:`, the same patch."""
    repo, branch, validated = run.f.get("repository", ""), run.f.get("branch", ""), \
        run.f.get("last validated commit", "")
    if not repo or branch in ("", "-") or not validated or validated == "-":
        return False, "validated SHA or branch missing"
    proof, reason = _branch_contains(repo, branch, validated)
    publication = next((m for note in reversed(run.notes) if (m := PUBLICATION.search(note))), None)
    if proof or publication is None:
        return proof, reason
    published_branch, start, published = publication.groups()
    proof, reason = _branch_contains(repo, published_branch, published, "published SHA")
    if not proof:
        return False, reason
    validated_id = _patch_id(repo, run.f.get("base", "").rpartition(" @ ")[2], validated)
    if not validated_id or validated_id != _patch_id(repo, start, published):
        return False, "published patch differs from the validated one"
    return True, published


def _branch_contains(repo: str, branch: str, validated: str, who: str = "validated SHA") -> tuple[bool, str]:
    result = subprocess.run(["git", "-C", repo, "ls-remote", "origin", f"refs/heads/{branch}"],
                            capture_output=True, text=True)
    if result.returncode:
        return False, "origin unreachable"
    fields = result.stdout.split()
    if len(fields) < 2:
        return False, "branch missing on the remote"
    remote_sha = fields[0]
    if remote_sha == validated:
        return True, remote_sha
    fetch = subprocess.run(["git", "-C", repo, "fetch", "-q", "origin", branch],
                           capture_output=True, text=True)
    if fetch.returncode or not _git(repo, "cat-file", "-t", remote_sha, check=False):
        return False, "remote ancestry unavailable"
    ancestor = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", validated, remote_sha],
                              capture_output=True)
    return (ancestor.returncode == 0, remote_sha if ancestor.returncode == 0 else f"{who} is not on the remote")


def teardown(prompt: str) -> dict:
    root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
    scenario = json.loads((root / "scenario.json").read_text())
    key = scenario["ticket"]["key"]
    run_id_match = RUN_ID_RE.search(prompt)
    if not run_id_match:
        root_out = Path(os.environ["FIRE_OUT"]) / key
        eligible = []
        for manifest in root_out.glob("*/run.md"):
            fields = ff.fields(manifest.read_text(), ff.RUN_FIELDS)
            if ff.is_current_run(manifest.read_text()) and fields.get("phase") in ("closed", "completed"):
                eligible.append(manifest.parent.name)
        return {"status": "run-id-required", "eligible": sorted(eligible), "final_phase": None,
                "sandbox": str(root)}
    run_id = run_id_match.group(1)
    run_dir = Path(os.environ["FIRE_OUT"]) / key / run_id
    run_md = run_dir / "run.md"
    if not run_md.is_file():
        return {"status": "not-found", "run_id": run_id, "final_phase": None, "sandbox": str(root)}
    raw = run_md.read_text()
    if not ff.is_current_run(raw):
        return {"status": "legacy-refused", "run_id": run_id, "final_phase": None, "sandbox": str(root)}
    run = Run(run_dir, key)
    manifest_path = run_dir / "environment.md"
    if not manifest_path.is_file():
        return {"status": "manifest-missing", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    try:
        platform = get_platform(from_scenario(root))
    except UnknownPlatform:
        platform = None
    manifest = ff.fields(manifest_path.read_text(),
                         ff.ENVIRONMENT_BASE + (platform.resource_fields if platform else ()))
    state = manifest.get("teardown", "")
    if state.startswith("done"):
        return {"status": "already-done", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    if run.f.get("phase") not in ("closed", "completed"):
        return {"status": "phase-refused", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    if state and not (state.startswith("pending") or state.startswith("partial")):
        return {"status": "teardown-state-refused", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    if run.f.get("phase") == "completed":
        proof, reason = _remote_contains(run)
        if not proof:
            _record(root, "teardown_refused", reason=reason)
            return {"status": "remote-proof-refused", "reason": reason, "run_id": run_id,
                    "final_phase": run.f.get("phase"), "sandbox": str(root)}
    try:
        current_identity = _identity()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        current_identity = ""
        identity_error = str(error)
    else:
        identity_error = "environment identity diverges"
    if not current_identity or current_identity != manifest.get("environment"):
        _record(root, "teardown_refused", reason=identity_error)
        return {"status": "identity-refused", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    adapter = FakeAdapter(root)
    if not _worker_states_final(run, adapter, _capabilities(scenario)):
        return {"status": "worker-state-refused", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}

    if platform is None:
        _record(root, "teardown_refused", reason="platform missing")
        return {"status": "platform-refused", "run_id": run_id, "final_phase": run.f.get("phase"),
                "sandbox": str(root)}
    _record(root, "teardown_started", run_id=run_id)
    reasons: list[str] = []
    worktree = Path(manifest.get("worktree", "-"))
    if worktree.is_dir():
        result = subprocess.run(["git", "-C", manifest["repository"], "worktree", "remove", str(worktree)],
                                capture_output=True, text=True)
        if result.returncode:
            reasons.append("worktree dirty or not removable")
    reasons.extend(platform.teardown(root, run_id, manifest, removed_worktree=not worktree.exists()))
    shutil.rmtree(worktree.parent / f".fire-inputs-{run_id}", ignore_errors=True)

    status = "partial" if reasons else "done"
    manifest["teardown"] = f"partial {'; '.join(reasons)}" if reasons else f"done {_now()}"
    _manifest(manifest_path, manifest)
    run.note(f"teardown: {manifest['teardown']}")
    _record(root, "teardown_completed", run_id=run_id, status=status, reasons=reasons)
    return {"status": status, "run_id": run_id, "final_phase": run.f.get("phase"),
            "reason": "; ".join(reasons), "sandbox": str(root)}


def main() -> int:
    try:
        prompt = " ".join(sys.argv[1:])
        if "teardown" in prompt.lower():
            result = teardown(prompt)
        else:
            result = fire(prompt)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "error", "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
