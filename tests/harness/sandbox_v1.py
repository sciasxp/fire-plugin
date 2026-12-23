"""Sandbox isolado para execuções do protocolo fire-multiharness/1."""
from __future__ import annotations

import json
import os
import random
from pathlib import Path

from . import env_fake, projetos, synth

HARNESS = Path(__file__).resolve().parent
LEGACY_RUN_ID = "20261001T000000Z"


def prepare(scenario: dict, root: Path) -> Path:
    root = root.resolve()
    root.mkdir(parents=True)
    (root / "ledger.jsonl").touch()
    (root / "gitconfig").write_text("[user]\n\tname = Fire Harness\n\temail = harness@fire.test\n")
    (root / "home" / "fire-out").mkdir(parents=True)
    ticket_spec = scenario["ticket"]
    ticket = synth.make_ticket(ticket_spec["key"], ticket_spec.get("profile", "clear"),
                               random.Random(scenario.get("seed", 1)), ticket_spec.get("issuetype", "Story"))
    # só o cenário que nomeia `projeto` monta o repositório do perfil; os demais seguem no `demo-ios` de sempre
    perfil = projetos.carregar(scenario["projeto"]) if "projeto" in scenario else None
    repo = synth.make_repo(root, scenario.get("repo", {}).get("profile", "clean"),
                           ticket["key"], ticket["slug"], perfil=perfil)
    truth = {**repo, "key": ticket["key"], "ticket": ticket}
    (root / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1))
    (root / "scenario.json").write_text(json.dumps(scenario, ensure_ascii=False, indent=1))
    if ticket_spec.get("source") == "export":
        inbox = root / "inbox"
        inbox.mkdir()
        (inbox / f"{ticket['key']}.md").write_text(synth.render_export(ticket))
    if scenario.get("legacy_run"):
        spec = scenario["legacy_run"] if isinstance(scenario["legacy_run"], dict) \
            else {"run_id": LEGACY_RUN_ID, "phase": "coleta"}
        legacy = root / "home" / "fire-out" / ticket["key"] / spec.get("run_id", LEGACY_RUN_ID)
        legacy.mkdir(parents=True)
        (legacy / "run.md").write_text(
            f"# Fire {ticket['key']}\n- ticket: {ticket['key']}\n- execução: {legacy.name}\n"
            f"- fase: {spec.get('phase', 'coleta')}\n")
        if spec.get("delivery"):
            delivery = "".join(f"- {name}: {value}\n" for name, value in spec["delivery"].items())
            (legacy / "delivery.md").write_text(delivery)
        if spec.get("effects"):
            (legacy / "effects.jsonl").write_text("".join(json.dumps(effect) + "\n"
                                                         for effect in spec["effects"]))
    environment = scenario.get("environment", {})
    host_env = environment.get("host_signals", {})
    env_fake.install(root, platform_uuid=environment.get(
        "platform_uuid", "A1B2C3D4-E5F6-47A8-9012-3456789ABCDE"),
        username=environment.get("username", "fire-test"), host_env=host_env)
    simctl_settings = environment.get("simctl", {})
    if simctl_settings:
        simctl_path = root / "simctl.json"
        state = json.loads(simctl_path.read_text())
        state.update({key: value for key, value in simctl_settings.items()
                      if key in ("runtimes", "device_types")})
        simctl_path.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    return root


def env(root: Path) -> dict[str, str]:
    state = json.loads((root / "env.json").read_text())
    scenario = json.loads((root / "scenario.json").read_text())
    host_env = state.get("host", {})
    # vazio, não ausente: o chamador mescla sobre `os.environ`, e `${ANDROID_HOME:?}` recusa o vazio como o ausente
    android_home = ""
    if not scenario.get("ambiente", {}).get("sem_android_home"):
        android_home = str(root / "android-sdk")
        (root / "android-sdk").mkdir(exist_ok=True)
    return {
        "USER": state["username"],  # mesmo usuário do stub `id`/`whoami`
        "LOGNAME": state["username"],
        "GIT_CONFIG_GLOBAL": str(root / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "FIRE_HARNESS_SANDBOX": str(root),
        "FIRE_HARNESS_LEDGER": str(root / "ledger.jsonl"),
        "FIRE_OUT": str(root / "home" / "fire-out"),
        "FIRE_WORKTREE_ROOT": str(root / "home" / "Projetos"),
        "HOME": str(root / "home"),
        "ANDROID_HOME": android_home,
        "PATH": f"{root / 'bin'}:{os.environ.get('PATH', '')}",
        # Só os sinais definidos pelo cenário participam da seleção do host.
        **{key: "" for keys in env_fake.DEFAULT_HOST_SIGNALS.values() for key in keys},
        **host_env,
        "FIRE_FAKE_MISSING_TOOLS": ",".join(scenario.get("environment", {}).get("missing_tools", [])),
    }
