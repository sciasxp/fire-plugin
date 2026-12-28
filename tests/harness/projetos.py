"""Projeto de um cenário do harness: o cenário nomeia o projeto e o harness lê o perfil de `fixtures/projetos/`."""
from __future__ import annotations

import functools
import importlib.util
import json
from pathlib import Path

PADRAO = "demo-ios"
SKILL = Path(__file__).resolve().parents[2] / "skills/fire"
PROJETOS = Path(__file__).resolve().parents[1] / "fixtures/projetos"


@functools.cache
def _perfil_py():
    # por caminho, como o próprio Fire: `scripts/` não é pacote nem está no sys.path do harness
    spec = importlib.util.spec_from_file_location("fire_perfil", SKILL / "scripts" / "project.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def do_cenario(root: Path) -> str:
    """`projeto` do cenário; o campo ou o arquivo ausente valem o padrão (cenários anteriores à F5)."""
    try:
        cenario = json.loads((root / "scenario.json").read_text())
    except FileNotFoundError:
        return PADRAO
    return cenario.get("projeto", PADRAO)


@functools.cache
def carregar(nome: str) -> dict[str, str]:
    """Perfil `<nome>.md` já validado; um perfil inválido levanta `ValueError` com os erros."""
    perfil = _perfil_py()
    dados = perfil.carregar_perfil(PROJETOS / f"{nome}.md")
    if erros := perfil.validar(dados, nome):
        raise ValueError(f"perfil {nome} inválido: {'; '.join(erros)}")
    return dados


def congelar(nome: str, run_dir: Path) -> None:
    _perfil_py().congelar(PROJETOS / f"{nome}.md", run_dir)


def do_run(run_dir: Path) -> dict[str, str] | None:
    """Perfil da cópia que a execução congelou em `projeto.md`, ou `None` quando não há cópia."""
    copia = run_dir / "projeto.md"
    return _perfil_py().carregar(copia) if copia.exists() else None
