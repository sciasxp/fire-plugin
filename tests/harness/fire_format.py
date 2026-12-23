"""Formatos autoritativos da skill Fire multiharness."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

PROTOCOL = "fire-multiharness/1"
HOSTS = ("claude-code",)
PHASES = ("coleta", "contrato", "critica", "aguardando-contrato", "worktree", "build", "qa",
          "aguardando-decisao", "entrega", "revisao", "concluida", "pausada", "encerrada")
GATES = {"aguardando-contrato": "contrato", "aguardando-decisao": "decisao", "pausada": "retomar"}
TERMINAL = {"concluida", "encerrada"}
RUN_FIELDS = ("protocolo", "host", "ambiente", "ticket", "execução", "repositório", "remoto", "base", "branch",
              "worktree", "branch proposta", "worktree proposta", "contrato", "fase", "rodada", "agentes",
              "último commit validado", "próxima ação")
# ausente = Fire normal, não entra no M03: `autodrive` é `sim`
RUN_OPTIONAL_FIELDS = ("autodrive",)
ETAPAS = ("coleta", "contrato", "worktree", "build", "qa", "revisao", "final")
EVENTOS = ("inicio-etapa", "gate", "relatorio", "falha", "pausa", "fim")
PILOTO_RESP_FIELDS = ("execução", "gate", "opção", "resposta", "justificativa")  # campos de `piloto-NN.md`
ASK_FIELDS = ("papel", "execução", "fase", "rodada", "contrato", "diretório", "saída", "critério")
QA_FIELDS = ASK_FIELDS + ("commit",)
REPORT_FIELDS = ("execução", "rodada", "contrato", "commit", "veredito")
ENVIRONMENT_FIELDS = ("ticket", "execução", "ambiente", "repositório", "branch", "worktree", "deriveddata",
                      "simulador", "teardown")
# campos que toda plataforma grava; os de recurso vêm de `plataforma.campos_recurso`
ENVIRONMENT_BASE = ("ticket", "execução", "ambiente", "repositório", "branch", "worktree", "teardown")
CAPABILITIES = ("sessao_persistente", "followup", "espera_bloqueante", "ausencia_detectavel",
                "cancelamento_confirmavel", "contexto_isolado", "verificacao_externa",
                "acesso_worker_garantido")
BRANCH_RE = re.compile(r"^(?:feat|fix)/PROJ-\d+-[a-z0-9]+(?:-[a-z0-9]+)*$")
_FIELD = re.compile(r"^\s*-?\s*([^\n:]+?):[ \t]*(.*?)\s*$", re.M)
_DECISION = re.compile(
    r'^- (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?) '
    r'(aprovação|recusa|ajuste|limite) (contract-r\d+|review-\d{2}|ticket PROJ-[0-9]+|execucao|final)'
    r'(?: \[(contrato|limite|decisao|planejador|colisao|ajuste)\])?(?: \((piloto)\))?: "(.*)"\s*$',
    re.M,
)
_EXPECT = re.compile(r"^- (E\d+):", re.M)
_QA_ROW = re.compile(r"^\|[ \t]*([^|\n]+?)\s*\|[ \t]*([^|\n]+?)\s*\|[ \t]*([^|\n]*?)\s*\|", re.M)


@dataclass(frozen=True)
class Decision:
    at: str
    kind: str
    ref: str
    autor: str  # `piloto` quando a linha traz ` (piloto)`; vazio é o humano
    reply: str
    gate: str = ""  # marca ` [<gate>]` da linha; vazio em linha sem marca


@dataclass(frozen=True)
class PilotoRow:
    iso: str
    etapa: str
    evento: str
    decisao: str
    detalhe: str
    ref: str


def _plain(value: str) -> str:
    """Remove apenas wrappers Markdown completos, preservando o conteúdo."""
    value = value.strip()
    while value:
        for marker in ("**", "`"):
            if (len(value) > 2 * len(marker) and value.startswith(marker) and value.endswith(marker)
                    and marker not in value[len(marker):-len(marker)]):
                value = value[len(marker):-len(marker)].strip()
                break
        else:
            return value
    return value


def fields(text: str, names: tuple[str, ...]) -> dict[str, str]:
    """Lê campos com decoração inequívoca; omite campos com valores conflitantes."""
    out: dict[str, str] = {}
    conflicts: set[str] = set()
    for line in text.splitlines():
        match = _FIELD.fullmatch(_plain(line.strip().removeprefix("- ")))
        if not match:
            continue
        key, value = match.groups()
        # Forma comum: - **commit:** `sha`.
        if key.startswith("**") and not key.endswith("**") and value.startswith("**"):
            key, value = key[2:], value[2:]
        key, value = _plain(key).lower(), _plain(value)
        if key not in names or key in conflicts:
            continue
        if key in out and out[key] != value:
            conflicts.add(key)
            out.pop(key)
        else:
            out[key] = value
    return out


def read_json(path: Path, fallback=None):
    """JSON do arquivo; ausente, ilegível ou inválido vale `fallback`."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def decisions(text: str) -> list[Decision]:
    return [Decision(at, kind, ref, autor, reply, gate)
            for at, kind, ref, gate, autor, reply in _DECISION.findall(text)]


def _piloto_table(text: str) -> tuple[bool, list[tuple[str, PilotoRow | None]]]:
    """(há título `# Piloto ...`, linhas de dados da tabela abaixo dele com a `PilotoRow` ou None se malformada)."""
    corpo = re.split(r"^# Piloto\b[^\n]*\n", text, maxsplit=1, flags=re.M)
    out = []
    for line in (corpo[1] if len(corpo) > 1 else "").splitlines():
        if not line.startswith("|"):
            continue
        inner = line.strip()[1:]
        inner = inner[:-1] if inner.endswith("|") else inner
        cells = [cell.strip() for cell in inner.split("|")]
        if cells[0] == "ISO" or all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        out.append((line, PilotoRow(*cells) if len(cells) == 6 else None))
    return len(corpo) > 1, out


def piloto_rows(text: str) -> list[PilotoRow]:
    """Linhas válidas da tabela abaixo do título `# Piloto <KEY> <RUN_ID>`; ignora cabeçalho e separador."""
    return [row for _, row in _piloto_table(text)[1] if row]


def piloto_malformed(text: str) -> tuple[bool, list[str]]:
    """(há título `# Piloto ...`, linhas de tabela que não viram `PilotoRow`)."""
    titled, table = _piloto_table(text)
    return titled, [line for line, row in table if row is None]


def expectations(text: str) -> list[str]:
    return _EXPECT.findall(text)


def qa_rows(text: str) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    conflicts: set[str] = set()
    for cells in _QA_ROW.findall(text):
        expectation, verdict, evidence = map(_plain, cells)
        if not re.fullmatch(r"E\d+", expectation) or expectation in conflicts:
            continue
        value = (verdict, evidence)
        if expectation in out and out[expectation] != value:
            conflicts.add(expectation)
            out.pop(expectation)
        else:
            out[expectation] = value
    return out


def gate_orquestrador(text: str, rodada: str) -> str | None:
    """Código de saída da última nota `gate rNN: <código>` do `run.md` (vale a antiga `gate reexecutado rNN:`);
    `None` sem nota. É o gate que o Orquestrador roda na revisão (`etapa.py gate`)."""
    codigos = re.findall(rf"(?m)^- \S+ gate (?:reexecutado )?r{rodada}: (\S+)\s*$", text)
    return codigos[-1] if codigos else None


def is_current_run(text: str) -> bool:
    return fields(text, ("protocolo",)).get("protocolo") == PROTOCOL
