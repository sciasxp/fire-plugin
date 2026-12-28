"""Project of a harness scenario: the scenario names the project and the harness reads the profile from `fixtures/projects/`."""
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
    # by path, like Fire itself: `scripts/` is not a package and is not in the harness's sys.path
    spec = importlib.util.spec_from_file_location("fire_project", SKILL / "scripts" / "project.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def from_scenario(root: Path) -> str:
    """`project` of the scenario; a missing field or file gives the default (scenarios earlier than F5)."""
    try:
        scenario = json.loads((root / "scenario.json").read_text())
    except FileNotFoundError:
        return DEFAULT
    return scenario.get("project", DEFAULT)


@functools.cache
def load(name: str) -> dict[str, str]:
    """Profile `<name>.md` already validated; an invalid profile raises `ValueError` with the errors."""
    profile = _profile_py()
    data = profile.load_profile(PROJECTS / f"{name}.md")
    if errors := profile.validate(data, name):
        raise ValueError(f"profile {name} is invalid: {'; '.join(errors)}")
    return data


def freeze(name: str, run_dir: Path) -> None:
    _profile_py().freeze(PROJECTS / f"{name}.md", run_dir)


def do_run(run_dir: Path) -> dict[str, str] | None:
    """Profile of the copy the run froze in `project.md`, or `None` when there is no copy."""
    copied = run_dir / "project.md"
    return _profile_py().load(copied) if copied.exists() else None
