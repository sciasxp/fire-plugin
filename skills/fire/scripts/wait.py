#!/usr/bin/env python3
"""Waits for the return line of a Claude Code worker in its transcript.

Usage: python3 wait.py --name <worker> <output> [limit_s]

<worker> is the `description` passed to `Agent` (`fire-<RUN_ID>-<role>`), or its `name`, a parameter that only exists
with agent teams on. The script finds the transcript by that field in
`~/.claude/projects/*/*/subagents/agent-<id>.meta.json`, even when the meta only appears after the wait has started
(call made in parallel with `Agent`). Only a text line from the worker itself counts, and only if it is
`FIRE-DONE <output>` or `FIRE-BLOCKED <output>`. Only BLOCKED accepts a reason after a space or tab. The request text
and the return of a previous request, with another `output`, do not count. Polls every 10 s (`FIRE_WAIT_INTERVAL`
changes the interval, in seconds; the tests use 0.2) up to `limit_s` (default 570, below the Bash timeout of 600000 ms).

Prints the line it found; on the next line, `worker: stopped` (the last event of the transcript holding the line is
the worker's end of turn) or `worker: active`; and `agent: <id>`, the address of `SendMessage` and `TaskStop`. When the
limit runs out, the known `agent: <id>` goes to stderr. Exits with 0 on `FIRE-DONE`, 1 on `FIRE-BLOCKED`, 2 when the limit runs
out with no return line (indeterminate) and 3 when the arguments are invalid: `output` must be an absolute path whose
directory exists and is not the root; 3 exits at once, without waiting."""
from __future__ import annotations

import glob
import json
import math
import os
import sys
import time

DEFAULT_INTERVAL = 10.0


def interval() -> float:
    """Pause between polls, in seconds: `FIRE_WAIT_INTERVAL` when it is a finite number from 0.05 up, otherwise
    10 (`inf` would sleep until the deadline and a tiny value would become a busy loop)."""
    try:
        value = float(os.environ.get("FIRE_WAIT_INTERVAL", ""))
    except ValueError:
        return DEFAULT_INTERVAL
    return value if math.isfinite(value) and value >= 0.05 else DEFAULT_INTERVAL


def transcripts_by_name(name: str) -> list[str]:
    """Transcripts of the workers whose `.meta.json` has `description` or `name` equal to `name`; an unreadable meta is
    ignored."""
    paths = []
    for meta in sorted(glob.glob(os.path.expanduser("~/.claude/projects/*/*/subagents/agent-*.meta.json"))):
        try:
            with open(meta, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and name in (data.get("description"), data.get("name")):
            paths.append(meta[: -len(".meta.json")] + ".jsonl")
    return paths


def _events(path: str):
    try:
        with open(path, encoding="utf-8", errors="replace") as transcript:
            for raw in transcript:
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict) and event.get("type") in ("user", "assistant"):
                    yield event
    except OSError:
        return


def return_line(paths: list[str], output: str) -> tuple[str, str] | None:
    """Last `FIRE-DONE|FIRE-BLOCKED <output>` line in the worker's text messages, and the transcript holding it."""
    found = None
    blocked = f"FIRE-BLOCKED {output}"
    for path in paths:
        for event in _events(path):
            if event["type"] != "assistant":
                continue
            content = (event.get("message") or {}).get("content") or []
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                for line in block.get("text", "").splitlines():
                    line = line.strip().strip("`*").strip()
                    if (line in (f"FIRE-DONE {output}", blocked)
                            or line.startswith((blocked + " ", blocked + "\t"))):
                        found = (line, path)
    return found


def worker_state(path: str) -> str:
    """`worker: stopped` when the last event of the transcript is the worker's end of turn."""
    last = None
    for last in _events(path):
        pass
    if last and last["type"] == "assistant" and (last.get("message") or {}).get("stop_reason") == "end_turn":
        return "worker: stopped"
    return "worker: active"


def agent_id(path: str) -> str:
    return os.path.basename(path)[len("agent-"):-len(".jsonl")]


def _invalid_output(output: str) -> str | None:
    if not os.path.isabs(output):
        return "relative path"
    parent = os.path.dirname(output)
    if parent == "/":
        return "the directory is the root (empty variable?)"
    if not os.path.isdir(parent):
        return f"directory does not exist: {parent}"
    return None


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4) or argv[0] != "--name":
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 3
    name, output = argv[1], argv[2]
    problem = _invalid_output(output)
    if problem:
        print(f"invalid output: {output} ({problem})", file=sys.stderr)
        return 3
    try:
        limit = float(argv[3]) if len(argv) == 4 else 570
    except ValueError:
        print(f"invalid time limit: {argv[3]}", file=sys.stderr)
        return 3
    deadline = time.monotonic() + limit
    while True:
        paths = transcripts_by_name(name)
        found = return_line(paths, output)
        if found:
            line, path = found
            print(line)
            print(worker_state(path))
            print(f"agent: {agent_id(path)}")
            return 0 if line.startswith("FIRE-DONE") else 1
        if time.monotonic() >= deadline:
            missing = "".join(f"\nagent: {agent_id(path)}" for path in paths) or " (worker not found)"
            print(f"no return line for {output} from {name}{missing}", file=sys.stderr)
            return 2
        time.sleep(min(interval(), max(0.0, deadline - time.monotonic())))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
