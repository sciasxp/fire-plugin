#!/usr/bin/env python3
"""Collects the task from a source, creates the run folder and writes `ticket.md`. Only reads the source.

Usage: python3 collect.py <source> [<ref>] --fire-out <dir> [--run-id <RUN_ID>] [--cwd <repository>] [--type <type>]
  text            the task comes from standard input; the first line is the title
  file <path>     Markdown or text; the title is the first `# ` or the first line
  github <ref>    issue number or URL, through `gh`, in the repository of --cwd
  gitlab <ref>    issue number or URL, through `glab`, in the repository of --cwd

The identifier is `GH-<n>`, `GL-<n>`, the key at the start of the title (`PROJ-12 ...`) or, without a key, the title slug.
Without --run-id, the RUN_ID is the current UTC time.

`type` is `Bug` when an issue label has the word bug, or the one from --type; otherwise `-`.

Creates `<fire-out>/<ticket>/<RUN_ID>/` with `evidence/` and `ticket.md` and prints `ticket:`, `key:` (`yes` or `no`),
`slug:`, `title:`, `type:` and `run_dir:`. Jira does not go through here: the session integration reads it.

Exits with 0; with 2, creating nothing, if the source does not answer, the task has no title or the folder already
exists, and prints `reason: <text>` to stdout. A usage error exits with 1."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

KEY = re.compile(r"([A-Z][A-Z0-9]*-[0-9]+):?\s+(\S.*)")
RUN_ID = re.compile(r"\d{8}T\d{6}Z")
BUG = re.compile(r"\bbug\b", re.I)
IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img\b[^>]*?\bsrc=[\"']([^\"']+)", re.I)
PER_PAGE = 100


class Failure(Exception):
    pass


def slug(title: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:40].rstrip("-") or "ticket"


def _json(command: list[str], cwd: Path):
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Failure(f"{command[0]}: {error}") from error
    if result.returncode != 0:
        raise Failure(f"{command[0]} exited with {result.returncode}: {' '.join(result.stderr.split()) or '-'}")
    try:
        return json.loads(result.stdout)
    except ValueError as error:
        raise Failure(f"{command[0]} did not return JSON: {error}") from error


def _title_and_body(text: str) -> tuple[str, str]:
    lines = text.strip().splitlines()
    if not lines:
        raise Failure("empty task")
    index = next((i for i, line in enumerate(lines) if line.startswith("# ")), 0)
    return lines[index].removeprefix("# ").strip(), "\n".join(lines[:index] + lines[index + 1:]).strip()


def from_text(text: str, source: str) -> dict:
    title, body = _title_and_body(text)
    match = KEY.fullmatch(title)
    return {"source": source, "key": match[1] if match else None, "title": match[2] if match else title,
            "body": body, "labels": [], "comments": [], "notes": []}


def from_github(ref: str, cwd: Path) -> dict:
    if not re.fullmatch(r"#?\d+|https://[^\s/]+/[^\s/]+/[^\s/]+/issues/\d+", ref):
        raise Failure(f"unreadable GitHub issue: {ref!r} (number or URL)")
    read_text = _json(["gh", "issue", "view", ref.lstrip("#"), "--json", "number,title,body,labels,comments,url"], cwd)
    return {"source": f"github {read_text['url']}", "key": f"GH-{read_text['number']}", "title": read_text["title"],
            "body": read_text.get("body") or "", "labels": [e["name"] for e in read_text.get("labels") or []],
            "comments": [((c.get("author") or {}).get("login") or "-", c.get("createdAt") or "-", c.get("body") or "")
                            for c in read_text.get("comments") or []], "notes": []}


def from_gitlab(ref: str, cwd: Path) -> dict:
    host, project_name = [], ":id"
    if match := re.fullmatch(r"https://[^\s?#]+?/(?:-/)?issues/(\d+)", ref):
        url = urlsplit(ref)
        host = ["--hostname", url.netloc]
        project_name, number = quote(re.sub(r"/(?:-/)?issues/\d+$", "", url.path).strip("/"), safe=""), match[1]
    elif re.fullmatch(r"#?\d+", ref):
        number = ref.lstrip("#")
    else:
        raise Failure(f"unreadable GitLab issue: {ref!r} (number or URL)")
    path = f"projects/{project_name}/issues/{number}"
    read_text = _json(["glab", "api", *host, path], cwd)
    notes = _json(["glab", "api", *host, f"{path}/notes?per_page={PER_PAGE}&sort=asc"], cwd)
    return {"source": f"gitlab {read_text['web_url']}", "key": f"GL-{read_text['iid']}", "title": read_text["title"],
            "body": read_text.get("description") or "", "labels": read_text.get("labels") or [],
            "comments": [((n.get("author") or {}).get("username") or "-", n.get("created_at") or "-", n.get("body") or "")
                            for n in notes if not n.get("system")],
            "notes": [f"comments beyond the first {PER_PAGE} (unavailable)"] if len(notes) == PER_PAGE else []}


def assemble_request(task: dict, ticket: str, title: str, kind: str) -> str:
    texts = [task["body"], *(body for _, _, body in task["comments"])]
    images = [a or b for text in texts for a, b in IMAGE.findall(text)]
    attachments = [*(f"{image} (unavailable)" for image in dict.fromkeys(images)), *task["notes"]]
    comments = "\n\n".join(f"### {author} at {when}\n{body.strip()}" for author, when, body in task["comments"])
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"- source: {task['source']}\n- collected: {now}\n- type: {kind}\n# {ticket} {title}\n"
            f"## Description\n{task['body'].strip() or '-'}\n## Comments\n{comments or '-'}\n"
            f"## Attachments\n" + ("\n".join(f"- {a}" for a in attachments) or "-") + "\n")


def collect_task(origin_ref: str, ref: str | None, cwd: Path) -> dict:
    if origin_ref == "text":
        return from_text(sys.stdin.read(), "text")
    if origin_ref == "file":
        path = Path(ref).expanduser().resolve()
        try:
            return from_text(path.read_text(encoding="utf-8"), f"file {path}")
        except (OSError, UnicodeDecodeError) as error:
            raise Failure(f"{path}: {error}") from error
    try:
        return (from_github if origin_ref == "github" else from_gitlab)(ref, cwd)
    except (KeyError, TypeError, AttributeError) as error:
        raise Failure(f"response from {origin_ref} not in the expected format: {error!r}") from error


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Collects the task and creates the run folder.")
    parser.add_argument("origin_ref", choices=("text", "file", "github", "gitlab"))
    parser.add_argument("ref", nargs="?")
    parser.add_argument("--fire-out", type=Path, required=True)
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    parser.add_argument("--type")
    try:
        args = parser.parse_args(argv)
        if (args.origin_ref == "text") != (args.ref is None):
            parser.error("ref is required for file, github and gitlab, and does not apply to text")
        if not RUN_ID.fullmatch(args.run_id):
            parser.error("--run-id must be YYYYMMDDTHHMMSSZ")
    except SystemExit as output:
        return 1 if output.code else 0
    try:
        task = collect_task(args.origin_ref, args.ref, args.cwd)
        title = " ".join(task["title"].split())
        if not title:
            raise Failure("task without a title")
        name = slug(title)
        ticket = task["key"] or name
        kind = " ".join((args.type or "").split()) or ("Bug" if any(BUG.search(e) for e in task["labels"]) else "-")
        run_dir = args.fire_out.expanduser().resolve() / ticket / args.run_id
        text = assemble_request(task, ticket, title, kind)
        run_dir.parent.mkdir(parents=True, exist_ok=True)
        run_dir.mkdir()
        (run_dir / "evidence").mkdir()
        (run_dir / "ticket.md").write_text(text, encoding="utf-8")
    except FileExistsError as error:
        print(f"reason: {error.filename} already exists; use another RUN_ID")
        return 2
    except (Failure, OSError) as error:
        print(f"reason: {error}")
        return 2
    print(f"ticket: {ticket}\nkey: {'yes' if task['key'] else 'no'}\nslug: {name}\ntitle: {title}\n"
          f"type: {kind}\nrun_dir: {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
