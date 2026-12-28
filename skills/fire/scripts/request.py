#!/usr/bin/env python3
"""Assembles and checks the request to a worker against the current `run.md`, before sending it.

Usage: python3 request.py assemble <run_dir> <Role> [--gate <gate>] [--variant retry|reask|gate] [--note -|<file>]
       python3 request.py <run_dir> <request file>

`assemble` writes the whole request from the template in `skills/fire/requests/` and the run files (`assemble.py`), with
the text of `--note` (standard input with `-`) in its own section, and checks it as described below.
The Pilot requires `--gate contract|limit|decision|review-NN`, the open gate.
Exits with 0 (`ok` and `send:`), 1 (what to fix, with the file written and no note) or 2 (wrong usage).

The second form only checks a request already written.

The file must be at `<run_dir>/requests/<lowercase role>-rNN.md`, NN being the round in `run.md`
(`critic-rN.md`, with the contract's N; `reviewer-NN.md`, with the NN of `await Reviewer review-NN` in `next action`;
`pilot-NN.md`, with the NN of the next free `pilot-NN.md`); the file takes `-retry` (Developer, Critic and Reviewer)
or `-reask` (QA) before `.md` if and only if `output:` is the repeated request (`round-NN-build-retry.md`,
`round-NN-qa-reask.md`, `contract-rN-critique-retry.md`, `review-NN-retry.md`).

A `criteria:` with a literal `<output>` is checked with the value of `output:` in its place, and the missing literal
paragraphs (`Work only in` and, with `execution_authorization: contract`, the role's authorization) are appended; the
file is only rewritten with these changes when the request passes, and then the output starts with
`rewritten with <changes>: send the file text as it is now`, for the host that sends the request text. The literal
authorization of another role in the request is refused.

Exits with 0 and prints `ok` when the request matches the run, followed by `send: <path>`, the file the worker reads:
for the Developer, the copy the script writes to `<inputs>/request-<file name>` (it never receives a `<run_dir>` path);
for QA, the file itself. With 0, also writes `- <ISO> request <file without .md>: request.py 0` to `## Notes` of
`run.md`, once per file. With 1, one line per problem, no copy and no note; with 2, wrong usage, unreadable `run.md` or
a role other than Planner, Probe, Developer, QA, Critic, Reviewer and Pilot."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inputs import EXPECTATION_ID, split_contract  # noqa: E402
import final  # noqa: E402
import project  # noqa: E402
import record  # noqa: E402
from retro import items  # noqa: E402

ROLES = ("Planner", "Probe", "Developer", "QA", "Critic", "Reviewer", "Pilot")
WITH_WORKTREE = ("Developer", "QA")  # receive `Work only in`, authorization and obstacles
NO_RUN_DIR = ("Planner", "Critic", "Pilot")  # `directory:` is the run_dir; the others work in the worktree
WITH_COMMIT = ("QA", "Reviewer")
REQUIRED = ("role", "run", "phase", "round", "contract", "directory", "output", "criteria")
WORK_ONLY = (
    "Work only in `directory:`: enter it before any command and use `git -C <directory>`. "
    "Edit and create files only by absolute path inside `directory:`; an editing tool may "
    "resolve a relative path outside it. The main checkout (`repository` in `run.md`) is read-only: "
    "do not edit, stage or commit in it."
)
AUTHORIZATION = {
    "Developer": "In this run the human authorized build, tests and local commits in this worktree; "
                   "this overrides the `AGENTS.md` prohibition for this request only.",
    "QA": "In this run the human authorized build and tests in this worktree; "
          "this overrides the `AGENTS.md` prohibition for this request only.",
}
RUN_FIELD = re.compile(r"- ([^:]+): (.*)")
REQUEST_FIELD = re.compile(r"([^:\s][^:]*): (.*)")
CONTRACT = re.compile(r"\bcontract-r\d+\.md\b")
RUN_ID_IN_PATH = re.compile(r"(?:\.fire-inputs-|/)(\d{8}T\d{6}Z)\b")
PLACEHOLDER = re.compile(r"(?<!\$)\{[A-Z][A-Z0-9_]*\}|<[^<>\n]* (?:do perfil|from the profile)>")
ROOTS = re.compile(r"roots: .*FIRE_WORKTREE_ROOT=(\S+)")
REQUESTED_REVIEW = re.compile(r"await Reviewer review-(\d+)(?: \((?:full|fix review-(\d+))\))?")
REPORTS = {"Developer": re.compile(r"round-(\d+)-build(-retry)?\.md"),
              "QA": re.compile(r"round-(\d+)-qa(-reask)?\.md")}
MAX_OBSTACLES = 10


class Usage(Exception):
    pass


def read_run(run_dir: Path) -> tuple[dict[str, str], str]:
    path = run_dir / "run.md"
    if not path.is_file():
        raise Usage(f"missing run.md: {path}")
    text = path.read_text(encoding="utf-8")
    fields: dict[str, str] = {}
    for line in text.split("\n## ", 1)[0].splitlines():
        if match := RUN_FIELD.fullmatch(line.strip()):
            fields.setdefault(match[1].strip(), match[2].strip())
    return fields, text


def read_request(text: str) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    problems: list[str] = []
    for line in text.split("\n\n", 1)[0].splitlines():
        match = REQUEST_FIELD.fullmatch(line.strip())
        if match is None:
            problems.append(f"unrecognized field line: {line!r}")
            continue
        name, value = match[1].strip(), match[2].strip()
        if name in fields and fields[name] != value:
            problems.append(f"{name}: conflicting values ({fields[name]!r} and {value!r})")
        fields.setdefault(name, value)
    return fields, problems


def next_pilot(run_dir: Path) -> str:
    """`NN` of the next free `pilot-NN.md` in `run_dir`, from `01`."""
    numbers = [int(c[1]) for p in run_dir.glob("pilot-*.md") if (c := re.fullmatch(r"pilot-(\d+)\.md", p.name))]
    return f"{max(numbers, default=0) + 1:02d}"


def inputs_folder(run: dict[str, str], run_md: str) -> Path:
    """`<inputs>`: `<FIRE_WORKTREE_ROOT>/.fire-inputs-<RUN_ID>`, with the root from the `roots:` note of `run.md`."""
    root = ROOTS.search(run_md)
    return Path(root[1] if root else Path(run.get("worktree", "")).parent) / f".fire-inputs-{run.get('run', '')}"


def obstacles(run_dir: Path, role: str, run: dict[str, str]) -> tuple[list[str], int]:
    """Obstacles from the rounds before the current one, same role: (lines, discarded).
    Left out, but counted, is a line that `check` would refuse in the request (another contract, placeholder, path of
    another run) and, for the Developer, one that cites an `## Expectations` ID or the `run_dir`."""
    round_nn = run.get("round", "")
    if not round_nn.isdigit():
        raise Usage(f"unreadable current round in run.md: {round_nn!r}")
    contract = run_dir / run.get("contract", "")
    private_items = split_contract(contract.read_text(encoding="utf-8"))[1] if contract.is_file() else set()
    views: list[str] = []
    for number, file in sorted(final.latest(run_dir, "round", REPORTS[role]).items(),
                                  key=lambda pair: -int(pair[0])):
        if int(number) < int(round_nn):
            try:
                text = file.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Usage(f"unreadable report (not UTF-8): {file}") from None
            for item in items(final.section(text, "Obstacles")):
                if not (item.lower().startswith("none") and "→" not in item) and item not in views:
                    views.append(item)

    def refused(item: str) -> bool:
        return bool(set(CONTRACT.findall(item)) - {run.get("contract")} or PLACEHOLDER.search(item)
                    or set(RUN_ID_IN_PATH.findall(item)) - {run.get("run")}
                    or role == "Developer" and (str(run_dir) in item
                                                   or private_items.intersection(EXPECTATION_ID.findall(item))))
    kept = [i for i in views if not refused(i)]
    return kept[:MAX_OBSTACLES], len(views) - len(kept)


def check(run_dir: Path, text: str, file: Path | None = None) -> list[str]:
    run, run_md = read_run(run_dir)
    request_doc, problems = read_request(text)
    role = request_doc.get("role")
    if role not in ROLES:
        raise Usage(f"role out of scope: {role!r} (only {', '.join(ROLES)})")

    for field in REQUIRED + (("commit",) if role in WITH_COMMIT else ()):
        if field not in request_doc:
            problems.append(f"{field}: missing")
    if role == "Developer" and "commit" in request_doc:
        problems.append("commit: only the request to QA and Reviewer carries a commit")

    for field, no_run in (("run", "run"), ("phase", "phase"), ("round", "round"),
                          ("contract", "contract")) + ((("directory", "worktree"),) if role not in NO_RUN_DIR else ()):
        if field in request_doc and request_doc[field] != run.get(no_run):
            problems.append(f"{field}: {request_doc[field]!r}, run.md has {no_run} {run.get(no_run)!r}")
    if role in NO_RUN_DIR and request_doc.get("directory", str(run_dir)) != str(run_dir):
        problems.append(f"directory: {request_doc['directory']!r}, the {role} works in {str(run_dir)!r}")

    execution, round_nn, worktree = run.get("run", ""), run.get("round", ""), run.get("worktree", "")
    if role == "Developer":
        inputs_dir = inputs_folder(run, run_md)
        expected_items = [inputs_dir / f"round-{round_nn}-build{s}.md" for s in ("", "-retry")]
        expected_items += [inputs_dir / f"gate-r{round_nn}-fix-{k}.md" for k in (1, 2)]
    elif role == "QA":
        expected_items = [run_dir / f"round-{round_nn}-qa{s}.md" for s in ("", "-reask")]
    elif role == "Planner":
        expected_items = [run_dir / run.get("contract", "")]
    elif role == "Critic":
        expected_items = [run_dir / f"{Path(run.get('contract', '')).stem}-critique{s}.md" for s in ("", "-retry")]
    elif role == "Reviewer":
        requested = REQUESTED_REVIEW.search(run.get("next action", ""))
        expected_items = [run_dir / f"review-{requested[1] if requested else 'NN'}{s}.md" for s in ("", "-retry")]
    elif role == "Pilot":
        expected_items = [run_dir / f"pilot-{next_pilot(run_dir)}.md"]
    else:
        expected_items = [run_dir / "probe.md"]
    output = request_doc.get("output")
    if output is not None and output not in map(str, expected_items):
        problems.append(f"output: {output!r}, expected {' or '.join(map(str, expected_items))}")
    if output and "criteria" in request_doc and f"FIRE-DONE {output}" not in request_doc["criteria"]:
        problems.append("criteria: does not cite FIRE-DONE with the output")

    if role in WITH_WORKTREE:
        suffix = {"Developer": "-retry", "QA": "-reask"}[role]
        redone = output is not None and Path(output).name == f"round-{round_nn}-{'build' if role == 'Developer' else 'qa'}{suffix}.md"
        name = f"{role.lower()}-r{round_nn}{suffix if redone else ''}.md"
        if fix := re.fullmatch(rf"gate-r{round_nn}-fix-(\d)\.md", Path(output or "").name):
            redone, name = True, f"developer-r{round_nn}-gate-{fix[1]}.md"  # without the round obstacles
    elif role == "Planner":
        redone = file is not None and file.stem.endswith("-retry")
        number = re.fullmatch(r"contract-r(\d+)\.md", run.get("contract", ""))
        name = f"planner-r{number[1] if number else '?'}{'-retry' if redone else ''}.md"
    elif role in ("Critic", "Reviewer"):
        redone = output == str(expected_items[1])
        number = re.search(r"-r?(\d+)(?:-critique)?\.md$", expected_items[0].name)
        name = f"{'critic-r' if role == 'Critic' else 'reviewer-'}{number[1] if number else '?'}{'-retry' if redone else ''}.md"
    elif role == "Pilot":
        redone, name = False, expected_items[0].name
    else:
        redone, name = False, "probe.md"
    if file is not None:
        expected = run_dir / "requests" / name
        if file.resolve() != expected.resolve():
            problems.append(f"file: {str(file)!r}, expected {str(expected)!r} (output: {output!r})")

    if role in WITH_COMMIT and "commit" in request_doc and worktree:
        head = subprocess.run(["git", "-C", worktree, "rev-parse", "HEAD"],
                              capture_output=True, text=True)
        if head.returncode != 0:
            problems.append(f"commit: unreadable HEAD in {worktree}")
        elif request_doc["commit"] != head.stdout.strip():
            problems.append(f"commit: {request_doc['commit']!r}, worktree HEAD is {head.stdout.strip()!r}")

    allowed = {run.get("contract")}
    if role in ("Planner", "Pilot") and (number := re.fullmatch(r"contract-r(\d+)\.md", run.get("contract", ""))) \
            and int(number[1]) > 1:
        allowed.update(f"contract-r{k}.md" for k in range(1, int(number[1])))
    for cited in sorted(set(CONTRACT.findall(text)) - allowed):
        problems.append(f"cited contract is not the one in force: {cited}")
    for cited in sorted(set(RUN_ID_IN_PATH.findall(text)) - {execution}):
        problems.append(f"path of another run: {cited}")
    if role == "Developer" and str(run_dir) in text:
        problems.append("the request to the Developer cites the run_dir")
    contract = run_dir / run.get("contract", "")
    if role == "Developer" and contract.is_file():
        _, private_items = split_contract(contract.read_text(encoding="utf-8"))
        if cited_items := sorted(private_items.intersection(EXPECTATION_ID.findall(text)),
                             key=lambda i: int(i[1:])):
            problems.append(f"the request to the Developer cites an Expectations ID: {', '.join(cited_items)}")
    if role in WITH_WORKTREE and not redone:  # retry and reask go to a worker that already received the obstacles
        for line in obstacles(run_dir, role, run)[0]:
            if line not in text:
                problems.append(f"missing obstacle from a previous round: {line}")
    for mark in sorted(set(PLACEHOLDER.findall(text))):
        problems.append(f"unreplaced placeholder: {mark}")

    project_name = run_dir / "project.md"
    if role in WITH_WORKTREE and WORK_ONLY not in text:
        problems.append("missing the literal paragraph 'Work only in `directory:`'")
    if role in WITH_WORKTREE and project_name.is_file() \
            and project.load(project_name).get("execution_authorization") == "contract" and AUTHORIZATION[role] not in text:
        problems.append("missing the literal execution authorization of the role")
    for other in WITH_WORKTREE:
        if other != role and AUTHORIZATION[other] in text:
            problems.append(f"literal authorization of another role: {other}")
    return problems


def write_atomic(path: Path, data: bytes) -> None:
    """Writes `data` to a temporary file next to `path` and swaps it in with `os.replace`: a crash midway leaves no
    truncated request."""
    temp = path.with_name(path.name + ".tmp")
    with temp.open("wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temp, path)


def send(run_dir: Path, file: Path) -> Path:
    """The file the worker reads. The Developer's goes to `<inputs>`, outside `run_dir`; QA's stays where it is."""
    if not file.name.startswith("developer-"):
        return file.resolve()
    run, run_md = read_run(run_dir)
    copied = inputs_folder(run, run_md) / f"request-{file.name}"
    copied.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(copied, file.read_bytes())
    return copied


def complete_output(text: str) -> str:
    """Replaces each `<output>` in the header's `criteria:` line with the value of `output:`; without it, no change."""
    header, separator, body = text.partition("\n\n")
    lines = header.split("\n")
    fields = [REQUEST_FIELD.fullmatch(line.strip()) for line in lines]
    output = next((c[2].strip() for c in fields if c and c[1].strip() == "output"), "")
    if not output:
        return text
    lines = [line.replace("<output>", output) if c and c[1].strip() == "criteria" else line
              for line, c in zip(lines, fields)]
    return "\n".join(lines) + separator + body


def complete_literals(run_dir: Path, text: str) -> str:
    """Appends the literal paragraphs missing from a Developer or QA request; the rest stays as is."""
    role = read_request(text)[0].get("role")
    if role not in WITH_WORKTREE:
        return text
    missing = [] if WORK_ONLY in text else [WORK_ONLY]
    project_name = run_dir / "project.md"
    if project_name.is_file() and project.load(project_name).get("execution_authorization") == "contract" \
            and AUTHORIZATION[role] not in text:
        missing.append(AUTHORIZATION[role])
    if not missing:
        return text
    return text.rstrip("\n") + "".join(f"\n\n{literal}" for literal in missing) + "\n"


def _cli_assemble(argv: list[str]) -> int:
    import argparse
    import assemble
    uses = (Usage, assemble.request.Usage)  # as a script, this module is `__main__` and assemble imports another `request`
    reader = argparse.ArgumentParser(prog="request.py assemble")
    reader.add_argument("run_dir", type=Path)
    reader.add_argument("role")
    reader.add_argument("--gate")
    reader.add_argument("--variant", choices=("retry", "reask", "gate"))
    reader.add_argument("--note")
    args = reader.parse_args(argv)
    try:
        note = None if args.note is None else (sys.stdin.read() if args.note == "-"
                                               else Path(args.note).read_text(encoding="utf-8"))
        file = assemble.assemble_request(args.run_dir, args.role, args.variant, note, args.gate)
        problems = check(args.run_dir, file.read_text(encoding="utf-8"), file)
        submission = None if problems else send(args.run_dir, file)
        if submission:
            record.add_note(args.run_dir, f"request {file.stem}: request.py 0", once=True)
    except assemble.Missing as missing_item:
        print(missing_item)
        return 1
    except (*uses, OSError, ValueError, project.InvalidProfile) as error:
        print(error, file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if submission:
        print(f"ok\nsend: {submission}")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["assemble"]:
        return _cli_assemble(argv[1:])
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    run_dir, file = Path(argv[0]), Path(argv[1])
    try:
        text = file.read_text(encoding="utf-8")
        with_output = complete_output(text)
        new = complete_literals(run_dir, with_output)
        problems = check(run_dir, new, file)
        rewritten = (["<output> in criteria"] if with_output != text else []) + [
            name for name, literal in [("Work only in paragraph", WORK_ONLY)]
            + [(f"{role} authorization", AUTHORIZATION[role]) for role in WITH_WORKTREE]
            if literal in new and literal not in text]
        if not problems and new != text:
            write_atomic(file, new.encode("utf-8"))
        submission = None if problems else send(run_dir, file)
        if submission:
            record.add_note(run_dir, f"request {file.stem}: request.py 0", once=True)
    except (Usage, OSError, ValueError, project.InvalidProfile) as error:
        print(error, file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if submission and rewritten:
        print(f"rewritten with {', '.join(rewritten)}: send the file text as it is now")
    if submission:
        print(f"ok\nsend: {submission}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
