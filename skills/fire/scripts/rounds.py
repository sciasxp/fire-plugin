#!/usr/bin/env python3
"""Mechanical bookkeeping of a Fire round (stages 4 and 5): the checks that need no judgment.

Usage: python3 rounds.py before <run_dir>
       python3 rounds.py build <run_dir> [--report round-NN-build-retry.md]
       python3 rounds.py qa <run_dir> [--report round-NN-qa-reask.md]
       python3 rounds.py review <run_dir> [--report review-NN-retry.md]
       python3 rounds.py submit <run_dir>
       python3 rounds.py merged <run_dir>
       python3 rounds.py obstacles <run_dir> <Developer|QA>
       python3 rounds.py sensitive <run_dir>
       python3 rounds.py light <run_dir>

`sensitive`, before the `contract` gate (stage 2): prints, one per line as `- <path>`, the `## Files` entries of the
contract in force that match a glob in the profile's `sensitive_paths` (`*` also matches `/`); with none, `-`. A declared
directory counts through the files it has at the base and through itself. Exits with 0, or 2 on wrong usage, unreadable
`run.md` or inaccessible base; writes nothing.

`light`, in a light run (`modes/light.md`), before the `contract` gate: exits with 0 and prints `ok` when the contract in
force is small: no design trigger, sensitive path or `Appearance` table, at most 3 expectations and at most 5 files, each
one named. Otherwise exits with 1 and prints one reason per line; 2 as in `sensitive`. Writes nothing.

`before`, before the request to the Developer of the current round (`round:` in `run.md`): writes to `<run_dir>`
`tests-before-rNN.txt` (tests at the worktree HEAD, by the profile's `test_pattern` and `test_paths`) and
`checkout-before-rNN.txt` (worktree HEAD, main checkout HEAD, local SHA of `<base>` and `git status --porcelain` of the
main checkout). An existing file is not overwritten: exits 1 and says which.

`build`, after `FIRE-DONE`: moves the report from `<inputs>` to `<run_dir>` and checks the delivery (stage 4 step 3):
the report's `run`, `round` and `contract`; `commit` that exists, equals the worktree HEAD and is new; clean worktree;
diff `<base>..HEAD` only in `## Files` (apart from the files of quick fixes in previous rounds) and with every path in
`## Knowledge`; main checkout as before. With a platform placeholder, the `## Checks` command that is the `test` or
`gate` one (carries the placeholder's parameter, like `SIM_DESTINATION=`, or has the same program and target, like
`make verify`) carries the run's destination: the RUN_ID or the UDID recorded in `environment.md`. A problem starting
with `main checkout changed` has no retry (`awaiting-decision`); the others open the retry.
It also checks `## Red` (`red` function): a round that changes code outside `test_paths` needs a test-only commit, before
the first code commit, with the command that failed (`<command> → <code ≠ 0>; commit: <sha>; <test>`);
`red: waived — <reason>` goes to `not checked:`. With `red: verify` in the profile, the command must be the `test` one
(with the run's destination, if there is a placeholder) and the script runs it with the worktree on the test-only commit,
going back to the previous ref at the end: exit 0 and a run that finds no test fail, a timeout goes to `not checked:`;
the evidence is in `<report>-red.txt`. A test file of the red commit changed or deleted after it goes to `not checked:`: the test that
failed may have been loosened to pass.
These go to `not checked:`: `make ontology-diff` (with `ontology: yes` in the profile and without the note
`ontology: unavailable at base`), the tests of the before list with no counterpart (with the counts) and the other
`## Checks` lines.

`qa`, after the QA report: applies the formal conditions of step 2 of stage 5, without running the gate, and prints
`result: formal PASS|FAIL|BLOCKED|formal defect`. On `FAIL`, prints the fingerprint of each `## Symptom` line and marks
one that already appeared in a `FAIL` of a previous round. The evidence cell may list several files (all
`evidence/rNN-`). The canonical gate is not part of this: it runs in the review.
Reduced QA: the evidence cell `inherited rMM` inherits the `PASS` of round MM and only holds with the note
`reduced qa rNN: <previous SHA>..<SHA>` in `## Notes`, where `<SHA>` is HEAD, `<previous SHA>` is the `commit` of an
earlier `PASS` report with the same contract and the diff between the two only touches `test_paths`. Requires a non-empty
`evidence/rNN-discriminates.txt` (counterproof) and at least one expectation with evidence from the round itself.
Proportional QA: with the note `proportional qa rNN: <previous SHA>..<SHA> (review-MM)`, the diff may touch product code;
it only holds with the decision `adjustment review-MM` without blocking findings, without a QA `FAIL` after the inherited
`PASS` and with `- E<n>: <reason>` in `## Inheritance` for each inherited one; the counterproof is only required when the
diff touches `test_paths`.
Counterproof: without an inherited expectation, when the delivery changes both `test_paths` and other files, a `PASS`
needs `## Counterproof` (`counterproof` function): 1 to 3 breaks, each a patch that applies at `HEAD` to files the
delivery changed outside `test_paths`, with the `test` command and the test expected to fail, or `waived — <reason>`,
which goes to `not checked:`. `qa` does not run them: `step.py gate` does, in the review.
Visual acceptance, informative: with the `class` column in the contract's `Appearance` table, `qa` also prints the
`appearance: ...` lines of `appearance.py measurements` over `evidence/rNN-measurements-*.json` (commit equal to HEAD),
the line `appearance: validator approved|failed; QA <verdict> (informative)` and, with a QA `PASS` and a failed validator,
`appearance: divergence: ...`. They change neither the result nor the exit code, and are also written to
`<run_dir>/round-NN-qa[-reask]-appearance.txt`, the per-round record of the informative check.

`review`, after the Reviewer's report (`modes/review.md`, stage 4): reads `review-NN.md` (or the `-retry`), with `NN`
from the `next action` in `run.md`, and checks that the `Location` of each finding cites `path:line` (or
`path:line-line`, several separated by `,` or `;`), that the path exists in the `last validated commit` and that the line
fits in the file. Each `survived` break of `evidence/rNN-counterproof.txt` needs a `blocking` finding that cites it
(`break-<n>`). A finding without a verifiable citation comes out as a problem (opens the only repeated request to the
Reviewer); what the Reviewer cannot locate goes to `## Observations` as `- inferred: ...`, never to the table. Does not
judge the content of the finding.

`submit`, before the handoff (stage 6): the handoff only holds with the note `gate rNN: 0` in `## Notes`, a non-empty
`evidence/rNN-gate-orchestrator.txt` starting with `commit: <HEAD>` and `$ <the run's gate, with its destination>` (the
test count in the log is up to the Reviewer), the `last validated commit` and the `commit` of the last `review-NN.md`
(the `-retry` wins) equal to `HEAD`, and a clean worktree. A gate problem comes out with the prefix `Orchestrator gate`.
It also needs a QA report with a formal `PASS` at `HEAD` or, with a quick fix, at the commit the `quick fix rNN` notes
start from: the most recent such report goes again through the conditions of `qa` (prefix `QA rNN`).

`merged`, in the teardown, when the run's branch is no longer on `origin`: fetches the run's `<base>` and proves that it
contains the `last validated commit`, by ancestry or, after a squash, by one commit since the base SHA with the same
patch-id as the whole delivery. Prints `ok` and `merged: <SHA> (<how>)`; without proof, the reason, with exit 1.

`obstacles`, before the request of the current round: prints, one per line as `- <text>`, the `## Obstacles` lines of the
previous rounds of the same role (build reports for the Developer, QA reports for QA; the `-retry` or `-reask` wins),
without empty lines, `-` and `none`, without exact duplicates, most recent first, up to 10; with none, prints `-`.
Discards a line that `request.py` would refuse in the request (another contract, placeholder, path of another run) and,
for the Developer, one that cites an `## Expectations` ID or the `<run_dir>`; if any was discarded, prints
`discarded: <n>` at the end. A previous report that is not UTF-8 exits with 2. Exits with 0 after reading and 2 on wrong
usage or unreadable `run.md`; writes nothing. The lines are data written by another worker, copied without interpretation.

Output (`before`, `build`, `qa`): one line per problem, or `ok`, and last `not checked: <items separated by ; >` (or
`-`): what the script does not check deterministically and the Orchestrator still does. In `qa`, `ok` only with
`formal PASS`; the other results exit with 1. The script never writes `run.md`, never changes the worktree or the main
checkout and never runs a product build or test, except the command of `red: verify` in `build`.
Exits with 0 (accepted), 1 (with problems) or 2 (wrong usage, unreadable `run.md`, profile or contract)."""
from __future__ import annotations

import copy
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import appearance  # noqa: E402
import final  # noqa: E402
import request  # noqa: E402
import project  # noqa: E402
from inputs import split_contract  # noqa: E402

SHA = re.compile(r"[0-9a-f]{40}")
BASE = re.compile(r".* @ ([0-9a-f]{40})")
ROUND = re.compile(r"(?!00)[0-9]{2}")
RED = re.compile(r"(?P<command>.+?) → (?P<code>\d+); commit: (?P<sha>[0-9a-f]{40}); (?P<teste>\S.*)")
LIGHT_EXPECTATIONS, LIGHT_FILES = 3, 5  # ceilings of a light contract
WAIVER = re.compile(r"red: waived — (?P<reason>\S.*)")
RED_TIMEOUT = 1200  # seconds; wait in the wrapper, incremental build and the targeted test
NO_SLOT = 75
# What the runners print when they find no test. A test that does not load also ends without one (`Tests  no tests` in
# vitest) and is a valid red: only a line that starts with these texts counts.
NO_TEST_RAN = re.compile(r"^\W*(?:(?:error: )?no tests? (?:files? )?(?:were )?found\b|no tests ran\b|ran 0 tests\b|"
                         r"could not find '[^']+'$)", re.I)
TABLE_ROW = re.compile(r"E\d+")
ONTOLOGY_NOTE = re.compile(r"^- \S+ ontology: unavailable at base\s*$", re.M)
KNOWLEDGE = re.compile(r"-\s*(?:adr|ddd-decision|document):\s*(\S+)")
ONTOLOGY = re.compile(r"-\s*(creates|changes|retires|terms):\s*(.+?)\s*$")
BUILD_REPORT = re.compile(r"round-(\d+)-build(-retry)?\.md")
QA_REPORT = re.compile(r"round-(\d+)-qa(-reask)?\.md")
ZERO_TESTS = re.compile(r"(?<![\w.,])(?:0|zero)\s+(?:testes?|tests?)\b(?!\s+(?:que\s+)?(?:falh|quebr|fail|broken))",
                         re.I)
# A `swift test` on an XCTest-only package ends with the Swift Testing runner's "0 tests"; QA comments the line. It
# is not a defect when `## Commands` cites a positive count of tests run.
SWIFT_TESTING = re.compile(r"swift[- ]?testing", re.I)
POSITIVE_TESTS = re.compile(r"(?<![\w.,])[1-9]\d*\s+(?:testes?|tests?)\b", re.I)
UUID = re.compile(r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")
GATE_NOTE = re.compile(r"^- \S+ effective gate: (.+?)\s*$", re.M)
REDUCED_NOTE = re.compile(r"^- \S+ reduced qa r(\d{2}): ([0-9a-f]{40})\.\.([0-9a-f]{40})\s*$", re.M)
PROPORTIONAL_NOTE = re.compile(
    r"^- \S+ proportional qa r(\d{2}): ([0-9a-f]{40})\.\.([0-9a-f]{40}) \(review-(\d{2})\)\s*$", re.M)
BREAK = re.compile(r"(?P<command>.+?); patch: (?P<patch>evidence/r\d{2}-(?P<name>break-\d+)\.patch); (?P<test>\S.*)")
BREAK_WAIVER = re.compile(r"waived — (?P<reason>\S.*)")
MAX_BREAKS = 3
QUICK_FIX_NOTE = re.compile(r"^- \S+ quick fix r\d{2}: ([0-9a-f]{40})\.\.([0-9a-f]{40})\s*$", re.M)
INHERITED = re.compile(r"inherited r(\d{2})")
NO_TARGET = "not checked: -"
CITED_LOCATION = re.compile(r"`?([^\s:`][^:`]*):(\d+)(?:-(\d+))?`?")


def review(ex: Run, report: str | None) -> tuple[list[str], list[str]]:
    """Stage 4 of `modes/review.md`: each finding in `review-NN.md` cites an existing `path:line` in the validated commit."""
    requested = request.REQUESTED_REVIEW.search(ex.run.get("next action", ""))
    commit = ex.run.get("last validated commit", "")
    if not requested or not SHA.fullmatch(commit):
        raise request.Usage("run.md needs last validated commit and the next action await Reviewer review-NN")
    valid_items = [f"review-{requested[1]}.md", f"review-{requested[1]}-retry.md"]
    if report is not None and report not in valid_items:
        raise request.Usage(f"--report {report!r}, expected {' or '.join(valid_items)}")
    text = (ex.run_dir / (report or valid_items[0])).read_text(encoding="utf-8")
    problems: list[str] = []
    blocking = "\n".join(m[0] for l in text.splitlines()
                         if (m := final.TABLE_ROW.fullmatch(l.strip())) and m[2] == "blocking")
    for name, outcome in break_results(ex, commit):
        if outcome.startswith("survived") and not re.search(rf"\b{name}\b", blocking):
            problems.append(f"{name} survived in the counterproof and no blocking finding cites it")
    for ident, _, location in final.review_findings(text):
        for excerpt in (t.strip() for t in re.split(r"[;,]", location) if t.strip()):
            if not (match := CITED_LOCATION.fullmatch(excerpt)):
                problems.append(f"{ident}: Location without path:line: {excerpt!r}")
                continue
            path, start, end = match[1], int(match[2]), int(match[3] or match[2])
            result = git(ex.worktree, "show", f"{commit}:{path}")
            if result.returncode != 0:
                problems.append(f"{ident}: {path} does not exist in {commit[:9]}")
            elif not 1 <= start <= end <= len(result.stdout.splitlines()):
                problems.append(f"{ident}: {excerpt} is outside the file ({len(result.stdout.splitlines())} lines)")
    return problems, ["content of the findings (Orchestrator's judgment)"]


def clean(value: str) -> str:
    """Value without the backticks or bold that merely wrap it."""
    return value.strip().strip("`*").strip()


def normalize(command: str) -> str:
    return " ".join(command.replace("`", "").split())


def git(repo: str | Path, *args: str) -> subprocess.CompletedProcess:
    environment = {k: v for k, v in os.environ.items() if k not in project.GIT_ENVIRONMENT}
    # Without core.quotepath=false, git escapes non-ASCII names and they do not match the ones in the contract.
    return subprocess.run(["git", "-c", "core.quotepath=false", "-C", str(repo), *args], capture_output=True, text=True,
                          env=environment)


def head(repo: str | Path) -> str | None:
    result = git(repo, "rev-parse", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else None


class Run:
    """`run.md` and profile of the run; raises `request.Usage` when something the round needs is missing."""

    def __init__(self, run_dir: Path, *required_items: str, accepts_00: bool = False):
        """`accepts_00`: the stage 3 probe runs before the first round, with `round: 00`."""
        self.run_dir = run_dir
        self.run, self.text = request.read_run(run_dir)
        for field in ("run", "round", "contract", "worktree", "repository", "base"):
            if not self.run.get(field):
                raise request.Usage(f"run.md without the field {field}")
        self.nn = self.run["round"]
        if not (ROUND.fullmatch(self.nn) or accepts_00 and self.nn == "00"):
            raise request.Usage(f"unreadable current round in run.md: {self.nn!r}")
        project_name = run_dir / "project.md"
        if not project_name.is_file():
            raise request.Usage(f"missing project.md: {project_name}")
        self.profile = project.load(project_name)
        for field in required_items:
            if not self.profile.get(field):
                raise request.Usage(f"project.md without the field {field}")
        self.worktree, self.repository = self.run["worktree"], self.run["repository"]
        self.id = self.run["run"]

    @property
    def inputs_dir(self) -> Path:
        return request.inputs_folder(self.run, self.text)

    @property
    def placeholder(self) -> str:
        name = self.profile.get("platform")
        if not name:
            return "-"
        if not project.SLUG.fullmatch(name):
            raise request.Usage(f"unreadable platform in the profile: {name!r}")
        return project.load(project.platform_file(name)).get("placeholder", "-")

    def contract(self) -> str:
        return (self.run_dir / self.run["contract"]).read_text(encoding="utf-8")

    @property
    def destinations(self) -> set[str]:
        """Identifiers created for the run in the resource fields of `environment.md` (between `worktree` and
        `teardown`): the UUID-shaped word (the simulator UDID). Runtime, device type and path are shared and do not
        identify the run; the token with the RUN_ID already counts through `ex.id`."""
        file = self.run_dir / "environment.md"
        values: set[str] = set()
        if not file.is_file():
            return values
        inside = False
        for line in file.read_text(encoding="utf-8").splitlines():
            if not (match := request.RUN_FIELD.fullmatch(line.strip())):
                continue
            name, value = match[1].strip(), match[2].strip()
            if name == "teardown":
                break
            if inside:
                values.update(p for p in value.split() if UUID.fullmatch(p))
            inside = inside or name == "worktree"
        return values


def tests(ex: Run) -> list[str] | None:
    """List of tests at the worktree HEAD, by the command of stage 4 step 2; `None` if git fails."""
    result = git(ex.worktree, "grep", "-h", "-o", "-E", "-e", ex.profile["test_pattern"],
                "--", ex.profile["test_paths"])
    if result.returncode == 1:
        return []
    return result.stdout.splitlines() if result.returncode == 0 else None


def snapshot(ex: Run) -> dict[str, str | None]:
    base = git(ex.repository, "rev-parse", "--verify", "-q", f"refs/heads/{ex.profile['base']}")
    status = git(ex.repository, "status", "--porcelain")
    return {"worktree": head(ex.worktree), "checkout": head(ex.repository),
            "base": base.stdout.strip() if base.returncode == 0 else "-",
            "status": status.stdout.rstrip("\n") if status.returncode == 0 else None}


def format_snapshot(data: dict[str, str | None]) -> str:
    return (f"- worktree: {data['worktree']}\n- checkout: {data['checkout']}\n- base: {data['base']}\n"
            f"## status\n{data['status']}\n")


def read_snapshot(path: Path) -> dict[str, str | None]:
    text = path.read_text(encoding="utf-8")
    return {**final.fields(text), "status": text.split("\n## status\n", 1)[-1].rstrip("\n")}


def before(ex: Run) -> tuple[list[str], list[str]]:
    destinations = [ex.run_dir / f"tests-before-r{ex.nn}.txt", ex.run_dir / f"checkout-before-r{ex.nn}.txt"]
    problems = [f"{d.name}: already exists in {ex.run_dir}; not overwritten" for d in destinations if d.exists()]
    listing, data = tests(ex), snapshot(ex)
    if listing is None:
        problems.append(f"test list: git grep failed in {ex.worktree}")
    if None in data.values():
        problems.append(f"unreadable HEAD or status: {data}")
    if not problems:
        for destination, content in zip(destinations, ("".join(f"{t}\n" for t in listing), format_snapshot(data))):
            with destination.open("x", encoding="utf-8") as output:
                output.write(content)
    return problems, []


def section_list(text: str, title: str) -> list[str]:
    return [clean(l.strip()[2:]) for l in final.section(text, title).splitlines() if l.strip().startswith("- ")]


def declared_paths(contract: str) -> list[str]:
    """Paths in `## Files`, without the comment the contract sometimes puts after them: an item starting with a backtick
    counts by the content of the 1st backticks; otherwise, by the text before ` (`, ` — `, ` – `, ` - ` or ` #` (the path
    may have spaces). Recurrence a3f8536e → 11e42d73."""
    paths = []
    for item in final.section(contract, "Files").splitlines():
        item = item.strip()
        if not item.startswith("- "):
            continue
        item = item[2:].strip()
        backtick = re.match(r"`([^`]+)`", item)
        paths.append(backtick[1].strip() if backtick else clean(re.split(r"\s+(?:\(|[—–#]|-\s)", item, maxsplit=1)[0]))
    return paths


def sensitive(ex: Run) -> list[str]:
    """Contract files in the profile's `sensitive_paths`; the field is optional and `-` is an empty list."""
    globs = ex.profile.get("sensitive_paths", "-")
    if globs == "-":
        return []
    if not (base := BASE.fullmatch(ex.run["base"])):
        raise request.Usage(f"base in run.md without a full SHA: {ex.run['base']!r}")
    candidates: set[str] = set()
    for declared_one in declared_paths(ex.contract()):
        at_base = git(ex.repository, "ls-tree", "-r", "-z", "--name-only", base[1], "--", declared_one.rstrip("/"))
        if at_base.returncode != 0:
            raise request.Usage(f"git ls-tree failed at base {base[1]}: {at_base.stderr.strip()}")
        candidates.update([declared_one, *filter(None, at_base.stdout.split("\0"))])
    return sorted(c for c in candidates if any(fnmatchcase(c, g) for g in globs.split(";")))


def light(ex: Run) -> list[str]:
    """Why the contract in force does not fit a light run (`modes/light.md`); empty when it fits."""
    contract, reasons = ex.contract(), []
    files = declared_paths(contract)
    expectations = re.findall(r"^- E\d+:", final.section(contract, "Expectations"), re.M)
    trigger = re.search(r"^- design trigger:\s*(.*)$", final.section(contract, "Decisions and gaps"), re.M)
    if not trigger or clean(trigger[1]) != "none":
        reasons.append(f"design trigger: {clean(trigger[1]) if trigger else 'missing'}")
    reasons += [f"sensitive path: {path}" for path in sensitive(ex)]
    if re.search(r"^\|[^\n]*\belement\b[^\n]*\bproperty\b", contract, re.M):
        reasons.append("Appearance table: visual ticket")
    if not 1 <= len(expectations) <= LIGHT_EXPECTATIONS:
        reasons.append(f"expectations: {len(expectations)}, from 1 to {LIGHT_EXPECTATIONS}")
    if not 1 <= len(files) <= LIGHT_FILES:
        reasons.append(f"files: {len(files)}, from 1 to {LIGHT_FILES}")
    if not (base := BASE.fullmatch(ex.run["base"])):
        raise request.Usage(f"base in run.md without a full SHA: {ex.run['base']!r}")
    for path in files:
        at_base = git(ex.repository, "cat-file", "-t", f"{base[1]}:{path.rstrip('/')}")
        if path.endswith("/") or at_base.stdout.strip() == "tree":
            reasons.append(f"directory in Files: {path}")
    return reasons


def fix_files(ex: Run) -> set[str]:
    """Files of the quick fix commits of previous rounds (`modes/review.md`), which are not bound to `## Files`:
    from the `commit` of the round's accepted build to the HEAD in `checkout-before` of the next round."""
    files: set[str] = set()
    for n in range(1, int(ex.nn)):
        builds = [p for s in ("-retry", "") if (p := ex.run_dir / f"round-{n:02d}-build{s}.md").is_file()]
        end = ex.run_dir / f"checkout-before-r{n + 1:02d}.txt"
        if not (ex.run_dir / "requests" / f"developer-r{n:02d}-gate-1.md").is_file() or not builds or not end.is_file():
            continue
        start = clean(final.fields(builds[0].read_text(encoding="utf-8")).get("commit", ""))
        files.update(git(ex.worktree, "diff", "--name-only", f"{start}..{read_snapshot(end)['worktree']}")
                        .stdout.splitlines())
    return files


def check_ontology(ex: Run, contract: str, base: str) -> list[str]:
    """`make ontology-diff` runs the product's Makefile: the script only says what the Orchestrator compares."""
    if ex.profile.get("ontology") != "yes" or ONTOLOGY_NOTE.search(ex.text):
        return []
    declared_one = section_list(contract, "Ontology")
    sets: dict[str, list[str]] = {"creates": [], "changes": [], "retires": [], "terms": []}
    for line in declared_one:
        if match := ONTOLOGY.fullmatch(f"- {line}"):
            sets[match[1]] += [("term_" if match[1] == "terms" else "") + i for i in re.split(r"[,\s]+", match[2])]
    expected = " ".join(f"{key}={','.join(ids) or '-'}" for key, ids in sets.items())
    return [f"`make -s ontology-diff BASE={base}` in the worktree, exit 0 and created=creates, changed=changes, "
            f"retired=retires, terms_changed=terms ({expected}), and `fingerprints_in_base: false` waives it"]


def slice_text(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def profile_command(ex: Run, command: str) -> bool:
    """Whether `command` is the `test` or `gate` one: it carries the parameter that receives the placeholder
    (`SIM_DESTINATION=`) or has the same program and the same literal target as the profile (`make verify`)."""
    words = slice_text(command)
    for key in ("test", "gate"):
        ref = slice_text(ex.profile.get(key, ""))
        for word in ref:
            if ex.placeholder in word and (parameter := re.match(r"\w+=", word)) and parameter[0] in command:
                return True
        if len(ref) > 1 and not re.match(r"-|.*<", ref[1]):
            for i, word in enumerate(words):
                following_items = [p for p in words[i + 1:] if not p.startswith("-")]
                if word == ref[0] and following_items[:1] == [ref[1]]:
                    return True
    return False


def check_checks(ex: Run, lines: list[str]) -> tuple[list[str], list[str]]:
    """With a platform placeholder, the profile's command carries the run's destination (the RUN_ID or the UDID recorded
    in `environment.md`); the other lines, and a line outside the `<command> → <code>` template (prose like
    "`make verify` not run"), are left to the Orchestrator."""
    if ex.placeholder == "-":
        return [], []
    problems, loose = [], []
    for line in lines:
        command = normalize(line.partition(" → ")[0])
        if " → " not in line or not profile_command(ex, command):
            loose.append(command)
        elif ex.id not in command and not any(d in command for d in ex.destinations):
            problems.append(f"Checks: {command!r} without this run's destination "
                             f"({ex.id} or the UDID recorded in environment.md)")
    pending_items = ["`## Checks` commands without a destination check (see whether they use a resource of another "
                 "run): " + ", ".join(f"`{c}`" for c in loose)] if loose else []
    return problems, pending_items


def commit_files(wt: str | Path, sha: str, *paths: str) -> set[str]:
    result = git(wt, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, *(["--", *paths] if paths else []))
    return set(result.stdout.splitlines()) if result.returncode == 0 else set()


def target_test_command(ex: Run, command: str) -> bool:
    """Whether `command` contains, in order, the words of the profile's `test`; `<...>` and `{PLACEHOLDER}` match any
    text. Keeps `## Red` from citing a command that fails for no reason (`false`)."""
    words = slice_text(command)
    remaining = iter(words)
    for ref in slice_text(ex.profile.get("test", "")):
        default = re.compile(".+".join(re.escape(p) for p in re.split(r"<[^>]*>|(?<!\$)\{[A-Z_]+\}", ref)) or ".+")
        if not any(default.fullmatch(p) for p in remaining):
            return False
    return True


def wrap(command: list[str], wrapper: str) -> list[str]:
    """`command` through the profile's `command_wrapper` (a build queue, for example); with `-`, the command itself."""
    return command if wrapper == "-" else [os.path.expanduser(p) for p in shlex.split(wrapper)] + command


def no_slot(code: int | None, output: str) -> bool:
    """The wrapper gave up without running the command (`NO_SLOT` can also be the command's own exit code)."""
    return code == NO_SLOT and re.search(r"(?m)^\S+: (?:sem vaga .*nada rodou|no slot .*nothing ran)$", output) is not None


def no_test_ran(code: int, output: str) -> str | None:
    """The line that shows the command failed without running a test, or `None`."""
    if code in (126, 127):  # the shell did not start the command
        return f"exit {code}"
    lines = (re.sub(r"\x1b\[[0-9;]*m", "", line).strip() for line in output.splitlines())
    return next((line for line in lines if NO_TEST_RAN.match(line)), None)


def run_test(ex: Run, command: str) -> tuple[int | None, str]:
    """Exit code (`None` on timeout) and output of a test command in the worktree, through the profile's wrapper."""
    environment = {k: v for k, v in os.environ.items() if k not in project.GIT_ENVIRONMENT}
    try:
        result = subprocess.run(wrap(["/bin/bash", "-c", command], ex.profile.get("command_wrapper", "-")),
                                cwd=ex.worktree, capture_output=True, text=True, errors="replace", env=environment,
                                timeout=RED_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, ""
    return result.returncode, result.stdout + result.stderr


def counterproof(ex: Run, text: str, wt_head: str | None) -> tuple[list[str], list[str]]:
    """The `## Counterproof` section of the QA report (see `qa` in the usage)."""
    base = BASE.fullmatch(ex.run["base"])
    if base is None or not ex.profile.get("test_paths"):
        raise request.Usage("the counterproof needs base in run.md with a full SHA and test_paths in project.md")
    interval = f"{base[1]}..{wt_head}"
    changed = git(ex.worktree, "diff", "--name-only", interval)
    in_tests = git(ex.worktree, "diff", "--name-only", interval, "--", ex.profile["test_paths"])
    if changed.returncode or in_tests.returncode:
        return [f"Counterproof: git diff {interval} failed in {ex.worktree}"], []
    code = set(changed.stdout.splitlines()) - set(in_tests.stdout.splitlines())
    if not code or not in_tests.stdout.strip():
        return [], []
    lines = [l for l in section_list(text, "Counterproof") if l != "-"]
    if not lines:
        return ["## Counterproof missing or empty: the delivery changes code and tests; give 1 to "
                f"{MAX_BREAKS} breaks or `waived — <reason>`"], []
    if len(lines) == 1 and (waiver := BREAK_WAIVER.fullmatch(lines[0])):
        return [], [f"counterproof waived by QA: {waiver['reason']} (check whether the reason holds)"]
    problems = [f"Counterproof: {len(lines)} breaks, at most {MAX_BREAKS}"] if len(lines) > MAX_BREAKS else []
    for line in lines:
        if not (match := BREAK.fullmatch(line)):
            problems.append("Counterproof: line outside the template `<command>; patch: evidence/rNN-break-<n>.patch; "
                            f"<test>`: {line!r}")
            continue
        command, patch, file = normalize(match["command"]), match["patch"], ex.run_dir / match["patch"]
        if not target_test_command(ex, command):
            problems.append(f"Counterproof: {command!r} is not the profile's test ({ex.profile.get('test')})")
        elif ex.placeholder != "-" and ex.id not in command and not any(d in command for d in ex.destinations):
            problems.append(f"Counterproof: {command!r} without this run's destination "
                            f"({ex.id} or the UDID recorded in environment.md)")
        if not patch.startswith(f"evidence/r{ex.nn}-") or not file.is_file():
            problems.append(f"Counterproof: {patch} missing or from another round")
            continue
        touched = patched_files(ex, file)
        if not touched or git(ex.worktree, "apply", "--check", str(file.absolute())).returncode != 0:
            problems.append(f"Counterproof: {patch} does not apply at the HEAD")
        elif outside := sorted(touched - code):
            problems.append(f"Counterproof: {patch} touches files that are not code of the delivery: {', '.join(outside)}")
    return problems, []


def patched_files(ex: Run, patch: Path) -> set[str]:
    result = git(ex.worktree, "apply", "--numstat", "-z", str(patch.absolute()))
    return {l.split("\t", 2)[2] for l in result.stdout.split("\0") if l.count("\t") >= 2} if result.returncode == 0 else set()


def declared_breaks(ex: Run) -> list[re.Match[str]]:
    """The breaks in the QA report in force of the current round."""
    report = final.latest(ex.run_dir, "round", QA_REPORT).get(ex.nn)
    return [match for l in section_list(report.read_text(encoding="utf-8"), "Counterproof")
            if (match := BREAK.fullmatch(l))] if report else []


def run_breaks(ex: Run) -> list[tuple[str, str]]:
    """Applies each declared break, runs its test and undoes it, with the worktree clean and at `HEAD`. `caught`: exit
    other than 0 with the test cited in the output; `survived`: exit 0; `inconclusive`: anything else, such as a break
    that does not compile. Writes `evidence/rNN-counterproof.txt` and the output of each break. No slot in the wrapper
    or a worktree that did not come back raises `request.Usage`, without the summary."""
    results, wt_head = [], head(ex.worktree)
    summary = ex.run_dir / "evidence" / f"r{ex.nn}-counterproof.txt"
    summary.unlink(missing_ok=True)
    for item in declared_breaks(ex):
        patch, command = ex.run_dir / item["patch"], normalize(item["command"])
        touched = patched_files(ex, patch)
        if not touched or git(ex.worktree, "apply", str(patch.absolute())).returncode != 0:
            results.append((item["name"], f"inconclusive: the patch does not apply at the HEAD; {item['test']}"))
            continue
        try:
            code, output = run_test(ex, command)
        finally:
            git(ex.worktree, "checkout", "-q", "HEAD", "--", *sorted(touched))
        if (now := head(ex.worktree)) != wt_head or git(ex.worktree, "status", "--porcelain").stdout.strip():
            raise request.Usage(f"worktree changed by the counterproof: {item['name']}, HEAD {wt_head}→{now}")
        if no_slot(code, output):
            raise request.Usage("counterproof did not run: no slot in the wrapper; run the same command again")
        log = patch.with_suffix(".txt")
        log.write_text(f"- command: {command}\n- commit: {wt_head}\n- code: {code if code is not None else 'timeout'}\n"
                       "## End of the output\n" + "".join(f"{l}\n" for l in output.splitlines()[-40:]), encoding="utf-8")
        if code == 0:
            outcome = "survived"
        elif code is None:
            outcome = f"inconclusive: more than {RED_TIMEOUT} s"
        elif item["test"].strip("`*") in output:
            outcome = "caught"
        else:
            outcome = "inconclusive: the command failed without citing the test"
        results.append((item["name"], f"{outcome}; {item['test']}; see {log}"))
    if results:
        summary.write_text(f"commit: {wt_head}\n" + "".join(f"- {n}: {o}\n" for n, o in results), encoding="utf-8")
    return results


def break_results(ex: Run, commit: str | None) -> list[tuple[str, str]]:
    """What `run_breaks` recorded in the current round for `commit`; empty without a record of it."""
    summary = ex.run_dir / "evidence" / f"r{ex.nn}-counterproof.txt"
    lines = summary.read_text(encoding="utf-8").splitlines() if summary.is_file() else []
    if not lines or lines[0] != f"commit: {commit}":
        return []
    return [(name, outcome) for l in lines[1:] for name, _, outcome in [l.removeprefix("- ").partition(": ")]]


def run_red(ex: Run, sha: str, command: str, evidence: Path) -> tuple[list[str], list[str]]:
    """Profile with `red: verify`: puts the worktree on the test-only commit, runs `command` and returns it to the
    previous ref. Exit 0 is a test that does not fail without the code (problem); a failure in which no test ran
    (`no_test_ran`) is a problem too; a timeout or failed checkout goes to `not checked:`. Writes command, commit, code and the end of the output to `evidence`."""
    wt = ex.worktree
    if not target_test_command(ex, command):
        return [f"Red: {command!r} is not the profile's test ({ex.profile['test']}); "
                "with red: verify, the script runs the declared command"], []
    if ex.placeholder != "-" and ex.id not in command and not any(d in command for d in ex.destinations):
        return [f"Red: {command!r} without this run's destination ({ex.id} or the UDID recorded in environment.md)"], []
    branch_name = git(wt, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    go_back = branch_name or head(wt)
    if git(wt, "checkout", "-q", "--detach", sha).returncode != 0:
        return [], [f"red not verified: git checkout {sha[:12]} failed in {wt}"]
    try:
        code, output = run_test(ex, command)
    finally:
        returned = git(wt, "checkout", "-q", go_back).returncode == 0
    lines = output.splitlines()[-40:]
    evidence.write_text(f"- command: {command}\n- commit: {sha}\n- code: {code if code is not None else 'timeout'}\n"
                         "## End of the output\n" + "".join(f"{l}\n" for l in lines), encoding="utf-8")
    problems, pending_items = [], []
    if not returned:
        problems.append(f"Red: the worktree did not go back to {go_back} after the check; it is at {sha[:12]}")
    if code is None:
        pending_items.append(f"red not verified: {command!r} took more than {RED_TIMEOUT} s (see {evidence.name})")
    elif no_slot(code, output):
        pending_items.append(f"red not verified: no slot in the wrapper for {command!r} (see {evidence.name})")
    elif code == 0:
        problems.append(f"Red: {command!r} exits with 0 at commit {sha[:12]}, without the code: the test does not fail without the "
                         f"change (see {evidence.name})")
    elif reason := no_test_ran(code, output):
        problems.append(f"Red: {command!r} ran no test at commit {sha[:12]}: {reason!r}; give the command that runs the new "
                         f"test (see {evidence.name})")
    return problems, pending_items


def changed_since_red(ex: Run, reds: list[str], end: str) -> list[str]:
    """Test files that a red commit of `reds` (oldest first) touched and that changed or vanished between it and `end`,
    each with the oldest red commit that touched it. The diff from the base does not show this for a new test."""
    items: dict[str, str] = {}
    for sha in reds:
        touched = git(ex.worktree, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "-z", sha, "--",
                      ex.profile["test_paths"])
        changed = git(ex.worktree, "diff", "--name-status", "-z", "--no-renames", "--diff-filter=MD", sha, end, "--",
                      ex.profile["test_paths"])
        if touched.returncode or changed.returncode:
            raise request.Usage(f"git diff failed for the range {sha}..{end} in {ex.worktree}")
        parts, names = changed.stdout.split("\0"), touched.stdout.split("\0")
        for state, name in zip(parts[::2], parts[1::2]):
            if name in names:
                items.setdefault(name, f"`{name}` since `{sha}`" + (" (deleted)" if state == "D" else ""))
    return [items[name] for name in sorted(items)]


def red(ex: Run, text: str, start: str, evidence: Path | None = None) -> tuple[list[str], list[str]]:
    """Red test before the code (stage 4 step 3): when the round (`start..HEAD`) changes code outside `test_paths`,
    `## Red` has `<command> → <code ≠ 0>; commit: <sha>; <failed test>` with a commit of the round that only touches
    `test_paths` and comes before any code commit; or `red: waived — <reason>`, which goes to `not checked:`. A round
    that only changes tests does not need the section. Checks the order and what the Developer declared; with
    `red: verify` in the profile and `evidence`, also runs the command on the test-only commit (`run_red`). A test of
    the red commit changed after it goes to `not checked:` (`changed_since_red`)."""
    wt, tests_pathspec = ex.worktree, ex.profile["test_paths"]
    listed = git(wt, "rev-list", "--reverse", f"{start}..HEAD")
    if listed.returncode != 0:
        return [f"red: git rev-list {start[:12]}..HEAD failed in {wt}"], []
    commits = listed.stdout.split()
    code_by_commit = {c: commit_files(wt, c) - commit_files(wt, c, tests_pathspec) for c in commits}
    first_code = next((i for i, c in enumerate(commits) if code_by_commit[c]), None)
    if first_code is None:
        return [], []
    lines = section_list(text, "Red")
    if not lines:
        return ["## Red missing or empty: the round changes code outside test_paths "
                f"({', '.join(sorted(code_by_commit[commits[first_code]])[:3])}); give the test-only commit "
                "with the command that failed, or `red: waived — <reason>`"], []
    problems, pending_items, is_ok = [], [], None
    for line in lines:
        if waiver := WAIVER.fullmatch(line):
            pending_items.append(f"red waived by the Developer: {waiver['reason']} (check whether the reason holds)")
        elif not (match := RED.fullmatch(line)):
            problems.append(f"Red: line outside the template `<command> → <code>; commit: <sha>; <test>`: {line!r}")
        elif int(match["code"]) == 0:
            problems.append(f"Red: {normalize(match['command'])!r} exited with 0; red is an exit code other than 0")
        elif match["sha"] not in commits:
            problems.append(f"Red: commit {match['sha'][:12]} is not in {start[:12]}..HEAD")
        else:
            position = commits.index(match["sha"])
            if not commit_files(wt, match["sha"]) or code_by_commit[match["sha"]]:
                problems.append(f"Red: commit {match['sha'][:12]} touches code outside test_paths: "
                                 f"{', '.join(sorted(code_by_commit[match['sha']])[:3])}")
            elif position > first_code:
                problems.append(f"Red: commit {match['sha'][:12]} comes after the first code commit "
                                 f"({commits[first_code][:12]})")
            elif is_ok is None:
                is_ok = match
    if not is_ok and not pending_items and not problems:
        problems.append("Red: no valid line")
    if is_ok and not problems and (changed := changed_since_red(ex, [is_ok["sha"]], "HEAD")):
        pending_items.append("tests changed after the red commit (read the diff: loosening one to pass is not allowed): "
                             + ", ".join(changed))
    if is_ok and not problems and evidence and ex.profile.get("red") == "verify":
        errors, loose = run_red(ex, is_ok["sha"], normalize(is_ok["command"]), evidence)
        problems += errors
        pending_items += loose
    return problems, pending_items


def build(ex: Run, report: str) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    pending_items: list[str] = []
    wt, nn = ex.worktree, ex.nn
    in_inputs, no_run = ex.inputs_dir / report, ex.run_dir / report
    if in_inputs.is_file():
        if no_run.exists():
            problems.append(f"{report}: exists in {ex.inputs_dir} and in the run; not moved")
        else:
            shutil.move(str(in_inputs), str(no_run))

    wt_head = head(wt)
    if wt_head is None:
        problems.append(f"unreadable HEAD in {wt}")
    if no_run.is_file():
        fields = final.fields(no_run.read_text(encoding="utf-8"))
        for field, expected in (("run", ex.id), ("round", nn), ("contract", ex.run["contract"])):
            if clean(fields.get(field, "")) != expected:
                problems.append(f"{field}: {clean(fields.get(field, ''))!r}, run.md has {expected!r}")
        commit = clean(fields.get("commit", ""))
        if not SHA.fullmatch(commit):
            problems.append(f"commit: {commit!r} is not a full SHA")
        else:
            kind = git(wt, "cat-file", "-t", commit).stdout.strip()
            if kind != "commit":
                problems.append(f"commit: {commit} does not exist in the worktree (cat-file -t: {kind!r})")
            if wt_head and commit != wt_head:
                problems.append(f"commit: {commit}, worktree HEAD is {wt_head}")
        checks = section_list(no_run.read_text(encoding="utf-8"), "Checks")
    else:
        problems.append(f"missing report: {report}")
        checks = []

    dirty = git(wt, "status", "--porcelain").stdout.splitlines()
    if dirty:
        problems.append(f"git status --porcelain of the worktree is not empty: {'; '.join(dirty[:5])}")

    before_file = ex.run_dir / f"checkout-before-r{nn}.txt"
    if before_file.is_file():
        previous, now = read_snapshot(before_file), snapshot(ex)
        if wt_head and wt_head == previous.get("worktree"):
            problems.append(f"worktree HEAD {wt_head} is not new: it is the one from before the round")
        for key, label in (("checkout", "main checkout HEAD"), ("base", f"local {ex.profile['base']}"),
                              ("status", "main checkout git status --porcelain")):
            if now[key] != previous.get(key):
                problems.append(f"main checkout changed: {label} was {previous.get(key)!r}, now {now[key]!r}")
    else:
        problems.append(f"{before_file.name}: missing; run `rounds.py before` before the request")

    contract = ex.contract()
    base = BASE.fullmatch(ex.run["base"])
    if base is None:
        raise request.Usage(f"base in run.md without a full SHA: {ex.run['base']!r}")
    diff = git(wt, "diff", "--name-only", f"{base[1]}..HEAD")
    if diff.returncode != 0:
        problems.append(f"git diff --name-only {base[1]}..HEAD failed in {wt}")
    else:
        names = diff.stdout.splitlines()
        allowed = [p.rstrip("/") for p in declared_paths(contract)]
        free = fix_files(ex)
        if outside := [n for n in names if n not in free
                    and not any(n == p or n.startswith(f"{p}/") for p in allowed)]:
            problems.append(f"diff {base[1][:12]}..HEAD outside ## Files: {', '.join(outside)}")
        declared = [match[1].strip("`") for l in section_list(contract, "Knowledge")
                      if (match := KNOWLEDGE.fullmatch(f"- {l}"))]
        if missing := [d for d in declared if d not in names]:
            problems.append(f"## Knowledge declares and the diff does not bring: {', '.join(missing)}")
    pending_items += check_ontology(ex, contract, base[1])

    tests_file = ex.run_dir / f"tests-before-r{nn}.txt"
    if not tests_file.is_file():
        problems.append(f"{tests_file.name}: missing; run `rounds.py before` before the request")
    else:
        old_items, current_items = tests_file.read_text(encoding="utf-8").splitlines(), tests(ex)
        if current_items is None:
            problems.append(f"test list: git grep failed in {wt}")
        else:
            vanished = sorted((Counter(old_items) - Counter(current_items)).elements())
            if vanished:
                pending_items.append(f"tests of the before list with no counterpart after ({len(old_items)} before, "
                                 f"{len(current_items)} now; renaming is fine, removing only if the contract changes the "
                                 f"test's behavior): {', '.join(vanished)}")

    if no_run.is_file() and wt_head:
        start = (read_snapshot(before_file).get("worktree") if before_file.is_file() else None) or base[1]
        check_errors, loose_checks = red(ex, no_run.read_text(encoding="utf-8"), start,
                                     ex.run_dir / f"{Path(report).stem}-red.txt")
        problems += check_errors
        pending_items += loose_checks

    errors, loose = check_checks(ex, checks)
    return problems + errors, pending_items + loose


def replace_base(command: str, ex: Run) -> str:
    """`{BASE_SHA}` replaced by the SHA of the base in `run.md`; raises `request.Usage` if the gate uses it and the base
    has no SHA."""
    if project.BASE_SHA not in command:
        return command
    if not (base := BASE.fullmatch(ex.run.get("base", ""))):
        raise request.Usage(f"base in run.md without a full SHA: {ex.run.get('base')!r}")
    return command.replace(project.BASE_SHA, base[1])


def expected_gate(ex: Run) -> re.Pattern[str]:
    """The run's `gate` (or the one in the `effective gate:` note); the placeholder matches a destination and
    `{WORKTREE}` matches the worktree path (quoted by `project.replace_worktree`)."""
    if effective := GATE_NOTE.findall(ex.text):
        return re.compile(re.escape(normalize(effective[-1])))
    gate = normalize(project.replace_worktree(replace_base(ex.profile["gate"], ex), ex.worktree))
    mark = ex.placeholder
    parts = gate.split(mark) if mark != "-" else [gate]
    return re.compile(r"([^\s'\"{}]+)".join(re.escape(p) for p in parts))


def gate_command(ex: Run) -> str:
    """The command the Orchestrator runs as the gate, which `expected_gate` matches. With the `effective gate:` note, the
    last one's, unchanged; otherwise the profile's `gate`, with the platform placeholder replaced by `fire-<run>` (only
    with a placeholder, as in `expected_gate`) and `{WORKTREE}` by the worktree path, quoted by `project.replace_worktree`.
    A leftover placeholder raises `request.Usage`."""
    if effective := GATE_NOTE.findall(ex.text):
        return effective[-1]
    command, mark = replace_base(ex.profile["gate"], ex), ex.placeholder
    if mark != "-":
        command = command.replace(mark, f"fire-{ex.id}")
    if leftover := project.PLACEHOLDER.search(command.replace(project.WORKTREE, "")):
        raise request.Usage(f"gate with a placeholder without a value: {leftover[0]}")
    return project.replace_worktree(command, ex.worktree)


def gate_problems(ex: Run, wt_head: str | None) -> list[str]:
    """The gate the Orchestrator runs in the review (`step.py gate`): the note `gate rNN: <code>` in `## Notes` with code 0
    and an existing, non-empty `evidence/rNN-gate-orchestrator.txt` starting with `commit: <SHA>` (equal to HEAD) and
    `$ <command>` (the run's `gate`, with its destination). The test count in the log is up to the Reviewer. Every
    problem starts with `Orchestrator gate`."""
    nn, problems = ex.nn, []
    notes = re.findall(rf"^- \S+ gate r{nn}: (\S+)\s*$", ex.text, re.M)
    if not notes:
        problems.append(f"Orchestrator gate without the note `gate r{nn}: <code>` in ## Notes")
    elif notes[-1] != "0":
        problems.append(f"Orchestrator gate → code {notes[-1]}, expected 0")
    evidence = ex.run_dir / "evidence" / f"r{nn}-gate-orchestrator.txt"
    if not evidence.is_file() or evidence.stat().st_size == 0:
        return [*problems, f"Orchestrator gate without {evidence} (missing or empty)"]
    text = evidence.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    commit = command = None
    if lines and (match := re.fullmatch(r"commit: (\S+)\s*", lines[0])):
        commit, lines = match[1], lines[1:]
    if lines and lines[0].startswith("$ "):
        command = lines[0][2:]
    if commit is None:
        problems.append("Orchestrator gate without the line `commit: <SHA>` in the evidence")
    elif commit != wt_head:
        problems.append(f"Orchestrator gate with commit {commit!r}, worktree HEAD is {wt_head}")
    if command is None:
        problems.append("Orchestrator gate without the line `$ <command>` in the evidence")
    else:
        default = expected_gate(ex)
        if not (match := default.fullmatch(normalize(command))):
            problems.append(f"Orchestrator gate with command {command!r}, expected the run's gate")
        elif others := [d for d in match.groups() if ex.id not in d and d not in ex.destinations]:
            problems.append(f"Orchestrator gate with destination {others[0]!r}, which is not from this run "
                             f"({ex.id} or the UDID recorded in environment.md)")
    return problems


def qa_problems(ex: Run, wt_head: str | None) -> list[str]:
    """The formal `PASS` the submission rests on. The report may be from an earlier round (an abandoned adjustment goes
    back to the validated commit), so it is judged with its own round and contract."""
    before_fix = {end: start for start, end in QUICK_FIX_NOTE.findall(ex.text)}
    commits = [wt_head]
    while (previous := before_fix.get(commits[-1])) and previous not in commits:
        commits.append(previous)
    reports = final.latest(ex.run_dir, "round", QA_REPORT)
    for number in sorted(reports, key=int, reverse=True):
        fields = final.fields(reports[number].read_text(encoding="utf-8"))
        if (commit := clean(fields.get("commit", ""))) not in commits:
            continue
        judged = copy.copy(ex)
        judged.nn = number
        if number != ex.nn:
            judged.run = {**ex.run, "contract": clean(fields.get("contract", ""))}
        lines = qa(judged, reports[number].name, commit)[0]
        if lines == ["result: formal PASS"]:
            return []
        # a later adjustment does not undo the eligibility the round had
        lines = [l for l in lines if l != "result: formal defect"
                 and not l.startswith("proportional qa: the last adjustment decision")]
        return [f"QA r{number}: {l}" for l in lines]
    return [f"no QA report with the PASS of the worktree HEAD {wt_head}"]


def submission(ex: Run) -> tuple[list[str], list[str]]:
    """Stage 6: the gate at 0 and the last review, both on the clean, validated `HEAD`, before showing the handoff."""
    current = head(ex.worktree)
    problems = gate_problems(ex, current)
    validated = ex.run.get("last validated commit", "")
    if validated != current:
        problems.append(f"last validated commit {validated!r}, worktree HEAD is {current}")
    if reviews := final.latest(ex.run_dir, "review", final.REVIEW):
        last_one = reviews[max(reviews, key=int)]
        commit = clean(final.fields(last_one.read_text(encoding="utf-8")).get("commit", ""))
        if commit != current:
            problems.append(f"{last_one.name} is from commit {commit!r}, worktree HEAD is {current}")
    else:
        problems.append("no review-NN.md: submission requires a review")
    problems += qa_problems(ex, current)
    if dirty := git(ex.worktree, "status", "--porcelain").stdout.splitlines():
        problems.append(f"git status --porcelain of the worktree is not empty: {'; '.join(dirty)}")
    return problems, []


def merged(ex: Run) -> tuple[str | None, str]:
    """(commit of `origin/<base>` that contains the delivery, how) or (None, reason)."""
    base, _, start = ex.run["base"].partition(" @ ")
    validated, remote = ex.run.get("last validated commit", ""), f"refs/remotes/origin/{base}"
    if not re.fullmatch(r"[0-9a-f]{40}", validated) or not start or validated == start:
        return None, f"no delivery to look for: base {start!r}, last validated commit {validated!r}"
    fetched = git(ex.repository, "fetch", "-q", "origin", f"+refs/heads/{base}:{remote}")
    if fetched.returncode != 0:
        return None, f"git fetch of {base} failed: {' '.join(fetched.stderr.split())}"
    if git(ex.repository, "merge-base", "--is-ancestor", validated, remote).returncode == 0:
        return git(ex.repository, "rev-parse", remote).stdout.strip(), f"origin/{base} contains {validated}"

    def patch_ids(*command: str) -> list[list[str]]:
        environment = {k: v for k, v in os.environ.items() if k not in project.GIT_ENVIRONMENT}
        shown = subprocess.run(["git", "-C", ex.repository, *command], capture_output=True, env=environment)
        ids = subprocess.run(["git", "patch-id", "--stable"], input=shown.stdout, capture_output=True, env=environment)
        return [line.split() for line in ids.stdout.decode().splitlines()] if shown.returncode == 0 else []

    delivery = patch_ids("diff", start, validated)
    if delivery:
        for patch, commit in patch_ids("log", "-p", "-m", "--first-parent", f"{start}..{remote}"):
            if patch == delivery[0][0]:
                return commit, f"same patch-id as {start}..{validated}"
    return None, f"origin/{base} has neither {validated} nor one commit with the same patch-id"


def prints(text: str) -> list[str]:
    """The `## Symptom` line up to the second `: `."""
    return [": ".join(line.split(": ", 2)[:2]) for line in section_list(text, "Symptom")]


def previously_failed(ex: Run) -> dict[str, str]:
    """Fingerprint -> first previous round of this run where it appeared in a `FAIL`."""
    views: dict[str, str] = {}
    for number, file in sorted(final.latest(ex.run_dir, "round", QA_REPORT).items()):
        text = file.read_text(encoding="utf-8")
        if int(number) < int(ex.nn) and clean(final.fields(text).get("verdict", "")) == "FAIL":
            for fingerprint_of in prints(text):
                views.setdefault(fingerprint_of, number)
    return views


def rows_of_table(text: str) -> dict[str, list[list[str]]]:
    """`| En | result | evidence |` rows of the QA report, by identifier."""
    matches: dict[str, list[list[str]]] = {}
    for line in text.splitlines():
        if line.strip().startswith("|"):
            cells = [clean(c) for c in line.strip().strip("|").split("|")]
            if len(cells) == 3 and TABLE_ROW.fullmatch(cells[0]):
                matches.setdefault(cells[0], []).append(cells)
    return matches


def reduced_qa(ex: Run, wt_head: str | None, report: str) -> tuple[str | None, set[str], list[str]]:
    """Reduced or proportional QA (stage 5): an adjustment on top of a commit with a formal `PASS`. Returns the round of
    the inherited `PASS`, the expectations with `PASS` in it and the problems; the conditions come from git and `run.md`,
    not from the report. `report` is the text of the QA report in force, where proportional reads `## Inheritance`."""
    proportional = [n for n in PROPORTIONAL_NOTE.findall(ex.text) if n[0] == ex.nn]
    notes = [n[:3] for n in proportional] or [n for n in REDUCED_NOTE.findall(ex.text) if n[0] == ex.nn]
    if not notes:
        return None, set(), [f"reduced qa: without the note `reduced qa r{ex.nn}: <previous SHA>..<SHA>` in ## Notes"]
    label = "proportional qa" if proportional else "reduced qa"
    _, start, end = notes[-1]
    problems: list[str] = []
    if end != wt_head:
        problems.append(f"{label}: the note ends at {end}, worktree HEAD is {wt_head}")
    reports = sorted(final.latest(ex.run_dir, "round", QA_REPORT).items())
    previous: tuple[str, str] | None = None
    for number, file in reports:
        text = file.read_text(encoding="utf-8")
        fields = final.fields(text)
        if (int(number) < int(ex.nn) and clean(fields.get("commit", "")) == start
                and clean(fields.get("verdict", "")) == "PASS"):
            previous = (number, text)
    if previous is None:
        return None, set(), [*problems, f"{label}: no PASS report of a previous round with commit {start}"]
    number, text = previous
    if clean(final.fields(text).get("contract", "")) != ex.run["contract"]:
        problems.append(f"{label}: the contract changed since the inherited PASS")
    if git(ex.worktree, "merge-base", "--is-ancestor", start, end).returncode != 0:
        problems.append(f"{label}: {start} is not an ancestor of {end}")
    all_items = set(git(ex.worktree, "diff", "--name-only", start, end).stdout.splitlines())
    only_tests = set(git(ex.worktree, "diff", "--name-only", start, end, "--",
                        ex.profile["test_paths"]).stdout.splitlines())
    if not all_items:
        problems.append(f"{label}: {start}..{end} changes no file")
    elif all_items != only_tests and not proportional:
        problems.append("reduced qa: the diff touches files outside test_paths: " + ", ".join(sorted(all_items - only_tests)[:5]))
    counterproof = ex.run_dir / f"evidence/r{ex.nn}-discriminates.txt"
    if (only_tests or not proportional) and (
            not counterproof.is_file() or not counterproof.read_text(encoding="utf-8").strip()):
        problems.append(f"{label}: missing or empty counterproof: {counterproof}")
    if proportional:
        problems.extend(eligible_proportional(ex, proportional[-1][3], number, reports, report))
    inherited_rows = {i for i, lines in rows_of_table(text).items() if any(l[1] == "PASS" for l in lines)}
    return number, inherited_rows, problems


def eligible_proportional(ex: Run, review: str, inherited: str, reports: list[tuple[str, Path]],
                          report: str) -> list[str]:
    """Proportional QA (stage 5, step 7): a round opened by `adjustment review-MM` without a blocking finding, without a
    QA `FAIL` after the inherited `PASS`, and with a reason in `## Inheritance` for each inherited expectation."""
    problems: list[str] = []
    file, answer, selected = final.review_selection(ex.run_dir, ex.text, review)
    if answer is None:
        problems.append(f"proportional qa: without the decision `adjustment review-{review}` in ## Decisions")
    elif file is None:
        problems.append(f"proportional qa: missing review-{review}.md")
    elif any(a[2] == "blocking" for a in selected):
        problems.append(f"proportional qa: the selection of review-{review} includes blocking")
    elif not selected:
        problems.append(f"proportional qa: the selection of review-{review} reaches no finding")
    adjustments = re.findall(r"^- \S+ adjustment ([^\s:]+)", final.section(ex.text, "Decisions"), re.M)
    if answer is not None and adjustments[-1] != f"review-{review}":
        problems.append(f"proportional qa: the last adjustment decision is `adjustment {adjustments[-1]}`, not `adjustment review-{review}`")
    for number, path in reports:
        if (int(inherited) < int(number) < int(ex.nn)
                and clean(final.fields(path.read_text(encoding="utf-8")).get("verdict", "")) == "FAIL"):
            problems.append(f"proportional qa: FAIL in r{number} after the PASS inherited from r{inherited}")
    reasons = {}
    for line in final.section(report, "Inheritance").splitlines():
        if match := re.fullmatch(r"-\s*[`*]*(E\d+)[`*]*\s*:\s*(.*?)\s*", line.strip()):
            reasons[match[1]] = match[2]
    for ident, lines in sorted(rows_of_table(report).items(), key=lambda i: int(i[0][1:])):
        if any(INHERITED.fullmatch(c[2].strip("`*")) for c in lines) and not reasons.get(ident):
            problems.append(f"proportional qa: {ident} inherited without a reason in ## Inheritance")
    return problems


def qa(ex: Run, report: str, validated: str | None = None) -> tuple[list[str], list[str]]:
    """`validated`: the submission judges the report again at that commit, which a quick fix may have left behind the
    `HEAD`; the state of the worktree is checked there."""
    path = ex.run_dir / report
    if not path.is_file():
        return [f"missing report: {path}", "result: formal defect"], []
    text = path.read_text(encoding="utf-8")
    fields = final.fields(text)
    verdict = clean(fields.get("verdict", ""))
    nn, wt = ex.nn, ex.worktree

    shared: list[str] = []
    for field, expected in (("run", ex.id), ("round", nn), ("contract", ex.run["contract"])):
        if clean(fields.get(field, "")) != expected:
            shared.append(f"{field}: {clean(fields.get(field, ''))!r}, run.md has {expected!r}")
    wt_head, commit = validated or head(wt), clean(fields.get("commit", ""))
    if wt_head is None:
        shared.append(f"unreadable HEAD in {wt}")
    elif commit != wt_head:
        shared.append(f"commit: {commit!r}, worktree HEAD is {wt_head}")
    if not validated and (dirty := git(wt, "status", "--porcelain").stdout.splitlines()):
        shared.append(f"git status --porcelain of the worktree is not empty: {'; '.join(dirty[:5])}")

    if verdict in ("FAIL", "BLOCKED"):
        views = previously_failed(ex) if verdict == "FAIL" else {}
        fingerprints = prints(text) if verdict == "FAIL" else []
        lines = [f"fingerprint: {d}" + (f"; already appeared in the FAIL of round {views[d]}" if d in views else "")
                  for d in fingerprints]
        pending_items = ["equivalence of the symptom with the FAIL of a previous round"] if verdict == "FAIL" and views else []
        if verdict == "FAIL" and not fingerprints:
            lines = ["fingerprint: -"]
        return [*shared, f"result: {verdict}", *lines], pending_items

    problems, pending_items = list(shared), []
    if verdict != "PASS":
        problems.append(f"verdict: {verdict!r}, expected PASS, FAIL or BLOCKED in capitals")
    else:
        table_rows = rows_of_table(text)
        inherited_row = any(INHERITED.fullmatch(c[2].strip("`*")) for ls in table_rows.values() for c in ls)
        origin_ref, inherited_rows, reduced = reduced_qa(ex, wt_head, text) if inherited_row else (None, set(), [])
        problems.extend(reduced)
        own_items = 0
        for ident in sorted(split_contract(ex.contract())[1], key=lambda i: int(i[1:])):
            if ident not in table_rows:
                problems.append(f"{ident}: no row in the report table")
            for _, outcome, evidence in table_rows.get(ident, []):
                if outcome != "PASS":
                    problems.append(f"{ident}: result {outcome!r}, expected 'PASS'")
                if match := INHERITED.fullmatch(evidence.strip("`*")):
                    if origin_ref is not None and (int(match[1]) != int(origin_ref) or ident not in inherited_rows):
                        problems.append(f"{ident}: inherited from r{match[1]}, but the inherited PASS is r{origin_ref}'s"
                                         if int(match[1]) != int(origin_ref) else f"{ident}: no PASS in r{origin_ref}")
                    continue
                own_items += 1
                for file in [a.strip("`*") for a in re.split(r"[,\s]+", evidence)] or [""]:
                    if not file.startswith(f"evidence/r{nn}-") or ".." in file.split("/"):
                        problems.append(f"{ident}: evidence {file!r}, expected evidence/r{nn}-<file>")
                    elif not (ex.run_dir / file).is_file():
                        problems.append(f"{ident}: missing evidence: {ex.run_dir / file}")
        if inherited_row and not own_items:
            label = "proportional qa" if any(n[0] == nn for n in PROPORTIONAL_NOTE.findall(ex.text)) else "reduced qa"
            problems.append(f"{label}: no expectation with evidence from the round itself")
        if not validated and not inherited_row:
            break_errors, pending_items = counterproof(ex, text, wt_head)
            problems.extend(break_errors)
        count = POSITIVE_TESTS.search(final.section(text, "Commands")) is not None
        for line in text.splitlines():
            if ZERO_TESTS.search(line) and not (count and SWIFT_TESTING.search(line)):
                problems.append(f"mention of zero tests: {line.strip()!r}")
    if problems:
        return [*problems, "result: formal defect"], []
    return ["result: formal PASS"], pending_items


def appearance_notice(ex: Run, report: str) -> list[str]:
    """Visual acceptance in informative mode: only with the `class` column in the contract's `Appearance` table, computes
    the rows and the integrity checks over `evidence/rNN-measurements-*.json` and compares with the QA verdict.
    Does not change the `qa` result."""
    contract = ex.contract()
    try:
        appearance.table(contract)
    except appearance.Usage:
        return []
    path = ex.run_dir / report
    verdict = clean(final.fields(path.read_text(encoding="utf-8")).get("verdict", "")) if path.is_file() else ""
    files = sorted(ex.run_dir.glob(f"evidence/r{ex.nn}-measurements-*.json"))
    try:
        problems = appearance.evaluate(contract, files, head(ex.worktree))
    except appearance.Usage as error:
        problems = [f"unreadable measurements: {error}"]
    lines = [f"appearance: {p}" for p in problems[:20]]
    if len(problems) > 20:
        lines.append(f"appearance: {len(problems) - 20} more problems (appearance.py measurements)")
    lines.append(f"appearance: validator {'failed' if problems else 'approved'}; QA {verdict or '-'} "
                  "(informative)")
    if verdict == "PASS" and problems:
        lines.append("appearance: divergence: QA PASS with a failed or unmeasured row")
    return lines


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else ""
    if sub == "obstacles":
        if len(argv) != 3 or argv[2] not in request.ROLES:
            print(__doc__, file=sys.stderr)
            return 2
        try:
            run_dir = Path(argv[1])
            lines, discarded = request.obstacles(run_dir, argv[2], request.read_run(run_dir)[0])
        except (request.Usage, OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        print("\n".join(f"- {line}" for line in lines) or "-")
        if discarded:
            print(f"discarded: {discarded}")
        return 0
    if sub == "sensitive" and len(argv) == 2:
        try:
            lines = sensitive(Run(Path(argv[1]), accepts_00=True))
        except (request.Usage, OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        print("\n".join(f"- {line}" for line in lines) or "-")
        return 0
    if sub == "light" and len(argv) == 2:
        try:
            reasons = light(Run(Path(argv[1]), accepts_00=True))
        except (request.Usage, OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        print("\n".join(reasons) or "ok")
        return 1 if reasons else 0
    if sub == "merged" and len(argv) == 2:
        try:
            commit, how = merged(Run(Path(argv[1])))
        except (request.Usage, OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        print(f"ok\nmerged: {commit} ({how})" if commit else how)
        return 0 if commit else 1
    report = None
    if sub in ("build", "qa", "review") and len(argv) == 4 and argv[2] == "--report":
        report, argv = argv[3], argv[:2]
    if sub not in ("before", "build", "qa", "review", "submit") or len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        ex = Run(Path(argv[1]), *{"before": ("test_pattern", "test_paths", "base"),
                                       "build": ("test_pattern", "test_paths", "base"),
                                       "qa": (), "review": (), "submit": ("gate",)}[sub])
        kinds = {"build": ("build", "retry"), "qa": ("qa", "reask")}
        if sub in kinds:
            name, suffix = kinds[sub]
            valid_items = [f"round-{ex.nn}-{name}.md", f"round-{ex.nn}-{name}-{suffix}.md"]
            if report is not None and report not in valid_items:
                raise request.Usage(f"--report {report!r}, expected {' or '.join(valid_items)}")
            report = report or valid_items[0]
        lines, pending_items = {"before": lambda: before(ex), "build": lambda: build(ex, report),
                             "qa": lambda: qa(ex, report), "review": lambda: review(ex, report),
                             "submit": lambda: submission(ex)}[sub]()
    except (request.Usage, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    accepted_item = not lines if sub != "qa" else lines == ["result: formal PASS"]
    if sub != "qa" and not lines:
        lines = ["ok"]
    elif accepted_item:
        lines = ["ok", *lines]
    if sub == "qa":
        try:
            notices = appearance_notice(ex, report)
        except (OSError, ValueError) as error:
            notices = [f"appearance: not computed: {error}"]
        if notices:  # per-round record, to measure the divergence with QA without a replay (item 7 of visual acceptance)
            (ex.run_dir / f"{Path(report).stem}-appearance.txt").write_text("\n".join(notices) + "\n",
                                                                             encoding="utf-8")
        lines.extend(notices)
    print("\n".join(lines))
    if sub != "submit":  # submit checks everything it promises
        print("not checked: " + ("; ".join(pending_items) if pending_items else "-"))
    return 0 if accepted_item else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
