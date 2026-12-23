"""Auditor atual: marca do gate nas decisões (M23) e crítica sem gatilho (M14)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import audit as audit_atual  # noqa: E402


class MarcaDoGateTest(unittest.TestCase):
    """M23: `contract-rN` e `ticket <KEY>` em `## Decisões` levam `[<gate>]`; as demais refs não."""

    def achados(self, *linhas):
        texto = "".join(f'- 2026-10-15T12:05:00Z {l}: "ok"\n' for l in linhas)
        return [f.id for f in audit_atual._audit_marca(f"## Decisões\n{texto}")]

    def test_linha_sem_marca_acusa(self):
        self.assertEqual(self.achados("aprovação contract-r1", "ajuste ticket PROJ-1"), ["M23", "M23"])

    def test_linha_com_marca_nao_acusa(self):
        self.assertEqual(self.achados("aprovação contract-r1 [contrato]", "ajuste ticket PROJ-1 [planejador]",
                                      "limite contract-r2 [limite]"), [])

    def test_refs_sem_marca_nao_acusam(self):
        self.assertEqual(self.achados("aprovação review-01", "aprovação execucao", "aprovação final"), [])


class CriticaSemGatilhoTest(unittest.TestCase):
    """M14: contrato aprovado sem gatilho. Fire normal exige a nota `dispensada`; com `autodrive: sim`, a crítica
    (ou `não executada`) vale, e `dispensada` segue aceita para run antigo ou retomado."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "contract-r1.md").write_text("## Decisões e lacunas\n- gatilho de design: nenhum\n")

    def achados(self, autodrive, *notas, critica=False):
        if critica:
            (self.dir / "contract-r1-critica.md").write_text("# Crítica contract-r1\n")
        campo = "- autodrive: sim\n" if autodrive else ""
        texto = (f"{campo}## Decisões\n- 2026-10-15T12:05:00Z aprovação contract-r1 [contrato]: \"ok\"\n"
                 "## Notas\n" + "".join(f"- 2026-10-15T12:00:00Z {nota}\n" for nota in notas))
        return [f.id for f in audit_atual._audit_critique(self.dir, texto, [], [0])]

    def test_fire_normal_continua_exigindo_a_nota_dispensada(self):
        self.assertEqual(self.achados(False), ["M14"])
        self.assertEqual(self.achados(False, "crítica contract-r1: dispensada (sem gatilho)"), [])
        self.assertEqual(self.achados(False, "crítica contract-r1: sem gatilho (autodrive)", critica=True), ["M14"])

    def test_autodrive_aceita_a_critica_sem_gatilho(self):
        self.assertEqual(self.achados(True, "crítica contract-r1: sem gatilho (autodrive)", critica=True), [])

    def test_autodrive_exige_a_critica_ou_uma_nota_valida(self):
        self.assertEqual(self.achados(True), ["M14"])
        self.assertEqual(self.achados(True, "crítica contract-r1: sem gatilho (autodrive)"), ["M14"])
        self.assertEqual(self.achados(True, critica=True), ["M14"])

    def test_autodrive_nao_acusa_run_antigo_nem_sem_contexto_isolado(self):
        self.assertEqual(self.achados(True, "crítica contract-r1: dispensada (sem gatilho)"), [])
        self.assertEqual(self.achados(True, "crítica contract-r1: não executada: contexto_isolado"), [])


if __name__ == "__main__":
    unittest.main()
