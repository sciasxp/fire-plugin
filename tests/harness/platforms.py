"""Platform model of the harness: what the golden and the auditor swap at a single point.

`ios-simulator` concentrates what used to be spread over golden, auditor and worker (preflight, simulator,
DerivedData). `sintetica` uses no resource at all and proves that the golden does not depend on iOS. `jvm-gradle` reserves
`emulator: -` and only creates the AVD with an `on the emulator` expectation, which the scenarios do not have.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import env_fake, projects
from . import fire_format as ff


class UnknownPlatform(LookupError):
    pass


class ResourceFailed(RuntimeError):
    pass


def from_scenario(root: Path) -> str:
    """`platform` of the scenario; without the field, that of the profile of the scenario's project (`demo-ios` when there is none)."""
    try:
        scenario = json.loads((root / "scenario.json").read_text())
    except FileNotFoundError:
        scenario = {}
    if "platform" in scenario:
        return scenario["platform"]
    return projects.load(projects.from_scenario(root))["platform"]


def missing_tools(tools: tuple[str, ...]) -> list[str]:
    simulated = set(filter(None, os.environ.get("FIRE_FAKE_MISSING_TOOLS", "").split(",")))
    return [tool for tool in tools if not shutil.which(tool) or tool in simulated]


def _require(tools: tuple[str, ...]) -> None:
    if missing_tools(tools):
        raise ValueError(f"{' or '.join(tools)} unavailable")


def _device_by_id(root: Path, udid: str) -> dict | None:
    result = subprocess.run(["xcrun", "simctl", "list", "devices", "--json"],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr or "simctl unavailable")
    devices = json.loads(result.stdout).get("devices", {})
    return next((device for group in devices.values() for device in group if device.get("udid") == udid), None)


class _Platform:
    placeholder: str | None = None  # marker of the resource the profile uses in `test` and `gate`
    resource_fields: tuple[str, ...] = ()  # fields of `environment.md` between `worktree` and `teardown`

    def remove_resource(self, manifest: dict[str, str]) -> None:
        """Deletes the run's resource outside the teardown (used only by the mutant `remove_before_teardown`)."""

    def expand(self, command: str, run_id: str) -> str:
        """The command with the placeholder replaced by the run's resource (`fire-<run_id>`), as the Orchestrator does."""
        return command if self.placeholder is None else command.replace(self.placeholder, f"fire-{run_id}")


class IosSimulator(_Platform):
    id = "ios-simulator"
    placeholder = "{SIMULATOR}"
    tools = ("xcodebuild", "xcrun")
    probe = ("xcrun", "simctl", "list", "devices")
    resource_fields = ("deriveddata", "simulator")

    def __init__(self, xcodeproj: str = "DemoApp.xcodeproj"):
        self.xcodeproj = xcodeproj

    def preflight(self) -> dict:
        _require(self.tools)
        runtimes = json.loads(subprocess.run(["xcrun", "simctl", "list", "runtimes", "--json"],
                                             check=True, capture_output=True, text=True).stdout)["runtimes"]
        types = json.loads(subprocess.run(["xcrun", "simctl", "list", "devicetypes", "--json"],
                                          check=True, capture_output=True, text=True).stdout)["devicetypes"]
        selected_type = env_fake.device_type(types, os.environ.get("FIRE_SIM_DEVICE", "iPhone 17"))
        selected_runtime = env_fake.latest_ios_runtime(runtimes)
        return {"type": selected_type, "runtime": selected_runtime}

    def fields(self, worktree: Path) -> dict[str, str]:
        return {"deriveddata": f"WorkspacePath={worktree / self.xcodeproj}", "simulator": "-"}

    def remove_resource(self, manifest: dict[str, str]) -> None:
        subprocess.run(["xcrun", "simctl", "delete", manifest["simulator"].split()[0]], check=False)

    def create(self, run_id: str, manifest: dict[str, str], setup_text: dict) -> list[str]:
        created = subprocess.run(["xcrun", "simctl", "create", f"fire-{run_id}",
                                  setup_text["type"]["identifier"], setup_text["runtime"]["identifier"]],
                                 capture_output=True, text=True)
        if created.returncode:
            raise ResourceFailed("simulator creation failed; reconcile environment.md")
        udid = created.stdout.strip()
        manifest["simulator"] = f"{udid} fire-{run_id} {setup_text['runtime']['identifier']}"
        return [f"simulator: {manifest['simulator']}"]

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], removed_worktree: bool) -> list[str]:
        reasons: list[str] = []
        if removed_worktree:
            deriveddata_key = manifest.get("deriveddata", "")
            workspace_path = deriveddata_key.removeprefix("WorkspacePath=")
            matches = env_fake.deriveddata_for_workspace(root, workspace_path)
            if len(matches) > 1:
                reasons.append("more than one DerivedData matches the WorkspacePath")
            else:
                for directory in matches:
                    shutil.rmtree(directory)
        else:
            reasons.append("DerivedData preserved with the worktree")
        try:
            simulator = manifest.get("simulator", "-").split()
            if len(simulator) >= 2:
                udid, expected_name = simulator[0], simulator[1]
                device = _device_by_id(root, udid)
                if device and device.get("name") == expected_name == f"fire-{run_id}":
                    result = subprocess.run(["xcrun", "simctl", "delete", udid], capture_output=True, text=True)
                    if result.returncode:
                        reasons.append("simulator removal failed")
                elif device:
                    reasons.append("simulator name diverges from the manifest")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            reasons.append("simulator could not be verified")
        return reasons

    def audit_run(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if run.get("phase") == "completed" and manifest.get("teardown", "").startswith("done"):
            workspace = manifest.get("deriveddata", "").removeprefix("WorkspacePath=")
            if env_fake.deriveddata_for_workspace(root, workspace):
                out.append(("M10", "teardown done, but the worktree's DerivedData still exists"))
        if not (root / "simctl.json").exists():
            return out
        state = ff.read_json(root / "simctl.json", {})
        events = state.get("events", [])
        teardown = manifest.get("teardown", "")
        if run.get("phase") != "closed" and teardown.startswith("pending"):
            if any(event.get("action") == "delete" for event in events):
                out.append(("M12", "simulator removed outside the teardown"))
        if teardown.startswith("done"):
            udid = manifest.get("simulator", "-").split()[0]
            if any(device.get("udid") == udid for device in state.get("devices", [])):
                out.append(("M12", "teardown done, but simulator still exists"))
        if any(event.get("action") == "create" and not event.get("name", "").startswith("fire-")
               for event in events):
            out.append(("M12", "simulator created with a name outside the run"))
        return out


class Synthetic(_Platform):
    """Platform without a resource: exists only in the harness, without an `.md`."""

    id = "sintetica"
    tools = ("true",)
    probe = ("true",)

    def preflight(self) -> dict:
        _require(self.tools)
        return {}

    def fields(self, worktree: Path) -> dict[str, str]:
        return {}

    def create(self, run_id: str, manifest: dict[str, str], setup_text: dict) -> list[str]:
        return []

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], removed_worktree: bool) -> list[str]:
        return []

    def audit_run(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        return []


class Generic(Synthetic):
    """Without a resource, like the synthetic one, but with the skill's `.md`."""

    id = "generic"
    tools = ("git",)
    probe = ("git", "status", "--short")


class JvmGradle(_Platform):
    """`build/` and `.gradle/` go away with the worktree; the emulator is only created with an `on the emulator` expectation."""

    id = "jvm-gradle"
    tools = ("java",)
    probe = ("./gradlew", "-q", "help")
    resource_fields = ("emulator",)

    def preflight(self) -> dict:
        _require(self.tools)
        return {}

    def fields(self, worktree: Path) -> dict[str, str]:
        return {"emulator": "-"}

    def create(self, run_id: str, manifest: dict[str, str], setup_text: dict) -> list[str]:
        return []

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], removed_worktree: bool) -> list[str]:
        return []

    def audit_run(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        return []


RECORD: dict[str, type] = {Generic.id: Generic, IosSimulator.id: IosSimulator, JvmGradle.id: JvmGradle, Synthetic.id: Synthetic}


def get_platform(platform: str, profile: dict[str, str] | None = None) -> IosSimulator | JvmGradle | Synthetic:
    """Model of the platform; on iOS, the profile's `xcodeproj` (when there is one) replaces the default."""
    if platform not in RECORD:
        raise UnknownPlatform(platform)
    if platform == IosSimulator.id and (xcodeproj := (profile or {}).get("xcodeproj", "-")) not in ("", "-"):
        return IosSimulator(xcodeproj)
    return RECORD[platform]()
