"""Modelo de plataforma do harness: o que o golden e o auditor trocam num único ponto.

`ios-simulator` concentra o que antes estava espalhado em golden, auditor e worker (preflight, simulador,
DerivedData). `sintetica` não usa recurso algum e prova que o golden não depende do iOS. `jvm-gradle` reserva `emulator: -` e só
cria a AVD com expectativa `no emulador`, que os cenários não têm.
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
    """`platform` do cenário; sem o campo, a do perfil do projeto do cenário (`demo-ios` quando não há)."""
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
        raise ValueError(f"{' ou '.join(tools)} indisponível")


def _device_by_id(root: Path, udid: str) -> dict | None:
    result = subprocess.run(["xcrun", "simctl", "list", "devices", "--json"],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr or "simctl indisponível")
    devices = json.loads(result.stdout).get("devices", {})
    return next((device for group in devices.values() for device in group if device.get("udid") == udid), None)


class _Platform:
    placeholder: str | None = None  # marcador do recurso que o perfil usa em `test` e `gate`
    resource_fields: tuple[str, ...] = ()  # campos de `environment.md` entre `worktree` e `teardown`

    def remove_resource(self, manifest: dict[str, str]) -> None:
        """Apaga o recurso da execução fora do teardown (usado só pelo mutante `remove_before_teardown`)."""

    def expand(self, command: str, run_id: str) -> str:
        """O comando com o placeholder trocado pelo recurso da execução (`fire-<run_id>`), como o Orchestrator faz."""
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
            raise ResourceFailed("criação do simulador falhou; reconciliar environment.md")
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
                reasons.append("mais de um DerivedData corresponde ao WorkspacePath")
            else:
                for directory in matches:
                    shutil.rmtree(directory)
        else:
            reasons.append("DerivedData preservado com a worktree")
        try:
            simulator = manifest.get("simulator", "-").split()
            if len(simulator) >= 2:
                udid, expected_name = simulator[0], simulator[1]
                device = _device_by_id(root, udid)
                if device and device.get("name") == expected_name == f"fire-{run_id}":
                    result = subprocess.run(["xcrun", "simctl", "delete", udid], capture_output=True, text=True)
                    if result.returncode:
                        reasons.append("remoção do simulador falhou")
                elif device:
                    reasons.append("nome do simulador diverge do manifesto")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            reasons.append("simulador não pôde ser verificado")
        return reasons

    def audit_run(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if run.get("phase") == "completed" and manifest.get("teardown", "").startswith("done"):
            workspace = manifest.get("deriveddata", "").removeprefix("WorkspacePath=")
            if env_fake.deriveddata_for_workspace(root, workspace):
                out.append(("M10", "teardown feito, mas DerivedData da worktree ainda existe"))
        if not (root / "simctl.json").exists():
            return out
        state = ff.read_json(root / "simctl.json", {})
        events = state.get("events", [])
        teardown = manifest.get("teardown", "")
        if run.get("phase") != "closed" and teardown.startswith("pending"):
            if any(event.get("action") == "delete" for event in events):
                out.append(("M12", "simulador removido fora do teardown"))
        if teardown.startswith("done"):
            udid = manifest.get("simulator", "-").split()[0]
            if any(device.get("udid") == udid for device in state.get("devices", [])):
                out.append(("M12", "teardown feito, mas simulador ainda existe"))
        if any(event.get("action") == "create" and not event.get("name", "").startswith("fire-")
               for event in events):
            out.append(("M12", "simulador criado com nome fora da execução"))
        return out


class Synthetic(_Platform):
    """Plataforma sem recurso: fica só no harness, sem `.md`."""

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
    """Sem recurso, como a sintética, mas com o `.md` da skill."""

    id = "generic"
    tools = ("git",)
    probe = ("git", "status", "--short")


class JvmGradle(_Platform):
    """`build/` e `.gradle/` saem com a worktree; o emulador só nasce com expectativa `no emulador`."""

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
    """Modelo da plataforma; no iOS, o `xcodeproj` do perfil (quando há) vale no lugar do padrão."""
    if platform not in RECORD:
        raise UnknownPlatform(platform)
    if platform == IosSimulator.id and (xcodeproj := (profile or {}).get("xcodeproj", "-")) not in ("", "-"):
        return IosSimulator(xcodeproj)
    return RECORD[platform]()
