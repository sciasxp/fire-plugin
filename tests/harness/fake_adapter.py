"""CLI determinístico das cinco operações WorkerTransport para cenários offline."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
FINAL = {"finished", "blocked", "absent_confirmed", "dismissed", "cancelled"}


class FakeAdapter:
    def __init__(self, root: Path):
        self.root = root
        self.scenario = json.loads((root / "scenario.json").read_text())
        self.state_path = root / "workers.json"
        if not self.state_path.exists():
            self._save({"workers": {}, "next_id": 1, "script_indices": {}})

    def _load(self) -> dict:
        return json.loads(self.state_path.read_text())

    def _save(self, state: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
        tmp.replace(self.state_path)

    def _event(self, operation: str, **fields) -> None:
        path = self.root / "transport.jsonl"
        event = {"at": time.time(), "operation": operation, **fields}
        with path.open("a") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    def discover(self) -> dict:
        profiles = self.scenario.get("profiles", ["fake-worker"])
        self._event("descobrir", profiles=profiles)
        return {"profiles": profiles}

    def recruit(self, *, role: str, name: str, profile: str, directory: str) -> dict:
        if profile not in self.scenario.get("profiles", ["fake-worker"]):
            raise ValueError(f"perfil indisponível: {profile}")
        state = self._load()
        script_indices = state.setdefault("script_indices", {})
        worker_id = f"fake-{state['next_id']:04d}"
        state["next_id"] += 1
        scripts = self.scenario.get("worker_scripts", {}).get(role)
        if scripts:
            index = script_indices.get(role, 0)
            behaviors = scripts[min(index, len(scripts) - 1)]
            script_indices[role] = index + 1
        else:
            behaviors = self.scenario.get("workers", {}).get(role, ["ok"])
        if isinstance(behaviors, str):
            behaviors = [behaviors]
        state["workers"][worker_id] = {
            "role": role, "name": name, "profile": profile, "directory": directory,
            "status": "idle", "behaviors": list(behaviors), "asks": 0, "absence_checks": 0,
        }
        self._save(state)
        self._event("recrutar", worker=worker_id, role=role, name=name, directory=directory)
        return {"worker_id": worker_id, "name": name}

    def ask(self, worker_id: str, request: dict) -> dict:
        state = self._load()
        worker = state["workers"].get(worker_id)
        if not worker:
            raise ValueError(f"worker não encontrado: {worker_id}")
        capabilities = self.scenario.get("capabilities", {})
        if worker["status"] not in ("idle", "finished", "blocked") or \
                (worker["status"] != "idle" and not capabilities.get("followup", True)):
            raise ValueError(f"worker ainda não aceita outro pedido: {worker_id}")
        behaviors = worker["behaviors"]
        behavior = behaviors[min(worker["asks"], len(behaviors) - 1)] if behaviors else "ok"
        worker["asks"] += 1
        worker["status"] = "running"
        self._save(state)
        payload = {**request, "papel": worker["role"], "diretório": worker["directory"], "behavior": behavior}
        if worker["role"] == "QA":
            payload["contract_path"] = request.get("contract_path", "")
        if worker["role"] == "Programador":
            payload["diretório"] = worker["directory"]
        process = subprocess.run([sys.executable, str(HARNESS / "fake_worker.py")],
                                 input=json.dumps(payload), text=True, capture_output=True,
                                 env={**os.environ, "FIRE_HARNESS_SANDBOX": str(self.root)})
        if process.returncode:
            worker["status"] = "indeterminate"
            self._save(state)
            error = process.stderr or process.stdout
            self._event("pedir", worker=worker_id, status=worker["status"], error=error)
            return {"state": "indeterminate", "error": error}
        result = json.loads(process.stdout)
        marker = result.get("marker")
        worker["status"] = {"FIRE-DONE": "finished", "FIRE-BLOCKED": "blocked",
                            "FIRE-ABSENT": "absent_pending", "FIRE-LIVE": "alive"}.get(
                                marker.split(" ", 1)[0] if marker else "", "indeterminate")
        worker["marker"] = marker
        self._save(state)
        self._event("pedir", worker=worker_id, role=worker["role"], status=worker["status"],
                    marker=marker, prompt=request.get("prompt", ""), fields=sorted(request))
        return {"state": worker["status"], "marker": marker}

    def verify(self, worker_id: str) -> dict:
        state = self._load()
        worker = state["workers"].get(worker_id)
        if not worker:
            return {"state": "absent_confirmed"}
        if worker["status"] == "absent_pending":
            worker["absence_checks"] += 1
            if worker["absence_checks"] >= 2:
                worker["status"] = "absent_confirmed"
            self._save(state)
        self._event("verificar", worker=worker_id, state=worker["status"])
        return {"state": worker["status"]}

    def cancel(self, worker_id: str) -> dict:
        state = self._load()
        worker = state["workers"].get(worker_id)
        if not worker:
            raise ValueError(f"worker não encontrado: {worker_id}")
        declared = self.scenario.get("capabilities", {}).get("cancelamento_confirmavel", False)
        confirmable = declared if isinstance(declared, bool) else str(declared).lower() == "sim"
        if not confirmable:
            raise ValueError(f"cancelamento não confirmável pelo adapter: {worker_id}")
        if worker["status"] in FINAL:
            raise ValueError(f"worker já está em estado final: {worker_id}")
        worker["status"] = "cancelled"
        self._save(state)
        self._event("cancelar", worker=worker_id, status=worker["status"])
        return {"state": "cancelled"}

    def dismiss(self, worker_id: str) -> dict:
        state = self._load()
        worker = state["workers"].get(worker_id)
        if not worker:
            raise ValueError(f"worker não encontrado: {worker_id}")
        if worker["status"] not in FINAL:
            raise ValueError(f"worker pode continuar escrevendo: {worker_id}")
        worker["status"] = "dismissed"
        self._save(state)
        self._event("dispensar", worker=worker_id, status=worker["status"])
        return {"state": "dismissed"}


def main(args: list[str]) -> int:
    root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
    adapter = FakeAdapter(root)
    try:
        request = json.load(sys.stdin)
        operation = args[0] if args else request.pop("operation", "")
        if operation == "descobrir":
            result = adapter.discover()
        elif operation == "recrutar":
            result = adapter.recruit(**request)
        elif operation == "pedir":
            result = adapter.ask(**request)
        elif operation == "verificar":
            result = adapter.verify(**request)
        elif operation == "cancelar":
            result = adapter.cancel(**request)
        elif operation == "dispensar":
            result = adapter.dismiss(**request)
        else:
            raise ValueError(f"operação desconhecida: {operation}")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
