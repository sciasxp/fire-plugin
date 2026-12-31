#!/usr/bin/env python3
"""Fire per-stage wrapper: puts in one command what the SKILL used to ask for in several loose steps.
Usage: python3 step.py open --cwd <dir> [--name <project>] [--profiles <dir>]
`open`, in stage 1 and before creating `<run_dir>`: prints `identity: macos:<IOPlatformUUID>:<user>` (from `ioreg
-rd1 -c IOPlatformExpertDevice` and `id -un`, found through `PATH`) or `identity: linux:<machine-id>:<user>` (from
`/etc/machine-id`), `profile: <absolute path>` (the `project.py select` choice) and the sheet: `roots:` (absolute,
default only for an empty variable), `plugin:` (the plugin manifest version, or `-` without a manifest),
`repository:`, `trust:` (`waived`, with the profile outside the repository; `approved`; or `pending <hash>`, followed
by one `command: <field>: <value>` line per profile command), `verified:` (`<SHA> <date>` of the green baseline of
`setup.py check` with these commands, or `-`), `origin:`, `permission:` (only with `CLAUDE_PID`), one
`adapter: <host> | <supported or unsupported> | <detected or -> | <path>` line per adapter, of the skill or of
`<config>/adapters`, and,
after `--- profile ---`, the profile with all fields; it only reads, writes nothing, and exits with 0. The identity
comes before any profile lookup: if it is unavailable, exits with 2 and prints only
`reason: identity unavailable: <detail>`. Without a single valid profile, exits with 2 and prints to stdout `reason:
<text>`, `candidates: <a;b>`, like `project.py select`, and one line `candidate: <name> | <repository>` per
candidate (`-` if the profile cannot be read). `--profiles` has the `project.py select` default.
`identity`, on resume, correction and teardown: prints only the `identity:` and `plugin:` lines; exit 2 as in `open`.
`worktree <run_dir>`, in stage 3: creates the worktree from the SHA of `base` (or checks the one already recorded),
writes `branch` and `worktree` to `run.md` and `environment.md`, creates `<inputs>` and runs the `setup` of
`project.md`. Prints `branch:`, `worktree:`, `inputs:` and `setup:` (`<code>` or `-`). Exit 1: branch or worktree
collision (`collision: ...`), diverging manifest (`diverging manifest: <field> ...`) or nonzero setup
(`setup: <code>` and `error: <first line>`). Exit 2: `reason: <text>` on stderr.
`build <run_dir> [--report <name>]`, in stage 4 (step 3): runs `rounds.py build` (exits 1 and 2 come back as they are,
without a note) and writes the note `build rNN: rounds.py 0`. Does not run the gate. With the note and the report
already in `<run_dir>` (resume, reask) it does not repeat `rounds.py build` (`build rNN: rounds.py 0 (already
recorded)`). Exit 2, `reason: <text>` on stderr: `HEAD` differs from the `commit` the build accepted.
`gate <run_dir> [--rerun] [--fix]`, only in review (`modes/review.md`): with `phase: review`, `HEAD` equal to
`last validated commit` and a clean worktree, runs the Orchestrator gate (`rounds.gate_command`) in the worktree, with
the evidence in `evidence/rNN-gate-orchestrator.txt` and the note `gate rNN: <code>`. Before, deletes the `rNN-gate-*`
of a previous gate (except the log); after, copies the artifacts (`artifacts.copy_artifacts`, `artifacts:` line).
Prints `gate rNN: <code>` and `evidence: <path>`; exits 0 with any gate code. With evidence of the current `HEAD` and
command, plus the note, it does not repeat the gate (`gate rNN: <code> (already recorded)`), except with `--rerun`
(environment failure).
`--fix`, after a quick fix: copies `gate-rNN-fix-*.md` from `<inputs>` to `<run_dir>`; `HEAD` is a new commit that
descends from `last validated commit`; with the gate at 0, writes the note `quick fix rNN: <previous>..<HEAD>` and
replaces `last validated commit`. Exit 2, `reason: <text>` on stderr: unmet precondition (no gate) or worktree changed
by the gate (note written); never exit 1.
With the gate at 0, it also runs the breaks QA declared in `## Counterproof` (`rounds.run_breaks`), prints one
`counterproof: break-<n>: caught|survived|inconclusive ...` line each and writes `evidence/rNN-counterproof.txt`; already
recorded for the same `HEAD`, it does not repeat them, except with `--rerun`. They do not change the exit code.
Output: one `key: value` line per result, on stdout. Usage (argparse) and I/O errors go to stderr, without a `reason:`
line on stdout: that `reason:` line is what separates, on exit 2, an undefined identity or profile from a usage error.
Exits with 0 (ok), 1 (problem) or 2 (wrong usage, identity or profile unavailable, I/O error)."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artifacts  # noqa: E402
import final  # noqa: E402
import request  # noqa: E402
import project  # noqa: E402
import record  # noqa: E402
import rounds  # noqa: E402

MANIFEST = Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json"
PLATFORM_UUID = re.compile(r'"IOPlatformUUID"\s*=\s*"([^"]+)"')


class Unavailable(Exception):
    """Machine data that `step.py` could not get; `reason` is a single line."""
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _output(*command: str) -> str:
    """Stdout of the command, found through `PATH`; failure to run or decode, or nonzero exit, is `Unavailable`."""
    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except (OSError, UnicodeDecodeError) as error:
        raise Unavailable(f"{command[0]}: {error}") from error
    if result.returncode != 0:
        raise Unavailable(f"{' '.join(command)} exited with {result.returncode}")
    return result.stdout


MACHINE_ID = Path("/etc/machine-id")


def identity(system: str = sys.platform, machine_id: Path = MACHINE_ID) -> str:
    """`macos:<IOPlatformUUID>:<user>` or `linux:<machine-id>:<user>`; raises `Unavailable` if a part is missing."""
    if system == "darwin":
        uuid = PLATFORM_UUID.search(_output("ioreg", "-rd1", "-c", "IOPlatformExpertDevice"))
        if not uuid:
            raise Unavailable("IOPlatformUUID missing from the ioreg output")
        machine = f"macos:{uuid.group(1)}"
    elif system.startswith("linux"):
        try:
            read_text = machine_id.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as error:
            raise Unavailable(f"{machine_id}: {error}") from error
        if not re.fullmatch(r"[0-9a-f]{32}", read_text):
            raise Unavailable(f"{machine_id} without a valid identifier")
        machine = f"linux:{read_text}"
    else:
        raise Unavailable(f"unsupported system: {system} (only macOS and Linux)")
    username = _output("id", "-un").strip()
    if not username:
        raise Unavailable("empty user in the id output")
    return f"{machine}:{username}"


DEFAULT_ROOTS = (("FIRE_OUT", "~/.fire-out"), ("FIRE_WORKTREE_ROOT", "~/.fire-worktrees"))


def roots(environment=None) -> str:
    """`roots:` line ready for `## Notes`: each root absolute, with the default only for an empty variable."""
    environment = os.environ if environment is None else environment
    parts = [f"{name}={Path(environment.get(name) or default).expanduser().resolve()}" for name, default in DEFAULT_ROOTS]
    return "roots: " + " ".join(parts)


def plugin() -> str:
    """`plugin:` line for `run.md`: the manifest version; `-` when the skill runs outside the plugin."""
    try:
        version = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        version = None
    return f"plugin: {version or '-'}"


def trust(path: Path, data: dict[str, str]) -> list[str]:
    """`trust:` line and, with the approval pending, the commands the human needs to see."""
    if not project.from_repository(path):
        return ["trust: waived (profile outside the repository)"]
    if project.approved(path, data):
        return ["trust: approved"]
    return [f"trust: pending {project.fingerprint(data)}",
            *(f"command: {field}: {value}" for field, value in project.commands(data).items())]


def origin(repository: Path) -> str:
    """`origin` URL of the profile's repository; `-` if git fails."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repository), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10,
            env={key: value for key, value in os.environ.items() if key not in project.GIT_ENVIRONMENT})
    except (OSError, subprocess.TimeoutExpired):
        return "origin: -"
    url = result.stdout.strip()
    return f"origin: {url}" if result.returncode == 0 and url else "origin: -"


PS = "/bin/ps"
OPPOSITE_MODES = ("bypassPermissions", "auto")


def permission(environment=None, ps: str | None = None, settings: Path | None = None) -> str | None:
    """`permission: ok|conflicting|not checked (...)` line for the Claude Code session; `None` without `CLAUDE_PID`."""
    environment = os.environ if environment is None else environment
    pid = environment.get("CLAUDE_PID", "").strip()
    if not pid:
        return None
    try:
        result = subprocess.run([ps or PS, "-o", "args=", "-p", pid], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"permission: not checked (ps: {_one_line(str(error))})"
    if result.returncode != 0:
        return f"permission: not checked ({_one_line(result.stderr or result.stdout) or 'ps failed'})"
    args = []
    for arg in result.stdout.split():  # `--permission-mode=<mode>` is the same as `--permission-mode <mode>`
        args += arg.split("=", 1) if arg.startswith("--permission-mode=") else [arg]
    if not args or os.path.basename(args[0]) != "claude":
        return "permission: not checked (process is not claude)"
    if "--dangerously-skip-permissions" in args:
        return "permission: conflicting (--dangerously-skip-permissions)"
    if "--permission-mode" in args[:-1]:
        mode = args[args.index("--permission-mode") + 1]
        return (f"permission: conflicting (--permission-mode {mode})" if mode in OPPOSITE_MODES
                else f"permission: ok ({mode} from arguments)")
    path = settings or Path.home() / ".claude" / "settings.json"
    try:
        mode = json.loads(path.read_text(encoding="utf-8")).get("permissions", {}).get("defaultMode")
    except FileNotFoundError:
        mode = None
    except (OSError, ValueError, AttributeError) as error:
        return f"permission: not checked (settings.json: {_one_line(str(error))})"
    if not mode:
        return "permission: ok (default when unset)"
    if mode in OPPOSITE_MODES:
        return f"permission: conflicting (settings.json defaultMode={mode})"
    return f"permission: ok ({mode} from settings.json)"


def _cli_open(cwd: Path, name: str | None, profiles: Path) -> int:
    try:
        who = identity()
    except Unavailable as error:
        print(f"reason: identity unavailable: {error.reason}")
        return 2
    try:
        chosen = project.select(profiles, cwd, name)
    except project.UndefinedSelection as error:
        print(f"reason: {error.reason}")
        print(f"candidates: {';'.join(error.candidates)}")
        for candidate in error.candidates:
            print(_candidate(profiles, candidate))
        return 2
    data = project.load_profile(chosen)
    repository = Path(data["repository"]).expanduser()
    lines = [f"identity: {who}", f"profile: {chosen}", roots(), plugin(), f"repository: {repository}",
              *trust(chosen, data), f"verified: {project.verified(data)}", origin(repository), permission(),
              *(project.adapter_line(file, os.environ) for file in project.adapters()), "--- profile ---",
              *(f"- {field}: {data[field]}" for field in (*project.FIELDS, *project.OPTIONAL_FIELDS)),
              "## Stack", data["stack"]]
    print("\n".join(line for line in lines if line is not None))
    return 0


def _cli_identity() -> int:
    try:
        print(f"identity: {identity()}\n{plugin()}")
    except Unavailable as error:
        print(f"reason: identity unavailable: {error.reason}")
        return 2
    return 0


def _candidate(profiles: Path, name: str) -> str:
    """`candidate: <name> | <repository>` for the `project` gate; an unreadable profile comes out as `-`."""
    try:
        data = project.load(profiles / f"{name}.md")
    except (OSError, UnicodeDecodeError, ValueError, project.InvalidProfile):
        return f"candidate: {name} | -"
    repository = Path(data.get("repository", "-")).expanduser()
    return f"candidate: {name} | {repository}"


def write_fields(file: Path, values: dict[str, str]) -> None:
    """Replaces the value of the `- field: value` lines before the first `## `; a missing field raises `request.Usage`.
    Atomic write (own temporary file in the same directory and `os.replace`), under the `.record.lock` lock of
    `record.add_note`, so that the two writes to `run.md` do not run over each other."""
    with (file.parent / ".record.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        text = file.read_text(encoding="utf-8")
        header, separator, rest = text.partition("\n## ")
        for field, value in values.items():
            header, replacements = re.subn(rf"(?m)^- {re.escape(field)}: .*$", lambda _: f"- {field}: {value}",
                                        header, count=1)
            if not replacements:
                raise request.Usage(f"field {field!r} missing in {file}")
        temp = file.with_name(file.name + ".fields.tmp")
        with temp.open("w", encoding="utf-8") as output:
            output.write(header + separator + rest)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, file)


def run_in_shell(command: str, cwd: Path, output=subprocess.PIPE, wrapper: str = "-") -> subprocess.CompletedProcess:
    """`/bin/sh -c <command>` in `cwd`, without the environment's `GIT_*`, stdout and stderr together in `output` (an open
    file or `subprocess.PIPE`). The result's `stdout` is the text, or `None` when `output` is a file.
    `command_wrapper` is the profile's (`rounds.wrap`)."""
    environment = {key: value for key, value in os.environ.items() if key not in project.GIT_ENVIRONMENT}
    return subprocess.run(rounds.wrap(["/bin/sh", "-c", command], wrapper), cwd=cwd, env=environment, text=True,
                          encoding="utf-8", errors="replace", stdout=output, stderr=subprocess.STDOUT)


def _fields_of(file: Path) -> dict[str, str]:
    """`- field: value` fields before the first `## `, like `request.read_run`, for a file that is not `run.md`."""
    fields: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").split("\n## ", 1)[0].splitlines():
        if match := request.RUN_FIELD.fullmatch(line.strip()):
            fields.setdefault(match[1].strip(), match[2].strip())
    return fields


def _require(fields: dict[str, str], names: tuple[str, ...], file: str) -> None:
    for name in names:
        if name not in fields:
            raise request.Usage(f"field {name!r} missing in {file}")


def _worktrees(repo: Path) -> list[tuple[str, str | None]]:
    """(real path, branch) of each worktree in `git worktree list --porcelain`; branch `None` if detached."""
    result = rounds.git(repo, "worktree", "list", "--porcelain")
    if result.returncode != 0:
        raise request.Usage(f"git worktree list failed in {repo}: {_one_line(result.stderr)}")
    items: list[tuple[str, str | None]] = []
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            items.append((os.path.realpath(line[len("worktree "):]), None))
        elif line.startswith("branch refs/heads/") and items:
            items[-1] = (items[-1][0], line[len("branch refs/heads/"):])
    return items


def _one_line(text: str) -> str:
    return " ".join(text.split()) or "-"


def _collisions(repo: Path, remote: str, branch: str, worktree: Path, existing: list[tuple[str, str | None]]) -> list[str]:
    matches: list[str] = []
    if rounds.git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0:
        matches.append(f"collision: branch {branch} (local)")
    if remote == "origin":
        result = rounds.git(repo, "ls-remote", "origin", f"refs/heads/{branch}")
        if result.returncode != 0:
            raise request.Usage(f"git ls-remote origin failed: {_one_line(result.stderr)}")
        if result.stdout.strip():
            matches.append(f"collision: branch {branch} (origin)")
    if os.path.realpath(worktree) in {path for path, _ in existing} or worktree.exists():
        matches.append(f"collision: worktree {worktree}")
    return matches


def _setup(run_dir: Path, command: str, worktree: Path) -> int:
    """Runs `setup` in the worktree and writes the note `setup: <code>`; prints the code and, if not 0, the `error:`."""
    result = run_in_shell(command.replace("{WORKTREE}", str(worktree)), worktree)
    record.add_note(run_dir, f"setup: {result.returncode}")
    print(f"setup: {result.returncode}")
    if result.returncode != 0:
        first = next((line.strip() for line in result.stdout.splitlines() if line.strip()), "-")
        print(f"error: {first}")
        return 1
    return 0


def _cli_worktree(run_dir: Path) -> int:
    """Stage 3, steps 4 and 5; raises `request.Usage` in the exit 2 cases."""
    for name in ("run.md", "environment.md", "project.md"):
        if not (run_dir / name).is_file():
            raise request.Usage(f"missing {name}: {run_dir / name}")
    run, text = request.read_run(run_dir)
    _require(run, ("repository", "remote", "base", "branch", "worktree", "environment"), "run.md")
    base = rounds.BASE.fullmatch(run["base"])
    if base is None:
        raise request.Usage(f"base in run.md without a full SHA: {run['base']!r}")
    try:
        project_name = project.load(run_dir / "project.md")
    except project.InvalidProfile as error:
        raise request.Usage(f"invalid project.md: {error}") from error
    setup_command = project_name.get("setup", "-")
    repo = Path(run["repository"]).expanduser()
    branch, worktree = run["branch"], run["worktree"]
    if (branch == "-") != (worktree == "-"):
        raise request.Usage(f"run.md with branch {branch} and worktree {worktree}: mixed state; record both or neither")

    if branch == "-":
        _require(run, ("proposed branch", "proposed worktree"), "run.md")
        branch, worktree = run["proposed branch"], run["proposed worktree"]
        existing = _worktrees(repo)
        if (os.path.realpath(worktree), branch) in existing:
            raise request.Usage(
                f"worktree {worktree} already exists on the proposed branch {branch}, but run.md has branch and worktree '-': "
                "partial state; check the worktree and record branch and worktree in run.md and environment.md before "
                "running again")
        collisions = _collisions(repo, run["remote"], branch, Path(worktree), existing)
        if collisions:
            print("\n".join(collisions))
            return 1
        _require(_fields_of(run_dir / "environment.md"), ("branch", "worktree"), "environment.md")
        created = rounds.git(repo, "worktree", "add", "-b", branch, worktree, base[1])
        if created.returncode != 0:
            raise request.Usage(f"git worktree add failed: {_one_line(created.stderr)}")
        # the manifest first: teardown reads it, and run.md only points to the worktree after the manifest records it
        write_fields(run_dir / "environment.md", {"branch": branch, "worktree": worktree})
        write_fields(run_dir / "run.md", {"branch": branch, "worktree": worktree})
        run, text = request.read_run(run_dir)
        redo_setup = True
    else:
        environment = _fields_of(run_dir / "environment.md")
        _require(environment, ("branch", "worktree", "environment"), "environment.md")
        divergent = [f"diverging manifest: {field} run.md={run[field]} environment.md={environment[field]}"
                       for field in ("branch", "worktree", "environment") if environment[field] != run[field]]
        current = rounds.git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
        if current.returncode != 0 or current.stdout.strip() != branch:
            divergent.append(f"diverging manifest: branch run.md={branch} worktree "
                               f"{worktree}={_one_line(current.stdout) if current.returncode == 0 else 'no git'}")
        if divergent:
            print("\n".join(divergent))
            return 1
        notes = re.findall(r"(?m)^- \S+ setup: (\S+)\s*$", text)
        redo_setup = not notes or notes[-1] != "0"

    inputs_dir = request.inputs_folder(run, text)
    inputs_dir.mkdir(parents=True, exist_ok=True)
    print(f"branch: {branch}")
    print(f"worktree: {worktree}")
    print(f"inputs: {inputs_dir}")
    if setup_command == "-":
        print("setup: -")
        return 0
    if not redo_setup:
        print("setup: 0")
        return 0
    return _setup(run_dir, setup_command, Path(worktree))


def _accepted_commit(report: Path) -> str:
    """The `commit:` of the build report already in `<run_dir>`, as `rounds.build` reads it."""
    if not report.is_file():
        raise request.Usage(f"missing report: {report}")
    try:
        text = report.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise request.Usage(f"{report} is not UTF-8: {error}") from error
    return rounds.clean(final.fields(text).get("commit", ""))


def _evidence_holds(evidence: Path, head: str, command: str) -> bool:
    """The existing evidence starts with `commit: <head>` and `$ <command>`."""
    if not evidence.is_file():
        return False
    return evidence.read_text(encoding="utf-8", errors="replace").splitlines()[:2] == [f"commit: {head}", f"$ {command}"]


def _gate(run_dir: Path, ex: rounds.Run, rerun: bool = False) -> int:
    """The Orchestrator gate in the clean worktree, with evidence and note; returns the gate code and raises
    `request.Usage` if it changes the worktree. Already recorded for the same `HEAD` and command, it only runs again
    with `rerun`."""
    nn, worktree = ex.nn, Path(ex.worktree)
    command = rounds.gate_command(ex)
    before = rounds.head(worktree)
    evidence = (run_dir / "evidence" / f"r{nn}-gate-orchestrator.txt").absolute()
    notes = re.findall(rf"(?m)^- \S+ gate r{nn}: (\S+)\s*$", ex.text)
    if notes and not rerun and _evidence_holds(evidence, before, command):
        print(f"gate r{nn}: {notes[-1]} (already recorded)")
        print(f"evidence: {evidence}")
        return int(notes[-1])
    evidence.parent.mkdir(parents=True, exist_ok=True)
    artifacts.clean(evidence.parent, nn)
    start = time.time()
    # the previous evidence only goes away once the gate is complete: an interrupted gate must not leave a header with
    # the new HEAD next to the old note, which the next call would take as recorded
    temp = evidence.with_name(evidence.name + ".tmp")
    with temp.open("w", encoding="utf-8") as output:
        output.write(f"commit: {before}\n$ {command}\n")
        output.flush()
        result = run_in_shell(command, worktree, output=output, wrapper=ex.profile.get("command_wrapper", "-"))
    # with no slot nothing ran: it is not a failed gate, so there is no note and no evidence
    if rounds.no_slot(result.returncode, temp.read_text(encoding="utf-8", errors="replace")):
        temp.unlink()
        raise request.Usage("gate did not run: no slot in the wrapper; run the same command again")
    # the note comes before the swap: a crash between the two leaves the old evidence, which does not hold for the new HEAD
    record.add_note(run_dir, f"gate r{nn}: {result.returncode}")
    os.replace(temp, evidence)
    # the copy does not touch the worktree: it comes before the checks, so that a resume after cleaning the worktree
    # still has the artifacts
    line = artifacts.copy_artifacts(run_dir, evidence.parent, nn, start)
    after = rounds.head(worktree)
    dirty = rounds.git(worktree, "status", "--porcelain").stdout.splitlines()
    if after != before:
        raise request.Usage(f"worktree changed by the gate: {before}→{after}")
    if dirty:
        raise request.Usage(f"worktree changed by the gate: status: {dirty[0]}")
    if line is not None:
        print(line)
    print(f"gate r{nn}: {result.returncode}")
    print(f"evidence: {evidence}")
    return result.returncode


def _cli_gate(run_dir: Path, rerun: bool, fix: bool) -> int:
    """`modes/review.md`, gate and quick fix; raises `request.Usage` in the exit 2 cases."""
    ex = _run(run_dir)
    if ex.run.get("phase") != "review":
        raise request.Usage(f"the gate only runs in phase: review, and run.md is in {ex.run.get('phase')!r}")
    if not (validated := ex.run.get("last validated commit")):
        raise request.Usage("run.md without last validated commit")
    if fix:  # each attempt's report stays in run_dir: the Reviewer reads the cause and teardown deletes <inputs>
        for report in ex.inputs_dir.glob(f"gate-r{ex.nn}-fix-*.md"):
            request.write_atomic(run_dir / report.name, report.read_bytes())
    current = rounds.head(ex.worktree)
    if fix and current == validated:
        raise request.Usage(f"fix without a new commit: HEAD is the last validated commit {validated}")
    descends = fix and current and rounds.git(
        ex.worktree, "merge-base", "--is-ancestor", validated, current).returncode == 0
    if current != validated and not descends:
        relation = "does not descend from" if fix else "differs from"
        raise request.Usage(f"HEAD {current or 'unreadable'} {relation} last validated commit {validated}")
    if dirty := rounds.git(ex.worktree, "status", "--porcelain").stdout.splitlines():
        raise request.Usage(f"dirty worktree before the gate: {dirty[0]}")
    if _gate(run_dir, ex, rerun) != 0:
        return 0
    if fix:
        note = f"quick fix r{ex.nn}: {validated}..{current}"
        record.add_note(run_dir, note, once=True)
        write_fields(run_dir / "run.md", {"last validated commit": current})
        print(note)
    for name, outcome in (not rerun and rounds.break_results(ex, current)) or rounds.run_breaks(ex):
        print(f"counterproof: {name}: {outcome}")
    return 0


def _run(run_dir: Path) -> rounds.Run:
    try:
        return rounds.Run(run_dir, "gate")
    except project.InvalidProfile as error:
        raise request.Usage(f"invalid project.md: {error}") from error


def _cli_build(run_dir: Path, report: str | None) -> int:
    """Stage 4, step 3; raises `request.Usage` in the exit 2 cases."""
    ex = _run(run_dir)
    nn = ex.nn
    name = report or f"round-{nn}-build.md"
    valid_items = (f"round-{nn}-build.md", f"round-{nn}-build-retry.md")
    if name not in valid_items:
        raise request.Usage(f"--report {name!r}, expected {' or '.join(valid_items)}")
    note = rf"(?m)^- \S+ build r{nn}: rounds\.py 0\s*$"
    if re.search(note, ex.text) and not (ex.inputs_dir / name).is_file():
        print(f"build r{nn}: rounds.py 0 (already recorded)")
        commit, current = _accepted_commit(run_dir / name), rounds.head(ex.worktree)
        if current != commit:
            raise request.Usage(f"HEAD {current or 'unreadable'} differs from the commit {commit} the build accepted in r{nn}")
    else:
        code = rounds.main(["build", str(run_dir), *(["--report", report] if report else [])])
        if code != 0:
            return code
        record.add_note(run_dir, f"build r{nn}: rounds.py 0", once=True)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Fire per-stage wrapper.")
    commands = parser.add_subparsers(dest="command", required=True)
    open_parser = commands.add_parser("open", help="prints identity, profile and sheet; exit 2 if unavailable")
    commands.add_parser("identity", help="prints the machine identity; exit 2 if unavailable")
    open_parser.add_argument("--cwd", type=Path, required=True)
    open_parser.add_argument("--name")
    open_parser.add_argument("--profiles", type=Path, default=project._profiles_dir())
    worktree_parser = commands.add_parser("worktree", help="creates the worktree, writes the manifest and runs the setup")
    worktree_parser.add_argument("run_dir", type=Path)
    build_parser = commands.add_parser("build", help="checks the delivery and writes the build note")
    build_parser.add_argument("run_dir", type=Path)
    build_parser.add_argument("--report")
    gate_parser = commands.add_parser("gate", help="in review, runs the Orchestrator gate and writes the evidence")
    gate_parser.add_argument("run_dir", type=Path)
    gate_parser.add_argument("--rerun", action="store_true", help="runs again on the same HEAD")
    gate_parser.add_argument("--fix", action="store_true", help="HEAD is the commit of a quick fix")
    args = parser.parse_args(argv)
    if args.command == "open":
        return _cli_open(args.cwd, args.name, args.profiles)
    if args.command == "identity":
        return _cli_identity()
    try:
        if args.command == "worktree":
            return _cli_worktree(args.run_dir)
        if args.command == "gate":
            return _cli_gate(args.run_dir, args.rerun, args.fix)
        return _cli_build(args.run_dir, args.report)
    except (request.Usage, OSError, ValueError) as error:
        print(f"reason: {_one_line(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
