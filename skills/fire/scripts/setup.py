#!/usr/bin/env python3
"""Mechanical part of `/fire:setup`: proposes the profile, proves the baseline and writes the session permissions.

Usage:
  python3 setup.py detect --cwd <dir> [--base <branch>]
  python3 setup.py check <profile> [--target <text>]... [--resource <name>] [--timeout <seconds>]
  python3 setup.py permissions <profile> [--xcode-logs] [--write [--replace]]

`detect` only reads, and reads the base commit, not the working tree. Prints a JSON with `fields` (`field`, `value`,
`source`), `options` (other values found, same format), `missing` (`field`, `reason`: a question for the human),
`read` (files that may contradict the proposal), `tests` (some test files) and `existing` (a profile already there).
`base` is a question when an integration branch such as develop is ahead of the default one; `--base` gives the answer.
Exit 1 with `reason: no tests found ...`: Fire needs a test suite. Exit 2 with `reason:`: no repository or no commit.

`check` creates a throwaway worktree at the profile's base, runs `setup`, `test` and `gate` there, and removes it, also
on failure. Each `<...>` of `test` takes one `--target`, quoted, in order; `--resource` replaces the platform's
placeholder. It stops at the first command that fails. Prints `<field>: <code> | <command>`, the end of the output,
`log:`, `problem:` lines, `warning:` lines (test files outside `test_paths`; files ignored by git that the tests cite and
a new worktree lacks), which do not change the result, and `verified: <SHA> <date>`, or `verified: -`. Exit 0: baseline green, recorded in
`<config>/verified.json` with the hash of the commands. Exit 1: baseline red, any earlier record dropped. Exit 2 with
`reason:`: nothing was proved (invalid profile, commands not approved, missing value, wrapper without a slot).

`permissions` prints the settings of a Fire session; `--write` saves them to `<config>/sessions/<name>.json` and prints
the command that opens the session. `--xcode-logs` adds reading DerivedData and the crash reports, of every project of
this user. Exit 2: a different file is already there and `--replace` was not given."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(os.path.abspath(__file__)).parent
sys.path.insert(0, str(SCRIPTS))
import project  # noqa: E402
import rounds  # noqa: E402
import step  # noqa: E402

SKILL = SCRIPTS.parent
TARGET = re.compile(r"<[^<>\s][^<>]*>")
TAIL = 15
AUTO_COMPACT = 400000


class Refused(Exception):
    """`reason:` line and exit code."""

    def __init__(self, reason: str, code: int = 2):
        super().__init__(reason)
        self.code = code


# --- detect ---------------------------------------------------------------------------------------------------------

NOT_OWN = re.compile(r"(^|/)(\.[^/]+|node_modules|vendor|Pods|third_party)/")


class Repository:
    """Files of one commit of the repository."""

    def __init__(self, root: Path, commit: str):
        self.root, self.commit = root, commit
        listed = rounds.git(root, "ls-tree", "-r", "-z", "--name-only", commit)
        self.files = [name for name in listed.stdout.split("\0") if name]
        # tests of installed tools and dependencies are not the project's
        self.own = [name for name in self.files if not NOT_OWN.search(name)]

    def __contains__(self, name: str) -> bool:
        return name in self.files

    def read(self, name: str) -> str:
        if name not in self:
            return ""
        shown = subprocess.run(["git", "-C", str(self.root), "show", f"{self.commit}:{name}"], capture_output=True)
        return shown.stdout.decode("utf-8", "replace")

    def matching(self, pattern: str) -> list[str]:
        return [name for name in self.own if re.search(pattern, name)]

    def containing(self, regex: str, pathspec: str) -> list[str]:
        found = rounds.git(self.root, "grep", "-l", "-z", "-E", "-e", regex, self.commit, "--", pathspec)
        names = [name.split(":", 1)[1] for name in found.stdout.split("\0") if name]
        return [name for name in names if not NOT_OWN.search(name)]


class Stack:
    """What one technology proposes: `values` maps a field to (value, source); `missing`, to the question."""

    def __init__(self, tests: list[str]):
        self.tests = tests
        self.values: dict[str, tuple[str, str]] = {}
        self.options: list[tuple[str, str, str]] = []
        self.missing: dict[str, str] = {}
        self.weak = False  # tests without a manifest: only the main stack when there is no other

    def paths(self, *by_name: str) -> None:
        """`test_paths` is one pathspec: the folder that holds every test or the name pattern that covers them all."""
        tops = {name.split("/", 1)[0] for name in self.tests if "/" in name}
        folder = [f"{tops.pop()}/*"] if len(tops) == 1 and all("/" in name for name in self.tests) else []
        # a folder such as src/ or lib/ holds code too
        folder = [f for f in folder if re.search(r"(?i)test|spec", f)]
        for candidate in (*folder, *by_name):
            if all(fnmatch.fnmatchcase(name, candidate) for name in self.tests):
                self.values["test_paths"] = (candidate, f"{len(self.tests)} test files, such as {self.tests[0]}")
                return
        counts = Counter(name.split("/", 1)[0] for name in self.tests if "/" in name)
        self.options += [("test_paths", f"{top}/*", f"{count} of {len(self.tests)} test files")
                         for top, count in counts.most_common(4)]
        self.missing["test_paths"] = f"no single pathspec covers the test files, such as {', '.join(self.tests[:3])}"


SIMPLE_NODE_RUNNER = re.compile(r"(?:node --test|(?:npx )?(?:vitest(?: run)?|jest|mocha))(?: --?[\w-]+(?:=\S+)?)*")
NODE_LOCKS = (("package-lock.json", "npm", "npm ci"), ("pnpm-lock.yaml", "pnpm", "pnpm install --frozen-lockfile"),
              ("yarn.lock", "yarn", "yarn install --frozen-lockfile"), ("bun.lock", "bun", "bun install --frozen-lockfile"),
              ("bun.lockb", "bun", "bun install --frozen-lockfile"))


def _node(repo: Repository) -> Stack | None:
    if "package.json" not in repo:
        return None
    stack = Stack(repo.matching(r"(^|/)(__tests__|tests?|spec)/.*\.[cm]?[jt]sx?$|\.(test|spec)\.[cm]?[jt]sx?$"))
    try:
        manifest = json.loads(repo.read("package.json"))
        scripts = manifest.get("scripts") or {}
        dependencies = {**(manifest.get("dependencies") or {}), **(manifest.get("devDependencies") or {})}
    except (ValueError, AttributeError, TypeError):
        scripts, dependencies = {}, {}
    lock, tool, install = next((item for item in NODE_LOCKS if item[0] in repo), ("package.json", "npm", "npm install"))
    if lock != "package.json" or dependencies:
        stack.values["setup"] = (f'cd "{{WORKTREE}}" && {install}', lock)
    script = str(scripts.get("test") or "")
    if not script or "no test specified" in script:
        stack.missing["test"] = stack.missing["gate"] = "package.json has no test script"
    else:
        run_test = "bun run test" if tool == "bun" else f"{tool} test"
        steps = [name for name in ("lint", "typecheck", "type-check") if name in scripts]
        stack.values["gate"] = (" && ".join([*(f"{tool} run {name}" for name in steps), run_test]),
                                f"package.json scripts: {', '.join([*steps, 'test'])}")
        if SIMPLE_NODE_RUNNER.fullmatch(script.strip()):
            separator = " --" if tool == "npm" else ""
            stack.values["test"] = (f"{run_test}{separator} <file>", f"package.json scripts.test: {script}")
        else:
            stack.missing["test"] = f"scripts.test may not run a single file: {script}"
            if runner := re.search(r"\b(vitest|jest|mocha)\b|node --test", script):
                direct = {"vitest": "npx vitest run", "node --test": "node --test"}.get(runner[0], f"npx {runner[0]}")
                stack.options.append(("test", f"{direct} <file>", f"runner of scripts.test: {script}"))
    stack.values["test_pattern"] = (r"(^|[^A-Za-z0-9_])(test|it)\(", "Node test functions")
    if stack.tests:
        stack.paths("*.test.*", "*.spec.*", "*__tests__/*", "*test/*", "*tests/*")
    return stack


def _python(repo: Repository) -> Stack | None:
    tests = repo.matching(r"(^|/)test_[^/]*\.py$|_test\.py$")
    manifests = [name for name in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "tox.ini", "pytest.ini")
                 if name in repo]
    if not tests and not manifests:
        return None
    stack = Stack(tests)
    stack.weak = not manifests
    prefix, sync, lock = next((item for item in (("uv run ", "uv sync", "uv.lock"),
                                                 ("poetry run ", "poetry install", "poetry.lock")) if item[2] in repo),
                              ("", "", ""))
    configured = [name for name in {*manifests, *repo.matching(r"^requirements[^/]*\.txt$")}
                  if name == "pytest.ini" or "pytest" in repo.read(name)]
    configured += repo.matching(r"(^|/)conftest\.py$")
    if configured:
        call = f"{prefix}pytest" if prefix else "python3 -m pytest"
        stack.values["test"] = (f"{call} <file>", f"pytest in {sorted(configured)[0]}")
        stack.values["gate"] = (call, f"pytest in {sorted(configured)[0]}")
    elif tests and (cases := repo.containing(r"^(import|from) unittest", "*.py")):
        call = f"{prefix}python3 -m unittest"
        tops = {name.split("/", 1)[0] if "/" in name else "." for name in tests}
        stack.values["test"] = (f"{call} <module>", f"unittest in {cases[0]}")
        stack.values["gate"] = (f"{call} discover -s {tops.pop()}" if len(tops) == 1 else f"{call} discover",
                                f"unittest in {cases[0]}")
    else:
        stack.missing["test"] = stack.missing["gate"] = "neither pytest nor unittest is declared"
    if sync:
        stack.values["setup"] = (f'cd "{{WORKTREE}}" && {sync}', lock)
    elif "requirements.txt" in repo or re.search(r"(?m)^dependencies\s*=\s*\[\s*[^\]\s]", repo.read("pyproject.toml")):
        stack.missing["setup"] = "the project declares dependencies and no lock says how to install them in a new worktree"
    stack.values["test_pattern"] = ("def test_[A-Za-z0-9_]*", "Python test functions")
    if tests:
        stack.paths("*test_*.py", "*_test.py")
    return stack


def _go(repo: Repository) -> Stack | None:
    if "go.mod" not in repo:
        return None
    stack = Stack(repo.matching(r"_test\.go$"))
    stack.values.update(test=("go test <package> -run <name>", "go.mod"),
                        gate=("go vet ./... && go test ./...", "go.mod"),
                        test_pattern=("func Test[A-Za-z0-9_]*", "Go test functions"),
                        test_paths=("*_test.go", "Go naming rule"))
    return stack


def _rust(repo: Repository) -> Stack | None:
    if "Cargo.toml" not in repo:
        return None
    attribute = r"#\[([a-z_]+::)*test[](]"
    tests = repo.containing(attribute, "*.rs")
    stack = Stack(tests)
    stack.values.update(test=("cargo test <name>", "Cargo.toml"), gate=("cargo test", "Cargo.toml"),
                        test_pattern=(attribute, "Rust test attribute"))
    if tests:
        stack.paths("*tests/*")
        if "test_paths" in stack.missing:
            stack.missing["test_paths"] = ("tests live in the same files as the code, and Fire asks for a first commit "
                                           "with tests only: choose the folder where new tests go")
            stack.options.append(("test_paths", "tests/*", "Cargo integration tests"))
    return stack


SWIFT_PATTERN = (r"func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)", "XCTest and Swift Testing")


def _swift(repo: Repository) -> Stack | None:
    if "Package.swift" not in repo:
        return None
    stack = Stack(repo.matching(r"(^|/)Tests/.*\.swift$"))
    stack.values.update(test=("swift test --filter <filter>", "Package.swift"), gate=("swift test", "Package.swift"),
                        test_pattern=SWIFT_PATTERN)
    if stack.tests:
        stack.paths("*Tests/*")
    return stack


def _gradle(repo: Repository) -> Stack | None:
    if "gradlew" not in repo:
        return None
    stack = Stack(repo.matching(r"(^|/)src/test/.*\.(java|kt|groovy)$"))
    builds = repo.matching(r"(^|/)build\.gradle(\.kts)?$|(^|/)libs\.versions\.toml$")
    android = next((name for name in builds if "com.android." in repo.read(name)), None)
    task = "testDebugUnitTest" if android else "test"
    source = f"gradlew and {android}" if android else "gradlew"
    stack.values.update(platform=("jvm-gradle", "gradlew"),
                        test=(f"./gradlew <module>:{task} --tests <filter>", source),
                        gate=(f"./gradlew {task}", source),
                        test_pattern=("^[[:space:]]*@Test", "JUnit"), test_paths=("*src/test/*", "Gradle layout"))
    stack.options.append(("gate", "./gradlew check", "gradlew"))
    if android:
        stack.missing["setup"] = "a new worktree has no local.properties: say how the build finds the Android SDK"
        stack.options.append(("setup", "printf 'sdk.dir=%s\\n' \"${ANDROID_HOME:?}\" > \"{WORKTREE}/local.properties\"",
                              android))
    return stack


def _xcode(repo: Repository) -> Stack | None:
    projects = sorted({match[1] for name in repo.files if (match := re.match(r"([^/]+\.xcodeproj)/", name))})
    if not projects:
        return None
    stack = Stack([name for name in repo.matching(r"Tests?/.*\.swift$|Tests?\.swift$")])
    stack.values["test_pattern"] = SWIFT_PATTERN
    if stack.tests:
        stack.paths("*Tests/*", "*Tests*")
    name = projects[0]
    schemes = sorted(match[1] for file in repo.files
                     if (match := re.fullmatch(re.escape(name) + r"/xcshareddata/xcschemes/(.+)\.xcscheme", file)))
    settings = repo.read(f"{name}/project.pbxproj")
    mac = "SDKROOT = macosx" in settings and "SDKROOT = iphoneos" not in settings
    if not mac:
        stack.values["platform"] = ("ios-simulator", name)
        stack.values["xcodeproj"] = (name, name)
    destination = "platform=macOS" if mac else "platform=iOS Simulator,name={SIMULATOR}"
    proposals = [(f"xcodebuild test -project {shlex.quote(name)} -scheme {shlex.quote(scheme)} -destination '{destination}'",
                  f"shared scheme {scheme}") for scheme in schemes]
    if len(projects) == 1 and len(schemes) == 1:
        command, source = proposals[0]
        stack.values["gate"] = (command, source)
        stack.values["test"] = (f"{command} -only-testing:<test>", source)
    else:
        reason = (f"more than one project: {', '.join(projects)}" if len(projects) > 1 else
                  f"more than one shared scheme: {', '.join(schemes)}" if schemes else f"{name} has no shared scheme")
        stack.missing["test"] = stack.missing["gate"] = reason
        for command, source in proposals:
            stack.options += [("gate", command, source), ("test", f"{command} -only-testing:<test>", source)]
    return stack


STACKS = (_node, _python, _go, _rust, _swift, _gradle, _xcode)
REQUIRED = ("test", "gate", "test_pattern", "test_paths")
GATE_TARGETS = ("ci", "check", "verify", "test")
TO_CONFER = re.compile(r"\.github/workflows/[^/]+\.ya?ml|\.gitlab-ci\.yml|(AGENTS|CLAUDE|CONTRIBUTING)\.md|Makefile")


INTEGRATION = ("develop", "development", "dev")


def _ahead(root: Path, base: str) -> tuple[str, int] | None:
    """(branch, commits) of the integration branch that has commits the default branch lacks."""
    for name in INTEGRATION:
        if name != base and (commit := base_commit(root, name)):
            count = int(rounds.git(root, "rev-list", "--count", f"{base_commit(root, base)}..{commit}").stdout or 0)
            if count:
                return name, count
    return None


def _base(root: Path) -> tuple[str | None, str]:
    """(branch, source) of the default branch; without a single answer, (None, reason)."""
    remote = rounds.git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD").stdout.strip()
    if remote.startswith("origin/"):
        return remote[len("origin/"):], "origin/HEAD"
    known = [name for name in ("main", "master")
             if any(_commit(root, ref) for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"))]
    if len(known) == 1:
        return known[0], "only main branch found"
    return None, "both main and master exist" if known else "origin/HEAD is not set and there is no main or master"


def _commit(root: Path, ref: str) -> str | None:
    found = rounds.git(root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    return found.stdout.strip() if found.returncode == 0 else None


def base_commit(root: Path, base: str) -> str | None:
    """Same choice as the run: `origin/<base>` and, without it, the local branch."""
    return _commit(root, f"refs/remotes/origin/{base}") or _commit(root, f"refs/heads/{base}")


def _existing(root: Path) -> str | None:
    if (root / project.IN_REPOSITORY).exists():
        return str(root / project.IN_REPOSITORY)
    for file in sorted(project._profiles_dir().glob("*.md")):
        try:
            if project._points_to(project.load(file).get("repository"), root):
                return str(file)
        except (OSError, UnicodeDecodeError, project.InvalidProfile):
            continue
    return None


def _stacks(repo: Repository) -> tuple[list[Stack], list[Stack], list[Stack]]:
    """(found, with tests, left aside: tests without a manifest beside a stack that has one)."""
    found = [stack for build in STACKS if (stack := build(repo))]
    tested = [stack for stack in found if stack.tests]
    loose = [stack for stack in tested if stack.weak] if any(not stack.weak for stack in tested) else []
    return found, [stack for stack in tested if stack not in loose], loose


def detect(cwd: Path, chosen: str | None = None) -> dict:
    try:
        root = project._checkout_root(cwd, [])
    except project.UndefinedSelection as error:
        raise Refused(error.reason) from error
    base, base_source = (chosen, "chosen by the human") if chosen else _base(root)
    if chosen and not base_commit(root, chosen):
        raise Refused(f"base {chosen} not found in {root}")
    commit = (base_commit(root, base) if base else None) or _commit(root, "HEAD")
    if commit is None:
        raise Refused(f"{root} has no commit")
    repo = Repository(root, commit)
    found, tested, loose = _stacks(repo)
    other = repo.matching(r"(?i)(^|/)(tests?|specs?|__tests__)/|[._-](test|spec)\.[a-z]+$")
    if not tested and (found or not other):
        raise Refused(f"no tests found at the base of {root}: Fire proves each delivery with the project's tests, so the "
                      "repository needs at least one before the setup", 1)

    name = re.sub(r"[^a-z0-9]+", "-", root.name.lower()).strip("-")
    fields = [("name", name, "repository folder")] if name else []
    missing: list[tuple[str, str]] = [] if name else [("name", "the folder name has no letter or digit")]
    options: list[tuple[str, str, str]] = []
    if base and not chosen and base_commit(root, base) and (ahead := _ahead(root, base)):
        missing.append(("base", f"{base_source} is {base}, but {ahead[0]} has {ahead[1]} commits that {base} lacks"))
        options += [("base", ahead[0], "integration branch"), ("base", base, base_source)]
    elif base:
        fields.append(("base", base, base_source))
    else:
        missing.append(("base", base_source))
    if len(tested) == 1:
        fields += [(field, *value) for field, value in tested[0].values.items()]
        missing += tested[0].missing.items()
        options += tested[0].options
    else:
        reason = "more than one technology has tests" if tested else "technology not recognized"
        missing += [(field, reason) for field in REQUIRED]
        for stack in tested:
            options += [(field, *value) for field, value in stack.values.items()] + stack.options
    for stack in loose:
        options += [(field, *stack.values[field]) for field in ("test", "gate") if field in stack.values]
    targets = re.findall(r"(?m)^([A-Za-z0-9_-]+)\s*:(?![=:])", repo.read("Makefile"))
    options += [("gate", f"make {target}", "Makefile") for target in GATE_TARGETS if target in targets]
    tests = [test for stack in tested for test in stack.tests] or other
    return {"repository": str(root), "commit": commit, "existing": _existing(root),
            "fields": [dict(zip(("field", "value", "source"), item)) for item in fields],
            "options": [dict(zip(("field", "value", "source"), item)) for item in options],
            "missing": [dict(zip(("field", "reason"), item)) for item in missing],
            "read": sorted(name for name in repo.files if TO_CONFER.fullmatch(name)), "tests": tests[:5]}


# --- check ----------------------------------------------------------------------------------------------------------

def _valid(file: Path) -> dict[str, str]:
    data, errors = project._read(file)
    if data is None or errors:
        raise Refused(f"{file} is invalid: {'; '.join(errors)}")
    return data


def _fill_targets(command: str, targets: list[str]) -> str:
    marks = TARGET.findall(command)
    if len(marks) != len(targets):
        raise Refused(f"test needs one --target for each of: {' '.join(marks) or '(none)'}")
    values = iter(targets)
    return TARGET.sub(lambda _: shlex.quote(next(values)), command)


def _run(command: str, worktree: Path, wrapper: str, log: Path, timeout: int) -> int | None:
    """Exit code, or `None` on timeout, with the whole process group ended and the output in `log`."""
    environment = {key: value for key, value in os.environ.items() if key not in project.GIT_ENVIRONMENT}
    with log.open("wb") as output:
        process = subprocess.Popen(rounds.wrap(["/bin/sh", "-c", command], wrapper), cwd=worktree, env=environment,
                                   stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            return process.wait(timeout=timeout)
        except BaseException as error:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            if isinstance(error, subprocess.TimeoutExpired):
                return None
            raise


def _roots(environment) -> tuple[Path, Path]:
    """(`FIRE_OUT`, `FIRE_WORKTREE_ROOT`), like the `roots:` line of `step.py open`."""
    out, trees = (Path(environment.get(name) or default).expanduser().resolve() for name, default in step.DEFAULT_ROOTS)
    return out, trees


def check(file: Path, targets: list[str], resource: str | None, timeout: int) -> int:
    data = _valid(file)
    if not project.approved(file, data):
        raise Refused(f"commands of {file} not approved by the human (hash {project.fingerprint(data)})")
    root = Path(data["repository"]).expanduser()
    sha = base_commit(root, data["base"])
    if sha is None:
        raise Refused(f"base {data['base']} not found in {root}")
    marker = project.load(project.platform_file(data["platform"]))["placeholder"]
    if marker != "-" and not resource:
        raise Refused(f"platform {data['platform']} needs --resource with the value of {marker}")
    commands = {"setup": data["setup"], "test": _fill_targets(data["test"], targets), "gate": data["gate"]}
    out, trees = _roots(os.environ)
    logs = out / "setup" / data["name"]
    logs.mkdir(parents=True, exist_ok=True)
    trees.mkdir(parents=True, exist_ok=True)
    worktree = trees / f".fire-setup-{data['name']}-{os.getpid()}"

    def ready(command: str) -> str:
        if marker != "-":
            command = command.replace(marker, resource or "")
        return project.replace_worktree(command.replace(project.BASE_SHA, sha), str(worktree))

    problems: list[str] = []
    created = rounds.git(root, "worktree", "add", "--detach", str(worktree), sha)
    if created.returncode != 0:
        raise Refused(f"git worktree add failed: {' '.join(created.stderr.split())}")
    try:
        if rounds.git(worktree, "grep", "-q", "-E", "-e", data["test_pattern"], "--", data["test_paths"]).returncode != 0:
            problems.append(f"test_pattern finds no test in test_paths ({data['test_paths']})")
        for field, command in commands.items():
            if command == "-":
                print(f"{field}: -")
                continue
            command, log = ready(command), logs / f"{field}.log"
            print(f"running {field}: {command}", file=sys.stderr, flush=True)
            # the run calls the setup without the wrapper
            wrapper = "-" if field == "setup" else data["command_wrapper"]
            code = _run(command, worktree, wrapper, log, timeout)
            output = log.read_text(encoding="utf-8", errors="replace").rstrip()
            if rounds.no_slot(code, output):
                raise Refused(f"command_wrapper gave no slot, {field} did not run: try again")
            print(f"{field}: {f'timeout after {timeout}s' if code is None else code} | {command}")
            print("\n".join(f"  {line}" for line in output.splitlines()[-TAIL:]))
            print(f"log: {log}")
            if code != 0:
                problems.append(f"{field} does not pass at the base")
                break
            if changed := rounds.git(worktree, "status", "--porcelain").stdout.split("\n")[:-1]:
                problems.append(f"{field} leaves changed files in the worktree: {', '.join(l[3:] for l in changed[:5])}")
                break
        warnings = _warnings(root, sha, worktree, data["test_paths"])
    finally:
        _remove(root, worktree, data["teardown"], ready, timeout, logs)

    for problem in problems:
        print(f"problem: {problem}")
    for warning in warnings:
        print(f"warning: {warning}")
    project.record_verified(data, None if problems else sha, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    print(f"verified: {project.verified(data)}")
    return 1 if problems else 0


def _warnings(root: Path, sha: str, worktree: Path, test_paths: str) -> list[str]:
    """What the green commands do not show: tests the profile leaves out and local files the tests need."""
    warnings = []
    covered = {name for name in rounds.git(worktree, "ls-files", "-z", "--", test_paths).stdout.split("\0") if name}
    tests = {test for stack in _stacks(Repository(root, sha))[1] for test in stack.tests}
    if outside := sorted(tests - covered):
        warnings.append(f"{len(outside)} of {len(tests)} test files are outside test_paths ({test_paths}), such as "
                        f"{', '.join(outside[:3])}")
    listed = rounds.git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory").stdout
    local = [name.rstrip("/") for name in listed.split("\0") if name and not (worktree / name).exists()]
    texts = {name: (worktree / name).read_text(encoding="utf-8", errors="replace")
             for name in sorted(tests | covered) if (worktree / name).is_file()}
    # git may list a folder and, again, an ignored one inside it
    for path in (path for path in local if not any(path.startswith(f"{other}/") for other in local)):
        # a single word such as `build` only counts as a path between quotes or slashes
        cited = re.compile(rf"(?<![\w.-]){re.escape(path)}(?![\w-])" if "/" in path else
                           rf"[\"'`/]{re.escape(path)}[\"'`/]")
        if by := next((name for name, text in texts.items() if cited.search(text)), None):
            warnings.append(f"{by} cites {path}, which git ignores and a new worktree does not have")
    return warnings


def _remove(root: Path, worktree: Path, teardown: str, ready, timeout: int, logs: Path) -> None:
    if teardown != "-":
        code = _run(ready(teardown), worktree, "-", logs / "teardown.log", timeout)
        if code != 0:
            print(f"teardown: {code} | {ready(teardown)}\nlog: {logs / 'teardown.log'}")
    removed = rounds.git(root, "worktree", "remove", "--force", str(worktree))
    if removed.returncode != 0:
        print(f"worktree not removed: {worktree}: {' '.join(removed.stderr.split())}")


# --- permissions ----------------------------------------------------------------------------------------------------

# the workers call `git -C <folder>`: with `cd <folder> && git ...`, Claude Code always asks
WORKTREE_GIT = ("status", "diff", "log", "show", "grep", "ls-files", "rev-parse", "add", "mv", "rm", "commit")
REPOSITORY_GIT = ("status", "diff", "log", "show", "grep", "ls-tree", "rev-parse", "fetch")
WITHOUT_ARGUMENTS = ("status", "diff", "log", "show")
# where Xcode leaves the build and test logs and macOS the crash reports, also those of the simulator
XCODE_LOGS = ("~/Library/Developer/Xcode/DerivedData", "~/Library/Logs/DiagnosticReports")
DENY = ("Bash(git push)", "Bash(git push *)", "Bash(git -C * push)", "Bash(git -C * push *)")


def plugin_rules(skill: Path) -> list[str]:
    """Rules for the skill's scripts. In the plugin cache the version becomes `*`, so an update keeps them valid."""
    plugin = skill.parent.parent
    installed = plugin.parts[-4:-2] and "/plugins/cache/" in f"{plugin}/"
    root = f"{plugin.parent}/*" if installed else str(plugin)
    readable = plugin.parent if installed else plugin
    return [f"Bash(python3 {root}/skills/fire/scripts/*)", f"Bash(sh '{root}/skills/fire/scripts/probe.sh' *)",
            f"Read(/{readable}/**)"]


def _prefix_rules(command: str) -> list[str]:
    """`Bash(<prefix> *)` of each part of the command, up to the first placeholder and without trailing flags."""
    rules = []
    for part in re.split(r"&&|\|\||[;|]", command):
        words = re.split(r"[<{]", part, maxsplit=1)
        prefix = words[0].split() if len(words) == 1 or words[0].endswith(" ") else words[0].split()[:-1]
        while len(prefix) > 2 and prefix[-1].startswith("-"):
            prefix.pop()
        if prefix and prefix[0] != "cd":
            rules.append(f"Bash({' '.join(prefix)} *)")
    return rules


def session_settings(data: dict[str, str], environment, skill: Path, file: Path, xcode_logs: bool = False) -> dict:
    out, trees = _roots(environment)
    repository = os.path.abspath(os.path.expanduser(data["repository"]))
    tools = project.load(project.platform_file(data["platform"]))["tools"].split(";")
    tests = _prefix_rules(data["test"])
    allow = [*plugin_rules(skill), f"Read(/{os.path.abspath(file)})",
             *(f"Read(/{os.path.expanduser(folder)}/**)" for folder in XCODE_LOGS if xcode_logs),
             *(f"Bash(git -C {trees}/* {command} *)" for command in WORKTREE_GIT),
             # with a `*` in the middle of the rule, the final ` *` requires an argument
             *(f"Bash(git -C {trees}/* {command})" for command in WITHOUT_ARGUMENTS),
             *(f"Bash(git -C {repository} {command} *)" for command in REPOSITORY_GIT),
             *tests,
             # the platform's preflight looks for the tool and its version
             "Bash(command -v *)", *(f"{re.split('[ )]', rule)[0]} --version)" for rule in tests),
             # `git` is covered above, one subcommand at a time
             *(f"Bash({tool} *)" for tool in tools if tool != "git"),
             "Bash(printenv CLAUDE_PID)", "Bash(/bin/ps -o args= -p *)", "Bash(date -u *)", "Bash(echo *)"]
    for field in ("command_wrapper", "knowledge_command"):
        if data[field] != "-":
            allow.append(f"Bash({' '.join(os.path.expanduser(word) for word in data[field].split())} *)")
    return {"autoCompactWindow": AUTO_COMPACT,
            "permissions": {"allow": list(dict.fromkeys(allow)), "deny": list(DENY),
                            "additionalDirectories": [str(out), str(trees)]}}


def permissions(file: Path, xcode_logs: bool, write: bool, replace: bool) -> int:
    data = _valid(file)
    text = json.dumps(session_settings(data, os.environ, SKILL, file, xcode_logs), indent=2, ensure_ascii=False) + "\n"
    if not write:
        print(text, end="")
        return 0
    session = project.config_dir() / "sessions" / f"{data['name']}.json"
    if session.exists() and session.read_text(encoding="utf-8") != text and not replace:
        raise Refused(f"{session} exists with other content: compare it and use --replace")
    session.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=session.parent, prefix=".session-", delete=False, encoding="utf-8") as output:
        output.write(text)
    os.replace(output.name, session)
    print(f"session: {session}")
    print(f"open with: claude --permission-mode acceptEdits --settings {shlex.quote(str(session))}")
    return 0


def main(argv: list[str]) -> int:
    parser = project._Parser(description="Mechanical part of /fire:setup.")
    commands = parser.add_subparsers(dest="command", required=True)
    detect_parser = commands.add_parser("detect", help="proposes the profile of the repository of --cwd")
    detect_parser.add_argument("--cwd", type=Path, required=True)
    detect_parser.add_argument("--base")
    check_parser = commands.add_parser("check", help="runs setup, test and gate in a throwaway worktree of the base")
    check_parser.add_argument("profile", type=Path)
    check_parser.add_argument("--target", action="append", default=[])
    check_parser.add_argument("--resource")
    check_parser.add_argument("--timeout", type=int, default=3600)
    permissions_parser = commands.add_parser("permissions", help="prints or writes the settings of the Fire session")
    permissions_parser.add_argument("profile", type=Path)
    permissions_parser.add_argument("--xcode-logs", action="store_true")
    permissions_parser.add_argument("--write", action="store_true")
    permissions_parser.add_argument("--replace", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "detect":
            print(json.dumps(detect(args.cwd, args.base), indent=2, ensure_ascii=False))
            return 0
        if args.command == "check":
            return check(args.profile, args.target, args.resource, args.timeout)
        return permissions(args.profile, args.xcode_logs, args.write, args.replace)
    except Refused as error:
        print(f"reason: {error}")
        return error.code
    except OSError as error:
        print(f"reason: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
