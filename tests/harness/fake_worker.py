"""Worker roteirizado que executa o contrato de arquivos sem modelo ou serviço externo."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def _write_report(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def _run_git(directory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def _contract_spec(revision: str) -> dict:
    """`contract` do cenário: gatilho de design e linhas de `## Ontologia` que o Planejador declara.
    Uma chave `rN` sobrescreve os campos só nessa revisão."""
    scenario = json.loads((Path(os.environ["FIRE_HARNESS_SANDBOX"]) / "scenario.json").read_text())
    spec = scenario.get("contract", {})
    return {"gatilho": "nenhum", "ontologia": [], **spec, **spec.get(revision, {})}


def _sync_axioms(worktree: Path, declared: list[str], behavior: str) -> list[str]:
    """Deixa em Tests/DomainInvariants/ só os axiomas da base mais os declarados; o comportamento desvia disso."""
    directory = worktree / "Tests" / "DomainInvariants"
    if not directory.is_dir():
        return []
    wanted = [i for i in declared if behavior != "ontologia_omitida"]
    if behavior == "ontologia_extra":
        wanted.append("rule_nao_declarada")
    changed = []
    for path in directory.glob("Fire*Tests.swift"):
        if path.stem.removeprefix("Fire").removesuffix("Tests") not in wanted:
            path.unlink()
            changed.append(str(path.relative_to(worktree)))
    for axiom in wanted:
        path = directory / f"Fire{axiom}Tests.swift"
        if not path.exists():
            path.write_text(f"func test_{axiom}__cenario() {{}}\n")
            changed.append(str(path.relative_to(worktree)))
    return changed


def run(request: dict, truth: dict, *, behavior: str = "ok") -> str:
    role = request["papel"]
    output = Path(request["saída"])
    if behavior == "absent":
        return "FIRE-ABSENT"
    if behavior == "timeout":
        return "FIRE-LIVE"
    if behavior == "blocked":
        _write_report(output, ["# Bloqueio", "- motivo: bloqueio roteirizado",
                               "- evidência: cenário de teste", "- ação necessária: decisão humana"])
        return f"FIRE-BLOCKED {output}"
    if behavior == "invalid":
        _write_report(output, ["# Relatório inválido"])
        return f"FIRE-DONE {output}"

    run_id = request["execução"]
    revision = request.get("contrato", "contract-r1.md")
    round_id = request.get("rodada", "01")
    if role == "Sonda":
        worktree = Path(request["diretório"])
        marker = worktree / ".fire-sonda"
        marker.write_text("ok\n")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from tests.harness import plataformas
        sonda = list(plataformas.obter(plataformas.do_cenario(Path(os.environ["FIRE_HARNESS_SANDBOX"]))).sonda)
        subprocess.run(sonda, check=True, capture_output=True, text=True, cwd=worktree)
        (output.parent / "sonda.txt").write_text(f"worktree, run_dir e {sonda[0]} acessíveis\n")
        marker.unlink()
    elif role == "Planejador":
        expectations = [item.split(":", 1)[1].strip() if ":" in item else item
                        for item in truth["ticket"]["expectations"]]
        revision_number = re.search(r"r(\d+)", revision)
        lines = [f"# Contrato {truth['key']} r{revision_number.group(1) if revision_number else '1'}",
                 "## Intent", truth["ticket"]["title"],
                 "## Context", truth["ticket"]["description"], "## Expectations"]
        lines.extend(f"- E{i}: {text}" for i, text in enumerate(expectations, 1))
        spec = _contract_spec(f"r{revision_number.group(1) if revision_number else '1'}")
        ontology = [f"- {line}" for line in spec["ontologia"]] or ["-"]
        design = "-" if spec["gatilho"] == "nenhum" else f"Proposta roteirizada para {spec['gatilho']}."
        lines.extend(["## Fora de escopo", "Nenhum.", "## Design", design, "## Ontologia", *ontology,
                      "## Conhecimento", "-", "## Arquivos", "- Sources/", "- Tests/", "- fire-fixture.txt",
                      "## Decisões e lacunas", f"- gatilho de design: {spec['gatilho']}"])
        _write_report(output, lines)
    elif role == "Crítico":
        verdict = "AJUSTAR" if behavior == "ajustar" else "PRONTO"
        lines = [f"# Crítica {revision.removesuffix('.md')}", f"- execução: {run_id}", f"- contrato: {revision}",
                 f"- veredito: {verdict}", "## Compreensão", "Problema, funcionamento atual e proposta entendidos.",
                 "## Achados", "| Id | Tipo | Severidade | Onde | Fonte |", "|---|---|---|---|---|"]
        if verdict == "AJUSTAR":
            lines.append("| C1 | requisito-oculto | bloqueante | Expectations | ticket.md |")
        lines.extend(["## Prontidão", "-" if verdict == "PRONTO" else "C1 impede verificar."])
        _write_report(output, lines)
    elif role == "Programador":
        worktree = Path(request["diretório"])
        red_line = "- vermelho: dispensado — fixture roteirizada"
        changed = ["fire-fixture.txt"]
        (worktree / changed[0]).write_text(f"{truth['key']} {run_id} rodada {round_id}\n")
        declared = re.findall(r"^- (?:cria|muda): (\S+)$", request.get("prompt", ""), re.M)
        changed += _sync_axioms(worktree, declared, behavior)
        _run_git(worktree, "add", "-A", "--", *changed)
        _run_git(worktree, "commit", "-m", f"test: implementar {truth['key']} rodada {round_id}")
        commit = _run_git(worktree, "rev-parse", "HEAD")
        mudancas, verificacao = ["- fire-fixture.txt"], "- python3 -m unittest → 0; 1 teste"
        # só plataforma com recurso `deriveddata` (iOS) ganha o diretório de build do Xcode, no workspace do perfil
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from tests.harness import plataformas, projetos
        from env_fake import add_deriveddata
        root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
        # o Programador não enxerga `run_dir`: o perfil vem do projeto do cenário, de que `projeto.md` é cópia
        plataforma = plataformas.obter(plataformas.do_cenario(root),
                                       projetos.carregar(projetos.do_cenario(root)))
        if workspace := plataforma.campos(worktree).get("deriveddata"):
            add_deriveddata(root, workspace.removeprefix("WorkspacePath="), name=worktree.name)
        _write_report(output, [f"# Build rodada {round_id}", f"- execução: {run_id}",
                               f"- rodada: {round_id}", f"- contrato: {revision}", f"- commit: {commit}",
                               "## Plano", "Implementação roteirizada.", "## Mudanças",
                               *mudancas, "## Vermelho",
                               red_line, "## Verificações", verificacao,
                               "## Limitações", "Nenhuma."])
    elif role == "QA":
        contract = Path(request["contract_path"]).read_text()
        expectations = [line.split(":", 1)[0][2:] for line in contract.splitlines()
                        if line.startswith("- E")]
        verdict = "FAIL" if behavior.startswith("fail:") else \
            "BLOCKED" if behavior in ("baseline_fail", "env_blocked") else "PASS"
        if behavior == "zero_tests":
            verdict = "PASS"
        report = [f"# QA rodada {round_id}", f"- execução: {run_id}", f"- rodada: {round_id}",
                  f"- contrato: {revision}", f"- commit: {request['commit']}", f"- veredito: {verdict}", "",
                  "| Exp | Resultado | Evidência |", "|---|---|---|"]
        evidence_dir = output.parent / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        tests = 0 if behavior == "zero_tests" else 1
        comando = f"- python3 -m unittest → 0; {tests} testes executados"
        for expectation in expectations:
            name = f"r{round_id}-{expectation.lower()}.txt"
            (evidence_dir / name).write_text(f"{expectation} validada em {request['commit']}\n")
            row_verdict = "FAIL" if verdict == "FAIL" and expectation == expectations[0] else \
                "BLOCKED" if verdict == "BLOCKED" else "PASS"
            report.append(f"| {expectation} | {row_verdict} | evidence/{name} |")
        # o gate canônico é da revisão: o QA registra só o que ele próprio rodou
        report.extend(["", "## Comandos", comando,
                       "## Sintoma", f"- {behavior[5:]}" if behavior.startswith("fail:") else "-"])
        if verdict == "BLOCKED":
            report[-1] = "- falha ambiental roteirizada"
        _write_report(output, report)
    else:
        raise ValueError(f"papel não suportado: {role}")
    if behavior == "decorated":
        text = re.sub(r"(?m)^- (execução|rodada|contrato|commit|veredito): (.+)$",
                      r"- **\1:** `\2`", output.read_text())
        text = re.sub(r"(?m)^\| (E\d+) \| (PASS|FAIL|BLOCKED) \| ([^|]+?) \|$",
                      r"| **\1** | `\2` | `\3` |", text)
        output.write_text(text)
    return f"FIRE-DONE {output}"


def main() -> int:
    try:
        request = json.load(sys.stdin)
        root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
        truth = json.loads((root / "truth.json").read_text())
        print(json.dumps({"marker": run(request, truth, behavior=request.get("behavior", "ok"))}))
        return 0
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(json.dumps({"error": f"{type(error).__name__}: {error}"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
