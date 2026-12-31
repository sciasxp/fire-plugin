"""Authoritative formats of the Fire multiharness skill."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

PROTOCOL = "fire/2"
HOSTS = ("claude-code", "herdr")
PHASES = ("collect", "contract", "critique", "awaiting-contract", "worktree", "build", "qa",
          "awaiting-decision", "delivery", "review", "completed", "paused", "closed")
GATES = {"awaiting-contract": "contract", "awaiting-decision": "decision", "paused": "resume"}
TERMINAL = {"completed", "closed"}
RUN_FIELDS = ("protocol", "host", "environment", "ticket", "run", "repository", "remote", "base", "branch",
              "worktree", "proposed branch", "proposed worktree", "contract", "phase", "round", "agents",
              "last validated commit", "next action", "plugin")
# missing = normal Fire, does not enter M03: `autodrive` is `yes`, `light` is `yes` or `no`
RUN_OPTIONAL_FIELDS = ("autodrive", "light")
STAGES = ("collect", "contract", "worktree", "build", "qa", "review", "final")
EVENTS = ("stage-start", "gate", "report", "failure", "pause", "end")
PILOT_ANSWER_FIELDS = ("run", "gate", "option", "answer", "rationale")  # fields of `pilot-NN.md`
ASK_FIELDS = ("role", "run", "phase", "round", "contract", "directory", "output", "criteria")
QA_FIELDS = ASK_FIELDS + ("commit",)
REPORT_FIELDS = ("run", "round", "contract", "commit", "verdict")
ENVIRONMENT_FIELDS = ("ticket", "run", "environment", "repository", "branch", "worktree", "deriveddata",
                      "simulator", "teardown")
# fields every platform writes; the resource ones come from the platform's `resource_fields`
ENVIRONMENT_BASE = ("ticket", "run", "environment", "repository", "branch", "worktree", "teardown")
CAPABILITIES = ("persistent_session", "followup", "blocking_wait", "detectable_absence",
                "confirmable_cancel", "isolated_context", "external_verification",
                "guaranteed_worker_access")
BRANCH_RE = re.compile(r"^(?:feat|fix)/PROJ-\d+-[a-z0-9]+(?:-[a-z0-9]+)*$")
_FIELD = re.compile(r"^\s*-?\s*([^\n:]+?):[ \t]*(.*?)\s*$", re.M)
_DECISION = re.compile(
    r'^- (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?) '
    r'(approval|rejection|adjustment|limit) (contract-r\d+|review-\d{2}|ticket PROJ-[0-9]+|execution|final)'
    r'(?: \[(contract|limit|decision|planner|collision|adjustment)\])?(?: \((pilot)\))?: "(.*)"\s*$',
    re.M,
)
_EXPECT = re.compile(r"^- (E\d+):", re.M)
_QA_ROW = re.compile(r"^\|[ \t]*([^|\n]+?)\s*\|[ \t]*([^|\n]+?)\s*\|[ \t]*([^|\n]*?)\s*\|", re.M)


@dataclass(frozen=True)
class Decision:
    at: str
    kind: str
    ref: str
    author: str  # `pilot` when the line carries ` (pilot)`; empty is the human
    reply: str
    gate: str = ""  # mark ` [<gate>]` of the line; empty on a line without a mark


@dataclass(frozen=True)
class PilotRow:
    iso: str
    stage: str
    event: str
    decision: str
    detail: str
    ref: str


def _plain(value: str) -> str:
    """Removes only complete Markdown wrappers, preserving the content."""
    value = value.strip()
    while value:
        for marker in ("**", "`"):
            if (len(value) > 2 * len(marker) and value.startswith(marker) and value.endswith(marker)
                    and marker not in value[len(marker):-len(marker)]):
                value = value[len(marker):-len(marker)].strip()
                break
        else:
            return value
    return value


def fields(text: str, names: tuple[str, ...]) -> dict[str, str]:
    """Reads fields with unambiguous decoration; omits fields with conflicting values."""
    out: dict[str, str] = {}
    conflicts: set[str] = set()
    for line in text.splitlines():
        match = _FIELD.fullmatch(_plain(line.strip().removeprefix("- ")))
        if not match:
            continue
        key, value = match.groups()
        # Common form: - **commit:** `sha`.
        if key.startswith("**") and not key.endswith("**") and value.startswith("**"):
            key, value = key[2:], value[2:]
        key, value = _plain(key).lower(), _plain(value)
        if key not in names or key in conflicts:
            continue
        if key in out and out[key] != value:
            conflicts.add(key)
            out.pop(key)
        else:
            out[key] = value
    return out


def read_json(path: Path, fallback=None):
    """JSON of the file; missing, unreadable or invalid gives `fallback`."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def decisions(text: str) -> list[Decision]:
    return [Decision(at, kind, ref, author, reply, gate)
            for at, kind, ref, gate, author, reply in _DECISION.findall(text)]


def _pilot_table(text: str) -> tuple[bool, list[tuple[str, PilotRow | None]]]:
    """(there is a `# Pilot ...` title, data rows of the table below it with the row object or None if malformed)."""
    body = re.split(r"^# Pilot\b[^\n]*\n", text, maxsplit=1, flags=re.M)
    out = []
    for line in (body[1] if len(body) > 1 else "").splitlines():
        if not line.startswith("|"):
            continue
        inner = line.strip()[1:]
        inner = inner[:-1] if inner.endswith("|") else inner
        cells = [cell.strip() for cell in inner.split("|")]
        if cells[0] == "ISO" or all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        out.append((line, PilotRow(*cells) if len(cells) == 6 else None))
    return len(body) > 1, out


def pilot_rows(text: str) -> list[PilotRow]:
    """Valid rows of the table below the title `# Pilot <KEY> <RUN_ID>`; ignores header and separator."""
    return [row for _, row in _pilot_table(text)[1] if row]


def pilot_malformed(text: str) -> tuple[bool, list[str]]:
    """(there is a `# Pilot ...` title, table lines that do not become a row object)."""
    titled, table = _pilot_table(text)
    return titled, [line for line, row in table if row is None]


def expectations(text: str) -> list[str]:
    return _EXPECT.findall(text)


def qa_rows(text: str) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    conflicts: set[str] = set()
    for cells in _QA_ROW.findall(text):
        expectation, verdict, evidence = map(_plain, cells)
        if not re.fullmatch(r"E\d+", expectation) or expectation in conflicts:
            continue
        value = (verdict, evidence)
        if expectation in out and out[expectation] != value:
            conflicts.add(expectation)
            out.pop(expectation)
        else:
            out[expectation] = value
    return out


def orchestrator_gate(text: str, round_nn: str) -> str | None:
    """Exit code of the last note `gate rNN: <code>` in `run.md` (the old `gate reexecutado rNN:` also counts);
    `None` without a note. It is the gate the Orchestrator runs in the review (`step.py gate`)."""
    codes = re.findall(rf"(?m)^- \S+ gate (?:reexecutado )?r{round_nn}: (\S+)\s*$", text)
    return codes[-1] if codes else None


def is_current_run(text: str) -> bool:
    return fields(text, ("protocol",)).get("protocol") == PROTOCOL
