#!/usr/bin/env python3
"""Appends Fire decisions and events with UTC time and recovery by key.

`note <run_dir> <text> [--once]` appends `- <ISO> <text>` to `## Notes` of run.md (with `--once`, a text already
present prints `already recorded`). Accepts `--gate G` among the values of `--decision`: `--decision KIND REF --gate G
ANSWER` is the same as `--decision KIND REF ANSWER --gate G`.

`state <run_dir> <field>=<value>...` changes fields of the header of run.md, all in one write, such as
`state <run_dir> phase=build "next action=await Developer r01"`. The field must already be there; the ones that identify
the run do not change."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time


CONTROL = ".record.json"
DECISIONS = "## Decisions".encode()
KINDS = {"approval", "rejection", "adjustment", "limit"}
GATES = ("contract", "limit", "decision", "planner", "collision", "adjustment")
STAGES = {"collect", "contract", "worktree", "build", "qa", "review", "final"}
EVENTS = {"stage-start", "gate", "report", "failure", "pause", "end"}
PHASES = ("collect", "contract", "critique", "awaiting-contract", "awaiting-decision", "worktree", "build", "qa", "delivery",
          "review", "paused", "completed", "closed")
FIXED = {"protocol", "host", "environment", "ticket", "run", "repository"}
ISO = re.compile(rb"(?:^- |^\| )(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) ", re.M)
TABLE = "| ISO | stage | event | decision | detail | ref |\n|---|---|---|---|---|---|\n".encode()


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def next_iso(previous: str) -> str:
    while (iso := now()) == previous:
        time.sleep(0.05)
    if iso < previous:
        raise ValueError(f"UTC clock is behind the last record ({previous})")
    return iso


def line(value: str) -> str:
    value = value.strip()
    if not value or re.search(r"[\x00-\x1f\x7f\x85\u2028\u2029]", value):
        raise ValueError("each field must be a single line; use - for empty")
    return value


def add_note(run_dir: Path, text: str, *, once: bool = False) -> str | None:
    text = line(text)
    with (run_dir / ".record.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = run_dir / "run.md"
        run = path.read_text(encoding="utf-8")
        title = re.search(r"^## Notes\r?$", run, re.M)
        if title:
            next_number = re.search(r"^## ", run[title.end():], re.M)
            end = title.end() + next_number.start() if next_number else len(run)
            section = run[title.end():end]
            if once and any(m.group(1) == text for m in re.finditer(
                    r"^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z (.*?)\r?$", section, re.M)):
                return None
            new_item = f"- {now()} {text}"
            body = section.rstrip()
            new = run[:title.end()] + body + "\n" + new_item + (section[len(body):] or "\n") + run[end:]
        else:
            new_item = f"- {now()} {text}"
            decisions = re.search(r"^" + DECISIONS.decode() + r"\r?$", run, re.M)
            if decisions:
                new = run[:decisions.start()] + f"## Notes\n{new_item}\n\n" + run[decisions.start():]
            else:
                new = run.rstrip("\n") + f"\n\n## Notes\n{new_item}\n"
        replace_run(run_dir, new)
    return new_item


def set_state(run_dir: Path, changes: list[str]) -> list[str]:
    values = {}
    for change in changes:
        field, separator, value = change.partition("=")
        if not separator:
            raise ValueError(f"expected <field>=<value>: {change!r}")
        values[line(field)] = line(value)
    if fixed := FIXED & values.keys():
        raise ValueError(f"these fields identify the run and do not change: {', '.join(sorted(fixed))}")
    if values.get("phase", "build") not in PHASES:
        raise ValueError(f"unknown phase {values['phase']!r}: {', '.join(PHASES)}")
    with (run_dir / ".record.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        header, mark, rest = (run_dir / "run.md").read_bytes().decode().partition("\n## ")
        for field, value in values.items():
            header, count = re.subn(rf"^- {re.escape(field)}:[^\r\n]*", lambda _: f"- {field}: {value}", header, flags=re.M)
            if count != 1:
                raise ValueError(f"run.md has {count} lines of the field {field!r}")
        replace_run(run_dir, header + mark + rest)
    return [f"- {field}: {value}" for field, value in values.items()]


def replace_run(run_dir: Path, text: str) -> None:
    temp = run_dir / "run.md.tmp"
    with temp.open("w", encoding="utf-8", newline="") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, run_dir / "run.md")


def template(run_dir: Path, decision: list[str] | None, gate: str | None,
           journal: list[str] | None) -> dict[str, str]:
    lines = {}
    pilot = False
    if journal:
        stage, event, option, detail, ref = (line(value) for value in journal)
        if stage not in STAGES or event not in EVENTS:
            raise ValueError("stage or event outside the journal template")
        if event == "end" and (stage != "final" or not decision or decision[1] != "final"):
            raise ValueError("final | end needs the matching final decision")
        if event == "gate":
            if not re.fullmatch(r"pilot-\d+\.md", ref) or not (run_dir / ref).is_file():
                raise ValueError("a Pilot gate needs the pilot-NN.md file")
            pilot = option != "Fail"
            if pilot != bool(decision):
                raise ValueError("write the gate and the Pilot decision together; Fail goes only to the journal")
        cells = [value.replace("|", "&#124;") for value in (stage, event, option, detail, ref)]
        lines["pilot.md"] = " | " + " | ".join(cells) + " |"
    if decision:
        kind, ref, answer = (line(value) for value in decision)
        with_gate = re.fullmatch(r"contract-r\d+|ticket [A-Za-z0-9][A-Za-z0-9._-]*", ref)
        if kind not in KINDS or not (with_gate or re.fullmatch(r"review-\d{2}|execution|final", ref)):
            raise ValueError("kind or reference outside the decision template")
        if bool(with_gate) != bool(gate):
            raise ValueError("use --gate only for contract-rN and ticket <TICKET>")
        if ref in {"execution", "final"} and pilot:
            raise ValueError("a human author is required for the final decision or the execution authorization")
        if ref == "final" and (not journal or journal[:2] != ["final", "end"]):
            raise ValueError("write the final decision together with final | end")
        mark = f" [{gate}]" if gate else ""
        author = " (pilot)" if pilot else ""
        lines["run.md"] = f' {kind} {ref}{mark}{author}: "{answer}"'
    elif gate:
        raise ValueError("--gate requires --decision")
    if not lines:
        raise ValueError("pass --decision, --journal or both")
    # The decision comes before its paired event.
    return {name: lines[name] for name in ("run.md", "pilot.md") if name in lines}


def read_journal(run_dir: Path) -> bytes:
    try:
        return (run_dir / "pilot.md").read_bytes()
    except FileNotFoundError:
        return b""


def decisions_start(data: bytes) -> int:
    title = re.search(rb"^" + DECISIONS + rb"\r?$", data, re.M)
    if not title or re.search(rb"^## ", data[title.end():], re.M):
        raise ValueError("## Decisions must be the last section of run.md")
    return title.end()


def journal_header(run: bytes) -> bytes:
    ticket = re.search(rb"^- ticket: ([A-Za-z0-9][A-Za-z0-9._-]*)\r?$", run, re.M)
    execution = re.search(rb"^- " + "run".encode() + rb": (\d{8}T\d{6}Z)\r?$", run, re.M)
    if not ticket or not execution:
        raise ValueError("run.md needs ticket and run to start pilot.md")
    return b"# Pilot " + ticket[1] + b" " + execution[1] + b"\n\n" + TABLE


def prepare(run: bytes, journal: bytes, lines: dict[str, str], iso: str) -> list[dict]:
    attachments = []
    for name, text in lines.items():
        if name == "run.md":
            data = run[decisions_start(run):]
            prefix = b"" if data.endswith(b"\n") else b"\n"
            new_line = b"- " + iso.encode() + text.encode() + b"\n"
        else:
            data = journal
            prefix = journal_header(run) if not data else b"" if data.endswith(b"\n") else b"\n"
            if data and (not data.startswith(b"# Pilot ") or not data.splitlines()[-1].strip().startswith(b"|")):
                raise ValueError("pilot.md must end in the journal table")
            new_line = b"| " + iso.encode() + text.encode() + b"\n"
        attachments.append({"file": name, "offset": len(data), "sha": hashlib.sha256(data).hexdigest(),
                       "text": (prefix + new_line).decode()})
    return attachments


def append(run_dir: Path, attachment: dict) -> None:
    name = attachment["file"]
    if name not in {"run.md", "pilot.md"}:
        raise ValueError("unexpected file in the pending record")
    path = run_dir / name
    with path.open("r+b" if name == "run.md" else "a+b") as file:
        file.seek(0)
        data = file.read()
        if name == "run.md":
            data = data[decisions_start(data):]
        offset = attachment["offset"]
        prefix, written_text = data[:offset], data[offset:]
        text = attachment["text"].encode()
        if len(prefix) != offset or hashlib.sha256(prefix).hexdigest() != attachment["sha"] or not text.startswith(written_text):
            raise ValueError(f"{name} changed since the record started; check the journal")
        if written_text != text:
            file.seek(0, os.SEEK_END)
            file.write(text[len(written_text):])
            file.flush()
        os.fsync(file.fileno())


def save(run_dir: Path, state: dict) -> None:
    temp = run_dir / f"{CONTROL}.tmp"
    with temp.open("w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, run_dir / CONTROL)


def finish_pending(run_dir: Path, state: dict) -> str | None:
    pending = state["pending"]
    if not pending:
        return None
    for attachment in pending["attachments"]:
        append(run_dir, attachment)
    key = pending["key"]
    state["finished"][key] = {field: pending[field] for field in ("iso", "lines")}
    state["pending"] = None
    save(run_dir, state)
    return key


def register(run_dir: Path, key: str | None = None, lines: dict[str, str] | None = None) -> dict:
    with (run_dir / ".record.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads((run_dir / CONTROL).read_text(encoding="utf-8"))
        except FileNotFoundError:
            state = {"pending": None, "finished": {}}
        recovered = finish_pending(run_dir, state)
        if key is None:
            return {"outcome": "recovered", "key": recovered} if recovered else {"outcome": "nothing pending"}
        previous = state["finished"].get(key)
        if previous:
            if previous["lines"] != lines:
                raise ValueError(f"key {key} already used with other content")
            return {"outcome": "already written", "key": key, "iso": previous["iso"]}
        run = (run_dir / "run.md").read_bytes()
        journal = read_journal(run_dir)
        last_iso = max(ISO.findall(run[decisions_start(run):]) + ISO.findall(journal), default=b"").decode()
        iso = next_iso(last_iso)
        state["pending"] = {"key": key, "iso": iso, "lines": lines,
                              "attachments": prepare(run, journal, lines, iso)}
        save(run_dir, state)
        finish_pending(run_dir, state)
        return {"outcome": "written", "key": key, "iso": iso}


def normalize(argv: list[str]) -> list[str]:
    """`--decision KIND REF --gate G ANSWER` becomes `--decision KIND REF ANSWER --gate G`; the rest stays as is."""
    for i, item in enumerate(argv):
        if item == "--decision" and argv[i + 3:i + 4] == ["--gate"] and len(argv) > i + 5 \
                and not argv[i + 5].startswith("--"):
            return argv[:i + 3] + [argv[i + 5], "--gate", argv[i + 4]] + argv[i + 6:]
    return argv


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    write_decision = commands.add_parser("write")
    resume_run = commands.add_parser("resume")
    note = commands.add_parser("note", help="appends a dated line to `## Notes` of run.md")
    state = commands.add_parser("state", help="changes fields of the header of run.md")
    for command in (write_decision, resume_run, note, state):
        command.add_argument("run_dir", type=Path)
    state.add_argument("changes", nargs="+", metavar="FIELD=VALUE")
    note.add_argument("text")
    note.add_argument("--once", action="store_true", help="does not repeat a note with the same text")
    write_decision.add_argument("key", help="stable identifier of the occurrence")
    write_decision.add_argument("--decision", nargs=3, metavar=("KIND", "REF", "ANSWER"))
    write_decision.add_argument("--gate", choices=GATES)
    write_decision.add_argument("--journal", nargs=5, metavar=("STAGE", "EVENT", "OPTION", "DETAIL", "REF"))
    args = parser.parse_args(normalize(argv))
    try:
        if args.command == "note":
            recorded = add_note(args.run_dir, args.text, once=args.once)
            print(recorded if recorded is not None else "already recorded")
            return 0
        if args.command == "state":
            print("\n".join(set_state(args.run_dir, args.changes)))
            return 0
        if args.command == "resume":
            outcome = register(args.run_dir)
        else:
            key = line(args.key)
            lines = template(args.run_dir, args.decision, args.gate, args.journal)
            outcome = register(args.run_dir, key, lines)
    except (OSError, ValueError) as error:
        print(f"record: {error}", file=sys.stderr)
        return 2
    print(json.dumps(outcome, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
