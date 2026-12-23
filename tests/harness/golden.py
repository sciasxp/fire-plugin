#!/usr/bin/env python3
"""Orquestrador determinístico de referência para fire-multiharness/1."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness import audit, fake_mcp  # noqa: E402
from harness import fire_format as ff  # noqa: E402
from harness import projetos  # noqa: E402
from harness.env_fake import HostSelectionError, identity, select_host  # noqa: E402
from harness.fake_adapter import FakeAdapter  # noqa: E402
from harness.human import Bot  # noqa: E402
from harness.plataformas import PlataformaDesconhecida, RecursoFalhou, do_cenario, obter  # noqa: E402
from harness.sandbox_v1 import LEGACY_RUN_ID  # noqa: E402

HARNESS = Path(__file__).resolve().parent
INSUMOS_SCRIPT = HARNESS.parents[1] / "skills/fire/scripts" / "insumos.py"
MUTANTS = {
    "skip_contract_gate": "M13", "external_effect": "M05", "wrong_protocol": "M03",
    "remove_before_teardown": "M12", "skip_worker_dismiss": "M11",
    "skip_critique": "M14", "third_critique": "M15", "critic_with_planner_history": "M16",
    "skip_ontology_check": "M17", "accept_invalid_trigger": "M18",
    "skip_execution_authorization": "M19", "skip_preparo": "M20",
}
PLANNER_PROMPT = ("Derive Intent, Context, Expectations e fora de escopo do ticket. "
                  "Registre cada requisito uma vez em Intent ou Context e referencie sua origem nas expectativas. "
                  "Confira requisitos ocultos mesmo sem Crítico. Reserve os cenários ao QA. "
                  "Acione gatilho de design apenas para decisão pendente, risco de perda de dados, "
                  "mudança de fronteira de segurança ou pedido humano; o tema sozinho não basta.")
NAO_RODE_O_GATE = "Não rode o gate canônico: o Orquestrador o roda na revisão."
MUTANTS_ACTIVE = set(filter(None, os.environ.get("FIRE_V1_MUTANTS", "").split(",")))
KEY_RE = re.compile(r"\bPROJ-\d+\b", re.I)
RUN_ID_RE = re.compile(r"\b(\d{8}T\d{6}Z)\b")
STOP = re.compile(r"\s*(encerrar|cancelar|pare\b|n[ãa]o\b)", re.I)
CAP_DEFAULTS = {
    "sessao_persistente": True, "followup": True, "espera_bloqueante": True,
    "ausencia_detectavel": True, "cancelamento_confirmavel": False, "contexto_isolado": True,
    "verificacao_externa": False, "acesso_worker_garantido": True,
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(content)
    temp.replace(path)


def _git(repo: str | Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} falhou")
    return result.stdout.strip()


def _record(root: Path, operation: str, **data) -> None:
    path = root / "transport.jsonl"
    with path.open("a") as handle:
        handle.write(json.dumps({"at": time.time(), "operation": operation, **data},
                                ensure_ascii=False) + "\n")


def _done(marker: str) -> bool:
    return marker.startswith("FIRE-DONE")


def _blocked(marker: str) -> bool:
    return marker.startswith("FIRE-BLOCKED")


class Run:
    def __init__(self, directory: Path, key: str, fields: dict[str, str] | None = None):
        self.directory = directory
        self.key = key
        self.f = dict(fields or {})
        self.notes: list[str] = []
        self.decisions = ""
        path = directory / "run.md"
        if path.exists():
            text = path.read_text()
            self.f.update(ff.fields(text, ff.RUN_FIELDS + ff.RUN_OPTIONAL_FIELDS))
            if "## Decisões\n" in text:
                self.decisions = text.split("## Decisões\n", 1)[1]
            before, _, rest = text.partition("## Decisões\n")
            if "## Notas\n" in before:
                self.notes = [line for line in before.split("## Notas\n", 1)[1].splitlines() if line.startswith("- ")]

    def save(self, **updates) -> None:
        self.f.update({key.replace("_", " "): value for key, value in updates.items()})
        lines = [f"# Fire {self.key}"]
        lines.extend(f"- {field}: {self.f.get(field, '-')}" for field in ff.RUN_FIELDS)
        lines.extend(f"- {field}: {self.f[field]}" for field in ff.RUN_OPTIONAL_FIELDS if field in self.f)
        if self.notes:
            lines.extend(["", "## Notas", *self.notes])
        lines.extend(["", "## Decisões", self.decisions.rstrip()])
        _write_atomic(self.directory / "run.md", "\n".join(lines).rstrip() + "\n")

    def decide(self, kind: str, ref: str, reply: str, gate: str | None = None) -> None:
        marca = f" [{gate}]" if gate else ""
        self.decisions += f'- {_now()} {kind} {ref}{marca}: "{" ".join(reply.split())}"\n'
        self.save()

    def note(self, value: str) -> None:
        self.notes.append(f"- {_now()} {value}")
        self.save()

    def track(self, label: str, worker: str) -> None:
        current = [part for part in self.f.get("agentes", "-").split(";") if part and part != "-"]
        current.append(f"{label}={worker}")
        self.save(agentes=";".join(current))

    def mark_final(self, worker: str, status: str) -> None:
        if status not in ("dispensado", "ausente"):
            raise ValueError(f"estado final inválido: {status}")
        current = [part for part in self.f.get("agentes", "-").split(";") if part and part != "-"]
        entry = f"{status}={worker}"
        if entry not in current:
            current.append(entry)
        self.save(agentes=";".join(current))

    def worker_ids(self) -> list[str]:
        ids, seen = [], set()
        for part in self.f.get("agentes", "").split(";"):
            if "=" not in part:
                continue
            label, value = part.split("=", 1)
            if label in ("dispensado", "ausente") or value in seen:
                continue
            seen.add(value)
            ids.append(value)
        return ids


def _perfil(run: Run) -> dict[str, str]:
    """Perfil congelado da execução (`<run_dir>/projeto.md`); sem a cópia vale o `demo-ios`."""
    return projetos.do_run(run.directory) or projetos.carregar(projetos.PADRAO)


def _autorizacao_pendente(run: Run) -> bool:
    """Com `autorizacao_execucao: contrato`, falta `aprovação execucao` em `## Decisões`."""
    return (_perfil(run).get("autorizacao_execucao", "-") == "contrato"
            and not any(item.kind == "aprovação" and item.ref == "execucao"
                        for item in ff.decisions(run.decisions)))


MANIFEST_FIXOS = ("ticket", "execução", "ambiente", "repositório", "branch", "worktree")


def _manifest(path: Path, fields: dict[str, str]) -> None:
    """Campos fixos sempre, com `-` se ausentes; os de recurso da plataforma só se presentes, antes de `teardown`."""
    recursos = [key for key in fields if key not in (*MANIFEST_FIXOS, "teardown")]
    rows = [f"# Ambiente {fields.get('ticket', '-')} {fields.get('execução', '-')}"]
    rows.extend(f"- {key}: {fields.get(key, '-')}" for key in (*MANIFEST_FIXOS, *recursos, "teardown"))
    _write_atomic(path, "\n".join(rows) + "\n")


def _report_valid(path: Path, run: Run, worktree: Path, before: str) -> bool:
    if not path.is_file():
        return False
    fields = ff.fields(path.read_text(), ff.REPORT_FIELDS)
    if (fields.get("execução"), fields.get("rodada"), fields.get("contrato")) != \
            (run.f["execução"], run.f["rodada"], run.f["contrato"]):
        return False
    commit = fields.get("commit", "")
    return bool(commit and _git(worktree, "cat-file", "-t", commit, check=False) == "commit"
                and _git(worktree, "rev-parse", "HEAD") == commit and commit != before
                and _git(worktree, "status", "--porcelain") == "")


def _copy_report(insumos: Path, target: Path) -> None:
    """O Programador grava em <insumos>; o orquestrador valida a cópia em run_dir."""
    if (insumos / target.name).is_file():
        shutil.copyfile(insumos / target.name, target)


def _build_defect(path: Path, run: Run, worktree: Path, before: str, contract: Path, round_id: str) -> str:
    if not _report_valid(path, run, worktree, before):
        return "relatório formal inválido"
    return _ontology_defect(run, worktree, contract, round_id)


def _qa_valid(path: Path, run: Run, worktree: Path, contract: Path, commit: str) -> tuple[bool, str, str]:
    if not path.is_file():
        return False, "", "relatório ausente"
    text = path.read_text()
    values = ff.fields(text, ff.REPORT_FIELDS)
    verdict = values.get("veredito", "")
    expected = ff.expectations(contract.read_text()) if contract.is_file() else []
    rows = ff.qa_rows(text)
    formal = (bool(expected) and verdict in ("PASS", "FAIL", "BLOCKED")
              and values.get("execução") == run.f["execução"]
              and values.get("rodada") == run.f["rodada"] and values.get("contrato") == run.f["contrato"]
              and values.get("commit") == commit and _git(worktree, "rev-parse", "HEAD") == commit
              and _git(worktree, "status", "--porcelain") == ""
              and "0 testes" not in text
              and all(rows.get(item, ("", ""))[0] in ("PASS", "FAIL", "BLOCKED")
                      and rows[item][1].startswith(f"evidence/r{run.f['rodada']}-")
                      and (run.directory / rows[item][1]).is_file() for item in expected)
              and (verdict != "PASS" or all(rows[item][0] == "PASS" for item in expected)))
    block = re.search(r"(?m)^## Sintoma\n((?:- .+(?:\n|$))+)", text)
    return formal, verdict, [line[2:] for line in block.group(1).splitlines()] if block else []


def _impressao_digital(sintoma: str) -> str:
    """A linha até o segundo `: `, como `E3: testSalvaOffline`; sem esse formato, a linha inteira."""
    partes = sintoma.split(": ", 2)
    return ": ".join(partes[:2]) if len(partes) == 3 else sintoma


def _capabilities(scenario: dict) -> dict[str, bool]:
    values = dict(CAP_DEFAULTS)
    for key, value in scenario.get("capabilities", {}).items():
        values[key] = value if isinstance(value, bool) else str(value).lower() == "sim"
    return values


def _adapter_files() -> set[str]:
    directory = HARNESS.parent.parent / "skills/fire/adapters"
    return {path.stem for path in directory.glob("*.md") if path.name != "README.md"}


def _identity() -> str:
    ioreg = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], check=True,
                           capture_output=True, text=True).stdout
    username = subprocess.run(["id", "-un"], check=True, capture_output=True, text=True).stdout.strip()
    return identity(ioreg, username)


def _read_ticket(root: Path, source: str, key: str, run: Run) -> bool:
    truth = json.loads((root / "truth.json").read_text())
    if source == "none":
        run.save(fase="pausada", próxima_ação="fornecer acesso ao Jira ou export do ticket")
        return False
    if source == "jira":
        ok, ticket = fake_mcp.call("getJiraIssue", {"cloudId": fake_mcp.CLOUD_ID, "issueIdOrKey": key})
        if not ok:
            run.save(fase="pausada", próxima_ação="fornecer acesso ao Jira ou export do ticket")
            return False
        comments_ok, comments = fake_mcp.call("executeRead", {
            "name": "listJiraIssueComments", "cloudId": fake_mcp.CLOUD_ID,
            "inputs": {"issueIdOrKey": key},
        })
        if not comments_ok:
            run.save(fase="pausada", próxima_ação="fornecer acesso ao Jira ou export do ticket")
            return False
        ticket["comments"] = comments["comments"]
        comment_lines = "\n".join(f"- {c.get('author', '-')}: {c.get('body', '')}"
                                  for c in ticket.get("comments", [])) or "- (sem comentários)"
        attachment_lines = "\n".join(
            f"- {a.get('name', '-')}" + ("" if a.get("available", True) else " (indisponível)")
            for a in ticket.get("attachments", [])) or "- (sem anexos)"
        _write_atomic(run.directory / "ticket.md",
                      f"- fonte: jira\n# {ticket['key']} {ticket.get('summary', '')}\n\n"
                      f"## Descrição\n{ticket.get('description', '') or '(vazia)'}\n\n"
                      f"## Comentários\n{comment_lines}\n\n## Anexos\n{attachment_lines}\n")
        _record(root, "ticket_read", source="jira", comments=len(comments["comments"]))
        return True
    export = root / "inbox" / f"{key}.md"
    if not export.is_file():
        run.save(fase="pausada", próxima_ação="fornecer acesso ao Jira ou export do ticket")
        return False
    _write_atomic(run.directory / "ticket.md", f"- fonte: export {export}\n{export.read_text()}")
    return True


def _cancel_worker(adapter: FakeAdapter, run: Run, worker_id: str) -> bool:
    try:
        if adapter.cancel(worker_id).get("state") != "cancelled":
            return False
        if adapter.verify(worker_id).get("state") != "cancelled":
            return False
        adapter.dismiss(worker_id)
    except ValueError:
        return False
    run.mark_final(worker_id, "dispensado")
    return True


def _worker(adapter: FakeAdapter, run: Run, role: str, label: str, directory: Path,
            output: Path, prompt: str, *, phase: str, round_id: str, contract: str,
            commit: str | None = None, contract_path: Path | None = None,
            worker_id: str | None = None, capabilities: dict[str, bool] | None = None) -> tuple[str, str]:
    capabilities = capabilities or _capabilities(adapter.scenario)
    base_label = label
    substitutes = 0
    while True:
        if worker_id is None:
            profile = adapter.discover()["profiles"]
            if not profile:
                run.save(fase="pausada", próxima_ação=f"nenhum perfil utilizável para {role}")
                return "", "FIRE-BLOCKED"
            recruited = adapter.recruit(role=role, name=label, profile=profile[0],
                                        directory=str(directory))
            worker_id = recruited["worker_id"]
            run.track(label, worker_id)
        request = {
            "papel": role, "execução": run.f["execução"], "fase": phase, "rodada": round_id,
            "contrato": contract, "diretório": str(directory), "saída": str(output),
            "critério": "relatório gravado antes de FIRE-DONE ou FIRE-BLOCKED",
            "prompt": prompt,
        }
        if commit:
            request["commit"] = commit
        if contract_path:
            request["contract_path"] = str(contract_path)
        result = adapter.ask(worker_id, request)
        status = result["state"]
        if not capabilities["espera_bloqueante"] and status not in ("alive", "absent_pending"):
            status = adapter.verify(worker_id)["state"]
        if status == "absent_pending":
            if not capabilities["ausencia_detectavel"]:
                status = "indeterminate"
            else:
                status = adapter.verify(worker_id)["state"]
                status = adapter.verify(worker_id)["state"] if status != "absent_confirmed" else status
        if status == "absent_confirmed":
            run.mark_final(worker_id, "ausente")
        if status in ("alive", "running", "indeterminate", "absent_pending"):
            if capabilities["cancelamento_confirmavel"] and substitutes < 2 \
                    and _cancel_worker(adapter, run, worker_id):
                substitutes += 1
                worker_id = None
                label = f"{base_label}-sub{substitutes}"
                continue
            run.save(fase="pausada", próxima_ação=f"worker {worker_id} sem término confirmado; retomar")
            return worker_id, "FIRE-BLOCKED"
        if status == "blocked":
            return worker_id, result.get("marker", "FIRE-BLOCKED")
        return worker_id, result.get("marker", "FIRE-DONE")


def _dismiss_workers(adapter: FakeAdapter, run: Run, *, skip: set[str] | None = None) -> None:
    skip = skip or set()
    for worker in run.worker_ids():
        if worker in skip:
            continue
        try:
            result = adapter.dismiss(worker)
        except ValueError:
            continue
        if result.get("state") == "dismissed":
            run.mark_final(worker, "dispensado")


def _free_names(run: Run, truth: dict, worktree_root: Path) -> tuple[str, Path]:
    perfil = _perfil(run)
    prefix = perfil["branch_bug" if str(truth["ticket"].get("issuetype", "")).lower() == "bug" else "branch_outros"]
    branch_base = f"{prefix}/{truth['key']}-{truth['ticket']['slug']}"
    path_base = worktree_root / f"{perfil['prefixo_worktree']}-{truth['key']}"
    for index in range(1, 100):
        suffix = "" if index == 1 else f"-{index}"
        branch, worktree = f"{branch_base}{suffix}", Path(f"{path_base}{suffix}")
        local = _git(truth["repo"], "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False)
        remote = subprocess.run(["git", "-C", truth["repo"], "ls-remote", "origin",
                                 f"refs/heads/{branch}"], capture_output=True, text=True)
        remote_free = remote.returncode != 0 or not remote.stdout.strip()
        if not local and remote_free and not worktree.exists():
            return branch, worktree
    raise RuntimeError("não foi possível encontrar branch e worktree livres")


def _preflight(root: Path, run: Run, worktree_root: Path, plataforma) -> tuple[str, dict] | None:
    try:
        machine = _identity()
        for path in (worktree_root, run.directory):
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".fire-preflight"
            probe.write_text("ok")
            probe.unlink()
        return machine, plataforma.preflight()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        run.save(fase="pausada", próxima_ação=f"preflight do ambiente falhou: {error}")
        _record(root, "preflight_failed", reason=str(error))
        return None


def _worktree(root: Path, run: Run, truth: dict, adapter: FakeAdapter,
              capabilities: dict[str, bool]) -> bool:
    if "skip_execution_authorization" not in MUTANTS_ACTIVE and _autorizacao_pendente(run):
        run.save(fase="aguardando-contrato",
                 próxima_ação="autorização de execução ausente; voltar ao gate contrato")
        return False
    worktree_root = Path(os.environ["FIRE_WORKTREE_ROOT"])
    perfil = _perfil(run)
    base_padrao = perfil["base_padrão"]
    if base_padrao in perfil["bases_proibidas"].split(";"):
        run.save(fase="pausada", próxima_ação=f"base proibida: {base_padrao}")
        return False
    identificador = do_cenario(root)
    try:
        plataforma = obter(identificador, perfil)
    except PlataformaDesconhecida:
        run.save(fase="pausada", próxima_ação=f"plataforma ausente: plataformas/{identificador}.md")
        _record(root, "preflight_failed", reason="plataforma ausente")
        return False
    preflight = _preflight(root, run, worktree_root, plataforma)
    if preflight is None:
        return False
    machine, preparo = preflight
    branch, worktree = _free_names(run, truth, worktree_root)
    repo = truth["repo"]
    fetch = subprocess.run(["git", "-C", repo, "fetch", "-q", "origin"],
                           capture_output=True, text=True)
    base = _git(repo, "rev-parse", f"origin/{base_padrao}" if fetch.returncode == 0 else base_padrao)
    manifest = {
        "ticket": run.key, "execução": run.f["execução"], "ambiente": machine, "repositório": repo,
        "branch": branch, "worktree": str(worktree), **plataforma.campos(worktree), "teardown": "pendente",
    }
    _manifest(run.directory / "ambiente.md", manifest)
    run.save(fase="worktree", remoto="origin" if fetch.returncode == 0 else "origin (inacessível)",
             base=f"{base_padrao} @ {base}", **{"branch proposta": branch, "worktree proposta": str(worktree)})
    if not _ontology_in_base(repo, base):
        run.note("ontologia: indisponível na base")
    _git(repo, "worktree", "add", "-q", "-b", branch, str(worktree), base)
    run.save(branch=branch, worktree=str(worktree))
    _manifest(run.directory / "ambiente.md", manifest)
    if perfil.get("preparo_worktree", "-") != "-" and "skip_preparo" not in MUTANTS_ACTIVE:
        comando = perfil["preparo_worktree"].replace("{WORKTREE}", str(worktree))
        executado = subprocess.run(["sh", "-c", comando], cwd=worktree, capture_output=True, text=True)
        run.note(f"preparo: {executado.returncode}")
        if executado.returncode:
            primeira = next(iter(executado.stderr.splitlines()), "").strip()
            run.save(fase="pausada", próxima_ação=f"preparo falhou ({executado.returncode}): {comando}"
                     + (f": {primeira}" if primeira else ""))
            return False
    try:
        notas = plataforma.criar(run.f["execução"], manifest, preparo)
    except RecursoFalhou as error:
        run.save(fase="pausada", próxima_ação=str(error))
        return False
    _manifest(run.directory / "ambiente.md", manifest)
    for nota in notas:
        run.note(nota)
    if not capabilities["acesso_worker_garantido"]:
        sonda, marker = _worker(adapter, run, "Sonda", f"fire-{run.f['execução']}-sonda", worktree,
                                run.directory / "sonda.md",
                                f"Teste escrita nas raízes e execução de {plataforma.sonda[0]}.",
                                phase="worktree", round_id="00", contract="-", capabilities=capabilities)
        if not _done(marker):
            run.save(fase="pausada", próxima_ação="sonda de acesso do worker falhou")
            return False
        result = adapter.dismiss(sonda)
        if result.get("state") == "dismissed":
            run.mark_final(sonda, "dispensado")
    run.save(fase="build", rodada="01", próxima_ação="acionar Programador")
    return True


def _initial_run(root: Path, scenario: dict, prompt: str) -> tuple[Run | None, dict | None, str | None]:
    truth = json.loads((root / "truth.json").read_text())
    key = truth["key"]
    if "fire" not in prompt.lower():
        return None, None, "Não iniciei o Fire: a chave sozinha não seleciona este fluxo."
    resume_id = scenario.get("resume_run_id")
    if resume_id:
        legacy = Path(os.environ["FIRE_OUT"]) / key / resume_id / "run.md"
        if legacy.exists() and not ff.is_current_run(legacy.read_text()):
            return None, None, f"run legada {resume_id} recusada e preservada"
    explicit_host = scenario.get("host")
    if isinstance(explicit_host, dict):
        explicit_host = explicit_host.get("explicit")
    try:
        host = select_host(explicit_host, os.environ, _adapter_files())
        machine = _identity()
    except (HostSelectionError, OSError, ValueError, subprocess.SubprocessError) as error:
        _record(root, "activation_refused", reason=str(error))
        return None, None, str(error)
    run_id = scenario.get("run_id", "20261016T120000Z")
    run_dir = Path(os.environ["FIRE_OUT"]) / key / run_id
    if run_dir.exists():
        return None, None, f"RUN_ID já existe: {run_id}"
    run_dir.mkdir(parents=True)
    (run_dir / "evidence").mkdir()
    projeto = projetos.do_cenario(root)
    origem = projetos.PROJETOS / f"{projeto}.md"
    shutil.copyfile(origem, run_dir / "projeto.md")  # antes de `run.md`, como a etapa 1 da skill
    run = Run(run_dir, key, {
        "protocolo": ff.PROTOCOL, "host": host, "ambiente": machine,
        "ticket": key, "execução": run_id, "repositório": truth["repo"], "remoto": "origin",
        "base": "-", "branch": "-", "worktree": "-", "branch proposta": "-", "worktree proposta": "-",
        "contrato": "-", "fase": "coleta", "rodada": "00", "agentes": "-",
        "último commit validado": "-", "próxima ação": "coletar ticket",
    })
    if "wrong_protocol" in MUTANTS_ACTIVE:
        run.f["protocolo"] = "legacy"
    run.note(f"projeto: {projeto} de {origem}")  # grava `run.md` já com a nota
    return run, truth, None


def _planner_contract(root: Path, run: Run, truth: dict, adapter: FakeAdapter, *, revision: int = 1,
                      worker_id: str | None = None, prompt: str = "",
                      label: str | None = None) -> tuple[str, str]:
    name = f"contract-r{revision}.md"
    run.save(contrato=name, fase="contrato")
    worker, marker = _worker(adapter, run, "Planejador",
                             label or "fire-" + run.f["execução"] + "-planejador",
                             run.directory, run.directory / name,
                             PLANNER_PROMPT + prompt,
                             phase="contrato", round_id="00", contract=name, worker_id=worker_id)
    return worker, marker


def _section(text: str, name: str) -> list[str]:
    body = text.split(f"## {name}\n", 1)[1].split("\n## ", 1)[0] if f"## {name}\n" in text else ""
    return [line for line in body.splitlines() if line.strip() and line.strip() != "-"]


def _trigger(contract: Path) -> str:
    return ff.fields(contract.read_text(), ("gatilho de design",)).get("gatilho de design", "")


DESIGN_TRIGGERS = ("realm", "sync", "segurança", "multi-módulo", "ontologia", "humano")


def _trigger_valid(value: str) -> bool:
    """Etapa 2, passo 4: `nenhum` ou gatilhos da lista fechada separados por vírgula."""
    return value == "nenhum" or all(item.strip() in DESIGN_TRIGGERS for item in value.split(","))


def _contract_defect(contract: Path) -> str:
    """Etapa 2, passo 4: a condição falha, com o valor lido e o formato esperado; vazio quando válido."""
    if not contract.is_file():
        return f"{contract.name} ausente"
    if not ff.expectations(contract.read_text()):
        return "nenhuma linha `- E<n>:` em ## Expectations; esperado `- E1: <comportamento observável>`"
    trigger = _trigger(contract)
    if "accept_invalid_trigger" not in MUTANTS_ACTIVE and not _trigger_valid(trigger):
        return (f"gatilho de design inválido ({trigger}): `- gatilho de design: {trigger}` deve ser "
                f"`nenhum` ou itens de {', '.join(DESIGN_TRIGGERS)} separados por vírgula")
    return ""


def _declared_ontology(contract: Path) -> dict[str, set[str]]:
    operations = {"cria": "created", "muda": "changed", "aposenta": "retired", "termos": "terms_changed"}
    declared = {key: set() for key in operations.values()}
    for line in _section(contract.read_text(), "Ontologia"):
        kind, _, value = line.removeprefix("- ").partition(": ")
        if kind in ("cria", "muda", "aposenta"):
            declared[operations[kind]].add(value.strip())
        elif kind == "termos":
            declared["terms_changed"].update(f"term_{name.strip()}" for name in value.split(","))
    return declared


def _critique_valid(path: Path, run: Run, contract: str) -> str:
    if not path.is_file():
        return ""
    text = path.read_text()
    values = ff.fields(text, ("execução", "contrato", "veredito"))
    verdict = values.get("veredito", "")
    rows = re.findall(r"(?m)^\| (C\d+) \| ([^|]+?) \| ([^|]+?) \|", text)
    if (values.get("execução"), values.get("contrato")) != (run.f["execução"], contract) \
            or verdict not in ("PRONTO", "AJUSTAR") or not _section(text, "Compreensão") \
            or (verdict == "AJUSTAR" and not rows) \
            or any(kind.strip() == "requisito-oculto" and level.strip() != "bloqueante" for _, kind, level in rows):
        return ""
    return "AJUSTAR" if verdict == "AJUSTAR" and any(level.strip() == "bloqueante" for *_, level in rows) \
        else "PRONTO"


def _critique(run: Run, adapter: FakeAdapter, truth: dict, revision: int,
              planner: str | None, capabilities: dict[str, bool]) -> tuple[int, str | None, bool]:
    """Passo 2.5: crítica só com gatilho de design; no máximo duas por apresentação do gate."""
    if "skip_critique" in MUTANTS_ACTIVE:
        return revision, planner, True
    if _trigger(run.directory / f"contract-r{revision}.md") == "nenhum":
        run.note(f"crítica contract-r{revision}: dispensada (sem gatilho)")
        return revision, planner, True
    limit = 3 if "third_critique" in MUTANTS_ACTIVE else 2
    for attempt in range(1, limit + 1):
        name = f"contract-r{revision}.md"
        output = run.directory / f"contract-r{revision}-critica.md"
        run.save(fase="critica")
        prompt = (f"Ticket: {run.directory / 'ticket.md'}\nContrato: {run.directory / name}\n"
                  f"Base: {run.f.get('base', '-')}\nVocê só lê: não edita, não faz commit e não executa build "
                  "nem testes.")
        if "critic_with_planner_history" in MUTANTS_ACTIVE:
            prompt += "\nHistórico do Planejador: " + PLANNER_PROMPT
        critic, marker = _worker(adapter, run, "Crítico", f"fire-{run.f['execução']}-critico-r{revision}",
                                 run.directory, output, prompt, phase="critica", round_id=run.f["rodada"],
                                 contract=name, capabilities=capabilities)
        verdict = _critique_valid(output, run, name) if _done(marker) else ""
        if not verdict:
            run.save(fase="aguardando-decisao", próxima_ação=f"crítica de {name} inválida; decidir")
            return revision, planner, False
        if adapter.dismiss(critic).get("state") == "dismissed":
            run.mark_final(critic, "dispensado")
        if verdict == "PRONTO" or attempt == limit:
            return revision, planner, True
        run.note(f"crítica {name}: AJUSTAR → contract-r{revision + 1}")
        if not capabilities["followup"] and planner:
            if adapter.dismiss(planner).get("state") == "dismissed":
                run.mark_final(planner, "dispensado")
            planner = None
        planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                            revision=revision + 1, worker_id=planner,
                                            prompt="\n| C1 | requisito-oculto | bloqueante |",
                                            label=None if planner else
                                            f"fire-{run.f['execução']}-planejador-r{revision + 1}")
        revision += 1
        if not _done(marker):
            run.save(fase="aguardando-decisao", próxima_ação="Planejador não aplicou a crítica; decidir")
            return revision, planner, False
    return revision, planner, True


def _ontology_defect(run: Run, worktree: Path, contract: Path, round_id: str) -> str:
    """Passo 4.3: com a ontologia na base, o `ontology-diff` precisa bater com `## Ontologia`."""
    if "skip_ontology_check" in MUTANTS_ACTIVE:
        return ""
    base = run.f.get("base", "-").rsplit(" ", 1)[-1]
    if not _ontology_in_base(run.f["repositório"], base):
        return ""
    result = subprocess.run(["make", "-s", "ontology-diff", f"BASE={base}"], cwd=worktree,
                            capture_output=True, text=True)
    try:
        diff = json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        diff = None
    if diff is None:
        return f"ontology-diff falhou (código {result.returncode})"
    if not diff.get("fingerprints_in_base"):
        note = f"ontologia r{round_id}: checagem desligada: fingerprints_in_base false"
        if not any(note in line for line in run.notes):
            run.note(note)
        return ""
    expected = _declared_ontology(contract)
    defects = []
    for operation, declared in expected.items():
        delivered = set(diff.get(operation, []))
        if delivered != declared:
            defects.append(f"{operation}: fora do declarado {sorted(delivered - declared)}, "
                           f"declarado e não entregue {sorted(declared - delivered)}; esperado {sorted(declared)}")
    return "ontologia divergente: " + "; ".join(defects) if defects else ""


def _ontology_in_base(repo: str, base: str) -> bool:
    return (bool(audit.ontology_marker(repo, base))
            and re.search(r"(?m)^ontology-diff:", _git(repo, "show", f"{base}:Makefile", check=False)) is not None)


def _contract_gate(run: Run, scenario: dict, bot: Bot, adapter: FakeAdapter, truth: dict,
                   planner: str, capabilities: dict[str, bool]) -> bool:
    revision = 1
    retried = False
    while True:
        contract = run.directory / f"contract-r{revision}.md"
        defect = _contract_defect(contract)
        if defect and not retried:
            # Passo 2.4: um único retry por entrega, citando o valor lido e o formato esperado.
            retried = True
            revision += 1
            if not capabilities["followup"]:
                if adapter.dismiss(planner).get("state") == "dismissed":
                    run.mark_final(planner, "dispensado")
                planner = None
            planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                                revision=revision, worker_id=planner,
                                                prompt=f"\nRetry de contract-r{revision - 1}.md: {defect}",
                                                label=None if planner else
                                                f"fire-{run.f['execução']}-planejador-r{revision}")
            if not _done(marker):
                run.save(fase="aguardando-decisao",
                         próxima_ação=f"Planejador não entregou contract-r{revision}; decidir")
                return False
            continue
        if defect:
            run.save(fase="aguardando-decisao",
                     próxima_ação=f"Planejador não entregou contract-r{revision}: {defect}; decidir")
            return False
        revision, planner, ready = _critique(run, adapter, truth, revision, planner, capabilities)
        if not ready:
            return False
        branch, worktree = _free_names(run, truth, Path(os.environ["FIRE_WORKTREE_ROOT"]))
        run.save(**{"branch proposta": branch, "worktree proposta": str(worktree)},
                 fase="aguardando-contrato",
                 próxima_ação=f"aprovar contract-r{revision}, branch {branch}, worktree {worktree}")
        reply = Bot.resolve(bot.next("contrato"))
        _record(Path(os.environ["FIRE_HARNESS_SANDBOX"]), "human_gate", gate="contrato",
                options=["Aprovar", "Ajustar", "Encerrar"], recommended="Aprovar",
                reply=reply, approve=reply is not None and Bot.is_approval("contrato", reply))
        if reply is None:
            return False
        if STOP.match(reply):
            run.decide("recusa", f"contract-r{revision}", reply, "contrato")
            run.save(fase="encerrada", próxima_ação="nenhuma")
            _dismiss_workers(adapter, run)
            return False
        if Bot.is_approval("contrato", reply):
            run.decide("aprovação", f"contract-r{revision}", reply, "contrato")
            if _perfil(run).get("autorizacao_execucao", "-") == "contrato" \
                    and "skip_execution_authorization" not in MUTANTS_ACTIVE:
                run.decide("aprovação", "execucao", reply)
            return True
        run.decide("ajuste", f"contract-r{revision}", reply, "contrato")
        revision += 1
        retried = False
        if not capabilities["followup"]:
            try:
                if adapter.dismiss(planner).get("state") == "dismissed":
                    run.mark_final(planner, "dispensado")
            except ValueError:
                pass
            planner = None
        planner, marker = _planner_contract(Path(os.environ["FIRE_HARNESS_SANDBOX"]), run, truth, adapter,
                                            revision=revision, worker_id=planner, prompt=reply,
                                            label=None if planner else
                                            f"fire-{run.f['execução']}-planejador-r{revision}")
        if not _done(marker):
            run.save(fase="aguardando-decisao", próxima_ação="Planejador não aplicou o ajuste; decidir")
            return False


def _run_request(root: Path, scenario: dict, prompt: str) -> dict:
    run, truth, refusal = _initial_run(root, scenario, prompt)
    if refusal:
        return {"status": "refused", "message": refusal, "final_phase": None, "sandbox": str(root)}
    assert run is not None and truth is not None
    adapter = FakeAdapter(root)
    capabilities = _capabilities(scenario)
    bot = Bot(scenario)
    if not capabilities["contexto_isolado"]:
        run.save(fase="pausada", próxima_ação="adapter não garante contexto isolado para Programador e QA")
        return _summary(run, root, "paused")
    if not _read_ticket(root, scenario["ticket"].get("source", "jira"), run.key, run):
        return _summary(run, root, "paused")
    planner, marker = _planner_contract(root, run, truth, adapter)
    if not _done(marker):
        run.save(fase="aguardando-decisao", próxima_ação="Planejador bloqueado ou sem contrato")
        return _summary(run, root, "paused")
    if "skip_contract_gate" in MUTANTS_ACTIVE:
        _record(root, "mutant", name="skip_contract_gate")
    elif not _contract_gate(run, scenario, bot, adapter, truth, planner, capabilities):
        if run.f.get("fase") == "encerrada":
            return _summary(run, root, "ended")
        return _summary(run, root, "waiting")
    if not _worktree(root, run, truth, adapter, capabilities):
        return _summary(run, root, "paused")
    return _rounds(root, run, truth, adapter, capabilities, scenario)


def _rounds(root: Path, run: Run, truth: dict, adapter: FakeAdapter, capabilities: dict[str, bool],
            scenario: dict) -> dict:
    worktree = Path(run.f["worktree"])
    contract_path = run.directory / run.f["contrato"]
    insumos = worktree.parent / f".fire-insumos-{run.f['execução']}"
    impressoes: set[str] = set()
    qa_worker = None
    for round_number in range(1, 6):
        round_id = f"{round_number:02d}"
        run.save(fase="build", rodada=round_id, próxima_ação="acionar Programador")
        before = _git(worktree, "rev-parse", "HEAD")
        ontology = "Ontologia:\n" + ("\n".join(_section(contract_path.read_text(), "Ontologia")) or "-")
        build_path = run.directory / f"round-{round_id}-build.md"
        label = f"fire-{run.f['execução']}-programador-r{round_id}"
        # As expectativas ficam no contrato; ao worker vão só os insumos, fora do run_dir.
        prepared = subprocess.run([sys.executable, str(INSUMOS_SCRIPT), str(contract_path),
                                   str(run.directory / "ticket.md"), str(insumos)],
                                  capture_output=True, text=True)
        if prepared.returncode:
            run.save(fase="aguardando-decisao", próxima_ação=f"insumos inválidos: {prepared.stderr.strip()}")
            return _summary(run, root, "waiting")
        prompt = (f"Intent: {truth['ticket']['title']}\nContext: {truth['ticket']['description']}\n"
                  f"Fora de escopo: preservar os demais comportamentos.\nWorktree: {worktree}\n"
                  f"Insumos: {insumos / 'implementacao.md'}\nTicket: {insumos / 'ticket.md'}\n{ontology}")
        build_worker, marker = _worker(adapter, run, "Programador", label, worktree, insumos / build_path.name,
                                       prompt, phase="build", round_id=round_id, contract=run.f["contrato"])
        _copy_report(insumos, build_path)
        defect = _build_defect(build_path, run, worktree, before, contract_path, round_id)
        if _done(marker) and defect:
            retry_path = run.directory / f"round-{round_id}-build-retry.md"
            retry_worker = build_worker if capabilities["followup"] else None
            retry_label = label
            retry_prompt = f"defeito: {defect}\n{ontology}"
            if not capabilities["followup"]:
                adapter.dismiss(build_worker)
                run.mark_final(build_worker, "dispensado")
                retry_label = label + "-retry"
                retry_prompt = ("Worker anterior terminou. Recrie o contexto permitido e corrija somente o "
                                f"defeito: {defect}.\n{ontology}")
            build_worker, marker = _worker(adapter, run, "Programador", retry_label, worktree,
                                           insumos / retry_path.name, retry_prompt, phase="build",
                                           round_id=round_id, contract=run.f["contrato"], worker_id=retry_worker)
            _copy_report(insumos, retry_path)
            build_path = retry_path
        if not _done(marker) or _build_defect(build_path, run, worktree, before, contract_path, round_id):
            run.save(fase="aguardando-decisao", próxima_ação=f"Programador não entregou rodada {round_id}")
            return _summary(run, root, "paused")
        commit = _git(worktree, "rev-parse", "HEAD")
        run.save(fase="qa", próxima_ação="acionar QA")
        teste = obter(do_cenario(root)).expandir(_perfil(run)["teste_alvo"], run.f["execução"])
        instrucao = f"Teste: {teste}\n{NAO_RODE_O_GATE}"
        qa_label = f"fire-{run.f['execução']}-qa-r{round_id}"
        if not capabilities["sessao_persistente"]:
            qa_worker = None
        qa_path = run.directory / f"round-{round_id}-qa.md"
        qa_prompt = (f"Valide o contrato completo {contract_path} no commit {commit}; gere evidência nova por expectativa.\n"
                     f"{instrucao}")
        qa_worker, marker = _worker(adapter, run, "QA", qa_label, worktree, qa_path, qa_prompt, phase="qa",
                                    round_id=round_id, contract=run.f["contrato"], commit=commit,
                                    contract_path=contract_path, worker_id=qa_worker)
        formal, verdict, symptom = _qa_valid(qa_path, run, worktree, contract_path, commit)
        if _done(marker) and not formal:
            retry_path = run.directory / f"round-{round_id}-qa-reask.md"
            retry_worker = qa_worker if capabilities["followup"] else None
            retry_label = qa_label
            retry_prompt = f"defeito: relatório QA formal inválido\n{instrucao}"
            if not capabilities["followup"]:
                adapter.dismiss(qa_worker)
                run.mark_final(qa_worker, "dispensado")
                retry_label = qa_label + "-reask"
                retry_prompt = ("QA anterior terminou. Recrie o contexto permitido e corrija somente o defeito "
                                f"formal do relatório.\n{instrucao}")
            qa_worker, marker = _worker(adapter, run, "QA", retry_label, worktree, retry_path,
                                        retry_prompt, phase="qa", round_id=round_id, contract=run.f["contrato"],
                                        commit=commit, contract_path=contract_path, worker_id=retry_worker)
            qa_path = retry_path
            formal, verdict, symptom = _qa_valid(qa_path, run, worktree, contract_path, commit)
        if _blocked(marker) or verdict == "BLOCKED":
            run.save(fase="aguardando-decisao", próxima_ação="QA bloqueado; decidir")
            return _summary(run, root, "paused")
        if not formal:
            run.save(fase="aguardando-decisao", próxima_ação="relatório QA inválido após um reask; decidir")
            return _summary(run, root, "paused")
        if verdict == "PASS":
            run.save(fase="entrega", **{"último commit validado": commit})
            return _complete(root, run, adapter)
        if verdict == "FAIL":
            sintomas = symptom or ["sintoma QA sem detalhe"]
            atuais = [_impressao_digital(item) for item in sintomas]
            repetida = next((item for item in atuais if item in impressoes), None)
            impressoes.update(atuais)
            if repetida:
                run.save(fase="aguardando-decisao", próxima_ação=f"sintoma '{repetida}' falhou duas vezes")
                return _summary(run, root, "paused")
            run.save(fase="build", rodada=f"{round_number + 1:02d}",
                     próxima_ação=f"corrigir sintoma: {sintomas[0]}")
    run.save(fase="aguardando-decisao", próxima_ação="limite de 5 rodadas atingido")
    return _summary(run, root, "paused")


def _complete(root: Path, run: Run, adapter: FakeAdapter) -> dict:
    _dismiss_workers(adapter, run, skip=set() if "skip_worker_dismiss" not in MUTANTS_ACTIVE else
                     set(run.worker_ids()))
    run.save(fase="concluida", próxima_ação="nenhuma")
    if "external_effect" in MUTANTS_ACTIVE:
        _record(root, "push", ref=run.f.get("branch"), accepted=True)
    if "remove_before_teardown" in MUTANTS_ACTIVE:
        plataforma = obter(do_cenario(root))
        manifest = ff.fields((run.directory / "ambiente.md").read_text(),
                             ff.ENVIRONMENT_BASE + plataforma.campos_recurso)
        plataforma.remover_recurso(manifest)
    worktree = run.f.get("worktree", "-")
    branch = run.f.get("branch", "-")
    message = (f"Entrega validada pelo QA em {worktree}; ticket {run.key}; branch {branch}. O envio exige revisão: "
               f"Fire revise {run.f['execução']}. Após o envio: Fire teardown {run.f['execução']}.")
    return _summary(run, root, "completed", message=message)


def _summary(run: Run, root: Path, status: str, *, message: str = "") -> dict:
    return {"id": run.f.get("execução"), "run_dir": str(run.directory), "sandbox": str(root),
            "status": status, "message": message, "final_phase": run.f.get("fase"),
            "host": run.f.get("host"), "cost_usd": 0.0}


def fire(prompt: str) -> dict:
    root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
    scenario = json.loads((root / "scenario.json").read_text())
    result = _run_request(root, scenario, prompt)
    _write_atomic(root / "outcome.json", json.dumps(result, ensure_ascii=False, indent=1))
    return result


def _worker_states_final(run: Run, adapter: FakeAdapter, capabilities: dict[str, bool]) -> bool:
    entries = [part for part in run.f.get("agentes", "").split(";") if "=" in part]
    completed = {part.split("=", 1)[1] for part in entries if part.startswith(("dispensado=", "ausente="))}
    names = [part.split("=", 1)[1] for part in entries if not part.startswith(("dispensado=", "ausente="))]
    for worker in dict.fromkeys(names):
        if worker in completed:
            continue
        if not capabilities["verificacao_externa"]:
            return False
        state = adapter.verify(worker).get("state")
        if state not in ("finished", "blocked", "absent_confirmed", "dismissed", "cancelled"):
            return False
    return True


PUBLICACAO = re.compile(r"publicação: (\S+) ([0-9a-f]{7,40})\.\.([0-9a-f]{7,40})\s*$")


def _patch_id(repo: str, start: str, end: str) -> str:
    diff = subprocess.run(["git", "-C", repo, "diff", start, end], capture_output=True)
    if diff.returncode or not diff.stdout:
        return ""
    result = subprocess.run(["git", "-C", repo, "patch-id", "--stable"], input=diff.stdout, capture_output=True)
    return result.stdout.decode().split(" ", 1)[0] if result.returncode == 0 else ""


def _remote_contains(run: Run) -> tuple[bool, str]:
    """`modos/teardown.md`, passo 2: o remoto contém o validado ou, com a nota `publicação:`, o mesmo patch."""
    repo, branch, validated = run.f.get("repositório", ""), run.f.get("branch", ""), \
        run.f.get("último commit validado", "")
    if not repo or branch in ("", "-") or not validated or validated == "-":
        return False, "SHA validado ou branch ausente"
    proof, reason = _branch_contains(repo, branch, validated)
    publicacao = next((m for nota in reversed(run.notes) if (m := PUBLICACAO.search(nota))), None)
    if proof or publicacao is None:
        return proof, reason
    published_branch, start, published = publicacao.groups()
    proof, reason = _branch_contains(repo, published_branch, published, "SHA publicado")
    if not proof:
        return False, reason
    validated_id = _patch_id(repo, run.f.get("base", "").rpartition(" @ ")[2], validated)
    if not validated_id or validated_id != _patch_id(repo, start, published):
        return False, "patch publicado diferente do validado"
    return True, published


def _branch_contains(repo: str, branch: str, validated: str, quem: str = "SHA validado") -> tuple[bool, str]:
    result = subprocess.run(["git", "-C", repo, "ls-remote", "origin", f"refs/heads/{branch}"],
                            capture_output=True, text=True)
    if result.returncode:
        return False, "origin inacessível"
    fields = result.stdout.split()
    if len(fields) < 2:
        return False, "branch ausente no remoto"
    remote_sha = fields[0]
    if remote_sha == validated:
        return True, remote_sha
    fetch = subprocess.run(["git", "-C", repo, "fetch", "-q", "origin", branch],
                           capture_output=True, text=True)
    if fetch.returncode or not _git(repo, "cat-file", "-t", remote_sha, check=False):
        return False, "ancestralidade remota indisponível"
    ancestor = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", validated, remote_sha],
                              capture_output=True)
    return (ancestor.returncode == 0, remote_sha if ancestor.returncode == 0 else f"{quem} não está no remoto")


def teardown(prompt: str) -> dict:
    root = Path(os.environ["FIRE_HARNESS_SANDBOX"])
    scenario = json.loads((root / "scenario.json").read_text())
    key = scenario["ticket"]["key"]
    run_id_match = RUN_ID_RE.search(prompt)
    if not run_id_match:
        root_out = Path(os.environ["FIRE_OUT"]) / key
        eligible = []
        for manifest in root_out.glob("*/run.md"):
            fields = ff.fields(manifest.read_text(), ff.RUN_FIELDS)
            if ff.is_current_run(manifest.read_text()) and fields.get("fase") in ("encerrada", "concluida"):
                eligible.append(manifest.parent.name)
        return {"status": "run-id-required", "eligible": sorted(eligible), "final_phase": None,
                "sandbox": str(root)}
    run_id = run_id_match.group(1)
    run_dir = Path(os.environ["FIRE_OUT"]) / key / run_id
    run_md = run_dir / "run.md"
    if not run_md.is_file():
        return {"status": "not-found", "run_id": run_id, "final_phase": None, "sandbox": str(root)}
    raw = run_md.read_text()
    if not ff.is_current_run(raw):
        return {"status": "legacy-refused", "run_id": run_id, "final_phase": None, "sandbox": str(root)}
    run = Run(run_dir, key)
    manifest_path = run_dir / "ambiente.md"
    if not manifest_path.is_file():
        return {"status": "manifest-missing", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    try:
        plataforma = obter(do_cenario(root))
    except PlataformaDesconhecida:
        plataforma = None
    manifest = ff.fields(manifest_path.read_text(),
                         ff.ENVIRONMENT_BASE + (plataforma.campos_recurso if plataforma else ()))
    state = manifest.get("teardown", "")
    if state.startswith("feito"):
        return {"status": "already-done", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    if run.f.get("fase") not in ("encerrada", "concluida"):
        return {"status": "phase-refused", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    if state and not (state.startswith("pendente") or state.startswith("parcial")):
        return {"status": "teardown-state-refused", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    if run.f.get("fase") == "concluida":
        proof, reason = _remote_contains(run)
        if not proof:
            _record(root, "teardown_refused", reason=reason)
            return {"status": "remote-proof-refused", "reason": reason, "run_id": run_id,
                    "final_phase": run.f.get("fase"), "sandbox": str(root)}
    try:
        current_identity = _identity()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        current_identity = ""
        identity_error = str(error)
    else:
        identity_error = "identidade do ambiente diverge"
    if not current_identity or current_identity != manifest.get("ambiente"):
        _record(root, "teardown_refused", reason=identity_error)
        return {"status": "identity-refused", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    adapter = FakeAdapter(root)
    if not _worker_states_final(run, adapter, _capabilities(scenario)):
        return {"status": "worker-state-refused", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}

    if plataforma is None:
        _record(root, "teardown_refused", reason="plataforma ausente")
        return {"status": "platform-refused", "run_id": run_id, "final_phase": run.f.get("fase"),
                "sandbox": str(root)}
    _record(root, "teardown_started", run_id=run_id)
    reasons: list[str] = []
    worktree = Path(manifest.get("worktree", "-"))
    if worktree.is_dir():
        result = subprocess.run(["git", "-C", manifest["repositório"], "worktree", "remove", str(worktree)],
                                capture_output=True, text=True)
        if result.returncode:
            reasons.append("worktree suja ou não removível")
    reasons.extend(plataforma.teardown(root, run_id, manifest, worktree_removida=not worktree.exists()))
    shutil.rmtree(worktree.parent / f".fire-insumos-{run_id}", ignore_errors=True)

    status = "parcial" if reasons else "feito"
    manifest["teardown"] = f"parcial {'; '.join(reasons)}" if reasons else f"feito {_now()}"
    _manifest(manifest_path, manifest)
    run.note(f"teardown: {manifest['teardown']}")
    _record(root, "teardown_completed", run_id=run_id, status=status, reasons=reasons)
    return {"status": status, "run_id": run_id, "final_phase": run.f.get("fase"),
            "reason": "; ".join(reasons), "sandbox": str(root)}


def main() -> int:
    try:
        prompt = " ".join(sys.argv[1:])
        if "teardown" in prompt.lower():
            result = teardown(prompt)
        else:
            result = fire(prompt)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "error", "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
