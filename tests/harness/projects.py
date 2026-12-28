"""Projeto de um cenário do harness: o cenário nomeia o projeto e o harness lê o perfil de `fixtures/projects/`."""
from __future__ import annotations

import functools
import importlib.util
import json
from pathlib import Path

DEFAULT = "demo-ios"
SKILL = Path(__file__).resolve().parents[2] / "skills/fire"
PROJECTS = Path(__file__).resolve().parents[1] / "fixtures/projects"


@functools.cache
def _profile_py():
    # por caminho, como o próprio Fire: `scripts/` não é pacote nem está no sys.path do harness
    spec = importlib.util.spec_from_file_location("fire_perfil", SKILL / "scripts" / "project.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def from_scenario(root: Path) -> str:
    """`project` do cenário; o campo ou o arquivo ausente valem o padrão (cenários anteriores à F5)."""
    try:
        scenario = json.loads((root / "scenario.json").read_text())
    except FileNotFoundError:
        return DEFAULT
    return scenario.get("project", DEFAULT)


@functools.cache
def load(name: str) -> dict[str, str]:
    """Perfil `<nome>.md` já validado; um perfil inválido levanta `ValueError` com os erros."""
    profile = _profile_py()
    data = profile.load_profile(PROJECTS / f"{name}.md")
    if errors := profile.validate(data, name):
        raise ValueError(f"profile {name} is invalid: {'; '.join(errors)}")
    return data


def freeze(name: str, run_dir: Path) -> None:
    _profile_py().freeze(PROJECTS / f"{name}.md", run_dir)


def do_run(run_dir: Path) -> dict[str, str] | None:
    """Perfil da cópia que a execução congelou em `project.md`, ou `None` quando não há cópia."""
    copied = run_dir / "project.md"
    return _profile_py().load(copied) if copied.exists() else None
