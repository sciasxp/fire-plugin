#!/usr/bin/env python3
"""Life cycle of the Fire workers in Herdr (`hc`): each mechanical step of the adapter in a single call.

Usage:
  herdr.py check
  herdr.py recruit <run_dir> --name N --cwd DIR --model M --effort E [--add-dir DIR]...
  herdr.py trust <run_dir> <t> --folder DIR
  herdr.py send <run_dir> <t> --role R --request FILE [--timeout S]
  herdr.py wait <t> <output> [--limit S]
  herdr.py show <t> [--lines N]
  herdr.py dismiss <run_dir> <t>

`check` proves that `claude` and an `hc` of the minimum version answer. `show` prints the state and the screen of a
worker, for the cases the other commands leave undecided.

`recruit` starts `claude` with the settings of the session `/fire:setup` wrote for the project of `<run_dir>/project.md`
(`<config>/sessions/<name>.json`) and `acceptEdits`, so the worker has the permissions of the Orchestrator's session; without
that file, the worker inherits the user's settings. Every worker may also read the repository, and the Developer (`-dev` in
the name) loses the folders that contain `<run_dir>`. It runs `hc run` (one new attempt if it fails), checks `foreground.pid`, `foreground.cwd` and `parent`, writes
`<run_dir>/.herdr/<t>.json` and the note `recruitment <t>: ...` in `## Notes` and waits for the boot. `trust` answers
the trust dialog approved at the gate (`down`, cursor checked on "Yes", `enter`) and waits for the boot again. `send`
checks the worker and the request's `directory:`, sends the two lines and confirms the start, with a single resend, only
for the refusal `unavailable`/`still starting`. `wait` looks for the marker `FIRE-DONE|FIRE-BLOCKED <output>` on the
worker's screen until the limit (default 4800 s). `dismiss` does `hc kill`, the proof of absence, `hc rm` and writes the
dismissal note. It only accepts terminals the run created (with `.herdr/<t>.json`).

Codes of check, show, recruit, trust, send and dismiss: 0 ready; 1 trust dialog for the `trust` gate (lines `folder:` and `kind:`);
2 pause, with `next action:` on the last line; 4 undetermined send (inspect before deciding). Codes of wait: 0
`FIRE-DONE`, 1 `FIRE-BLOCKED` (the printed line has the reason), 2 limit exhausted without a marker (undetermined), 3
`hc` error, 4 unexpected state (`finished`, `blocked`, `null`). Wrong usage exits with 5 in all."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project  # noqa: E402

RECORD = Path(__file__).resolve().parent / "record.py"
HC = os.environ.get("FIRE_HERDR_HC", "hc")
# The worktree inherits the repository's settings.local.json: without autoCompactWindow, the worker would compact at the
# Orchestrator's limit.
SETTINGS = {"enabledPlugins": {"context-mode@context-mode": False}, "autoCompactWindow": 400000}
MINIMUM = (0, 1, 23)
# the `hc` server starts the worker with its own environment: these come from the Orchestrator's when set
PASSED = ("PATH", "CLAUDE_CONFIG_DIR", "JAVA_HOME", "ANDROID_HOME", "DEVELOPER_DIR")
NAME = re.compile(r"[a-z0-9_-]{1,32}")
DEVELOPER = re.compile(r"-dev(-|$)")
DIALOGS = (("Accessing workspace:", "Yes, I trust this folder", "folder"),
            ("Trust this folder?", "Yes, I trust this folder", "folder"),
            ("Adding a new directory:", "Yes, add it", "extra directory"))


class Usage(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        print(f"wrong usage: {message}", file=sys.stderr)
        sys.exit(5)


def interval() -> float:
    """Pause between readings of the screen of a worker in `done` or `idle` (20 s), ceiling of the short pauses;
    `FIRE_HERDR_INTERVAL` only in the tests."""
    try:
        return max(0.05, float(os.environ.get("FIRE_HERDR_INTERVAL", "20")))
    except ValueError:
        return 20.0


def hc(*args: str, timeout: float = 120) -> tuple[int, str]:
    try:
        done = subprocess.run([HC, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)
    return done.returncode, (done.stdout + done.stderr).strip()


def hc_json(command: str, *args: str, timeout: float = 120) -> tuple[dict | None, str]:
    """`hc <command> --json <args>`: `--json` comes before the arguments, so it does not fall in the argv of `hc run -- ...`."""
    rc, output = hc(command, "--json", *args, timeout=timeout)
    try:
        data = json.loads(output)
    except ValueError:
        return None, output
    return (data if rc == 0 and isinstance(data, dict) else None), output


def screen(t: str, lines: int = 0) -> str:
    return hc("read", t, *(("--lines", str(lines)) if lines else ()))[1]


def tail(text: str, n: int = 15) -> str:
    return "\n".join([line for line in text.splitlines() if line.strip()][-n:])


def same_path(a: str | None, b: str | None) -> bool:
    return bool(a and b) and os.path.realpath(os.path.expanduser(a)) == os.path.realpath(os.path.expanduser(b))


def inside(folder: str, root: str) -> bool:
    folder, root = (os.path.realpath(os.path.expanduser(path)) for path in (folder, root))
    return os.path.commonpath((folder, root)) == root


def pause(reason_text: str, action: str, code: int = 2) -> int:
    print(reason_text)
    print(f"next action: {action}")
    return code


def directory_of(request: str) -> str | None:
    """The `directory:` field of the request header (before the first blank line)."""
    found = re.search(r"(?m)^directory: *(.+?) *$", request.split("\n\n", 1)[0])
    return found[1] if found else None


def add_note(run_dir: Path, text: str) -> str:
    """The line `record.py note` wrote in `## Notes`; `SystemExit` with its error when it did not write."""
    done = subprocess.run([sys.executable, str(RECORD), "note", str(run_dir), text],
                          capture_output=True, text=True)
    if done.returncode != 0:
        print(f"record.py note failed: {(done.stderr or done.stdout).strip()}\nnext action: record in run.md: {text}")
        raise SystemExit(2)
    return done.stdout.strip()


def record_path(run_dir: Path, t: str) -> Path:
    return run_dir / ".herdr" / f"{t}.json"


def record_of(run_dir: Path, t: str) -> dict | None:
    try:
        return json.loads(record_path(run_dir, t).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def dialog(text: str) -> tuple[str, str] | None:
    """(folder, kind) of the trust dialog on the screen, from the line after the header; None without a dialog."""
    lines = [line.strip() for line in text.splitlines()]
    for heading, option, kind in DIALOGS:
        if heading in lines and any(option in line for line in lines):
            rest = [line for line in lines[lines.index(heading) + 1:] if line]
            if rest:
                return rest[0], kind
    return None


def boot(t: str, allowed: list[str], limit: float = 60) -> int:
    """Waits for `status: idle`; a dialog of an allowed folder exits with 1, an unrecognized screen with 2 at the limit."""
    end = time.monotonic() + limit
    while True:
        # in short waits: the extra directory dialog leaves the status empty, and `hc wait` would only return at the end
        remaining = max(1, min(5, int(end - time.monotonic())))
        waited, _ = hc_json("wait", t, "--timeout", str(remaining), timeout=remaining + 30)
        status = (waited or {}).get("status")
        if status == "idle":
            print(f"ready: {t}")
            return 0
        found = dialog(screen(t))
        if found:
            folder, kind = found
            if any(same_path(folder, p) for p in allowed):
                print(f"dialog: trust ({kind})\nfolder: {folder}\nkind: {kind}\ngate: trust")
                return 1
            return pause(f"{kind} dialog for a folder outside this recruitment: {folder}",
                         f"approve the {kind} dialog ({folder}) in {t}")
        if time.monotonic() >= end:
            return pause(f"{t} not idle in {int(limit)} s; screen:\n{tail(screen(t))}", f"approve the dialog in {t}")
        time.sleep(min(1.0, interval()))


def session_file(run_dir: Path) -> Path | None:
    """The session settings `/fire:setup` wrote for the project of the run."""
    try:
        name = project.load(run_dir / "project.md").get("name", "")
    except (OSError, UnicodeDecodeError, project.InvalidProfile):
        return None
    file = project.config_dir() / "sessions" / f"{name}.json"
    return file if name and file.is_file() else None


def check(a: argparse.Namespace) -> int:
    rc, output = hc("--version")
    version = re.search(r"(\d+)\.(\d+)\.(\d+)", output)
    if rc != 0 or not version:
        return pause(f"hc --version failed: {output}", "install Herdr or fix the PATH")
    if tuple(map(int, version.groups())) < MINIMUM:
        return pause(f"hc {version[0]} is older than {'.'.join(map(str, MINIMUM))}", "update Herdr")
    listed, output = hc_json("ls")
    if listed is None:
        return pause(f"hc ls failed: {output}", "open Herdr")
    claude = shutil.which("claude")
    if not claude:
        return pause("claude outside the orchestrator's PATH", "install Claude Code or fix the PATH")
    print(f"hc: {version[0]}\nclaude: {claude}")
    return 0


def show(a: argparse.Namespace) -> int:
    data, output = hc_json("get", a.t)
    if not data:
        return pause(f"hc get {a.t} failed: {output}", f"check the worker {a.t}")
    print(f"state: {data.get('state')}:{(data.get('status') or {}).get('state')}\nturn: {data.get('turn')}\n"
          f"reason: {data.get('reason') or '-'}\n--- screen ---\n{tail(screen(a.t), a.lines)}")
    return 0


def recruit(a: argparse.Namespace) -> int:
    run_dir = Path(a.run_dir)
    if not NAME.fullmatch(a.name):
        return pause(f"invalid name: {a.name!r} (use [a-z0-9_-], 1 to 32)", "fix the worker name", 5)
    claude = shutil.which("claude")
    if not claude:
        return pause("claude outside the orchestrator's PATH", "install Claude Code or fix the PATH")
    session = session_file(run_dir)
    settings, mode, add_dir = SETTINGS, [], a.add_dir
    if session:
        try:
            own = json.loads(session.read_text(encoding="utf-8"))
            settings = {**own, **SETTINGS, "enabledPlugins": {**own.get("enabledPlugins", {}), **SETTINGS["enabledPlugins"]}}
            rules = dict(own.get("permissions", {}))
            covered = rules.get("additionalDirectories", [])
            if DEVELOPER.search(a.name) and covered:  # the Developer does not receive the run_dir
                covered = rules["additionalDirectories"] = [root for root in covered if not inside(str(run_dir), root)]
            repository = project.load(run_dir / "project.md").get("repository", "")
            if repository:  # Planner, Critic and Pilot start in the run_dir: without the rule, reading the repository asks
                rules["allow"] = [*rules.get("allow", []), f"Read(/{os.path.abspath(os.path.expanduser(repository))}/**)"]
            if rules:
                settings["permissions"] = rules
        except (OSError, ValueError, AttributeError, TypeError) as error:  # without it the worker would lose the denied push
            return pause(f"unreadable session settings {session}: {error}", "write the session settings again with /fire:setup")
        mode = ["--permission-mode", "acceptEdits"]
        # a folder in the settings opens without a dialog; in `--add-dir`, each new worker asks again
        add_dir = [folder for folder in add_dir if not any(inside(folder, root) for root in covered)]
    environment = ["/usr/bin/env", *(f"{name}={os.environ[name]}" for name in PASSED if os.environ.get(name))]
    command = ["run", "--bg", "--no-notify", "--name", a.name, "--cwd", a.cwd, "--", *environment, claude, "--model", a.model,
               "--effort", a.effort, *mode, "--settings", json.dumps(settings, ensure_ascii=False)]
    for folder in add_dir:
        command += ["--add-dir", folder]
    for _ in range(2):
        created, output = hc_json(*command)
        if created and created.get("address"):
            break
    else:
        return pause(f"hc run failed twice: {output}", "check Herdr (hc run failed)")
    t = created["address"]
    print(f"address: {t}")
    data = None
    for _ in range(20):
        data, _ = hc_json("get", t)
        if data and (data.get("foreground") or {}).get("pid"):
            break
        time.sleep(min(0.5, interval()))
    fg = (data or {}).get("foreground") or {}
    pid, cwd, parent = fg.get("pid"), fg.get("cwd"), (data or {}).get("parent")
    problems = []
    if not isinstance(pid, int) or pid <= 0:
        problems.append(f"foreground.pid missing: {pid!r}")
    if not same_path(cwd, a.cwd):
        problems.append(f"foreground.cwd {cwd!r} differs from --cwd {a.cwd!r}")
    if (data or {}).get("argv", [])[:len(environment)] != environment:
        problems.append("argv without the orchestrator's environment: the worker would inherit the minimal PATH of hc")
    if parent != os.environ.get("HC_TERMINAL_ID"):
        problems.append(f"parent {parent!r} differs from HC_TERMINAL_ID {os.environ.get('HC_TERMINAL_ID')!r}")
    if problems:
        return pause("; ".join(problems), f"check the recruitment of {t} before the request")
    record = {"address": t, "name": a.name, "pid": pid, "cwd": a.cwd, "parent": parent, "add_dir": add_dir}
    record_path(run_dir, t).parent.mkdir(exist_ok=True)
    record_path(run_dir, t).write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    print(add_note(run_dir, f"recruitment {t}: name={a.name} pid={pid} cwd={cwd} parent={parent} "
                            f"settings={session or '-'}"))
    return boot(t, [a.cwd, *add_dir])


def trust(a: argparse.Namespace) -> int:
    record = record_of(Path(a.run_dir), a.t)
    if not record:
        return pause(f"{a.t} without a recruitment record in this run", f"check the dialog in {a.t}")
    found = dialog(screen(a.t))
    if not found or not same_path(found[0], a.folder):
        return pause(f"the screen of {a.t} does not show the dialog of {a.folder}", f"check the dialog in {a.t}")
    # `down enter` in one call may not move the cursor, and the dialog's default is "No, exit": check before the enter.
    hc("keys", a.t, "down")
    cursor = [line for line in screen(a.t).splitlines() if "❯" in line]
    if not cursor or "Yes" not in cursor[-1]:
        return pause(f"cursor outside the Yes option: {cursor[-1].strip() if cursor else 'no cursor'}",
                     f"check the dialog in {a.t}")
    hc("keys", a.t, "enter")
    code = boot(a.t, [record["cwd"], *record.get("add_dir", [])])
    if code == 1 and same_path((dialog(screen(a.t)) or ("",))[0], a.folder):
        return pause(f"the dialog of {a.folder} is still on the screen after the keys", f"check the dialog in {a.t}")
    return code


def send(a: argparse.Namespace) -> int:
    record = record_of(Path(a.run_dir), a.t)
    if not record:
        return pause(f"{a.t} without a recruitment record in this run", f"check the worker {a.t}")
    try:
        directory = directory_of(Path(a.request).read_text(encoding="utf-8"))
    except OSError as error:
        return pause(f"unreadable request: {error}", f"check the request {a.request}")
    text = f"role: {a.role}\nRead the file {a.request} and follow the request written in it."
    for attempt in range(2):
        data, output = hc_json("get", a.t)
        if not data:
            return pause(f"hc get {a.t} failed: {output}", f"check the worker {a.t}")
        status = (data.get("status") or {}).get("state")
        fg = data.get("foreground") or {}
        problems = []
        if data.get("state") != "live" or status not in ("idle", "done"):
            problems.append(f"state {data.get('state')}:{status}")
        if fg.get("pid") != record["pid"]:
            problems.append(f"pid {fg.get('pid')} differs from the recorded {record['pid']}")
        if not same_path(fg.get("cwd"), record["cwd"]):
            problems.append(f"cwd {fg.get('cwd')!r} differs from the recorded {record['cwd']!r}")
        if not same_path(directory, record["cwd"]):
            problems.append(f"directory: of the request {directory!r} differs from the recorded cwd {record['cwd']!r}")
        if problems:
            return pause("do not send: " + "; ".join(problems), f"check the worker {a.t} before the request")
        turn = data.get("turn")
        rc, output = hc("send", a.t, text, "--wait", "--timeout", str(a.timeout), "--json",
                       timeout=a.timeout + 60)
        if "unavailable" in output and "still starting" in output:
            if attempt:
                return pause(f"{a.t} still unavailable: {output}", f"resume sending the request to {a.t}")
            time.sleep(min(5.0, interval()))
            hc_json("wait", a.t, "--timeout", "60", timeout=90)
            continue
        try:
            receipt = json.loads(output)
        except ValueError:
            receipt = {}
        waited = receipt.get("wait") or {}
        if receipt.get("started") is True and (waited.get("turn") == (turn or 0) + 1
                                               or waited.get("status") == "working"):
            print(f"sent: {a.t} turn {turn} → wait {waited.get('status')}/{waited.get('turn')}")
            return 0
        print(f"incomplete receipt (rc {rc}): {output}")
        print(f"screen of {a.t}:\n{tail(screen(a.t))}")
        print("inspect: hc get, hc read and the session transcript before deciding")
        print(f"next action: check the delivery of the request to {a.t}")
        return 4
    return pause(f"{a.t} unavailable", f"resume sending the request to {a.t}")


def wait_marker(a: argparse.Namespace) -> int:
    # Claude Code only puts the bullet (`⏺` or `●`) on the first paragraph; in a long answer the marker comes indented and without it. The
    # echo of the request and markers of another output do not match. `working` with the output written: a background shell
    # of the worker may keep it `working` after the marker. `done`/`idle` without a marker is waiting (a background job).
    output = re.escape(a.output)
    marker = re.compile(rf"^\s*(?:[⏺●]\s+)?(FIRE-DONE {output}\s*(?:│\s*)?|FIRE-BLOCKED {output}(?:\s.*)?)$")
    end = time.monotonic() + a.limit

    def seen() -> str | None:
        lines = [m.group(0).strip() for m in map(marker.match, screen(a.t, 300).splitlines()) if m]
        return lines[-1].strip("│ ") if lines else None

    while True:
        data, raw = hc_json("get", a.t)
        if not data:
            print(f"hc error: {raw}")
            return 3
        state = f"{data.get('state')}:{(data.get('status') or {}).get('state')}"
        if state == "live:working":
            hc_json("wait", a.t, "--timeout", "60", timeout=90)
            line = seen() if Path(a.output).exists() and Path(a.output).stat().st_size else None
        elif state in ("live:done", "live:idle"):
            line = seen()
            if not line:
                time.sleep(min(interval(), max(0.0, end - time.monotonic())))
        else:
            print(f"state {state}")
            return 4
        if line:
            print(line)
            return 0 if line.lstrip("⏺● ").startswith("FIRE-DONE") else 1
        if time.monotonic() >= end:
            print(f"timeout {state}")
            return 2


def dismiss(a: argparse.Namespace) -> int:
    run_dir = Path(a.run_dir)
    record = record_of(run_dir, a.t)
    if not record:
        return pause(f"{a.t} without a recruitment record in this run: not killed or removed",
                     f"check the ownership of {a.t}")
    data, output = hc_json("get", a.t)
    if data and data.get("state") == "live":
        hc_json("kill", a.t)
    for _ in range(20):
        data, output = hc_json("get", a.t)
        if data and data.get("state") == "finished":
            break
        time.sleep(min(0.5, interval()))
    reason = (data or {}).get("reason")
    if not data or data.get("state") != "finished" or reason not in ("killed", "exited"):
        return pause(f"hc get {a.t}: {output}", f"confirm the absence of {a.t}")
    pid = record["pid"]
    ps = subprocess.run(["ps", "-p", str(pid), "-o", "pid="], capture_output=True, text=True)
    observed = f"ps -p {pid} rc={ps.returncode} stdout='{ps.stdout.strip()}' stderr='{ps.stderr.strip()}'"
    if ps.returncode != 1 or ps.stdout or ps.stderr:
        return pause(f"process of {a.t} undetermined: {observed}", f"confirm the absence of {a.t}")
    rc, output = hc("rm", a.t, "--json")
    if rc != 0:
        return pause(f"hc rm {a.t} failed: {output}", f"remove {a.t}")
    print(add_note(run_dir, f"dismissal {a.t}: hc get state=finished reason={reason}; {observed}; hc rm ok"))
    return 0


def main(argv: list[str]) -> int:
    parser = Usage(prog="herdr.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Usage)
    commands.add_parser("check").set_defaults(fn=check)
    p = commands.add_parser("show")
    p.add_argument("t")
    p.add_argument("--lines", type=int, default=40)
    p.set_defaults(fn=show)
    p = commands.add_parser("recruit")
    p.add_argument("run_dir")
    p.add_argument("--name", required=True)
    p.add_argument("--cwd", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--effort", required=True)
    p.add_argument("--add-dir", action="append", default=[])
    p.set_defaults(fn=recruit)
    p = commands.add_parser("trust")
    p.add_argument("run_dir")
    p.add_argument("t")
    p.add_argument("--folder", required=True)
    p.set_defaults(fn=trust)
    p = commands.add_parser("send")
    p.add_argument("run_dir")
    p.add_argument("t")
    p.add_argument("--role", required=True)
    p.add_argument("--request", required=True)
    p.add_argument("--timeout", type=int, default=60)
    p.set_defaults(fn=send)
    p = commands.add_parser("wait")
    p.add_argument("t")
    p.add_argument("output")
    p.add_argument("--limit", type=float, default=4800)
    p.set_defaults(fn=wait_marker)
    p = commands.add_parser("dismiss")
    p.add_argument("run_dir")
    p.add_argument("t")
    p.set_defaults(fn=dismiss)
    a = parser.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
