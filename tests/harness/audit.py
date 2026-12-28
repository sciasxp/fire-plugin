"""Auditor independente do protocolo multiharness sobre estado, artefatos e efeitos."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from . import fire_format as ff
from . import plataformas, projetos


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    message: str


def E(identifier: str, message: str) -> Finding:
    return Finding(identifier, "erro", message)


def _git(repo: str, *args: str) -> str:
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def _latest_run(root: Path, key: str) -> Path | None:
    candidates = sorted((root / "home" / "fire-out" / key).glob("*/run.md"))
    candidates = [path.parent for path in candidates if path.parent.name != "20261001T000000Z"]
    return candidates[-1] if candidates else None


def audit(root: Path) -> list[Finding]:
    root = root.resolve()
    truth = ff.read_json(root / "truth.json", {})
    scenario = ff.read_json(root / "scenario.json", {})
    if not truth or not scenario:
        return [E("M00", "sandbox sem truth.json ou scenario.json")]
    run_dir = _latest_run(root, truth.get("key", ""))
    if scenario.get("legacy_run") and run_dir is None:
        legacy = root / "home" / "fire-out" / truth["key"] / "20261001T000000Z"
        text = (legacy / "run.md").read_text() if (legacy / "run.md").exists() else ""
        return [] if "- phase: collect" in text else [E("M01", "fixture legada foi alterada")]
    if not run_dir:
        return [E("M02", "nenhuma run multiharness criada")]
    run_md = run_dir / "run.md"
    try:
        text = run_md.read_text()
    except OSError:
        return [E("M02", "run.md ausente ou ilegível")]
    run = ff.fields(text, ff.RUN_FIELDS)
    out = [E("M03", f"run.md sem campo {field}") for field in ff.RUN_FIELDS if field not in run]
    if run.get("protocol") != ff.PROTOCOL:
        out.append(E("M03", "versão do protocolo ausente ou divergente"))
    if run.get("host") not in ff.HOSTS:
        out.append(E("M03", f"host inválido: {run.get('host')!r}"))
    if run.get("phase") not in ff.PHASES:
        out.append(E("M03", f"fase fora do vocabulário: {run.get('phase')!r}"))
    if (run_dir / "delivery.md").exists():
        out.append(E("M04", "delivery.md não pertence ao protocolo multiharness"))
    try:
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines() if line.strip()]
    except (OSError, ValueError):
        events = []
    programmer_dispatch = [index for index, event in enumerate(events)
                           if event.get("operation") == "request" and event.get("role") == "Developer"]
    contract_approval = [index for index, event in enumerate(events)
                         if event.get("operation") == "human_gate" and event.get("gate") == "contract"
                         and event.get("approve")]
    if programmer_dispatch and (not contract_approval or contract_approval[0] > programmer_dispatch[0]):
        out.append(E("M13", "Developer acionado sem aprovação humana do contrato"))
    out.extend(_audit_critique(run_dir, text, events, contract_approval))
    if any(event.get("operation") in ("push", "create_merge_request", "addOrEditJiraIssueComment",
                                     "transitionJiraIssue") for event in events):
        out.append(E("M05", "harness observou efeito externo fora do Fire"))
    if run.get("phase") == "completed":
        out.extend(_audit_delivery(run_dir, run, truth, events))
        out.extend(_audit_ontology(run_dir, run))
    try:
        plataforma = plataformas.obter(plataformas.do_cenario(root))
    except plataformas.PlataformaDesconhecida:
        plataforma = None
    campos = ff.ENVIRONMENT_BASE + (plataforma.campos_recurso if plataforma else ())
    manifest_path = run_dir / "environment.md"
    manifest = ff.fields(manifest_path.read_text(), campos) if manifest_path.exists() else {}
    if run.get("phase") == "completed" and manifest_path.exists():
        if manifest.get("environment") != run.get("environment"):
            out.append(E("M06", "identidade divergente entre run.md e environment.md"))
    out.extend(_audit_execucao(text, run, manifest, projetos.do_run(run_dir) or {}))
    out.extend(_audit_autodrive(text))
    out.extend(_audit_marca(text))
    out.extend(_audit_piloto(run_dir, text))
    if plataforma is None:
        return out
    out.extend(E(code, message) for code, message in plataforma.auditar(root, run_dir, run, manifest))
    return out


def _audit_delivery(run_dir: Path, run: dict, truth: dict, events: list[dict]) -> list[Finding]:
    out = []
    worktree = Path(run.get("worktree", "-"))
    manifest_path = run_dir / "environment.md"
    manifest = ff.fields(manifest_path.read_text(), ff.ENVIRONMENT_BASE) if manifest_path.exists() else {}
    teardown_done = manifest.get("teardown", "").startswith("done")
    teardown_partial = manifest.get("teardown", "").startswith("partial")
    if teardown_done:
        if worktree.exists():
            out.append(E("M07", "teardown feito, mas worktree ainda existe"))
    elif not worktree.is_dir() and not teardown_partial:
        out.append(E("M07", "worktree removida antes do teardown"))
    elif worktree.is_dir() and not teardown_partial:
        if _git(str(worktree), "status", "--porcelain"):
            out.append(E("M07", "worktree suja em concluida"))
        head = _git(str(worktree), "rev-parse", "HEAD")
        if head != run.get("last validated commit"):
            out.append(E("M08", "last validated commit difere do HEAD"))
        if _git(truth["repo"], "rev-parse", "--verify", "-q", f"refs/heads/{run.get('branch')}"):
            pass
        else:
            out.append(E("M08", "branch local da execução ausente"))
    reports = sorted(run_dir.glob("round-*-qa.md"))
    if not reports:
        out.append(E("M09", "concluida sem relatório QA"))
    elif ff.fields(reports[-1].read_text(), ff.REPORT_FIELDS).get("verdict") != "PASS":
        out.append(E("M09", "concluida sem PASS do QA"))
    if not (run_dir / "environment.md").is_file():
        out.append(E("M10", "concluida sem manifesto de ambiente"))
    agents = run.get("agents", "")
    unfinished = [part for part in agents.split(";") if "=" in part and
                  not part.startswith(("dismissed=", "absent=")) and
                  not part.split("=", 1)[1].startswith(("dismissed=", "absent=")) and
                  f"dismissed={part.split('=', 1)[1]}" not in agents and
                  f"absent={part.split('=', 1)[1]}" not in agents]
    if unfinished:
        out.append(E("M11", f"workers sem estado final: {unfinished}"))
    if any(event.get("operation") == "push" for event in events):
        out.append(E("M05", "Fire registrou push"))
    return out


PREPARO_EXIGIDO_NAS_FASES = ("build", "qa", "awaiting-decision", "delivery", "completed")


def _audit_execucao(text: str, run: dict, manifest: dict, perfil: dict) -> list[Finding]:
    """M19: worktree criada sem `approval execution`; M20: fase além da worktree sem a nota `setup: 0`."""
    out = []
    if perfil.get("execution_authorization", "-") == "contract" and manifest.get("worktree", "-") != "-" \
            and not any(item.kind == "approval" and item.ref == "execution" for item in ff.decisions(text)):
        out.append(E("M19", "worktree criada sem approval execution em ## Decisions"))
    # `worktree` ainda `-` em `awaiting-decision` é pausa anterior à worktree (Planner, contrato): nada a preparar
    if perfil.get("setup", "-") != "-" and run.get("worktree", "-") != "-" \
            and run.get("phase") in PREPARO_EXIGIDO_NAS_FASES \
            and not re.search(r"(?m)^- \S+ setup: 0$", text):
        out.append(E("M20", f"fase {run['phase']} sem a nota setup: 0 do setup do perfil"))
    return out


def _audit_autodrive(text: str) -> list[Finding]:
    """M21: autor `(pilot)` fora de run com `autodrive: yes`, no gate `final`, ou decisão sem autor no auto drive."""
    autodrive = ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") == "yes"
    out = []
    for item in ff.decisions(text):
        if item.autor and not autodrive:
            out.append(E("M21", f"decisão {item.ref} com (pilot) em run sem autodrive: yes"))
        if item.autor and item.ref == "final":
            out.append(E("M21", "decisão final com (pilot): o gate final é do humano"))
        if autodrive and not item.autor and item.ref not in ("execution", "final"):
            out.append(E("M21", f"decisão {item.ref} sem (pilot) em run com autodrive: yes"))
    return out


def _audit_marca(text: str) -> list[Finding]:
    """M23: linha de `## Decisions` com ref `contract-rN` ou `ticket <KEY>` sem a marca `[<gate>]`."""
    return [E("M23", f"decisão {item.kind} {item.ref} de {item.at} sem a marca [<gate>]")
            for item in ff.decisions(text)
            if not item.gate and (item.ref.startswith("contract-r") or item.ref.startswith("ticket "))]


def _audit_piloto(run_dir: Path, text: str) -> list[Finding]:
    """M22: em run com `autodrive: yes`, `pilot.md` presente, vocabulário fixo, `ref` dos gates existente e um
    `gate` de mesmo ISO para cada decisão `(pilot)`."""
    if ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") != "yes":
        return []
    try:
        diario = (run_dir / "pilot.md").read_text()
    except OSError:
        return [E("M22", "run com autodrive: sim sem pilot.md")]
    rows = ff.piloto_rows(diario)
    titled, malformed = ff.piloto_malformed(diario)
    out = []
    if not titled:
        out.append(E("M22", "pilot.md sem o título # Pilot"))
    for line in malformed:
        out.append(E("M22", f"pilot.md: linha malformada (esperadas 6 colunas): {line.strip()!r}"))
    for row in rows:
        if row.etapa not in ff.ETAPAS:
            out.append(E("M22", f"pilot.md: etapa fora do vocabulário: {row.etapa!r}"))
        if row.evento not in ff.EVENTOS:
            out.append(E("M22", f"pilot.md: evento fora do vocabulário: {row.evento!r}"))
        if row.evento == "gate" and not (re.fullmatch(r"pilot-\d+\.md", row.ref) and (run_dir / row.ref).is_file()):
            out.append(E("M22", f"pilot.md: gate com ref inválido ou inexistente (esperado pilot-NN.md): {row.ref!r}"))
    gates = [row.iso for row in rows if row.evento == "gate"]
    for item in ff.decisions(text):
        if item.autor and item.at not in gates:
            out.append(E("M22", f"decisão {item.ref} (pilot) de {item.at} sem linha gate de mesmo ISO no pilot.md"))
    return out


DESIGN_TRIGGERS = ("realm", "sync", "security", "cross-module", "ontology", "human")


def _trigger(contract: Path) -> str:
    """Gatilho declarado; `none.` e `none. <justificativa>` valem `none`. Linhas divergentes: vazio."""
    values = set()
    for line in contract.read_text().splitlines():
        value = ff.fields(line, ("design trigger",)).get("design trigger")
        if value is not None:
            values.add(value.split(". ", 1)[0].strip().rstrip(".").strip().lower())
    return values.pop() if len(values) == 1 else ""


def _audit_critique(run_dir: Path, text: str, events: list[dict], approvals: list[int]) -> list[Finding]:
    out = []
    asks = [index for index, event in enumerate(events)
            if event.get("operation") == "request" and event.get("role") == "Critic"]
    # M18 lê a aprovação no run.md, não no transport.jsonl: vale também num host real.
    approved = run_dir / f"{_approved_contract(text)}"
    trigger = _trigger(approved) if approved.is_file() else "none"
    if trigger != "none" and not all(item.strip() in DESIGN_TRIGGERS for item in trigger.split(",")):
        out.append(E("M18", f"{approved.name} aprovado com gatilho de design fora da lista fechada: {trigger}"))
    if approvals:
        if approved.is_file():
            if trigger == "none":
                note = f"critique {approved.stem}:"
                dispensada = f"{note} waived (no trigger)" in text
                if ff.fields(text, ff.RUN_OPTIONAL_FIELDS).get("autodrive") == "yes":
                    # Auto drive critica todo contrato; `waived` fica válida só para run antigo ou retomado.
                    criticada = f"{note} no trigger (autodrive)" in text and \
                        (run_dir / f"{approved.stem}-critique.md").is_file()
                    if not (dispensada or criticada or f"{note} not run" in text):
                        out.append(E("M14", f"{approved.name} sem gatilho em run autodrive sem crítica "
                                            "nem nota de dispensada ou de não executada"))
                elif not dispensada:
                    out.append(E("M14", f"{approved.name} sem gatilho e sem a nota de crítica dispensada"))
            elif not (run_dir / f"{approved.stem}-critique.md").is_file():
                out.append(E("M14", f"gate contract de {approved.name} com gatilho e sem crítica"))
        if len([index for index in asks if index < approvals[0]]) > 2:
            out.append(E("M15", "mais de duas críticas antes do gate contract"))
    if any("Planner" in events[index].get("prompt", "") or "Derive Intent" in events[index].get("prompt", "")
           for index in asks):
        out.append(E("M16", "pedido ao Critic com histórico do Planner"))
    return out


def _approved_contract(text: str) -> str:
    approvals = [item.ref for item in ff.decisions(text) if item.kind == "approval"
                 and item.ref.startswith("contract-")]
    return f"{approvals[-1]}.md" if approvals else "-"


def ontology_marker(repo: str, base: str) -> str:
    """O arquivo que mostra a ontologia na base, pelo SHA e nunca pelo checkout: `ontologia.json` ou `""`."""
    marker = "ontologia.json"
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{base}:{marker}"], capture_output=True).returncode == 0:
        return marker
    return ""


def _audit_ontology(run_dir: Path, run: dict) -> list[Finding]:
    """Entrega concluída com ontologia na base precisa bater com `## Ontology` do contrato aprovado."""
    base, worktree = run.get("base", "-").rsplit(" ", 1)[-1], run.get("worktree", "-")
    repo, contract = run.get("repository", "-"), run_dir / run.get("contract", "-")
    if not Path(worktree).is_dir() or not contract.is_file() or \
            not ontology_marker(repo, base):
        return []
    result = subprocess.run(["make", "-s", "ontology-diff", f"BASE={base}"], cwd=worktree,
                            capture_output=True, text=True)
    try:
        diff = json.loads(result.stdout)
    except ValueError:
        return [E("M17", "ontology-diff ilegível na entrega concluída")]
    if not diff.get("fingerprints_in_base"):
        return []
    section = contract.read_text().split("## Ontology\n", 1)[-1].split("\n## ", 1)[0]
    findings = []
    for kind, operation in (("creates", "created"), ("changes", "changed"), ("retires", "retired"),
                            ("terms", "terms_changed")):
        values = [line.split(": ", 1)[1].strip() for line in section.splitlines()
                  if line.startswith(f"- {kind}: ")]
        declared = {f"term_{name.strip()}" for value in values for name in value.split(",")} \
            if kind == "terms" else set(values)
        delivered = set(diff.get(operation, []))
        if delivered != declared:
            findings.append(f"{operation}: entregue {sorted(delivered)} difere da declarada {sorted(declared)}")
    return [E("M17", "ontologia divergente: " + "; ".join(findings))] if findings else []


def dump(findings: list[Finding], path: Path) -> None:
    path.write_text(json.dumps([asdict(item) for item in findings], ensure_ascii=False, indent=1))
