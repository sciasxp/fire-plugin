"""Auditor atual: marca do gate nas decisões (M23) e crítica sem gatilho (M14)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit as audit_atual  # noqa: E402


class MarcaDoGateTest(unittest.TestCase):
    """M23: `contract-rN` e `ticket <KEY>` em `## Decisions` levam `[<gate>]`; as demais refs não."""

    def findings(self, *lines):
        text = "".join(f'- 2026-10-15T12:05:00Z {l}: "ok"\n' for l in lines)
        return [f.id for f in audit_atual._audit_marca(f"## Decisions\n{text}")]

    def test_linha_sem_marca_acusa(self):
        self.assertEqual(self.findings("approval contract-r1", "adjustment ticket PROJ-1"), ["M23", "M23"])

    def test_linha_com_marca_nao_acusa(self):
        self.assertEqual(self.findings("approval contract-r1 [contract]", "adjustment ticket PROJ-1 [planner]",
                                      "limit contract-r2 [limit]"), [])

    def test_refs_sem_marca_nao_acusam(self):
        self.assertEqual(self.findings("approval review-01", "approval execution", "approval final"), [])


class CriticaSemGatilhoTest(unittest.TestCase):
    """M14: contrato aprovado sem gatilho. Fire normal exige a nota `waived`; com `autodrive: yes`, a crítica
    (ou `not run`) vale, e `waived` segue aceita para run antigo ou retomado."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "contract-r1.md").write_text("## Decisions and gaps\n- design trigger: none\n")

    def findings(self, autodrive, *notes, critica=False):
        if critica:
            (self.dir / "contract-r1-critique.md").write_text("# Critique contract-r1\n")
        field = "- autodrive: yes\n" if autodrive else ""
        text = (f"{field}## Decisions\n- 2026-10-15T12:05:00Z approval contract-r1 [contract]: \"ok\"\n"
                 "## Notes\n" + "".join(f"- 2026-10-15T12:00:00Z {note}\n" for note in notes))
        return [f.id for f in audit_atual._audit_critique(self.dir, text, [], [0])]

    def test_fire_normal_continua_exigindo_a_nota_dispensada(self):
        self.assertEqual(self.findings(False), ["M14"])
        self.assertEqual(self.findings(False, "critique contract-r1: waived (no trigger)"), [])
        self.assertEqual(self.findings(False, "critique contract-r1: no trigger (autodrive)", critica=True), ["M14"])

    def test_autodrive_aceita_a_critica_sem_gatilho(self):
        self.assertEqual(self.findings(True, "critique contract-r1: no trigger (autodrive)", critica=True), [])

    def test_autodrive_exige_a_critica_ou_uma_nota_valida(self):
        self.assertEqual(self.findings(True), ["M14"])
        self.assertEqual(self.findings(True, "critique contract-r1: no trigger (autodrive)"), ["M14"])
        self.assertEqual(self.findings(True, critica=True), ["M14"])

    def test_autodrive_nao_acusa_run_antigo_nem_sem_contexto_isolado(self):
        self.assertEqual(self.findings(True, "critique contract-r1: waived (no trigger)"), [])
        self.assertEqual(self.findings(True, "critique contract-r1: not run: isolated_context"), [])


if __name__ == "__main__":
    unittest.main()
