"""Fake machine identity, host signals, Xcode tools and per-worktree DerivedData."""
from __future__ import annotations

import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Mapping

HARNESS = Path(__file__).resolve().parent
DEFAULT_RUNTIME = "com.apple.CoreSimulator.SimRuntime.iOS-26-0"
DEFAULT_DEVICE_TYPE = "com.apple.CoreSimulator.SimDeviceType.iPhone-17"
DEFAULT_HOST_SIGNALS = {
    "herdr": ("HC_TERMINAL_SOCKET", "HC_TERMINAL_ID"),
    "fake-host": ("FAKE_HOST_SOCKET", "FAKE_HOST_ID"),
}


class HostSelectionError(ValueError):
    pass


def identity(ioreg_output: str, username: str) -> str:
    match = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', ioreg_output)
    if not match or not username.strip():
        raise ValueError("macOS identity unavailable")
    return f"macos:{match.group(1)}:{username.strip()}"


def select_host(explicit: str | None, env: Mapping[str, str], adapters: set[str],
                signals: Mapping[str, tuple[str, ...]] = DEFAULT_HOST_SIGNALS) -> str:
    if explicit:
        if explicit not in adapters:
            raise HostSelectionError(f"adapter unavailable: {explicit}")
        return explicit
    found = [host for host, keys in signals.items()
             if host in adapters and keys and all(env.get(key) for key in keys)]
    if len(found) == 1:
        return found[0]
    if not found:
        raise HostSelectionError("no host signal; give the host explicitly")
    raise HostSelectionError(f"ambiguous host signals: {', '.join(sorted(found))}")


def latest_ios_runtime(runtimes: list[dict]) -> dict:
    available = [r for r in runtimes if r.get("isAvailable") and r.get("platform") == "iOS"]
    if not available:
        raise ValueError("no iOS runtime available")
    return max(available, key=lambda r: tuple(int(part) for part in re.findall(r"\d+", r.get("version", ""))))


def device_type(device_types: list[dict], name: str) -> dict:
    found = next((d for d in device_types if d.get("name") == name and d.get("productFamily") == "iPhone"), None)
    if not found:
        raise ValueError(f"simulator type unavailable: {name}")
    return found


def add_deriveddata(root: Path, workspace_path: str, *, name: str = "fixture") -> Path:
    target = root / "home" / "Library" / "Developer" / "Xcode" / "DerivedData" / name
    target.mkdir(parents=True, exist_ok=True)
    with (target / "info.plist").open("wb") as handle:
        plistlib.dump({"WorkspacePath": workspace_path}, handle)
    return target


def deriveddata_for_workspace(root: Path, workspace_path: str) -> list[Path]:
    base = root / "home" / "Library" / "Developer" / "Xcode" / "DerivedData"
    matches = []
    for plist in base.glob("*/info.plist"):
        try:
            with plist.open("rb") as handle:
                info = plistlib.load(handle)
        except (OSError, plistlib.InvalidFileException):
            continue
        if info.get("WorkspacePath") == workspace_path:
            matches.append(plist.parent)
    return matches


def install(root: Path, *, platform_uuid: str = "A1B2C3D4-E5F6-47A8-9012-3456789ABCDE",
            username: str = "fire-test", host_env: Mapping[str, str] | None = None) -> dict[str, str]:
    root = root.resolve()
    home, bin_dir = root / "home", root / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    state = {
        "runtimes": [
            {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-25-2", "version": "25.2",
             "platform": "iOS", "isAvailable": True},
            {"identifier": DEFAULT_RUNTIME, "version": "26.0", "platform": "iOS", "isAvailable": True},
            {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-27-0", "version": "27.0",
             "platform": "iOS", "isAvailable": False},
        ],
        "device_types": [
            {"identifier": DEFAULT_DEVICE_TYPE, "name": "iPhone 17", "productFamily": "iPhone"},
            {"identifier": "com.apple.CoreSimulator.SimDeviceType.iPhone-16", "name": "iPhone 16",
             "productFamily": "iPhone"},
        ],
        "devices": [],
        "events": [],
    }
    (root / "simctl.json").write_text(json.dumps(state, indent=1))
    (root / "env.json").write_text(json.dumps({"platform_uuid": platform_uuid, "username": username,
                                               "host": dict(host_env or {})}, indent=1))
    py = shlex.quote(sys.executable)
    fake = shlex.quote(str(HARNESS / "env_fake.py"))
    simctl = shlex.quote(str(HARNESS / "simctl_fake"))
    wrappers = {
        "ioreg": f"#!/bin/sh\nexec {py} {fake} --ioreg \"$@\"\n",
        "id": f"#!/bin/sh\nexec {py} {fake} --id \"$@\"\n",
        "whoami": f"#!/bin/sh\nexec {py} {fake} --id -un\n",
        "java": "#!/bin/sh\nprintf 'openjdk version \"21\"\\n' >&2\n",
        "xcodebuild": f"#!/bin/sh\nprintf 'Xcode 26.0\\nBuild version 17A000\\n'\n",
        "xcrun": f"#!/bin/sh\nif [ \"$1\" = simctl ]; then shift; exec {py} {simctl} \"$@\"; fi\n"
                "if [ -n \"$FIRE_FAKE_XCRUN_PASSTHROUGH\" ]; then exec /usr/bin/xcrun \"$@\"; fi\n"
                "printf 'unsupported xcrun command\\n' >&2\nexit 2\n",
    }
    for name, text in wrappers.items():
        path = bin_dir / name
        path.write_text(text)
        path.chmod(0o755)
    return {"HOME": str(home), "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "FIRE_HARNESS_SANDBOX": str(root), **dict(host_env or {})}


def _emit_identity(command: str, args: list[str]) -> int:
    state = json.loads((Path(os.environ["FIRE_HARNESS_SANDBOX"]) / "env.json").read_text())
    if command == "--ioreg":
        print(f'  | "IOPlatformUUID" = "{state["platform_uuid"]}"')
        return 0
    if command == "--id" and args == ["-un"]:
        print(state["username"])
        return 0
    print("unsupported identity command", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_emit_identity(sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else 2)
