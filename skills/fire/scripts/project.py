#!/usr/bin/env python3
"""Loads, validates, approves and freezes the Fire project profile (format in `references/profile.md`).

Usage:
  python3 project.py validate <file>
  python3 project.py select --cwd <dir> [--name <project>] [--profiles <dir>]
  python3 project.py approve <file> --hash <hash>
  python3 project.py freeze <file> <run_dir>
  python3 project.py run <run_dir>

`validate` exits with 0 and no text if the profile is valid; with 1 and one error per line on stderr if it is
invalid, unreadable or has duplicate fields with different values. It also requires `platform` to name a valid
`platforms/<id>.md` and checks placeholders, `xcodeproj` and the gates against what that platform declares
(`placeholder`, `profile_fields`).

`select` prints the profile path and exits with 0: it uses `.fire/project.md` in the main checkout of the repository of
`--cwd` and, without it, the profile in `--profiles` whose `repository` is that one. Without a single valid profile,
exits with 2 and prints to stdout `reason: <text>` and `candidates: <a;b>`.
`--profiles` takes `$FIRE_PROJECTS` when set and not empty, otherwise `<config>/projects`. `<config>` is `$FIRE_CONFIG`
or `~/.config/fire`.

`approve` records in `<config>/approved.json` that the human approved the commands of a `.fire/project.md`, which come
from the repository and may be third-party. `--hash` is the one `step.py open` showed next to the commands: if the file
has changed since, exits with 2 and does not approve.

`freeze` writes `<run_dir>/project.md`, the profile with all fields (omitted ones with the default value). Exits with 2,
writing nothing, if the profile is invalid, if its commands were not approved or if the copy already exists.

`run` resolves the project of an existing run: prints `project: <name>` and `profile: <path>` and exits with 0 when
`run.md` has the `project:` note and `project.md` is a valid copy; otherwise exits with 2 and prints to stdout
`reason: <text>`.

A usage error (missing or invalid argument) exits with 1, with the message on stderr and empty stdout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

FIELDS = (
    "profile", "name", "repository", "worktree_prefix", "key", "bug_branch", "feature_branch",
    "base", "forbidden_bases", "platform", "xcodeproj", "test", "gate",
    "test_pattern", "test_paths", "database_trigger", "handoff", "teardown",
)
# absence is the same as `-`
OPTIONAL_FIELDS = ("setup", "execution_authorization", "sensitive_paths", "red", "command_wrapper",
                    "knowledge", "knowledge_command", "ontology")
# value of a field the profile omits; `worktree_prefix` comes from the name, and `repository` in `.fire/project.md`, from its folder
DEFAULTS = {
    "key": "-", "bug_branch": "fix", "feature_branch": "feat", "forbidden_bases": "-", "platform": "generic",
    "xcodeproj": "-", "database_trigger": "database", "handoff": "-", "teardown": "-",
    **{field: "-" for field in OPTIONAL_FIELDS},
}
DEFAULT_STACK = ("3. The language's standard library, in the version the project declares.\n"
                "4. The platform: what the framework in use already offers.")
# what Fire or a worker executes: changing one of these in a `.fire/project.md` asks for a new approval
COMMAND_FIELDS = ("test", "gate", "setup", "teardown", "command_wrapper",
                     "knowledge_command")
IN_REPOSITORY = Path(".fire") / "project.md"
PLATFORMS = Path(__file__).resolve().parent.parent / "platforms"
ADAPTERS = PLATFORMS.parent / "adapters"
PLATFORM_FIELDS = ("platform", "id", "tools", "probe", "placeholder", "profile_fields")
# profile fields the platform may require to be filled; in the other profiles they are `-`
PLATFORM_PROFILE_FIELDS = ("xcodeproj",)
PLATFORM_SECTIONS = ("## Preflight", "## Resources", "## Teardown")
OPTIONAL_PLATFORM_SECTION = "## Hosts"
VALIDATION_PLATFORM_SECTION = "## Visual validation"
NEW_TESTS_PLATFORM_SECTION = "## New tests"
REAL_USE_PLATFORM_SECTION = "## Real use"
FIXED_TRIGGERS = ("sync", "security", "cross-module", "ontology", "human")
WORKTREE = "{WORKTREE}"
# SHA of the run's base (`run.md`, `base: <ref> @ <sha>`); only in `gate`, which compares against the base
BASE_SHA = "{BASE_SHA}"
# `handoff` is text for the human, replaced by the Orchestrator in stage 6
HANDOFF_FIELDS = ("{BRANCH}", "{BASE}", "{RUN_DIR}")
MAY_BE_EMPTY = ("key", "forbidden_bases", "handoff", "teardown", "xcodeproj", *OPTIONAL_FIELDS)
# variables that make git answer for a repository other than the one in `-C`
GIT_ENVIRONMENT = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

FIELD = re.compile(r"^-\s+([^\s:]+):\s*(.*?)\s*$")
WRAPPING_BACKTICKS = re.compile(r"`([^`]*)`")
# `${NAME}` is shell expansion, not a placeholder
PLACEHOLDER = re.compile(r"(?<!\$)\{[A-Z_]+\}")
PROJECT_NOTE = re.compile(r"^- \S+ project: (\S+)(?: from (.+?))?\s*$")
SLUG = re.compile(r"[a-z0-9-]+")
VARIABLES = re.compile(r"[A-Z_][A-Z0-9_]*(;[A-Z_][A-Z0-9_]*)*")
LOWERCASE = re.compile(r"[a-z]+")
BASES = re.compile(r"-|[^\s;]+(;[^\s;]+)*")
TOOLS = re.compile(r"[a-z0-9._-]+(;[a-z0-9._-]+)*")
# the orchestrator pastes the probe unquoted into a command: no shell metacharacters
PROBE = re.compile(r"[A-Za-z0-9_./=-]+( [A-Za-z0-9_./=-]+)*")


class InvalidProfile(ValueError):
    pass



def replace_worktree(command: str, worktree: str) -> str:
    """Replaces `{WORKTREE}` with the path quoted according to the profile's quotes around it: outside quotes, with
    `shlex.quote`; inside double quotes, with `\\`, `"`, `$` and the backtick escaped; inside single quotes, closing and
    reopening the quote (`'\\''`). A path without special characters comes out as is in the last two cases."""
    output: list[str] = []
    state, i = "", 0
    while i < len(command):
        if command.startswith(WORKTREE, i):
            if not state:
                output.append(shlex.quote(worktree))
            elif state == '"':
                output.append(re.sub(r'([\\"$`])', r"\\\1", worktree))
            else:
                output.append(worktree.replace("'", "'\\''"))
            i += len(WORKTREE)
            continue
        c = command[i]
        if c == "\\" and state != "'" and i + 1 < len(command):
            output.append(command[i:i + 2])
            i += 2
            continue
        if not state and c in "'\"":
            state = c
        elif state and c == state:
            state = ""
        output.append(c)
        i += 1
    return "".join(output)

def _register(data: dict[str, str], key: str, value: str) -> None:
    if key in data and data[key] != value:
        raise InvalidProfile(f"{key}: conflicting values ({data[key]!r} and {value!r})")
    data[key] = value


def load(path: Path) -> dict[str, str]:
    """`- field: value` fields before the first `## `; each section becomes a key with its non-empty lines.

    In the header, only a blank line, a `# ...` title and a field are accepted; anything else raises `InvalidProfile`.

    `## Stack` becomes `stack`; any other section becomes `## Title`, which `validate` rejects and
    `validate_platform` accepts for the platform's sections."""
    header: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            sections.append(("stack" if title == "Stack" else f"## {title}", []))
        elif sections:
            if line.strip():
                sections[-1][1].append(line.strip())
        else:
            header.append(line)

    data: dict[str, str] = {}
    for line in header:
        if not line.strip() or line.startswith("# "):
            continue
        field = FIELD.match(line)
        if field is None:
            raise InvalidProfile(f"unrecognized line: {line!r}")
        value = field[2]
        if wrapped := WRAPPING_BACKTICKS.fullmatch(value):
            value = wrapped[1]
        _register(data, field[1], value)
    for key, lines in sections:
        _register(data, key, "\n".join(lines))
    return data


def config_dir() -> Path:
    """`$FIRE_CONFIG` or `~/.config/fire`: profiles, platforms, adapters and approvals of the person using Fire."""
    return Path(os.environ.get("FIRE_CONFIG") or Path.home() / ".config" / "fire")


def adapters() -> list[Path]:
    """The skill's adapters and the ones in `<config>/adapters`: with the same name, the skill's holds."""
    return [file for folder in (ADAPTERS, config_dir() / "adapters") for file in sorted(folder.glob("*.md"))
            if SLUG.fullmatch(file.stem) and (folder == ADAPTERS or not (ADAPTERS / file.name).exists())]


def adapter_line(file: Path, environment) -> str:
    """`adapter: <host> | <status> | <detected or -> | <path>`, from the `Status:` and `Signal:` lines of the header.

    `Signal` is a list of variables separated by `;`: the host is detected when all have a value. An unreadable file
    comes out as `unsupported`."""
    try:
        header = file.read_text(encoding="utf-8").split("\n## ", 1)[0]
    except (OSError, UnicodeDecodeError):
        header = ""
    fields = dict(re.findall(r"(?m)^(Status|Signal): *(.*?) *$", header))
    signal = fields.get("Signal", "")
    detected = VARIABLES.fullmatch(signal) and all(environment.get(name) for name in signal.split(";"))
    status = "supported" if fields.get("Status") == "supported" else "unsupported"
    return f"adapter: {file.stem} | {status} | {'detected' if detected else '-'} | {file}"


def from_repository(path: Path) -> bool:
    """The profile is the `.fire/project.md` versioned in a repository."""
    return path.parts[-2:] == IN_REPOSITORY.parts


def load_profile(path: Path) -> dict[str, str]:
    """The profile with all fields: the omitted ones get the default."""
    data = load(path)
    if from_repository(path):
        if "repository" in data:
            raise InvalidProfile(f"repository: not declared in {IN_REPOSITORY}, the file's folder is used")
        data["repository"] = os.path.abspath(path.parent.parent)
    if "name" in data:
        data.setdefault("worktree_prefix", f"{data['name']}-fire")
    data.setdefault("stack", DEFAULT_STACK)
    return {**DEFAULTS, **data}


def expected_name(path: Path, data: dict[str, str]) -> str:
    """The name `validate` requires: the file's or, in `.fire/project.md`, the one it declares."""
    return data.get("name", "") if from_repository(path) else path.stem


def commands(data: dict[str, str]) -> dict[str, str]:
    return {field: data[field] for field in COMMAND_FIELDS if data.get(field, "-") != "-"}


def fingerprint(data: dict[str, str]) -> str:
    """Hash of the repository (real path) and of the profile's commands."""
    root = os.path.realpath(os.path.expanduser(data["repository"]))
    return hashlib.sha256(json.dumps([root, commands(data)], sort_keys=True).encode()).hexdigest()


def _approved_file() -> list[str]:
    """Approved hashes; a missing or unreadable file approves nothing."""
    try:
        loaded = json.loads((config_dir() / "approved.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [h for h in loaded if isinstance(h, str)] if isinstance(loaded, list) else []


def approved(path: Path, data: dict[str, str]) -> bool:
    """A profile outside the repository belongs to the person using Fire and needs no approval."""
    return not from_repository(path) or fingerprint(data) in _approved_file()


def _write_config(name: str, content) -> None:
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=folder, prefix=f".{name}-", delete=False, encoding="utf-8") as output:
        json.dump(content, output, indent=1)
    os.replace(output.name, folder / name)


def approve(data: dict[str, str]) -> None:
    _write_config("approved.json", sorted({*_approved_file(), fingerprint(data)}))


def _verified_file() -> dict[str, dict[str, str]]:
    """Baselines proved by `setup.py check`, by fingerprint; a missing or unreadable file proves nothing."""
    try:
        loaded = json.loads((config_dir() / "verified.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def verified(data: dict[str, str]) -> str:
    """`<SHA> <date>` of the green baseline with these commands, or `-`."""
    entry = _verified_file().get(fingerprint(data))
    return f"{entry.get('sha')} {entry.get('date')}" if isinstance(entry, dict) else "-"


def record_verified(data: dict[str, str], sha: str | None, date: str) -> None:
    """Records the green baseline; with `sha` `None`, drops the record."""
    entries = {key: value for key, value in _verified_file().items() if key != fingerprint(data)}
    if sha is not None:
        entries[fingerprint(data)] = {"name": data["name"], "sha": sha, "date": date}
    _write_config("verified.json", entries)


def _valid_key(value: str) -> bool:
    if value == "-":
        return True
    try:
        return re.compile(value).search("") is None
    except (re.error, OverflowError, RecursionError):
        return False


def validate_platform(data: dict[str, str], file_name: str) -> list[str]:
    """Platform errors (`platforms/<id>.md`, already through `load`); an empty list when valid."""
    errors: list[str] = []
    known = (*PLATFORM_FIELDS, *PLATFORM_SECTIONS, OPTIONAL_PLATFORM_SECTION, VALIDATION_PLATFORM_SECTION,
                  NEW_TESTS_PLATFORM_SECTION, REAL_USE_PLATFORM_SECTION)
    errors.extend(f"{key}: unknown field or section" for key in data if key not in known)

    def require(field: str, is_valid, rule: str) -> None:
        if field not in data:
            errors.append(f"{field}: missing field")
        elif not is_valid(data[field]):
            errors.append(f"{field}: {rule}")

    require("platform", lambda v: v == "fire-platform/1", "must be fire-platform/1")
    require("id", lambda v: SLUG.fullmatch(v) and v == file_name,
          f"must be [a-z0-9-]+ and equal to the file name without .md ({file_name})")
    require("tools", TOOLS.fullmatch, "must be [a-z0-9._-]+ separated by ';', without spaces")
    require("probe", lambda v: PROBE.fullmatch(v) and (v.split(" ")[0] in data.get("tools", "").split(";")
                                                      or (v.startswith("./") and ".." not in v.split(" ")[0].split("/"))),
          "must be words of [A-Za-z0-9_./=-] separated by spaces, the first one in tools or starting with ./ (relative to the worktree, without '..')")
    require("placeholder", lambda v: v == "-" or (PLACEHOLDER.fullmatch(v) and v != WORKTREE),
          f"must be '-' or a marker {{NAME}} of [A-Z_] other than {WORKTREE}")
    require("profile_fields", lambda v: v == "-" or all(c in PLATFORM_PROFILE_FIELDS for c in v.split(";")),
          f"must be '-' or names from {';'.join(PLATFORM_PROFILE_FIELDS)} separated by ';', without spaces")
    errors.extend(f"{section}: missing or empty section" for section in PLATFORM_SECTIONS if not data.get(section))
    return errors


def platform_file(name: str, platforms: Path = PLATFORMS) -> Path:
    """The skill's `<id>.md` or, if it has none, the one in `<config>/platforms`."""
    from_skill, external = platforms / f"{name}.md", config_dir() / "platforms" / f"{name}.md"
    return external if not from_skill.exists() and external.exists() else from_skill


def _platform(name: str, platforms: Path) -> tuple[dict[str, str] | None, str | None]:
    """`(data, None)` if `name` is a usable platform in `platforms`; otherwise `(None, reason)`."""
    if not SLUG.fullmatch(name):
        return None, "must be [a-z0-9-]+, the name of a platforms/<id>.md"
    file = platform_file(name, platforms)
    if not file.exists():
        return None, f"{file} does not exist"
    try:
        data = load(file)
        errors = validate_platform(data, name)
    except (OSError, UnicodeDecodeError, InvalidProfile) as error:
        errors = [str(error)]
    if errors:
        return None, f"{file} is invalid ({'; '.join(errors)})"
    return data, None


def validate(profile: dict[str, str], file_name: str, platforms: Path = PLATFORMS) -> list[str]:
    """Profile errors, one per item; an empty list when valid.

    `platform` must name a file in `platforms` that passes `validate_platform`; with it loaded, placeholders,
    `xcodeproj`, `test` and `gate` are checked against what the platform declares.
    With an invalid platform only the `platform:` error counts, and those rules are skipped."""
    errors: list[str] = []
    platform_data, platform_error = (
        _platform(profile["platform"], platforms) if "platform" in profile else (None, None))
    marker = "-" if platform_data is None else platform_data["placeholder"]
    accepted: tuple[str, ...] | None = None  # without a usable platform, placeholders are not judged
    if platform_data is not None:
        accepted = (WORKTREE,) if marker == "-" else (marker, WORKTREE)
    with_empty_value = f"{', '.join(MAY_BE_EMPTY[:-1])} e {MAY_BE_EMPTY[-1]}"

    for key in profile:
        if key.startswith("## "):
            errors.append(f"{key}: unknown section (only '## Stack' exists)")
        elif key != "stack" and key not in (*FIELDS, *OPTIONAL_FIELDS):
            errors.append(f"{key}: unknown field")
        else:
            if key in FIELDS and key not in MAY_BE_EMPTY and profile[key] == "-":
                errors.append(f"{key}: '-' is only accepted in {with_empty_value}")
            if accepted is not None:
                # setup runs before the platform resources: only the worktree exists
                accepted_in_field = ((WORKTREE,) if key == "setup"
                                    else (*accepted, BASE_SHA) if key == "gate"
                                    else HANDOFF_FIELDS if key == "handoff" else accepted)
                for finding in PLACEHOLDER.findall(profile[key]):
                    if finding not in accepted_in_field:
                        errors.append(
                            f"{key}: unknown placeholder {finding} (accepted: {', '.join(accepted_in_field)})")

    def require(field: str, is_valid, rule: str) -> None:
        if field not in profile:
            errors.append(f"{field}: missing field")
        elif not is_valid(profile[field]):
            errors.append(f"{field}: {rule}")

    require("profile", lambda v: v == "fire-project/1", "must be fire-project/1")
    require("name", lambda v: SLUG.fullmatch(v) and v == file_name,
          f"must be [a-z0-9-]+ and equal to the file name without .md ({file_name})")
    require("repository", lambda v: os.path.isabs(os.path.expanduser(v)), "must be an absolute path (~ accepted)")
    require("worktree_prefix", SLUG.fullmatch, "must be [a-z0-9-]+")
    require("key", _valid_key, "must be '-' or a valid regex that does not match empty text")
    require("bug_branch", LOWERCASE.fullmatch, "must be [a-z]+")
    require("feature_branch", LOWERCASE.fullmatch, "must be [a-z]+")
    require("base", lambda v: v != "-" and v != "" and ".." not in v and not re.search(r"\s", v),
          "must be a branch name without spaces or '..', not empty and not '-'")
    require("forbidden_bases",
          lambda v: BASES.fullmatch(v) and profile.get("base") not in v.split(";"),
          "must be '-' or names separated by ';' without spaces, not including base")
    if "platform" not in profile:
        errors.append("platform: missing field")
    elif platform_error is not None:
        errors.append(f"platform: {platform_error}")
    # without a usable platform only presence is checked: the `platform:` error already blocks the profile
    valid_xcodeproj = valid_gate = lambda v: True
    xcodeproj_rule = gate_rule = ""
    if platform_data is not None:
        if "xcodeproj" in platform_data["profile_fields"].split(";"):
            valid_xcodeproj, xcodeproj_rule = (lambda v: v.endswith(".xcodeproj")), "must end in .xcodeproj"
        else:
            valid_xcodeproj, xcodeproj_rule = (lambda v: v == "-"), f"must be '-' on platform {profile['platform']}"
        if marker == "-":
            valid_gate, gate_rule = bool, "cannot be empty"
        else:
            valid_gate, gate_rule = (lambda v: marker in v), f"must contain {marker}"
    require("xcodeproj", valid_xcodeproj, xcodeproj_rule)
    require("test", valid_gate, gate_rule)
    require("gate", valid_gate, gate_rule)
    require("test_pattern", bool, "cannot be empty")
    require("test_paths", bool, "cannot be empty")
    require("database_trigger", lambda v: LOWERCASE.fullmatch(v) and v not in FIXED_TRIGGERS,
          f"must be [a-z]+ and not one of {';'.join(FIXED_TRIGGERS)}")
    require("handoff", bool, "must be '-' or the text Fire shows the human at the end")
    require("teardown", lambda v: v == "-" or WORKTREE in v, f"must be '-' or contain {WORKTREE}")
    if "setup" in profile:
        require("setup", lambda v: v == "-" or WORKTREE in v, f"must be '-' or contain {WORKTREE}")
    if "execution_authorization" in profile:
        require("execution_authorization", lambda v: v in ("-", "contract"), "must be '-' or contract")
    if "sensitive_paths" in profile:
        require("sensitive_paths",
              lambda v: v == "-" or all(g and g == g.strip() and g != "-" and not g.startswith("/") for g in v.split(";")),
              "must be '-' or globs relative to the repository separated by ';'")
    if "red" in profile:
        # `verify`: `rounds.py build` runs the `## Red` command on the test-only commit
        require("red", lambda v: v in ("-", "verify"), "must be '-' or verify")
    if "command_wrapper" in profile:
        require("command_wrapper", lambda v: v == "-" or bool(_words(v)), "must be '-' or a simple command")
    if "knowledge" in profile:
        require("knowledge", lambda v: v == "-" or all(g and g == g.strip() and not g.startswith("/")
                                                        for g in v.split(";")),
              "must be '-' or paths relative to the repository separated by ';'")
    if "knowledge_command" in profile:
        require("knowledge_command", bool, "must be '-' or a command, which gets the task title at the end")
    if "ontology" in profile:
        require("ontology", lambda v: v in ("-", "yes"), "must be '-' or yes")

    if "stack" not in profile:
        errors.append("stack: section '## Stack' missing")
    else:
        items = profile["stack"].split("\n")
        if len(items) != 2 or not items[0].startswith("3. ") or not items[1].startswith("4. "):
            errors.append("stack: must have exactly 2 lines, the first starting with '3. ' and the second with '4. '")
    return errors


def _words(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


class UndefinedSelection(Exception):
    """No single valid profile for the request; `candidates` are names of valid profiles, sorted."""

    def __init__(self, reason: str, candidates: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.candidates = list(candidates or [])


def _read(path: Path, name: str | None = None,
         platforms: Path = PLATFORMS) -> tuple[dict[str, str] | None, list[str]]:
    """Profile fields and their validation errors; `(None, [error])` if the file does not even load.

    `name` is the expected profile name; without it, the file's without `.md` is used."""
    try:
        data = load_profile(path)
    except (OSError, UnicodeDecodeError, InvalidProfile) as error:
        return None, [str(error)]
    return data, validate(data, expected_name(path, data) if name is None else name, platforms)


def _checkout_root(cwd: Path, candidates: list[str]) -> Path:
    """Root of the repository of `cwd`; the parent of `--git-common-dir` takes a linked worktree to the main checkout."""
    try:
        output = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True,
            env={key: value for key, value in os.environ.items() if key not in GIT_ENVIRONMENT})
    except OSError as error:
        raise UndefinedSelection(f"could not run git: {error}", candidates) from error
    if output.returncode != 0:
        raise UndefinedSelection("outside a git repository", candidates)
    lines = output.stdout.splitlines()
    if len(lines) != 1 or not os.path.isabs(lines[0]):
        raise UndefinedSelection(f"unexpected git output: {output.stdout!r}", candidates)
    return Path(lines[0]).parent


def _points_to(repository: str | None, root: Path) -> bool:
    """The profile's `repository` (accepts `~`) is the same directory as `root`, compared by realpath."""
    if not repository:
        return False
    expanded = os.path.expanduser(repository)
    # a relative one never matches: realpath would resolve it against the process cwd
    return os.path.isabs(expanded) and os.path.realpath(expanded) == os.path.realpath(root)


def _in_repository(cwd: Path) -> Path | None:
    try:
        path = _checkout_root(cwd, []) / IN_REPOSITORY
    except UndefinedSelection:
        return None
    return path if path.exists() else None


def _valid_or_undefined(path: Path) -> Path:
    if errors := _read(path)[1]:
        raise UndefinedSelection(f"{path} is invalid: {'; '.join(errors)}")
    return Path(os.path.abspath(path))


def freeze(path: Path, run_dir: Path) -> Path:
    """Writes `<run_dir>/project.md` with all fields; an invalid or unapproved profile raises `InvalidProfile`."""
    data, errors = _read(path)
    if data is None or errors:
        raise InvalidProfile("; ".join(errors))
    if not approved(path, data):
        raise InvalidProfile(f"commands of {path} not approved by the human (hash {fingerprint(data)})")
    destination = run_dir / "project.md"
    lines = [f"- {field}: {data[field]}" for field in (*FIELDS, *OPTIONAL_FIELDS)]
    with destination.open("x", encoding="utf-8") as output:
        output.write(f"# Project {data['name']}\n" + "\n".join(lines) + f"\n\n## Stack\n{data['stack']}\n")
    return destination


def select(profiles: Path, cwd: Path, name: str | None = None) -> Path:
    """Absolute path of the profile for `name`; without it, the `.fire/project.md` of the git repository of `cwd` or the
    only profile in `profiles` whose `repository` is that repository. With `name`, the one in `profiles` wins over the
    repository's.

    Fails closed: a named or matched profile that is invalid raises `UndefinedSelection` and never falls back to another.
    A profile that does not even load matches nothing and is never a candidate."""
    files = sorted((c for c in profiles.glob("*.md") if c.name != "README.md" and c.is_file()),
                      key=lambda c: c.stem)
    loaded = {file: _read(file) for file in files}
    valid_items = [a.stem for a, (data, errors) in loaded.items() if data is not None and not errors]

    if name is not None:
        # searches the listed files, not `profiles / f"{name}.md"`: the name cannot escape the folder
        chosen = next((a for a in files if a.stem == name), None)
        if chosen is None:
            if (from_cwd := _in_repository(cwd)) and (_read(from_cwd)[0] or {}).get("name") == name:
                return _valid_or_undefined(from_cwd)
            raise UndefinedSelection(f"no profile {name!r} in {profiles}", valid_items)
        errors = loaded[chosen][1]
        if errors:
            raise UndefinedSelection(f"profile {name!r} is invalid: {'; '.join(errors)}")
        return Path(os.path.abspath(chosen))

    root = _checkout_root(cwd, valid_items)
    if (root / IN_REPOSITORY).exists():
        return _valid_or_undefined(root / IN_REPOSITORY)
    matched = [a for a, (data, _) in loaded.items()
               if data is not None and _points_to(data.get("repository"), root)]
    if not matched:
        reason = f"no profile for the repository {root}"
        unreadable = [f"{a.stem} ({errors[0]})" for a, (data, errors) in loaded.items() if data is None]
        if unreadable:
            reason += f"; profiles that do not load: {', '.join(unreadable)}"
        raise UndefinedSelection(reason, valid_items)
    if len(matched) > 1:
        raise UndefinedSelection(
            f"more than one profile for the repository {root}: {';'.join(a.stem for a in matched)}",
            [a.stem for a in matched if not loaded[a][1]])
    errors = loaded[matched[0]][1]
    if errors:
        raise UndefinedSelection(f"profile {matched[0].stem!r} matches {root} but is invalid: {'; '.join(errors)}")
    return Path(os.path.abspath(matched[0]))


class UndefinedRun(Exception):
    """There is no single valid project for the run; `reason` says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _valid_profile_or_fail(path: Path, name: str, platforms: Path, where: str) -> Path:
    data, errors = _read(path, name, platforms)
    if data is None:
        raise UndefinedRun(f"unreadable {where}: {errors[0]}")
    if errors:
        raise UndefinedRun(f"{where} is invalid: {'; '.join(errors)}")
    return Path(os.path.abspath(path))


def run_profile(run_dir: Path, platforms: Path = PLATFORMS) -> tuple[str, Path]:
    """`(project name, absolute profile path)` of the run in `run_dir`.

    The copy `run_dir/project.md` counts together with the `project:` note of `run.md`; without one of them, or with an
    invalid profile, raises `UndefinedRun`."""
    run_md = run_dir / "run.md"
    try:
        lines = run_md.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise UndefinedRun(f"missing {run_md}") from None
    except (OSError, UnicodeDecodeError) as error:
        raise UndefinedRun(f"unreadable {run_md}: {error}") from error
    names = sorted({note[1] for line in lines if (note := PROJECT_NOTE.match(line))})
    if len(names) > 1:
        raise UndefinedRun(f"conflicting project: notes ({';'.join(names)})")
    copied = run_dir / "project.md"
    if names and copied.exists():
        return names[0], _valid_profile_or_fail(copied, names[0], platforms, str(copied))
    if copied.exists():
        raise UndefinedRun(f"{copied} without a project: note in run.md")
    if names:
        raise UndefinedRun(f"project: note {names[0]} without {copied}")
    raise UndefinedRun(f"{run_md} without a project: note and without {copied}")


def _cli_run(run_dir: Path) -> int:
    try:
        name, path = run_profile(run_dir)
    except UndefinedRun as error:
        print(f"reason: {error.reason}")
        return 2
    print(f"project: {name}")
    print(f"profile: {path}")
    return 0


def _cli_validate(file: Path) -> int:
    try:
        data = load_profile(file)
        errors = validate(data, expected_name(file, data))
    except (OSError, UnicodeDecodeError, InvalidProfile) as error:
        print(f"{file}: {error}", file=sys.stderr)
        return 1
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


def _cli_approve(file: Path, seen_item: str) -> int:
    data, errors = _read(file)
    if data is None or errors:
        print(f"reason: {file} is invalid: {'; '.join(errors)}")
        return 2
    if seen_item != fingerprint(data):
        print(f"reason: the commands of {file} changed after they were shown; run step.py open again")
        return 2
    approve(data)
    print(f"approved: {seen_item}")
    return 0


def _cli_freeze(file: Path, run_dir: Path) -> int:
    try:
        print(f"profile: {freeze(file, run_dir)}")
    except (InvalidProfile, OSError) as error:
        print(f"reason: {error}")
        return 2
    return 0


def _cli_select(profiles: Path, cwd: Path, name: str | None) -> int:
    try:
        chosen = select(profiles, cwd, name)
    except UndefinedSelection as error:
        print(f"reason: {error.reason}")
        print(f"candidates: {';'.join(error.candidates)}")
        return 2
    print(chosen)
    return 0


def _profiles_dir() -> Path:
    """`$FIRE_PROJECTS` when set and not empty (used by the harness); otherwise `<config>/projects`."""
    return Path(os.environ.get("FIRE_PROJECTS") or config_dir() / "projects")


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # a usage error exits with 1: 2 belongs to UndefinedSelection and UndefinedRun, which the caller reads as "undefined profile"
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv: list[str]) -> int:
    parser = _Parser(description="Fire project profile.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate_parser = commands.add_parser("validate", help="validates a profile; exit 0 without text if valid")
    validate_parser.add_argument("file", type=Path)
    select_parser = commands.add_parser(
        "select", help="prints the profile of the repository of --cwd or of --name; exit 2 if undefined")
    select_parser.add_argument("--cwd", type=Path, required=True)
    select_parser.add_argument("--name")
    select_parser.add_argument("--profiles", type=Path, default=_profiles_dir())
    run_parser = commands.add_parser(
        "run", help="prints the project and profile of a run; exit 2 if undefined")
    run_parser.add_argument("run_dir", type=Path)
    approve_parser = commands.add_parser("approve", help="records the human approval of the commands of .fire/project.md")
    approve_parser.add_argument("file", type=Path)
    approve_parser.add_argument("--hash", required=True)
    freeze_parser = commands.add_parser("freeze", help="writes <run_dir>/project.md with all fields")
    freeze_parser.add_argument("file", type=Path)
    freeze_parser.add_argument("run_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        return _cli_run(args.run_dir)
    if args.command == "approve":
        return _cli_approve(args.file, args.hash)
    if args.command == "freeze":
        return _cli_freeze(args.file, args.run_dir)
    if args.command == "select":
        return _cli_select(args.profiles, args.cwd, args.name)
    return _cli_validate(args.file)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
