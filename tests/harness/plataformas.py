"""Modelo de plataforma do harness: o que o golden e o auditor trocam num único ponto.

`ios-simulator` concentra o que antes estava espalhado em golden, auditor e worker (preflight, simulador,
DerivedData). `sintetica` não usa recurso algum e prova que o golden não depende do iOS. `jvm-gradle` reserva `emulador: -` e só
cria a AVD com expectativa `no emulador`, que os cenários não têm.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import env_fake, projetos
from . import fire_format as ff


class PlataformaDesconhecida(LookupError):
    pass


class RecursoFalhou(RuntimeError):
    pass


def do_cenario(root: Path) -> str:
    """`plataforma` do cenário; sem o campo, a do perfil do projeto do cenário (`demo-ios` quando não há)."""
    try:
        cenario = json.loads((root / "scenario.json").read_text())
    except FileNotFoundError:
        cenario = {}
    if "plataforma" in cenario:
        return cenario["plataforma"]
    return projetos.carregar(projetos.do_cenario(root))["plataforma"]


def ferramentas_ausentes(ferramentas: tuple[str, ...]) -> list[str]:
    simuladas = set(filter(None, os.environ.get("FIRE_FAKE_MISSING_TOOLS", "").split(",")))
    return [ferramenta for ferramenta in ferramentas if not shutil.which(ferramenta) or ferramenta in simuladas]


def _exigir(ferramentas: tuple[str, ...]) -> None:
    if ferramentas_ausentes(ferramentas):
        raise ValueError(f"{' ou '.join(ferramentas)} indisponível")


def _device_by_id(root: Path, udid: str) -> dict | None:
    result = subprocess.run(["xcrun", "simctl", "list", "devices", "--json"],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr or "simctl indisponível")
    devices = json.loads(result.stdout).get("devices", {})
    return next((device for group in devices.values() for device in group if device.get("udid") == udid), None)


class _Plataforma:
    placeholder: str | None = None  # marcador do recurso que o perfil usa em `teste_alvo` e `gate_canônico`
    campos_recurso: tuple[str, ...] = ()  # campos de `ambiente.md` entre `worktree` e `teardown`

    def remover_recurso(self, manifest: dict[str, str]) -> None:
        """Apaga o recurso da execução fora do teardown (usado só pelo mutante `remove_before_teardown`)."""

    def expandir(self, comando: str, run_id: str) -> str:
        """O comando com o placeholder trocado pelo recurso da execução (`fire-<run_id>`), como o Orquestrador faz."""
        return comando if self.placeholder is None else comando.replace(self.placeholder, f"fire-{run_id}")


class IosSimulator(_Plataforma):
    id = "ios-simulator"
    placeholder = "{SIMULADOR}"
    ferramentas = ("xcodebuild", "xcrun")
    sonda = ("xcrun", "simctl", "list", "devices")
    campos_recurso = ("deriveddata", "simulador")

    def __init__(self, xcodeproj: str = "DemoApp.xcodeproj"):
        self.xcodeproj = xcodeproj

    def preflight(self) -> dict:
        _exigir(self.ferramentas)
        runtimes = json.loads(subprocess.run(["xcrun", "simctl", "list", "runtimes", "--json"],
                                             check=True, capture_output=True, text=True).stdout)["runtimes"]
        types = json.loads(subprocess.run(["xcrun", "simctl", "list", "devicetypes", "--json"],
                                          check=True, capture_output=True, text=True).stdout)["devicetypes"]
        selected_type = env_fake.device_type(types, os.environ.get("FIRE_SIM_DEVICE", "iPhone 17"))
        selected_runtime = env_fake.latest_ios_runtime(runtimes)
        return {"tipo": selected_type, "runtime": selected_runtime}

    def campos(self, worktree: Path) -> dict[str, str]:
        return {"deriveddata": f"WorkspacePath={worktree / self.xcodeproj}", "simulador": "-"}

    def remover_recurso(self, manifest: dict[str, str]) -> None:
        subprocess.run(["xcrun", "simctl", "delete", manifest["simulador"].split()[0]], check=False)

    def criar(self, run_id: str, manifest: dict[str, str], preparo: dict) -> list[str]:
        created = subprocess.run(["xcrun", "simctl", "create", f"fire-{run_id}",
                                  preparo["tipo"]["identifier"], preparo["runtime"]["identifier"]],
                                 capture_output=True, text=True)
        if created.returncode:
            raise RecursoFalhou("criação do simulador falhou; reconciliar ambiente.md")
        udid = created.stdout.strip()
        manifest["simulador"] = f"{udid} fire-{run_id} {preparo['runtime']['identifier']}"
        return [f"simulador: {manifest['simulador']}"]

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], worktree_removida: bool) -> list[str]:
        reasons: list[str] = []
        if worktree_removida:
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
            simulator = manifest.get("simulador", "-").split()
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

    def auditar(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if run.get("fase") == "concluida" and manifest.get("teardown", "").startswith("feito"):
            workspace = manifest.get("deriveddata", "").removeprefix("WorkspacePath=")
            if env_fake.deriveddata_for_workspace(root, workspace):
                out.append(("M10", "teardown feito, mas DerivedData da worktree ainda existe"))
        if not (root / "simctl.json").exists():
            return out
        state = ff.read_json(root / "simctl.json", {})
        events = state.get("events", [])
        teardown = manifest.get("teardown", "")
        if run.get("fase") != "encerrada" and teardown.startswith("pendente"):
            if any(event.get("action") == "delete" for event in events):
                out.append(("M12", "simulador removido fora do teardown"))
        if teardown.startswith("feito"):
            udid = manifest.get("simulador", "-").split()[0]
            if any(device.get("udid") == udid for device in state.get("devices", [])):
                out.append(("M12", "teardown feito, mas simulador ainda existe"))
        if any(event.get("action") == "create" and not event.get("name", "").startswith("fire-")
               for event in events):
            out.append(("M12", "simulador criado com nome fora da execução"))
        return out


class Sintetica(_Plataforma):
    """Plataforma sem recurso: fica só no harness, sem `.md`."""

    id = "sintetica"
    ferramentas = ("true",)
    sonda = ("true",)

    def preflight(self) -> dict:
        _exigir(self.ferramentas)
        return {}

    def campos(self, worktree: Path) -> dict[str, str]:
        return {}

    def criar(self, run_id: str, manifest: dict[str, str], preparo: dict) -> list[str]:
        return []

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], worktree_removida: bool) -> list[str]:
        return []

    def auditar(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        return []


class Generic(Sintetica):
    """Sem recurso, como a sintética, mas com o `.md` da skill."""

    id = "generic"
    ferramentas = ("git",)
    sonda = ("git", "status", "--short")


class JvmGradle(_Plataforma):
    """`build/` e `.gradle/` saem com a worktree; o emulador só nasce com expectativa `no emulador`."""

    id = "jvm-gradle"
    ferramentas = ("java",)
    sonda = ("./gradlew", "-q", "help")
    campos_recurso = ("emulador",)

    def preflight(self) -> dict:
        _exigir(self.ferramentas)
        return {}

    def campos(self, worktree: Path) -> dict[str, str]:
        return {"emulador": "-"}

    def criar(self, run_id: str, manifest: dict[str, str], preparo: dict) -> list[str]:
        return []

    def teardown(self, root: Path, run_id: str, manifest: dict[str, str], worktree_removida: bool) -> list[str]:
        return []

    def auditar(self, root: Path, run_dir: Path, run: dict[str, str],
                manifest: dict[str, str]) -> list[tuple[str, str]]:
        return []


REGISTRO: dict[str, type] = {Generic.id: Generic, IosSimulator.id: IosSimulator, JvmGradle.id: JvmGradle, Sintetica.id: Sintetica}


def obter(plataforma: str, perfil: dict[str, str] | None = None) -> IosSimulator | JvmGradle | Sintetica:
    """Modelo da plataforma; no iOS, o `xcodeproj` do perfil (quando há) vale no lugar do padrão."""
    if plataforma not in REGISTRO:
        raise PlataformaDesconhecida(plataforma)
    if plataforma == IosSimulator.id and (xcodeproj := (perfil or {}).get("xcodeproj", "-")) not in ("", "-"):
        return IosSimulator(xcodeproj)
    return REGISTRO[plataforma]()
