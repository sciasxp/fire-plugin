#!/usr/bin/env python3
"""Retrospective of a Fire run: what the workers declared and what the transcript shows went wrong.

Usage: python3 retro.py <run_dir>

Reads `run.md`, the run's reports (`## Obstacles` of build and QA, repeated requests, `FAIL` symptoms) and the
workers' transcripts. A transcript belongs to a worker of this run when the first user message carries the Request
(`role: <Role>` and `run: <RUN_ID>`). Root searched: `FIRE_RETRO_CLAUDE_DIR` (default `~/.claude/projects`), only files
modified after the run started.

Exits with 0 and the `retro.md` on stdout; with 2 on wrong usage or unreadable `run.md`, with the reason on stderr."""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from final import fields, section  # noqa: E402

LIMIT = 160
REPETITION = 3
MAXIMUM = 15
SHELL = {"Bash", "exec", "exec_command", "shell", "local_shell"}
SYMPTOM = re.compile(r"-\s*(.+?: .+?): ")
NOISE = re.compile(r"Exit code:? \d+|Script (failed|completed)|Wall time .*|Output:|Script error:|=+|-+|Shell cwd was reset to .*")
# A line shaped like an error message, not code that mentions "error": shell, `cmd: target: reason`, `error:` from a
# compiler or tool, a Python exception, or a harness refusal.
ERROR_PATTERN = re.compile(
    r"^(?:\(eval\):|(?:zsh|bash|sh|fatal|error|erro|falha|Traceback)\b)"
    r"|^[\w./~-]+: .*(?:No such file|not found|Permission denied|cannot|can't|[Ii]nvalid|illegal|não encontrad)"
    r"|^[\w.]*(?:Error|Exception): |(?:^|: )error: |\bFAILED\b|classifier gave no verdict|\bdenied\b")


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LIMIT else text[: LIMIT - 1] + "…"


def start(run_id: str) -> float:
    try:
        return datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def items(text: str) -> list[str]:
    return [line.strip()[2:].strip() for line in text.splitlines()
            if line.strip().startswith("- ") and line.strip()[2:].strip() not in ("", "-")]


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(b.get("text") or b.get("content") or "") for b in content if isinstance(b, dict))
    return ""


def call(name: str, entry) -> str:
    if isinstance(entry, str):
        try:
            entry = json.loads(entry)
        except ValueError:
            match = re.search(r'cmd:\s*"((?:[^"\\]|\\.)*)"', entry)
            return f"{name}: {match[1] if match else entry}"
    if isinstance(entry, dict):
        for key in ("command", "cmd", "file_path", "path", "pattern", "url"):
            if key in entry:
                value = entry[key]
                return f"{name}: {' '.join(value) if isinstance(value, list) else value}"
    return name


def error_of(text: str) -> tuple[str, bool]:
    """The line that explains the failure, and whether it is a real error (error message or tool refusal).

    Nonzero exit without an error message (like `grep` with no match) returns the last line and `False`."""
    if "<tool_use_error>" in text:
        return (re.sub(r"</?tool_use_error>", "", text).strip().splitlines() or ["(no message)"])[0], True
    lines = [l.strip() for l in text.splitlines() if l.strip() and not NOISE.fullmatch(l.strip())]
    for line in reversed(lines):
        if ERROR_PATTERN.search(line):
            return line, True
    return (lines[-1] if lines else "(no output)"), False


class Worker:
    def __init__(self, role: str, round_nn: str, path: Path):
        self.label = f"{role} r{round_nn}" if round_nn else role
        self.path = path
        self.calls: Counter[str] = Counter()
        self.errors: Counter[tuple[str, str]] = Counter()
        self.nonzero: Counter[tuple[str, str]] = Counter()

    def fail(self, description: str, text: str) -> None:
        message_text, grave = error_of(text)
        (self.errors if grave else self.nonzero)[(description, short(message_text))] += 1


def request_doc(text: str, run_id: str) -> tuple[str, str] | None:
    """Role and round of the worker of this run: from the `run:` line or, when the 1st message only
    points to the file, from the request path with the RUN_ID (`<run_dir>/requests/` or `<inputs>/request-`)."""
    role = re.search(r"^\s*(?:<[^>]*>)?role:\s*(\S+)", text, re.M)
    if not role:
        return None
    if re.search(rf"^\s*(?:<[^>]*>)?run:\s*{re.escape(run_id)}\s*$", text, re.M):
        round_nn = re.search(r"^\s*round:\s*(\d+)", text, re.M)
        return role[1], round_nn[1] if round_nn else ""
    # <run_dir>/requests/ or, for the Developer, the copy <inputs>/request-; file <role>-rNN[-variant].md,
    # reviewer-NN.md, pilot-NN.md or probe.md (no round)
    run = re.escape(run_id)
    path = re.search(rf"Read the file \S*(?:/{run}/requests/|/\.fire-inputs-{run}/request-)[a-z]+(?:-r?(\d+))?[^/\s]*\.md",
                        text)
    return (role[1], path[1] or "") if path else None


def read_claude(path: Path, run_id: str) -> Worker | None:
    worker: Worker | None = None
    pending_items: dict[str, str] = {}
    failed: set[str] = set()  # the transcript may repeat a message, with the same ids, in another line
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            content = (event.get("message") or {}).get("content")
            if worker is None:
                if event.get("type") != "user":
                    continue
                finding = request_doc(text_of(content), run_id)
                if not finding:
                    return None
                worker = Worker(*finding, path)
                continue
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("id", "") not in pending_items:
                    description = short(call(block.get("name", "?"), block.get("input")))
                    pending_items[block.get("id", "")] = description
                    worker.calls[description] += 1
                elif block.get("type") == "tool_result" and block.get("is_error"):
                    id_ = block.get("tool_use_id", "")
                    if id_ not in failed:
                        failed.add(id_)
                        worker.fail(pending_items.get(id_, "?"), text_of(block.get("content")))
    return worker


def transcripts(run_id: str) -> list[Worker]:
    since = start(run_id)
    root = Path(os.environ.get("FIRE_RETRO_CLAUDE_DIR") or Path.home() / ".claude/projects")
    workers: list[Worker] = []
    if not root.is_dir():
        return workers
    for path in sorted(root.rglob("*.jsonl")):
        try:
            if path.stat().st_mtime < since:
                continue
        except OSError:
            continue
        if worker := read_claude(path, run_id):
            workers.append(worker)
    return workers


def reports(run_dir: Path) -> tuple[list[str], list[str], list[str]]:
    obstacles: list[str] = []
    failures: list[str] = []
    for file in sorted(run_dir.glob("round-*.md")):
        text = file.read_text(encoding="utf-8", errors="replace")
        obstacles += [f"{file.stem}: {item}" for item in items(section(text, "Obstacles"))]
        if "-qa" in file.name and fields(text).get("verdict") == "FAIL":
            for line in section(text, "Symptom").splitlines():
                if match := SYMPTOM.match(line.strip() + " "):
                    failures.append(f"{file.stem}: {short(match[1])}")
    new_items = sorted(p.name for p in run_dir.glob("*.md") if re.search(r"-(retry|reask)\.md$", p.name))
    return obstacles, failures, new_items


def markers(lines: list[str]) -> list[str]:
    """Up to `MAXIMUM` items; the rest becomes a count line."""
    output = [f"- {line}" for line in lines[:MAXIMUM]]
    if len(lines) > MAXIMUM:
        output.append(f"- (+{len(lines) - MAXIMUM} omitted)")
    return output or ["-"]


def group(workers: list[Worker], field: str) -> list[str]:
    """One line per message (numbers and `===` rulers normalized), with the total, the workers and an example."""
    total: Counter[str] = Counter()
    who: dict[str, list[str]] = {}
    example: dict[str, tuple[str, str]] = {}
    for worker in workers:
        for (description, message_text), n in getattr(worker, field).items():
            key = re.sub(r"\d+", "N", re.sub(r"([=-])\1+", r"\1", message_text))
            total[key] += n
            who.setdefault(key, [])
            if worker.label not in who[key]:
                who[key].append(worker.label)
            example.setdefault(key, (message_text, description))
    return [f"×{n} ({', '.join(who[key])}): {example[key][0]} ← `{example[key][1]}`"
            for key, n in total.most_common()]


def assemble_request(run_dir: Path) -> str:
    run = fields((run_dir / "run.md").read_text(encoding="utf-8"))
    run_id = run.get("run") or run_dir.name
    obstacles, failures, new_items = reports(run_dir)
    workers = transcripts(run_id)
    agents = [a for a in run.get("agents", "").split(";") if "=" in a]
    contracts = [p for p in run_dir.glob("contract-r*.md") if re.fullmatch(r"contract-r\d+\.md", p.name)]

    errors = group(workers, "errors")
    nonzero = group(workers, "nonzero")
    repetitions = [f"{w.label} ×{n}: `{desc}`" for w in workers for desc, n in w.calls.most_common()
                  if n >= REPETITION and desc.split(":", 1)[0] in SHELL]
    seen = [f"{w.label}: {w.path} ({sum(w.calls.values())} calls, {sum(w.errors.values())} errors, "
              f"{sum(w.nonzero.values())} nonzero exits)"
              for w in workers] or ["no transcript found: tool errors not checked"]

    output = [
        f"# Retro {run.get('ticket', '-')} {run_id}",
        f"- run: {run_id}",
        f"- phase: {run.get('phase', '-')}",
        f"- rounds: {run.get('round', '-')}",
        f"- contract revisions: {len(contracts)}",
        f"- repeated requests: {len(new_items)}",
        f"- transcripts: {len(workers)} (agents in run.md: {len(agents)})",
        f"- tool calls: {sum(sum(w.calls.values()) for w in workers)}",
        f"- tool errors: {sum(sum(w.errors.values()) for w in workers)}",
        f"- nonzero exits without an error: {sum(sum(w.nonzero.values()) for w in workers)}",
        f"- findings: {len(obstacles) + len(errors)}",
        "",
        "## Declared obstacles",
        *markers(obstacles),
        "",
        "## Tool errors",
        *markers(errors),
        "",
        "## Non-zero exits without error",
        *markers(nonzero),
        "",
        "## Repetitions",
        *markers(repetitions),
        "",
        "## Re-asks and failures",
        *markers([f"repeated request: {n}" for n in new_items] + [f"FAIL {f}" for f in failures]),
        "",
        "## Transcripts",
        *markers(seen),
    ]
    return "\n".join(output) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: retro.py <run_dir>", file=sys.stderr)
        return 2
    run_dir = Path(argv[1])
    try:
        text = assemble_request(run_dir)
    except (OSError, UnicodeDecodeError) as error:
        print(f"unreadable run.md: {error}", file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
